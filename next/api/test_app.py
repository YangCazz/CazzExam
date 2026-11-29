from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient

from accounts import SESSION_COOKIE
from app import create_app
from practice_content import QUESTIONS, TOPIC_ONLY_QUESTIONS, TOPIC_QUESTIONS
from topic_content import TOPIC_SLUG

PREFIX = "/api/v1"


class ContentApiTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.study_db = Path(directory) / "study.sqlite3"
        self.app = create_app(study_db_path=self.study_db)
        self.client = self.enterContext(TestClient(self.app))

    def test_explore_without_default_qualification(self):
        data = self.client.get(PREFIX + "/concepts").json()
        self.assertGreaterEqual(len(data["items"]), 7)
        self.assertTrue(data["content_version"])
        self.assertEqual(len({c["id"] for c in data["items"]}), len(data["items"]))
        self.assertTrue(all(c["match_reason"] is None for c in data["items"]))

    def test_search_exact_alias_chinese_question_and_empty(self):
        for q, slug, reason in [
            ("事务一致性", "transaction-consistency", "标题完全匹配"),
            (" ＯＵＴＢＯＸ ", "transactional-outbox", "别名完全匹配"),
            ("服务拆分后为什么会遇到事务一致性？", "service-decomposition", "问题中包含概念标题"),
            ("拆分", "service-decomposition", "标题包含关键词"),
        ]:
            with self.subTest(q=q):
                items = self.client.get(PREFIX + "/concepts", params={"q": q}).json()["items"]
                self.assertEqual(items[0]["slug"], slug)
                self.assertEqual(items[0]["match_reason"], reason)
        for q in ("xyz无匹配xyz", "%", "_", "' OR 1=1 --", "acidity"):
            with self.subTest(q=q):
                self.assertEqual(self.client.get(PREFIX + "/concepts", params={"q": q}).json()["items"], [])
        self.assertEqual(self.client.get(PREFIX + "/concepts", params={"q": "a" * 121}).status_code, 422)

    def test_directional_relation_links_resolve(self):
        first = self.client.get(PREFIX + "/concepts/service-decomposition").json()
        self.assertEqual({section["heading"] for section in first["sections"]},
                         {"核心解释", "实际例子", "贯穿案例", "边界与取舍"})
        self.assertEqual(first["sections"][2]["heading"], "贯穿案例")
        self.assertIn("未知", first["sections"][2]["body"])
        self.assertIn("原创", first["source_label"])
        self.assertEqual(first["relations"][0]["slug"], "transaction-consistency")
        self.assertTrue(first["relations"][0]["reason"])
        second = self.client.get(PREFIX + "/concepts/" + first["relations"][0]["slug"]).json()
        self.assertNotIn(first["slug"], [r["slug"] for r in second["relations"]])
        self.assertEqual(self.client.get(PREFIX + "/concepts/does-not-exist").status_code, 404)

    def test_topic_detail_and_conjunctive_search_clues(self):
        topic = self.client.get(PREFIX + "/topics/" + TOPIC_SLUG).json()
        self.assertEqual(topic["slug"], TOPIC_SLUG)
        self.assertEqual(topic["title"], "跨服务一致性")
        self.assertEqual(topic["qualification"], "architect")
        self.assertEqual([chapter["slug"] for chapter in topic["chapters"]],
                         ["service-decomposition", "transaction-consistency",
                          "transactional-outbox", "idempotency"])
        concepts = {item["slug"]: item["title"]
                    for item in self.client.get(PREFIX + "/concepts").json()["items"]}
        self.assertEqual([chapter["title"] for chapter in topic["chapters"]],
                         [concepts[chapter["slug"]] for chapter in topic["chapters"]])
        self.assertTrue(all(chapter["question"] and chapter["objective"]
                            for chapter in topic["chapters"]))
        self.assertEqual(topic["practice_count"], 10)
        self.assertEqual(topic["reference"]["title"], "《系统架构设计师考试大纲》（2022 年审定）")
        self.assertEqual(topic["reference"]["url"],
                         "https://www.tup.tsinghua.edu.cn/upload/books/yz/091904-01.pdf")
        self.assertIn("原创", topic["reference"]["note"])
        self.assertTrue(topic["content_version"])
        self.assertEqual(self.client.get(PREFIX + "/topics/unknown").status_code, 404)

        for query, slug in [
            ("为什么系统拆分之后反而更复杂？", "service-decomposition"),
            ("为什么系统拆分之后，反而更复杂？", "service-decomposition"),
            ("系统 拆分 之后 更 耦合", "service-decomposition"),
            ("两个用户同时抢最后一个名额怎么办", "transaction-consistency"),
            ("把系统拆成多个服务后，为什么变得难排查？", "service-decomposition"),
            ("两个人一起抢最后一张票怎么办？", "transaction-consistency"),
            ("订单已经写入了，提醒却发不出去怎么办？", "transactional-outbox"),
            ("短信怎么发了两遍？", "idempotency"),
            ("数据已提交但通知失败怎么办", "transactional-outbox"),
            ("已经扣了库存，通知却没发出去怎么办", "transactional-outbox"),
            ("为什么消息会重复发送？", "idempotency"),
            ("顾客同时下单只剩一件，该怎么防止超卖？", "transaction-consistency"),
            ("数据库更新成功了，程序崩溃，导致短信没发出", "transactional-outbox"),
        ]:
            with self.subTest(query=query):
                items = self.client.get(PREFIX + "/concepts", params={"q": query}).json()["items"]
                self.assertEqual(items[0]["slug"], slug)
                self.assertEqual(items[0]["match_reason"], "专题问题线索：跨服务一致性")
        self.assertEqual(self.client.get(PREFIX + "/concepts", params={"q": "系统拆分"}).json()["items"], [])

    def test_qualifications_filter_same_concept_with_distinct_editorial_lenses(self):
        items = self.client.get(PREFIX + "/qualifications").json()["items"]
        self.assertEqual(len(items), 5)
        for q in ("architect", "systems-analyst"):
            filtered = self.client.get(PREFIX + "/concepts",
                                       params={"qualification": q, "q": "质量属性场景"}).json()["items"]
            self.assertEqual([row["id"] for row in filtered], ["cx-007"])
        detail = self.client.get(PREFIX + "/concepts/quality-attribute-scenario").json()
        self.assertEqual(len({m["label"] for m in detail["mappings"]}), 2)
        self.assertTrue(all(m["evidence_status"] == "editorial_topic" and m["source_url"] is None
                            for m in detail["mappings"]))
        self.assertEqual(self.client.get(PREFIX + "/concepts?qualification=network-planner").json()["items"], [])
        self.assertEqual(self.client.get(PREFIX + "/concepts?qualification=unknown").status_code, 422)

    def test_separate_startups_have_isolated_read_only_databases(self):
        with TestClient(create_app(study_db_path=self.study_db)) as another:
            self.assertEqual(self.client.get(PREFIX + "/concepts").json(),
                             another.get(PREFIX + "/concepts").json())
            self.assertIsNot(self.app.state.db, another.app.state.db)
        self.assertEqual(self.app.state.db.execute("PRAGMA database_list").fetchone()["file"], "")
        self.assertEqual(self.app.state.db.execute("PRAGMA foreign_key_check").fetchall(), [])
        with self.assertRaises(sqlite3.OperationalError):
            self.app.state.db.execute("DELETE FROM concept")


class StudyApiTests(unittest.TestCase):
    slug = "service-decomposition"
    study_path = PREFIX + "/study"
    entry_path = study_path + "/" + slug
    practice_path = PREFIX + "/practice"

    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.study_db = Path(directory) / "private" / "study.sqlite3"

    def test_partial_entries_persist_across_lifespans(self):
        with TestClient(create_app(study_db_path=self.study_db)) as client:
            self.assertEqual(client.get(self.study_path).json(), {
                "entries": [], "practice": {"answered": 0, "correct": 0}, "review": [],
            })
            saved = client.patch(self.entry_path, json={"saved": True}).json()
            self.assertEqual(saved["title"], "服务拆分")
            self.assertEqual(saved["slug"], self.slug)
            self.assertTrue(saved["summary"])
            self.assertIsNone(saved["last_read_at"])
            note = client.patch(self.entry_path, json={"note": "自己的笔记\n第二行"}).json()
            self.assertTrue(note["saved"])
            read = client.patch(self.entry_path, json={"mark_read": True}).json()
            self.assertEqual(read["note"], note["note"])
            self.assertTrue(read["last_read_at"].endswith("+00:00"))

        with TestClient(create_app(study_db_path=self.study_db)) as client:
            response = client.get(self.study_path)
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertEqual(response.json()["entries"], [read])
            cleared = client.patch(self.entry_path, json={"saved": False, "note": " \n "}).json()
            self.assertFalse(cleared["saved"])
            self.assertEqual(cleared["note"], "")
            self.assertEqual(cleared["last_read_at"], read["last_read_at"])
            self.assertEqual(client.get(self.study_path).json()["entries"], [cleared])

    def test_patch_validation_and_unvisited_clear(self):
        with TestClient(create_app(study_db_path=self.study_db)) as client:
            for changes in ({}, {"saved": "false"}, {"saved": None}, {"note": "字" * 2001},
                            {"note": 123}, {"mark_read": False}, {"unexpected": True}):
                with self.subTest(changes=changes):
                    self.assertEqual(client.patch(self.entry_path, json=changes).status_code, 422)
            self.assertEqual(client.patch(self.study_path + "/unknown", json={"saved": True}).status_code, 404)
            self.assertEqual(client.patch(self.entry_path, json={"note": "字" * 2000}).status_code, 200)
            self.assertEqual(client.patch(self.entry_path, json={"note": ""}).status_code, 200)
            self.assertEqual(client.get(self.study_path).json()["entries"], [])

    def test_original_practice_is_filtered_and_only_reveals_answers_after_grading(self):
        with TestClient(create_app(study_db_path=self.study_db)) as client:
            bank = client.get(self.practice_path).json()["questions"]
            concepts = client.get(PREFIX + "/concepts").json()["items"]
            self.assertGreaterEqual(len(bank), 12)
            self.assertEqual({question["slug"] for question in bank}, {concept["slug"] for concept in concepts})
            self.assertEqual(len({question["id"] for question in bank}), len(bank))
            filtered = client.get(self.practice_path, params={"slug": self.slug}).json()["questions"]
            self.assertEqual(filtered, [question for question in bank if question["slug"] == self.slug])
            self.assertEqual(client.get(self.practice_path, params={"qualification": "architect"}).json()["questions"], bank)
            self.assertEqual(client.get(self.practice_path, params={"qualification": "systems-analyst"}).json()["questions"],
                             [question for question in bank if question["slug"] == "quality-attribute-scenario"])
            self.assertEqual(client.get(self.practice_path, params={"qualification": "network-planner"}).json()["questions"], [])
            self.assertEqual(client.get(self.practice_path, params={"qualification": "unknown"}).status_code, 422)
            self.assertEqual(client.get(self.practice_path, params={"slug": "unknown"}).status_code, 404)
            question = filtered[0]
            for params, expected in [
                ({"question": question["id"]}, [question]),
                ({"question": question["id"], "slug": self.slug}, [question]),
                ({"question": question["id"], "slug": "idempotency"}, []),
                ({"question": question["id"], "qualification": "network-planner"}, [question]),
                ({"slug": self.slug, "qualification": "network-planner"}, filtered),
            ]:
                with self.subTest(params=params):
                    self.assertEqual(client.get(self.practice_path, params=params).json()["questions"], expected)
            self.assertEqual(client.get(self.practice_path, params={"question": "unknown"}).status_code, 404)
            self.assertEqual(set(question), {"id", "slug", "concept_title", "prompt", "options"})
            self.assertEqual(len({option["text"] for option in question["options"]}), 4)
            self.assertTrue(all(set(option) == {"id", "text"} for option in question["options"]))
            answer_path = self.practice_path + "/" + question["id"] + "/answer"
            self.assertEqual(client.post(answer_path, json={"option_id": "missing"}).status_code, 422)
            self.assertEqual(client.post(self.practice_path + "/missing/answer", json={"option_id": "a"}).status_code, 404)
            wrong = client.post(answer_path, json={"option_id": "a", "attempt_id": "first"}).json()
            self.assertFalse(wrong["correct"])
            self.assertEqual(wrong["correct_option_id"], "b")
            self.assertTrue(wrong["explanation"])
            retry = client.post(answer_path, json={"option_id": "a", "attempt_id": "first"})
            self.assertEqual(retry.json(), wrong)
            self.assertEqual(client.post(answer_path, json={"option_id": "b", "attempt_id": "first"}).status_code, 409)
            right = client.post(answer_path, json={"option_id": "b", "attempt_id": "second"}).json()
            self.assertTrue(right["correct"])

        with TestClient(create_app(study_db_path=self.study_db)) as client:
            expected_stats = {"answered": 2, "correct": 1}
            self.assertEqual(client.get(self.study_path).json()["practice"], expected_stats)
            exported = client.get(self.study_path + "/export").json()
            self.assertEqual(exported["practice"], expected_stats)
            self.assertEqual(exported["entries"], [])
            self.assertTrue(exported["exported_at"].endswith("+00:00"))
            first, second = exported["attempts"]
            self.assertEqual(first["question_id"], question["id"])
            self.assertEqual(first["option_id"], "a")
            self.assertFalse(first["correct"])
            self.assertTrue(first["answered_at"].endswith("+00:00"))
            self.assertNotIn("attempt_id", first)
            self.assertTrue(second["correct"])

    def test_topic_practice_bank_order_and_selection_priority(self):
        with TestClient(create_app(study_db_path=self.study_db)) as client:
            ordinary = client.get(self.practice_path).json()["questions"]
            self.assertEqual(len(ordinary), 12)
            self.assertEqual([item["id"] for item in ordinary], [item.id for item in QUESTIONS])
            topic = client.get(self.practice_path, params={"topic": TOPIC_SLUG}).json()["questions"]
            self.assertEqual(len(topic), 10)
            self.assertEqual([item["id"] for item in topic], [item.id for item in TOPIC_QUESTIONS])
            self.assertEqual([item["slug"] for item in topic], [
                "service-decomposition", "service-decomposition",
                "transaction-consistency", "transaction-consistency",
                "transactional-outbox", "transactional-outbox", "transactional-outbox",
                "idempotency", "idempotency", "idempotency",
            ])
            self.assertEqual(set(topic[0]), {"id", "slug", "concept_title", "prompt", "options"})
            for lens in ("architect", "network-planner"):
                self.assertEqual(client.get(self.practice_path, params={
                    "topic": TOPIC_SLUG, "qualification": lens}).json()["questions"], topic)
            by_slug = client.get(self.practice_path,
                                 params={"slug": "service-decomposition"}).json()["questions"]
            self.assertEqual(client.get(self.practice_path, params={
                "slug": "service-decomposition", "topic": TOPIC_SLUG}).json()["questions"], by_slug)
            variant = topic[-1]
            self.assertEqual(client.get(self.practice_path, params={
                "question": variant["id"], "topic": TOPIC_SLUG}).json()["questions"], [variant])
            self.assertEqual(client.get(self.practice_path, params={"topic": "unknown"}).status_code, 404)

    def test_topic_variants_grade_and_reenter_review(self):
        answer_paths = {}
        with TestClient(create_app(study_db_path=self.study_db)) as client:
            for index, question in enumerate(TOPIC_ONLY_QUESTIONS):
                wrong = next(option for option in ("a", "b", "c", "d")
                             if option != question.answer)
                path = self.practice_path + "/" + question.id + "/answer"
                payload = client.post(path, json={"option_id": wrong,
                                                  "attempt_id": f"topic-{index}"}).json()
                self.assertFalse(payload["correct"])
                self.assertEqual(payload["correct_option_id"], question.answer)
                self.assertTrue(payload["explanation"])
                answer_paths[question.id] = path
            review = client.get(self.study_path).json()["review"]
            self.assertEqual([item["id"] for item in review],
                             [question.id for question in reversed(TOPIC_ONLY_QUESTIONS)])
            self.assertTrue(all(item["concept_title"] for item in review))

        with TestClient(create_app(study_db_path=self.study_db)) as client:
            for index, question in enumerate(TOPIC_ONLY_QUESTIONS):
                payload = client.post(answer_paths[question.id], json={
                    "option_id": question.answer, "attempt_id": f"topic-right-{index}"}).json()
                self.assertTrue(payload["correct"])
            self.assertEqual(client.get(self.study_path).json()["review"], [])

    def test_review_keeps_the_latest_wrong_attempt_until_answered_correctly(self):
        first_id = "service-boundary"
        second_id = "service-coupling"
        first_path = self.practice_path + "/" + first_id + "/answer"
        second_path = self.practice_path + "/" + second_id + "/answer"
        with TestClient(create_app(study_db_path=self.study_db)) as client:
            self.assertEqual(client.post(first_path, json={"option_id": "b"}).status_code, 200)
            self.assertEqual(client.post(first_path, json={"option_id": "a"}).status_code, 200)
            self.assertEqual(client.post(second_path, json={"option_id": "b"}).status_code, 200)

        with TestClient(create_app(study_db_path=self.study_db)) as client:
            review = client.get(self.study_path).json()["review"]
            self.assertEqual([item["id"] for item in review], [second_id, first_id])
            self.assertEqual(set(review[0]), {"id", "slug", "concept_title", "prompt", "last_answered_at"})
            self.assertTrue(review[0]["last_answered_at"].endswith("+00:00"))
            self.assertEqual(client.get(self.study_path + "/export").json()["review"], review)
            self.assertEqual(client.post(first_path, json={"option_id": "b"}).status_code, 200)

        with TestClient(create_app(study_db_path=self.study_db)) as client:
            study = client.get(self.study_path).json()
            self.assertEqual(study["review"], [review[0]])
            self.assertEqual(study["practice"], {"answered": 4, "correct": 2})


class LocalAccountTests(unittest.TestCase):
    account_path = PREFIX + "/account"
    study_path = PREFIX + "/study"
    entry_path = study_path + "/service-decomposition"
    answer_path = PREFIX + "/practice/service-boundary/answer"
    scope_header = "X-CazzExam-Study-Scope"

    def test_registration_validation_cookie_and_logout_in_memory(self):
        credentials = {"username": " Ａｂ-读者 ", "password": "测试用的密码123"}
        with TestClient(create_app(study_db_path=":memory:")) as client:
            self.assertEqual(client.get(self.account_path).json(), {"account": None})
            for invalid in ({**credentials, "username": "含 空格"}, {**credentials, "password": "短密码"}):
                self.assertEqual(client.post(self.account_path + "/register", json=invalid).status_code, 422)
            registered = client.post(self.account_path + "/register", json=credentials,
                                     headers={"Origin": "http://testserver"})
            self.assertEqual(registered.status_code, 201)
            self.assertEqual(registered.headers["cache-control"], "no-store")
            self.assertIn("HttpOnly", registered.headers["set-cookie"])
            self.assertIn("SameSite=strict", registered.headers["set-cookie"])
            self.assertEqual(registered.json()["account"]["username"], "Ab-读者")
            self.assertEqual(client.get(self.account_path).json(), registered.json())
            same_user = {**credentials, "username": "ab-读者"}
            self.assertEqual(client.post(self.account_path + "/register", json=same_user).status_code, 409)
            self.assertEqual(client.post(self.account_path + "/login", json={**same_user, "password": "错误的密码123"}).status_code, 401)
            saved = client.patch(self.entry_path, json={"saved": True})
            self.assertTrue(saved.json()["saved"])
            self.assertEqual(client.post(self.account_path + "/logout", headers={"Origin": "http://other.test"}).status_code, 403)
            token = registered.cookies.get(SESSION_COOKIE)
            self.assertEqual(client.post(self.account_path + "/logout").json(), {"account": None})
            self.assertEqual(client.get(self.account_path, headers={"Cookie": f"{SESSION_COOKIE}={token}"}).json(), {"account": None})
            self.assertEqual(client.get(self.study_path).json()["entries"], [])
            self.assertEqual(client.post(self.account_path + "/login", json=same_user).json(), registered.json())
            self.assertTrue(client.get(self.study_path).json()["entries"][0]["saved"])

    def test_guest_and_two_accounts_isolate_records_and_survive_restart(self):
        directory = self.enterContext(TemporaryDirectory())
        db_path = Path(directory) / "study.sqlite3"
        with TestClient(create_app(study_db_path=db_path)) as client:
            self.assertEqual(client.patch(self.entry_path, json={"note": "访客笔记"}).status_code, 200)

        first_user = {"username": "alice", "password": "password-for-alice"}
        other_user = {"username": "bob", "password": "password-for-bob"}
        with TestClient(create_app(study_db_path=db_path)) as client:
            first = client.post(self.account_path + "/register", json=first_user).json()["account"]
            first_scope = {self.scope_header: first["id"]}
            self.assertEqual(client.get(self.study_path, headers=first_scope).json()["entries"], [])
            self.assertEqual(client.patch(self.entry_path, json={"note": "账号笔记"}, headers=first_scope).status_code, 200)
            answer = {"option_id": "a", "attempt_id": "same-attempt-id"}
            self.assertFalse(client.post(self.answer_path, json=answer, headers=first_scope).json()["correct"])

            other = client.post(self.account_path + "/register", json=other_user)
            other_scope = {self.scope_header: other.json()["account"]["id"]}
            self.assertEqual(client.get(self.study_path, headers=first_scope).status_code, 409)
            self.assertEqual(client.patch(self.entry_path, json={"note": "旧标签页"}, headers=first_scope).status_code, 409)
            self.assertEqual(client.post(self.answer_path, json=answer, headers=first_scope).status_code, 409)
            self.assertEqual(client.get(self.study_path + "/export", headers=first_scope).status_code, 409)
            empty_export = client.get(self.study_path + "/export", headers=other_scope).json()
            self.assertEqual(empty_export["entries"], [])
            self.assertEqual(empty_export["attempts"], [])
            self.assertTrue(client.post(self.answer_path, json={**answer, "option_id": "b"}, headers=other_scope).json()["correct"])
            self.assertEqual(client.post(self.account_path + "/logout").json(), {"account": None})
            guest = client.get(self.study_path, headers={self.scope_header: "guest"}).json()
            self.assertEqual(guest["entries"][0]["note"], "访客笔记")
            self.assertEqual(guest["practice"], {"answered": 0, "correct": 0})

            first_login = client.post(self.account_path + "/login", json=first_user)
            first_token = first_login.cookies.get(SESSION_COOKIE)

        with TestClient(create_app(study_db_path=db_path)) as client:
            first_headers = {**first_scope, "Cookie": f"{SESSION_COOKIE}={first_token}"}
            self.assertEqual(client.get(self.account_path, headers=first_headers).json(), {"account": first})
            exported = client.get(self.study_path + "/export", headers=first_headers).json()
            self.assertEqual(exported["entries"][0]["note"], "账号笔记")
            self.assertEqual(exported["practice"], {"answered": 1, "correct": 0})
            self.assertEqual(len(exported["review"]), 1)
            self.assertEqual(len(exported["attempts"]), 1)


if __name__ == "__main__":
    unittest.main()
