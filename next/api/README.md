# CazzExam Next API

从仓库根目录进入 `next/api`。使用 Python 3.12：

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8010
```

Windows PowerShell 可执行 `.\.venv\Scripts\Activate.ps1` 激活虚拟环境。前端开发服务将 `/api` 请求转发给该端口。

日常使用可以在 `next/web` 执行 `npm ci` 和 `npm run build`，然后启动或重启 API。它会从 `next/web/dist` 同源提供页面和接口，入口为 `http://127.0.0.1:8010/`，无需另开前端开发服务。

```sh
python -m pip install -r requirements-test.txt
python -m unittest -v
```

- `GET /api/v1/concepts`：探索、`q` 搜索以及 `qualification` 可选筛选。词法匹配标题、别名、摘要，对包含已知术语的提问也可返回结果；不是生成式问答或语义搜索。
- `GET /api/v1/concepts/{slug}`：阅读正文、关联方向及理由、编辑视角。
- `GET /api/v1/qualifications`：列出五个可见视角及目前是否有内容。
- `GET /api/v1/account`：查看当前会话，返回 `account` 对象（`id`、`username`）或 `null`。
- `POST /api/v1/account/register` 与 `POST /api/v1/account/login`：提交 `username` 和 `password`，建立本机会话并返回当前账户。`POST /api/v1/account/logout` 结束会话。
- `GET /api/v1/study`：读取收藏、笔记、阅读记录、累计练习统计及待复练错题。每道题按最近一次作答判断，答对后移出复练清单。
- `PATCH /api/v1/study/{slug}`：按需更新 `saved`、`note` 或 `mark_read`。笔记最多 2,000 字符，传入空字符串可删除笔记。
- `GET /api/v1/study/export`：导出学习记录及逐次作答明细，格式为 JSON。
- `GET /api/v1/practice`：获取原创练习。自由练习可以按 `qualification` 筛选。通过 `slug` 或 `question` 打开特定概念或题目时，以这两个参数为准，两项同时提供需同时匹配。
- `POST /api/v1/practice/{id}/answer`：提交 `option_id`，返回判分、正确选项和解析。同一次网络重试复用可选的 `attempt_id`，避免重复计入累计作答。

知识库使用启动时建立的内存只读 SQLite。映射为本站编辑标注，当前覆盖架构师主题和一个系统分析师对照条目。未知视角返回 422，暂未收录内容的视角返回空列表。练习题为原创，正确选项和解析在提交后返回。

访客学习数据写入 `next/api/.local/study.sqlite3`。账户和各自的学习库保存到同目录的 `study.sqlite3.accounts/`。登录后读取该账户的笔记、收藏和作答，退出后回到访客记录。使用自定义数据库时，设置 `CAZZEXAM_STUDY_DB` 为 SQLite 文件的绝对路径，同名 `.accounts/` 目录随之放置。

会话使用同源 HttpOnly Cookie。读取或更新学习数据时可以附带 `X-CazzExam-Study-Scope`，传当前账户 `id` 或 `guest`。当另一个标签页切换了会话，携带旧标识的请求返回 409。继续按上述命令监听本机回环地址。

## 系统架构设计师题库

- 在 `next/api` 运行 `python -m exam_bank` 构建题库；可用 `--output` 指定输出路径，或设置环境变量 `CAZZEXAM_BANK_DB`。
- 题库写入独立的 SQLite 文件，与学习记录数据库分开，不会改动学习数据。
- `GET /api/v1/bank` 返回总览，`GET /api/v1/bank/syllabus` 返回站内整理的考纲知识点及层级关系。
- 需在本地预览历史记录时，临时设置 `CAZZEXAM_BANK_LOCAL_REVIEW=1`（PowerShell 为 `$env:CAZZEXAM_BANK_LOCAL_REVIEW='1'`），并按上文用 `127.0.0.1` 启动服务；历史候选题仍待核实，不能计分。

## 信息系统项目管理师题库

在 `next/api` 运行 `python -m exam_bank --qualification project-manager` 构建高项独立题库，默认输出为 `.local/project-manager-bank.sqlite3`。可通过 `CAZZEXAM_PM_BANK_DB` 指定独立库路径。选择高项时，题库接口使用 `qualification=project-manager`。要在站内看本机 PDF，设置 `CAZZEXAM_BANK_LOCAL_REVIEW=1` 和 `CAZZEXAM_PM_MATERIALS_ROOT`（资料根目录的绝对路径），再用 `127.0.0.1` 启动服务。应用从登记的本机路径读取 PDF。

### 2023 年历史答题位

`data/sources/project-manager-2023-slots.json` 只记录资料内编号、PDF 页码和审校备注。启用本机复核并配置资料根目录后，总览会列出可查看的答题位。更新后在 `next/api` 运行 `python -m exam_bank --qualification project-manager` 重建。
如已获准转录，可在 Git 忽略的本机目录内保存审核 JSON，并将 `CAZZEXAM_PM_VERIFIED_SLOTS_FILE` 设为该文件的绝对路径。其 `records` 每条填写 `paper_id`、`number`、`confirmed_same_version: true`、`rights`（`scope` 为 `local_transcription`，另含 `license`、`attribution`、`permission_ref`）、题卷和答卷的 `question_ref`、`answer_ref`（同卷不同登记 PDF，均需页码），以及 `stem`、完整 A–D 的 `options`（`{id, text}`）和 `answer_option_id`。重建时，综合知识记录须为 `verified` 且无标记，或为 `located` 且标记仅限 `no_text_permission`、`answer_unverified`，才可凭上述证据启用判分。
