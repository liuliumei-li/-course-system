# 课程学习智能问答与知识检索系统

面向课程学习的 RAG 应用：把课程资料（课件 / 教材 / 讲义）建成知识库，学生提问时先检索相关片段、再基于片段作答，并给出出处（文档名 + 页码）。

**技术栈**：Vue 3 + FastAPI + LangChain + Embedding（Ollama）+ Chroma + SQLite

> 完整设计与实施计划见 [docs/项目路线图.md](docs/项目路线图.md)。

---

## 当前进度

| 里程碑 | 状态 | 说明 |
|---|---|---|
| M0 骨架与环境 | ✅ 完成 | 前后端可运行、`/api/health` 自检、依赖装齐并验证 |
| M1 数据与索引 | ⬜ 待开始 | 课程/文档 CRUD、PDF 解析、切块、向量化入库 |
| M2 检索 | ⬜ | `/api/search` 返回带出处的片段 |
| M3 问答 | ⬜ | `/api/chat` + SSE 流式 + 引用 |
| M4 前端页面 | ⬜ | 课程/上传/对话/历史 |
| M5 优化与评测 | ⬜ | 混合检索、重排、Recall@K |
| M6 收尾 | ⬜ | README、演示、答辩材料 |

已验证版本（Python 3.14.8 / Node 24）：FastAPI 0.166、SQLAlchemy 2.1、LangChain 1.5.3、langchain-core 1.9.3、langchain-openai 1.8.8、Chroma 1.5.9、Vue 3.5、Vite 8.4、Element Plus 2.14。

---

## 目录结构

```
course_system/
├─ backend/
│  ├─ app/
│  │  ├─ main.py            # FastAPI 入口（CORS / 路由挂载 / 启动建表）
│  │  ├─ core/config.py     # 全部配置项（.env）
│  │  ├─ db/session.py      # engine / SessionLocal / Base / get_db
│  │  ├─ api/router.py      # 路由汇总
│  │  ├─ api/routes/        # health.py，后续 courses / documents / chat / search
│  │  └─ services/          # M1 起：parsing / chunking / embedding / vector_store / rag
│  ├─ .env.example          # 复制为 .env 后填写
│  ├─ requirements.txt
│  └─ requirements.lock.txt
├─ frontend/
│  ├─ src/api/              # axios 客户端
│  ├─ src/router/ views/    # 页面
│  └─ vite.config.ts        # /api 代理到 127.0.0.1:8000
└─ docs/项目路线图.md
```

---

## 快速开始

### 0. 前置

- Python 3.14（本机已装）；Node 24
- Ollama 已安装，且拉取了 embedding 模型：

```powershell
ollama serve                       # 若未作为后台服务运行
ollama pull qwen3-embedding:0.6b   # 已存在会秒过
ollama list                        # 确认模型在列表中
```

- DeepSeek API Key（[platform.deepseek.com](https://platform.deepseek.com)）

### 1. 后端

```powershell
cd backend
copy .env.example .env        # 然后编辑 .env，填入 LLM_API_KEY
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

- 健康检查：<http://127.0.0.1:8000/api/health>
- 接口文档：<http://127.0.0.1:8000/docs>

### 2. 前端

```powershell
cd frontend
npm install
npm run dev
```

打开 <http://localhost:5173> ，首页会显示后端健康状态（数据库、Ollama、模型配置）。

> 注意用 `localhost:5173` 访问；Vite 8 默认只监听 `localhost`（IPv6 `::1`），直接用 `127.0.0.1:5173` 可能连不上。

---

## 注意事项

1. **解释器选 `backend/.venv`**：项目根目录那个 `.venv` 是早期创建的，其目录权限不允许当前用户写入（pip 会报 Permission denied），已弃用。请在 PyCharm 里把解释器指到 `backend\.venv\Scripts\python.exe`，并可以顺手删掉根目录的 `.venv` 和 `.idea` 之外的旧配置。
2. **`.env` 不要提交**：已在 `.gitignore` 中排除。`/api/health` 只回显"是否已配置 Key"，不会泄露密钥。
3. **依赖锁定**：改依赖后执行 `pip freeze > requirements.lock.txt`，保证换机器可复现。
4. **换 embedding 模型**：必须同时改 `EMBEDDING_DIM` 并重建整个向量库，否则检索结果会错乱。
