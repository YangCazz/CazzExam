# CazzExam Next

一个从问题出发、顺着概念关系学下去的软考学习工作台。可以搜索和阅读架构主题，记笔记，再用原创练习检验理解。

这是 `dev/cazzexam-next` 分支的运行说明。旧版仍在 [`master`](https://github.com/YangCazz/CazzExam/tree/master)；试卷来源与缺口独立维护在 [题源核验分支](https://github.com/YangCazz/CazzExam/tree/docs/question-bank-audit)。新版不会读取或迁移旧版学习数据库。

## 现在能用什么

| 能力 | 状态 |
| --- | --- |
| 知识探索 | 搜索「拆分」「ACID」或「幂等」，阅读 7 个原创概念及 10 条有解释的关系 |
| 资格视角 | 供选择的高级资格共 5 类，当前内容集中于架构设计，映射为编辑参考 |
| 个人学习记录 | 最近阅读、收藏、可编辑和清空的笔记，以及 JSON 导出 |
| 原创练习 | 12 道原创题，支持按概念练习、即时解析、跨会话错题回练及累计记录 |

当前是本机单人版本。系统架构类主题可以走完一轮学习流程，历年真题、完整考纲、论文与案例、账号同步和旧版迁移仍在范围之外。

桌面侧栏和移动端底栏提供相同入口，正文优先显示概念解释、实例和取舍。设计细节和范围见[产品设计](docs/cazzexam-next/product-architecture-ui.md)及[验收路线图](docs/cazzexam-next/release-acceptance.md)。

## 本地启动

需要 Python 3.12、Node.js 22.12 或以上和 npm。切换到 `dev/cazzexam-next`。日常开发可各开一个终端运行 API 与 Web。

**终端 1：API（端口 8010）**

```bash
cd next/api
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-test.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8010
```

Windows PowerShell 把激活命令换成 `.\.venv\Scripts\Activate.ps1`；如果不激活，也可以用 `.\.venv\Scripts\python.exe` 运行后两条命令。

**终端 2：Web（端口 5174）**

```bash
cd next/web
npm ci
npm run dev
```

打开 `http://127.0.0.1:5174`。开发服务器会把 API 请求转给 8010。若页面提示读取失败，先检查第一个终端是否仍在运行，再点重试。

**单进程运行**。在 `next/web` 执行 `npm ci` 和 `npm run build`，再启动或重启上面的 API 进程。构建产物和 API 共用 `http://127.0.0.1:8010`，日常使用只需保持该进程运行。

## 架构与数据

```text
next/web/           Vue + TypeScript + Vite，负责阅读、学习记录、练习和错题回练
next/api/           FastAPI，负责知识查询、练习判分及本机学习数据
docs/cazzexam-next/ 产品、架构、跨端 UI 基线与验收
frontend/           旧版前端，未迁移
backend/            旧版后端，未迁移
data/               旧版来源与导入流程，Next 不读取
```

原创知识种子每次启动载入只读的内存 SQLite。个人记录独立保存在 `next/api/.local/study.sqlite3`。可以通过 `CAZZEXAM_STUDY_DB` 指定自己的文件位置，并在「学习记录」下载 JSON。笔记草稿和未完成的练习轮次存放在当前浏览器标签页，已保存的笔记和已提交的作答存放在 SQLite。

## 验证

在 API 已激活的虚拟环境中执行 `cd next/api` 后，运行 `python -m unittest -v`。在 `next/web` 中运行：

```bash
npm ci
npm run test:unit
npm run build
```

在 `next/web` 执行 `npx playwright install chromium` 和 `npm test` 可跑浏览器流程。测试会启动自己的 API 与前端并使用内存学习库，避免写入本机的个人记录。已有兼容的 Chromium 可通过 `CHROMIUM_PATH` 指定。测试覆盖中文搜索与历史、笔记导出及保存失败、练习重试和错题回练。详见[验证记录](next/VERIFICATION.md)。

## 内容、版本与提交

公开提交仅包含原创样例、可公开的索引、规则和可授权内容。公开可阅读不等于有权再分发；缺项、冲突或权利不明的题不计分。项目代码许可证见 [LICENSE](LICENSE)，不扩展到任何第三方资料。可发布内容逐批提交并验证远端 SHA，避免云电脑是唯一副本。
