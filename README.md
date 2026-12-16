# 课程学习智能问答与知识检索系统

把课程资料（PDF / PPT / Word / **教学视频**）建成知识库，学生提问时先检索、再基于资料作答，并指出来源——**课件给页码，视频给时间戳**。

**技术栈**：Vue 3 + FastAPI + LangChain + DeepSeek + Ollama Embedding + numpy 向量检索 + SQLite

---

## 快速开始

### 方式一：Docker（推荐）

需要：Docker Desktop 已启动、本机装有 Ollama、填好 `backend/.env` 里的 `LLM_API_KEY`。

```powershell
# 1. 让 Ollama 能被容器访问（新窗口，保持开着）
$env:OLLAMA_HOST = "0.0.0.0"
ollama serve

# 2. 构建（首次 10–20 分钟）
cd D:\26qiu_Software_Engineering\course_system
docker compose build

# 3. 装载演示数据（1 门课 / 6 份课件 / 向量已算好，免上传免索引）
docker compose run --rm backend python scripts/load_demo.py

# 4. 启动
docker compose up -d
```

打开 **<http://localhost:8080>**。

> 想从空库开始？跳过第 3 步，启动后跑 `docker compose exec backend python scripts/migrate_auth.py` 建账号，课程和课件自己建、自己传。

### 方式二：本机直接跑

需要：Python 3.14、Node 24、Ollama（并 `ollama pull qwen3-embedding:0.6b`）、DeepSeek Key。

```powershell
# 首次：装依赖、配 .env（第二次起可跳过）
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env        # 填 LLM_API_KEY，并把 JWT_SECRET 换成随机值

# 装载演示数据（可选，但推荐）：免上传、免索引
.\.venv\Scripts\python.exe scripts\load_demo.py

cd ..\frontend
npm install

# 窗口 A：后端
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000

# 窗口 B：前端
cd frontend
npm run dev
```

打开 **<http://localhost:5173>**。

### 演示账号

| 角色 | 用户名 | 密码 |
|---|---|---|
| 教师 | `teacher` | `teacher123` |
| 学生 | `student` | `student123` |

登录页底部有快捷按钮，点一下就填好。

### 演示数据

仓库自带 `backend/demo_data/`（约 15MB），由 `scripts/load_demo.py` 装进 `storage/`：

- 1 门课「软件工程 SE2026」+ **6 份课件**（3 份 PDF、PPTX、DOCX、6 分钟 UML 视频）
- **171 个知识块，向量与视频转写都已算好**
- 1 条示例会话（2 轮问答，带引用）
- 上面两个账号，学生已选课

装载后**不用上传课件、不用重跑索引**，直接检索和问答即可（提问时仍需要本机 Ollama 算问题的向量）。

如果 `storage/` 里已经有数据，脚本会停下不覆盖；确实要覆盖加 `--force`（会先备份到 `storage/.backup-时间戳/`）。

> 演示视频压到 480p（6MB，原 38MB）以控制仓库体积，时间戳不受影响。

---

## 能做什么

- **登录/注册**：学生、教师两种角色，未登录跳登录页
- **课程管理**：教师建课、发布/取消发布、改名、删除；学生选课、退课
- **课件库**：教师上传 PDF / PPT / Word / 视频，自动解析、切块、向量化；学生只读
- **知识检索**：全课程检索，或**只搜某一份课件**；结果带出处，点一条直接跳到对应页/时间点
- **智能问答**：逐字流式回答，每句带 `[1][2]` 引用（可点、可看原文片段），无关问题拒答
- **出处跳转**：PDF/PPT/Word 翻到对应页；视频**跳到那一秒**
- **学情监控**（教师）：提问数、拒答率、高频提问词、按天趋势、最近提问

## 权限

| 操作 | 学生 | 教师（自己的课） |
|---|---|---|
| 建/改/删课程、发布 | ❌ | ✅ |
| 上传/删课件 | ❌ | ✅ |
| 检索/问答 | ✅（仅已选课） | ✅ |
| 看会话 | 仅自己的 | 该课下所有学生的（只读） |
| 学情监控 | ❌ | ✅ |

## 效果

33 道评测题（21 PDF / 3 PPT / 2 Word / 3 视频 / 4 应拒答），当前配置：

| Recall@1 | Recall@3 | Recall@5 | MRR | 拒答正确率 | 检索耗时 |
|---|---|---|---|---|---|
| **86.2%** | **96.6%** | 96.6% | **0.908** | 4/4 | 465ms |

## 常见问题

| 现象 | 原因 / 解决 |
|---|---|
| 页面转圈、报错 | 后端没起，或端口不对。看 <http://127.0.0.1:8000/api/health> |
| 检索/问答报 ollama down | Ollama 没启动。本机 `ollama serve`；Docker 还要设 `OLLAMA_HOST=0.0.0.0` |
| 登录 401 / 账号不存在 | 跑一次 `scripts/migrate_auth.py` |
| PPT/Word 点查看没反应 | 没装 LibreOffice（`winget install TheDocumentFoundation.LibreOffice`） |
| `docker compose` 拉镜像卡住 | Docker Desktop → Settings → Docker Engine 配 `registry-mirrors` |
| 容器和本机同时开着 | 共用同一个 SQLite 文件，**只开一边** |

---

## 更多文档

| 文档 | 内容 |
|---|---|
| **README（本文件）** | 怎么跑起来、能做什么 |
| [docs/技术说明.md](docs/技术说明.md) | 里程碑、评测数据、目录结构、接口清单、实现要点与取舍 |
| [docs/答辩材料.md](docs/答辩材料.md) | 架构图、演示流程、预设问答 |
| [docs/功能验收清单.md](docs/功能验收清单.md) | 36 项逐条验收 |
