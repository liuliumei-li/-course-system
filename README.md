# 课程学习智能问答与知识检索系统

面向课程学习的 RAG 应用：把课程资料（课件 / 教材 / 讲义）建成知识库，学生提问时先检索相关片段、再基于片段作答，并给出出处（文档名 + 页码）。

**技术栈**：Vue 3 + FastAPI + LangChain + DeepSeek + Ollama Embedding + numpy 向量检索 + SQLite

> 完整设计与实施计划见 [docs/项目路线图.md](docs/项目路线图.md)，M1 的逐步实现见 [docs/M1-数据与索引.md](docs/M1-数据与索引.md)。

---

## 当前进度

| 里程碑 | 状态 | 说明 |
|---|---|---|
| M0 骨架与环境 | ✅ 完成 | 前后端可运行、`/api/health` 自检、依赖装齐并验证 |
| M1 数据与索引 | ✅ 完成 | PDF 解析（保留页码）、行合并、按页切块、Ollama 向量化、向量入库 |
| M2 检索 | ✅ 完成 | `/api/search` 返回带出处的片段，支持课程隔离与 `top_k` |
| M3 问答 | ✅ 完成 | `/api/chat` + `/api/chat/stream`，引用标注、阈值拒答、多轮历史 |
| M4 前端页面 | ✅ 完成 | 课程页 / 资料上传页 / 对话页（流式 + 引用）/ 会话历史侧栏 |
| M5 优化与评测 | ⬜ 待开始 | 混合检索、重排、查询改写、Recall@K |
| M6 收尾 | ⬜ | README 定稿、演示脚本、答辩材料 |

**功能现状**

一条完整的链路，全部能在浏览器里操作：

1. 课程页 —— 新建 / 查看课程
2. 资料页 —— 拖拽上传 PDF，实时看索引状态（排队中 → 解析中 → 向量化中 → 已完成）
3. 对话页 —— 提问后**逐字流式**回答，带 `[1][2]` 引用与出处标签，无关问题拒答，支持多轮追问
4. 会话侧栏 —— 列出历史会话，点一条翻出完整对话记录

还没做：登录鉴权（目前所有课程对所有人可见）、文档删除、评测集（M5）。

已验证版本（Python 3.14.8 / Node 24.16）：FastAPI 0.166、SQLAlchemy 2.1.10、LangChain 1.5.3、langchain-core 1.9.3、langchain-openai 1.8.8、Vue 3.5、Vite 8.4、Element Plus 2.14。

**实测基线**（两份课件共 113 页，23351 字，112 个知识块）

| 指标 | 数值 |
|---|---|
| 相关问题命中 | top-1 命中正确页，余弦 0.68 |
| 无关问题最高分 | 0.318 → 拒答阈值取 0.40 |
| 检索延迟 | ~100ms（Ollama 模型已加载） |
| 流式首字延迟 | 0.7–0.9s（热）；冷启动约 5s，已用 `keep_alive` 缓解 |
| 索引速度 | 约 0.17 秒/页（43 页耗时 7 秒） |

---

## 目录结构

```
course_system/
├─ backend/
│  ├─ .env.example                 # 复制为 .env 后填写密钥
│  ├─ requirements.txt / .lock.txt # 直接依赖 + pip freeze 锁版
│  ├─ app/
│  │  ├─ main.py                   # FastAPI 入口（CORS / 路由挂载 / 启动建表）
│  │  ├─ core/config.py            # 全部配置项，从 .env 读取
│  │  ├─ db/
│  │  │  ├─ session.py             # engine / SessionLocal / Base / get_db / 外键 PRAGMA
│  │  │  ├─ base.py                # 模型聚合入口
│  │  │  └─ models.py              # 六张表：users/courses/documents/chunks/conversations/messages
│  │  ├─ api/
│  │  │  ├─ router.py              # 路由汇总
│  │  │  └─ routes/                # health / courses / documents / search / chat / conversations
│  │  ├─ schemas/                  # pydantic 请求响应模型，按领域拆分
│  │  └─ services/
│  │     ├─ parsing/pdf.py         # PDF → TextPage（保留页码）
│  │     ├─ parsing/clean.py       # 版面行 → 语义段落
│  │     ├─ chunking.py            # 按页切块，绝不跨页
│  │     ├─ embedding.py           # Ollama 批量编码
│  │     ├─ vector_store.py        # 向量库封装（upsert / query / delete）
│  │     ├─ indexing.py            # 索引编排 + 状态机
│  │     └─ rag/                   # retriever / prompt / chain
│  ├─ scripts/                     # 一次性与诊断脚本（不属于产品代码）
│  │  ├─ check_env.py              # 环境自检：库 / Ollama / DeepSeek
│  │  ├─ check_db.py               # 表结构、索引、外键是否生效
│  │  ├─ try_index.py              # 单文档离线索引与检索验证
│  │  ├─ try_stream.py             # 消费 SSE，打印首字延迟与事件顺序
│  │  └─ probe_llm.py / probe_usage.py / probe_lc.py   # 延迟定位用
│  └─ storage/                     # git 忽略
│     ├─ course_system.db          # SQLite
│     ├─ vectors.npz / vectors_meta.json   # 向量与元数据
│     ├─ uploads/{course_id}/      # 上传的原文件
│     └─ samples/                  # 测试用课件
├─ frontend/
│  ├─ src/
│  │  ├─ api/
│  │  │  ├─ client.ts              # axios 实例 + 错误拦截
│  │  │  ├─ types.ts               # 与后端 schema 一一对应的类型
│  │  │  ├─ course.ts              # 课程与文档列表
│  │  │  ├─ document.ts            # 上传、查状态
│  │  │  ├─ chat.ts                # SSE 流式问答（fetch + ReadableStream）
│  │  │  └─ system.ts              # 健康检查
│  │  ├─ views/
│  │  │  ├─ CoursesView.vue        # /courses        课程列表与新建
│  │  │  ├─ DocumentsView.vue      # /courses/:id    上传 + 索引进度轮询
│  │  │  ├─ ChatView.vue           # /courses/:id/chat  对话 + 会话侧栏
│  │  │  └─ HomeView.vue           # /status         环境自检
│  │  ├─ router/index.ts
│  │  ├─ App.vue  main.ts  styles/
│  │  └─ env.d.ts
│  ├─ vite.config.ts               # /api 代理到 127.0.0.1:8000
│  ├─ tsconfig.json
│  └─ package.json
├─ docs/
└─ README.md
```

---

## 快速开始

### 0. 前置

- Python 3.14、Node 24
- Ollama 已安装，且拉取了 embedding 模型：

```powershell
ollama serve                       # 若未作为后台服务运行
ollama pull qwen3-embedding:0.6b   # 已存在会秒过
ollama list                        # 确认模型在列表中
```

- DeepSeek API Key（[platform.deepseek.com](https://platform.deepseek.com)）

### 1. 后端（窗口 A，保持运行）

```powershell
cd backend
copy .env.example .env        # 然后编辑 .env，填入 LLM_API_KEY
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\check_env.py    # 三项都应为 PASS
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

看到 `Application startup complete.` 才算起来。

- 健康检查：<http://127.0.0.1:8000/api/health>
- 接口文档：<http://127.0.0.1:8000/docs>

### 2. 前端（窗口 B）

```powershell
cd frontend
npm install
npm run dev
```

打开 <http://localhost:5173> ，会自动跳到课程页。

> 用 `localhost:5173` 访问；Vite 8 默认只监听 `localhost`（IPv6 `::1`），用 `127.0.0.1:5173` 可能连不上。

### 3. 第一次使用（全部在浏览器里）

1. **建课程** —— 课程页点「新建课程」，填「软件工程 / SE2026」
2. **传资料** —— 点该课程的「资料」，把 PDF 拖进虚线框；表格里会显示「排队中 → 解析中 → 向量化中 → 已完成」，全程自动刷新
3. **提问** —— 点「开始问答」，输入问题；回答逐字出现，下方列出 `[1][2]` 对应的文档与页码
4. **翻历史** —— 左侧侧栏列出所有会话，点一条即可回看

> 需要调试接口时，`/docs` 仍然可用：<http://127.0.0.1:8000/docs>。离线验证索引链路可以用
> `python scripts/try_index.py "storage/samples/xxx.pdf"`，流式验证用
> `python scripts/try_stream.py "你的问题" 1`。

---

## 接口一览

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查（库 / Ollama / 模型配置） |
| POST / GET | `/api/courses` | 新建 / 列出课程 |
| POST | `/api/courses/{id}/documents` | 上传文档并触发后台索引（202） |
| GET | `/api/courses/{id}/documents` | 课程下的文档列表与索引状态 |
| GET | `/api/documents/{id}` | 单文档状态（前端轮询） |
| POST | `/api/search` | 纯检索，不生成回答 |
| POST | `/api/chat` | 问答（非流式） |
| POST | `/api/chat/stream` | 问答（SSE 流式） |
| GET | `/api/conversations` | 会话列表 |
| GET | `/api/conversations/{id}/messages` | 会话消息明细 |

SSE 事件格式：`sources`（引用）→ `delta`（正文增量，多条）→ `done`（message_id / latency / refused）。

---

## 实现要点

1. **页码优先**：切块绝不跨页，`page_no` 从 1 开始，保证「点击出处跳原文第 N 页」永不偏移。
2. **前缀只在链路上拼**：数据库存干净原文；送 embedding 与送 prompt 时才拼 `《文档名》第N页`，前端高亮仍能精确匹配原文。
3. **关系库是事实，向量库是缓存**：先写 `chunks` 再写向量，任一步失败都能从 `chunks` 重建向量，不必重新解析 PDF。
4. **两级质量闸门**：检索分数低于 `MIN_RELEVANCE_SCORE`（0.40）直接拒答，不调模型——省时省钱，更重要的是不给编造的机会。
5. **同步路由而非 async**：embedding 与 LLM 都是阻塞网络调用，写成 `def` 由 FastAPI 丢进线程池，避免卡住事件循环。
6. **前端不用 EventSource**：SSE 需要 POST 一个 JSON body，而 `EventSource` 只支持 GET。改为 `fetch` + `ReadableStream` 手工解析 SSE 帧（按 `\n\n` 切帧，`TextDecoder(stream: true)` 处理中文被切断的情况）。

---

## 注意事项

1. **解释器选 `backend/.venv`**：项目根目录曾有一个 `.venv`，其目录权限不允许当前用户写入（pip 报 Permission denied），已弃用。
2. **`.env` 不要提交**：已在 `.gitignore` 中排除，`/api/health` 只回显「是否已配置 Key」。
3. **依赖锁定**：改依赖后执行 `pip freeze > requirements.lock.txt`，保证换机器可复现。
4. **换 embedding 模型**：必须同时改 `EMBEDDING_DIM`，并删除 `storage/vectors.npz`、`vectors_meta.json` 与 `chunks` 表内容后重建索引，否则向量空间不一致，检索会静默变差。
5. **改 `.env` 必须重启 uvicorn**：`--reload` 只监听 `.py`，且 `get_settings()` 带 `lru_cache`，不重启不生效。
6. **PowerShell 5.1 发中文 JSON**：`Invoke-RestMethod -Body` 直接传字符串会按 GBK 编码（中文变 `????`），必须转成 UTF-8 字节：
   ```powershell
   $bytes = [System.Text.Encoding]::UTF8.GetBytes($json)
   Invoke-RestMethod -Uri ... -Method Post -Body $bytes -ContentType "application/json; charset=utf-8"
   ```
7. **Git 推送失败先查代理**：`git config --get http.proxy` 如果指向一个没启动的本地端口，会报 `Failed to connect ... via 127.0.0.1`。要么启动代理软件，要么用 `git -c http.proxy= push` 跳过代理直连。

---

## 已知取舍

**向量库为自实现（numpy 暴力余弦检索），未使用 Chroma。**

初期选用 Chroma，但其 Rust SQLite 后端在本机安全策略下无法打开数据库（`sqlx code 14`，多路径、全新目录均复现），与代码无关。权衡后改为自实现：

- 千级 chunk 规模下延迟 < 1ms，完全够用；
- 零外部依赖、零文件锁，可解释性强（`vectors.npz` + JSON 元数据，可直接打开检查）；
- 代价是万级以上规模需要换成 HNSW 类索引，已封装为 `vector_store.py` 的四个函数，替换成本低。

M5 计划与 FAISS 做一次对比实验，作为「自实现 vs 工业库」的评测素材。
