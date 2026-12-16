# 课程学习智能问答与知识检索系统

面向课程学习的 RAG 应用：把课程资料（课件 / 教材 / 讲义 / **教学视频**）建成知识库，学生提问时先检索相关片段、再基于片段作答，并给出来源——**PDF/PPT 给页码，视频给时间戳**。

**技术栈**：Vue 3 + FastAPI + LangChain + DeepSeek + Ollama Embedding + numpy 向量检索 + SQLite，
多媒介解析用 pymupdf / python-pptx / LibreOffice / faster-whisper

> 完整设计与实施计划见 [docs/项目路线图.md](docs/项目路线图.md)，
> M1 的逐步实现见 [docs/M1-数据与索引.md](docs/M1-数据与索引.md)，
> 答辩用的架构图、指标表与预设问答见 [docs/答辩材料.md](docs/答辩材料.md)。

---

## 当前进度

| 里程碑 | 状态 | 说明 |
|---|---|---|
| M0 骨架与环境 | ✅ 完成 | 前后端可运行、`/api/health` 自检、依赖装齐并验证 |
| M1 数据与索引 | ✅ 完成 | PDF 解析（保留页码）、行合并、按页切块、Ollama 向量化、向量入库 |
| M2 检索 | ✅ 完成 | `/api/search` 返回带出处的片段，支持课程隔离与 `top_k` |
| M3 问答 | ✅ 完成 | `/api/chat` + `/api/chat/stream`，引用标注、阈值拒答、多轮历史 |
| M4 前端页面 | ✅ 完成 | 课程页 / 资料上传页 / 对话页（流式 + 引用）/ 会话历史侧栏 |
| M5 优化与评测 | ✅ 完成 | 33 题评测集（含跨媒介）、BM25 混合检索（加权 RRF）、查询改写实验（负结果，已关闭） |
| M6 多媒介 | ✅ 完成 | PPTX / DOCX / 视频接入；ASR 转写与时间戳引用；按媒介分组的评测 |
| M7 收尾 | 🚧 进行中 | README 定稿、演示演练、答辩材料 |

**功能现状**

一条完整的链路，全部能在浏览器里操作：

1. **登录 / 注册** —— 学生与教师两种角色，JWT 鉴权，未登录一律跳登录页
2. 课程页 —— 教师：新建/发布/删除自己的课程；学生：选课、退课，只看**已发布且已选**的课程
3. 课件库 —— 教师可拖拽上传 **PDF / PPTX / DOCX / MP4**，卡片显示状态（排队中 → 解析中 → 向量化中 → 已完成，含已等待秒数）、页数或时长、知识块数；学生只读
4. 检索 —— 课程内检索知识点，返回片段 + 出处，点一条直接跳到对应页 / 时间点；
   支持**限定单份课件**（下拉选范围），结果区会标注「仅《xxx》」
5. 对话页 —— 提问后**逐字流式**回答，带 `[1][2]` 引用与出处标签（可点、可看原文片段），无关问题拒答，支持多轮追问
6. 出处跳转 —— 引用 PDF/PPT/DOCX 时打开内嵌查看器并翻到对应页；引用视频时**打开播放器并跳到那一秒**
7. 会话侧栏 —— 学生只看自己的历史；教师可查看**自己课程下所有学生**的提问（只读），但只能删自己发起的会话
8. **学情监控**（教师）—— 某门课的学生数、提问数、拒答率、高频提问词、按天趋势、最近提问列表（可直接跳进对应会话）

**权限矩阵**

| 操作 | 学生 | 教师（自己的课） | 教师（别人的课） |
|---|---|---|---|
| 课程列表 | 只看到已选+已发布 | 自己名下全部（含草稿） | 不可见 |
| 建 / 改 / 删课程 | 403 | ✅ | 403 |
| 发布 / 取消发布 | 403 | ✅ | 403 |
| 上传 / 删课件 | 403 | ✅ | 403 |
| 检索 / 问答 | ✅（限已选课） | ✅ | 403 |
| 看会话 | 仅自己的 | 该课下所有学生的 | 403 |
| 删会话 | 仅自己发起的 | 仅自己发起的 | 403 |
| 学情监控 | 403 | ✅ | 403 |

还没做：字幕文件导入、移动端适配。

已验证版本（Python 3.14.8 / Node 24.16）：FastAPI 0.166、SQLAlchemy 2.1.10、LangChain 1.5.3、langchain-core 1.9.3、langchain-openai 1.8.8、Vue 3.5、Vite 8.4、Element Plus 2.14。

**实测基线**（5 份课件：2 PDF + 1 PPT + 1 Word + 1 视频，113 页 + 6 分钟视频，25755 字，127 个知识块）

| 指标 | 数值 |
|---|---|
| 相关问题命中 | top-1 命中正确位置 |
| 无关问题最高分 | 0.430；相关题最低 0.532 → 拒答阈值取 **0.48** |
| 检索延迟 | ~140ms（混合检索，Ollama 模型已加载） |
| 流式首字延迟 | 0.7–0.9s（热）；冷启动约 5s，已用 `keep_alive` 缓解 |
| 索引速度 | 约 0.17 秒/页（43 页耗时 7 秒） |

**检索优化演进**（25 题评测集：21 道可答题 + 4 道应拒答题）

| 方案 | Recall@1 | Recall@3 | Recall@5 | MRR | 拒答正确率 | 平均耗时 |
|---|---|---|---|---|---|---|
| 纯向量（基线） | 81.0% | 90.5% | 95.2% | 0.859 | 75% | 57ms |
| + BM25 混合（等权 RRF） | 76.2% | 81.0% | 90.5% | 0.805 | 75% | 75ms |
| **+ BM25 混合（加权 1:0.1）** | **85.7%** | 90.5% | 95.2% | **0.883** | 75% | 75ms |
| + 查询改写 | 85.7% | 90.5% | 95.2% | 0.883 | 50% | 971ms |

两点值得说明：

- **等权融合反而更差**（81.0% → 76.2%）：BM25 把"两路都靠前但语义无关"的块顶到第一（拿了两份融合分），挤掉了向量排第一的正确答案；中文课件单页只有两三百字、常用词密度高，BM25 噪声被放大。降到 0.1 后回到 85.7%，该权重由 `scripts/tune_rrf.py` 扫描得到。
- **Recall@5 始终 95.2%，说明瓶颈在排序不在召回**：只有 1 道题的答案根本没被召回，其余差距都是"答案在前 5 但没排第一"。这解释了为什么加 BM25 能抬高 @1 却抬不动 @5。
- **沿着"排序"继续走，就是重排（rerank）**：加了交叉编码器后 R@1 到 86.2%、R@3 到 96.6%，详见下面的「多媒介评测」。

> **表注：以上是 2 份 PDF、112 个块时的结果。** 语料增长后的同一批评测题变化如下：
>
> | 语料 | 块数 | Recall@1 | Recall@5 |
> |---|---|---|---|
> | 2 份 PDF | 112 | 85.7% | 95.2% |
> | + 1 份 PPT | 118 | 81.0% | 95.2% |
> | + 1 份 DOCX + 1 段视频 | 126 | 76.2% | 95.2% |
>
> **召回始终不变（95.2%），@1 却一路下滑**。原因是同主题的短概述页（PPT 一页几十字、
> 视频转写一段一两百字）语义更"泛"、更容易拿到高分，与信息密度高的正文页竞争。
> 这恰好说明：**课件越多、越重叠，排序问题越突出**。

**多媒介评测**（33 题：21 PDF / 3 PPT / 2 Word / 3 视频 / 4 应拒答）

**重排前**（加权 RRF 混合检索）

| 媒介 | 题数 | Recall@1 | Recall@3 | Recall@5 |
|---|---|---|---|---|
| PDF | 21 | 76.2% | 81.0% | 95.2% |
| PPT（幻灯片） | 3 | 66.7% | 100% | 100% |
| Word | 2 | 100% | 100% | 100% |
| 视频（时间戳） | 3 | 66.7% | 100% | 100% |
| 合计 | 29 | 75.9% | 86.2% | 96.6% |

**重排后**（+ BGE reranker，10 个候选）

| 媒介 | 题数 | Recall@1 | Recall@3 | Recall@5 |
|---|---|---|---|---|
| PDF | 21 | 85.7% | 95.2% | 95.2% |
| PPT（幻灯片） | 3 | 66.7% | 100% | 100% |
| Word | 2 | 100% | 100% | 100% |
| **视频（时间戳）** | 3 | **100%** | 100% | 100% |
| 合计 | 29 | **86.2%** | **96.6%** | 96.6% |

| 指标 | 重排前 | 重排后 |
|---|---|---|
| Recall@1 | 75.9% | **86.2%** |
| Recall@3 | 86.2% | **96.6%** |
| MRR | 0.825 | **0.908** |
| 拒答正确率 | 4/4 | 4/4 |
| 平均检索耗时 | 240ms | 465ms |

**候选数不是越多越好**（实测扫描，`RERANK_CANDIDATES`）：

| 候选数 | 8 | **10** | 12 | 15 | 20 |
|---|---|---|---|---|---|
| Recall@1 | 79.3% | **86.2%** | 86.2% | 79.3% | 79.3% |
| 平均耗时 | 434ms | 465ms | 623ms | 693ms | 1011ms |

候选太多时，长片段靠词面重叠就能拿到高分，反而把正确答案挤下去；10 是拐点，
12 质量相同但更慢。这是重排的典型特征：**它放大候选内的相对差异，也放大噪声**。

三点解读：

1. **视频可以按时间戳被检索到**：重排后 3 道视频题全部命中第一，
   说明"ASR 转写 → 时间窗切块 → 时间戳引用"这条链路是通的，不只是演示。
2. **Word / PPT 的 R@1 反而更高**：它们的块更短、更"标题化"，与题目的用词重合度高；
   而 PDF 正文页信息量大、稀释了与问题的相似度。这再次印证"短文本更容易拿高分"。
3. **重排对"答案在候选里但排位靠后"的情况最有效**：MRR 从 0.825 抬到 0.908，
   而 Recall@5 一点没变——它没有新增召回，只是把对的那条提到了前面。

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
│  │  │  └─ models.py              # 七张表：users/courses/course_members/documents/chunks/conversations/messages
│  │  ├─ core/
│  │  │  ├─ config.py              # 全部配置项，从 .env 读取
│  │  │  ├─ security.py            # 密码哈希（bcrypt）+ JWT 签发/校验
│  │  │  └─ deps.py                # 认证依赖与权限判断（角色/课程归属/课件归属）
│  │  ├─ api/
│  │  │  ├─ router.py              # 路由汇总
│  │  │  └─ routes/                # health / auth / courses / documents / search / chat / conversations / analytics
│  │  ├─ schemas/                  # pydantic 请求响应模型，按领域拆分
│  │  └─ services/
│  │     ├─ parsing/pdf.py         # PDF → TextPage（保留页码）
│  │     ├─ parsing/pptx.py        # PPTX → 每张幻灯片一页（含表格与备注）
│  │     ├─ parsing/docx.py        # DOCX → 先转 PDF 再按页解析
│  │     ├─ parsing/clean.py       # 版面行 → 语义段落
│  │     ├─ convert.py             # LibreOffice 转 PDF（profile / 临时目录 / 重试）
│  │     ├─ asr.py                 # faster-whisper 转写 + 术语纠正 + 结果缓存
│  │     ├─ chunking.py            # 按页切块 / 按时间窗切块
│  │     ├─ embedding.py           # Ollama 批量编码
│  │     ├─ vector_store.py        # 向量库封装（upsert / query / delete）
│  │     ├─ bm25_index.py          # BM25 关键词索引（内存缓存 + 失效接口）
│  │     ├─ indexing.py            # 索引编排 + 状态机（按媒介分流）
│  │     └─ rag/                   # retriever / prompt / chain / rewriter
│  ├─ eval/questions.json          # 33 题评测集（含答案位置、题型、媒介）
│  ├─ scripts/                     # 一次性与诊断脚本（不属于产品代码）
│  │  ├─ check_env.py              # 环境自检：库 / Ollama / DeepSeek
│  │  ├─ check_db.py               # 表结构、索引、外键是否生效
│  │  ├─ check_auth.py             # 权限自检：两个账号撞 33 条边界
│  │  ├─ migrate_location.py       # 位置抽象的一次性迁移
│  │  ├─ migrate_auth.py           # 建默认账号 + 给老数据补 owner/user
│  │  ├─ try_index.py              # 单文档离线索引与检索验证
│  │  ├─ try_stream.py             # 消费 SSE，打印首字延迟与事件顺序
│  │  ├─ eval_retrieval.py         # 评测：Recall@K / MRR / 拒答率 / 按媒介分组
│  │  ├─ tune_rrf.py               # 扫 RRF 的 BM25 权重
│  │  └─ probe_llm.py / probe_usage.py / probe_lc.py   # 延迟定位用
│  └─ storage/                     # git 忽略
│     ├─ course_system.db          # SQLite
│     ├─ vectors.npz / vectors_meta.json   # 向量与元数据
│     ├─ uploads/{course_id}/      # 上传的原文件 + 转换出的预览 PDF + 转写缓存
│     ├─ models/                   # ASR 模型权重（约 464MB）
│     └─ samples/                  # 测试用课件
├─ frontend/
│  ├─ src/
│  │  ├─ api/
│  │  │  ├─ client.ts              # axios 实例 + token 头 + 401 跳登录
│  │  │  ├─ types.ts               # 与后端 schema 一一对应的类型
│  │  │  ├─ course.ts              # 课程/选课/发布开关
│  │  │  ├─ document.ts            # 上传（含进度）、查状态
│  │  │  ├─ search.ts              # 检索，支持限定单份课件
│  │  │  ├─ analytics.ts           # 学情监控
│  │  │  └─ chat.ts                # SSE 流式问答（fetch + ReadableStream）
│  │  ├─ composables/
│  │  │  ├─ auth.ts                # token 存取、登录态、withToken(给 iframe/video 用)
│  │  │  └─ theme.ts               # 暗色模式切换（localStorage + prefers-color-scheme）
│  │  ├─ components/VideoPlayer.vue # 视频播放器，支持从指定秒开始播
│  │  ├─ utils/location.ts         # 位置格式化：「第 3 页」/「12:34」的唯一入口
│  │  ├─ styles/tokens.css         # 设计令牌：颜色/间距/圆角/阴影/动效
│  │  ├─ views/
│  │  │  ├─ LoginView.vue          # /login                     登录 / 注册
│  │  │  ├─ CoursesView.vue        # /courses                   课程列表（课程名即入口）
│  │  │  ├─ DocumentsView.vue      # /courses/:id               课件库 + 范围检索
│  │  │  ├─ ChatView.vue           # /courses/:id/chat          三栏对话（历史 / 对话流 / 引用）
│  │  │  └─ AnalyticsView.vue      # /courses/:id/analytics     学情监控（教师）
│  │  ├─ router/index.ts
│  │  ├─ App.vue  main.ts  styles/
│  │  └─ env.d.ts
│  ├─ vite.config.ts               # /api 代理到 127.0.0.1:8000
│  ├─ tsconfig.json
│  └─ package.json
├─ docs/
│  ├─ 项目路线图.md                 # 架构、数据模型、里程碑
│  ├─ M1-数据与索引.md              # M1 的逐步实现记录
│  └─ 答辩材料.md                   # 架构图、指标表、预设问答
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
- **LibreOffice**（可选但强烈建议）：用于把 PPTX/DOCX 转成 PDF 以便在线预览。
  没装也能解析和检索，只是这两类文件点「查看」会提示需要安装。

```powershell
winget install --id TheDocumentFoundation.LibreOffice --source winget
# 装完新开终端验证
soffice --version
```

- 视频转写模型（约 464MB）首次使用时自动下载到 `backend/storage/models`。
  默认走国内镜像 `hf-mirror.com`，不需要手动配置。

### 1. 后端（窗口 A，保持运行）

```powershell
cd backend
copy .env.example .env        # 然后编辑 .env：填 LLM_API_KEY，并把 JWT_SECRET 换成随机值
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\check_env.py       # 三项都应为 PASS
.\.venv\Scripts\python.exe scripts\migrate_auth.py     # 建默认账号 + 绑定老数据归属
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

> `migrate_auth.py` 只跑一次，但**不能不跑**：鉴权依赖 `courses.owner_id` 与
> `conversations.user_id`，这两个字段为空时权限判断会全部落空。
> 它会创建两个演示账号（见下），并把已有课程/会话绑定到它们名下。

看到 `Application startup complete.` 才算起来。

- 健康检查：<http://127.0.0.1:8000/api/health>
- 接口文档：<http://127.0.0.1:8000/docs>

### 2. 前端（窗口 B）

```powershell
cd frontend
npm install
npm run dev
```

打开 <http://localhost:5173> ，会自动跳到登录页。

> 用 `localhost:5173` 访问；Vite 8 默认只监听 `localhost`（IPv6 `::1`），用 `127.0.0.1:5173` 可能连不上。

**演示账号**（由 `migrate_auth.py` 创建）：

| 角色 | 用户名 | 密码 |
|---|---|---|
| 教师 | `teacher` | `teacher123` |
| 学生 | `student` | `student123` |

登录页底部有「演示账号」快捷按钮，点一下就填好，不用手打。

### 3. 第一次使用（全部在浏览器里）

**教师视角：**

1. **登录** —— 用 `teacher` 登录
2. **建课程** —— 课程页点「新建课程」，填「软件工程 / SE2026」
3. **传课件** —— 点该课程的「资料」，把 PDF / PPTX / DOCX / MP4 拖进虚线框；卡片会显示「排队中 → 解析中 · 12s → 向量化中 → 已完成」，全程自动刷新
4. **提问** —— 点「开始问答」，输入问题；回答逐字出现，下方列出 `[1][2]` 对应的文档与位置
5. **看出处** —— 点引用：PDF/PPT/DOCX 打开内嵌查看器并翻到该页；**视频打开播放器并跳到该秒**
6. **看学情** —— 对话页左栏能看到自己课程下所有学生的提问记录（只读，不能删别人的）

**学生视角：**

1. **登录** —— 用 `student` 登录，或在登录页切到「注册」自己建一个学生号
2. **选课** —— 课程页底部「可选的课程」里点「加入课程」
3. **检索 / 提问** —— 只能在自己选的课程里检索与提问，跨课程检索会被 403 挡住
4. **翻历史** —— 左栏只显示自己的会话

> 需要调试接口时，`/docs` 仍然可用：<http://127.0.0.1:8000/docs>。离线验证索引链路可以用
> `python scripts/try_index.py "storage/samples/xxx.pdf"`，流式验证用
> `python scripts/try_stream.py "你的问题" 1`。

### 4. 演示前自检（推荐）

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\demo_check.py            # 只读检查，7 项
.\.venv\Scripts\python.exe scripts\demo_check.py --upload   # 额外测上传+索引
```

8 项分别覆盖登录、健康检查、课程、索引状态、检索、问答、拒答，任何一项 FAIL 都说明现场会翻车。

### 5. 复现评测结果

```powershell
# 33 题（21 PDF / 3 PPT / 2 Word / 3 视频 / 4 拒答），末尾会打印按媒介分组的统计
.\.venv\Scripts\python.exe scripts\eval_retrieval.py 5 hybrid

# 只看 PDF、对比不同检索模式（需要先把非 PDF 课件挪走，否则语料不同）
.\.venv\Scripts\python.exe scripts\eval_retrieval.py 5 vector
```

### 6. Docker 部署（可选）

**前置三样**：

1. Docker Desktop（已启动，左下角 `Engine running`）
2. **本机已安装 Ollama**，并拉过向量模型：
   ```powershell
   ollama pull qwen3-embedding:0.6b
   ```
3. `backend/.env` 里填了 `LLM_API_KEY`

> 为什么 Ollama 不在容器里：官方镜像 **3.4GB**（内含 GPU 运行库），而本机已经装好了。
> 直接复用宿主机，省掉一次 3.4GB 下载。代价是 Ollama 必须把监听地址设成 `0.0.0.0`。

**步骤**：

```powershell
# 1. 让 Ollama 监听所有网卡（容器要从虚拟网卡连进来；默认只听 127.0.0.1）
$env:OLLAMA_HOST = "0.0.0.0"
ollama serve                  # 这个窗口保持开着

# 2. 构建镜像（首次 10–20 分钟，LibreOffice + 依赖）
cd D:\26qiu_Software_Engineering\course_system
docker compose build

# 3. 启动（只有 backend + frontend 两个容器）
docker compose up -d
docker compose ps

# 4. 建演示账号（幂等：已存在会跳过）
docker compose exec backend python scripts/migrate_auth.py

# 5. 验证
curl.exe http://localhost:8001/api/health     # 期望 "ollama":"up"
start http://localhost:8080                  # teacher / teacher123
```

**端口**：

| 服务 | 宿主端口 | 说明 |
|---|---|---|
| 前端（nginx） | **8080** | 页面入口，`/api` 反向代理到 backend |
| 后端（uvicorn） | **8001** | 接口文档 <http://localhost:8001/docs>；用 8001 避开本机开发的 8000 |
| Ollama | 11434 | 宿主机上的服务，容器通过 `host.docker.internal:11434` 访问 |

**数据是挂载的**：`./backend/storage` ↔ 容器 `/app/storage`。所以本机已有的课件、账号、
730MB 的 ASR/reranker 模型容器直接复用，不会重新下载。

> ⚠️ 容器与本机开发后端共用同一个 SQLite 文件。**不要同时运行两边**（会争抢写锁）；
> 切换时先 `docker compose down` 或关掉本机 uvicorn。

**三个容易踩的点**：

1. **Ollama 必须监听 0.0.0.0**：容器写 `127.0.0.1` 访问的是它自己，会报 `Connection refused`。
   `docker compose logs backend` 里能看到。
2. **镜像拉不动**：Docker Desktop → Settings → Docker Engine 配
   `"registry-mirrors": ["https://docker.1panel.live", "https://hub.rat.dev"]`（实测可用）。
   pip / npm 的国内源已写进 Dockerfile，可用 `--build-arg` 覆盖。
3. **中文字体**：后端镜像装了 `fonts-noto-cjk`。不装的话 PPTX/DOCX 转出的 PDF 中文全是方框，
   而解析、检索都正常——只有预览坏，极难排查。

**停止**：

```powershell
docker compose down           # 停容器（数据在卷里，不会丢）
```

---

## 接口一览

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查（库 / Ollama / 模型配置），**不需要登录** |
| POST | `/api/auth/register` | 注册（可选 student / teacher），返回 token |
| POST | `/api/auth/login` | 登录，返回 token |
| GET | `/api/auth/me` | 当前用户（前端刷新后恢复登录态） |
| POST / GET | `/api/courses` | 新建（教师，默认**未发布**）/ 列出（按角色过滤） |
| PATCH | `/api/courses/{id}` | 改名 / 改简介 / 发布开关（教师） |
| GET | `/api/courses/available` | 学生可选但未选的课程（只含已发布） |
| GET | `/api/courses/{id}/analytics` | 学情监控：提问数、拒答率、高频词、趋势（教师） |
| POST / DELETE | `/api/courses/{id}/enroll` | 学生选课 / 退课 |
| GET | `/api/courses/{id}/members` | 选课名单（教师） |
| POST | `/api/courses/{id}/documents` | 上传课件并触发后台索引（教师，202） |
| GET | `/api/courses/{id}/documents` | 课程下的课件列表与索引状态 |
| DELETE | `/api/courses/{id}` | 删除课程（教师，连带课件/向量/会话） |
| GET | `/api/documents/{id}` | 单文档状态（前端轮询） |
| GET | `/api/documents/{id}/file` | 预览文件：PDF 原样 / PPT&DOCX 给转换后的 PDF / 视频给 mp4；**支持 `?token=`** |
| POST | `/api/documents/{id}/reindex` | 重建索引（教师） |
| DELETE | `/api/documents/{id}` | 删除课件（教师，文件 + 知识块 + 向量） |
| POST | `/api/search` | 纯检索，不生成回答；可选 `document_id` 限定单份课件 |
| POST | `/api/chat` | 问答（非流式） |
| POST | `/api/chat/stream` | 问答（SSE 流式） |
| GET | `/api/conversations` | 会话列表（学生只看自己；教师需带 `course_id`） |
| GET | `/api/conversations/{id}/messages` | 会话消息明细 |
| DELETE | `/api/conversations/{id}` | 删除会话（只能删自己发起的） |

鉴权方式：除 `/api/health` 与 `/api/auth/*` 外，所有接口都需要
`Authorization: Bearer <token>`。

**一个例外**：`/api/documents/{id}/file` 还接受 `?token=` 查询参数——
因为 `<iframe>` 和 `<video>` 由浏览器直接发请求，带不了自定义头。
没有这个例外，一开鉴权课件预览和视频播放就全 401。

SSE 事件格式：`sources`（引用）→ `delta`（正文增量，多条）→ `done`（message_id / latency / refused）。

---

## 实现要点

1. **位置即引用**：所有知识块都带 `location_type`（`page` / `time`）与 `location_value`（页码 / 起始秒数）。
   切块绝不跨页（视频绝不跨时间窗），所以「点引用跳原文」永不偏移。
2. **前缀只在链路上拼**：数据库存干净原文；送 embedding 与送 prompt 时才拼 `《文档名》第N页` 或 `《文档名》12:34`。
3. **关系库是事实，向量库是缓存**：先写 `chunks` 再写向量，任一步失败都能从 `chunks` 重建向量，不必重新解析。
4. **统一成 PDF 再预览**：PPTX/DOCX 经 LibreOffice 转 PDF，浏览器用内置查看器渲染——不必为每种格式写一个前端查看器。
5. **转写结果要缓存**：视频转写是整条链路最贵的一步（6 分钟视频约 50 秒 CPU），结果落成 `{uuid}.transcript.json`，
   并用「模型 + 术语表」的哈希做配方指纹，参数一变缓存自动失效。
6. **两级质量闸门**：检索分数低于 `MIN_RELEVANCE_SCORE`（当前 **0.48**）直接拒答，不调模型——省时省钱，更重要的是不给编造的机会。
   ⚠️ 这个阈值**必须随语料重新校准**：只有 2 份 PDF 时间隙在 0.40 附近；加到 171 个块后，应拒答题的分数被抬高到 0.43，0.40 就失效了（拒答率从 75% 掉到 50%）。换语料后重跑 `eval_retrieval.py` 看分布再定。
7. **同步路由而非 async**：embedding、LLM、ASR、重排都是阻塞调用，写成 `def` 由 FastAPI 丢进线程池，避免卡住事件循环。
8. **重排放在融合之后、截断之前**：先取 10 个候选（RRF 排序），再让交叉编码器挑出最像答案的 5 个。
   如果先截到 5 再重排，可选的余地就没了。重排用 `BAAI/bge-reranker-base` 的 ONNX int8 版，
   只依赖 `onnxruntime + tokenizers`，**不装 torch**（省 2.5GB）。
9. **重排分与余弦分分开用**：余弦分决定「是否拒答」（阈值 0.48 是按余弦校准的），
   重排分只决定「怎么排序」。混用会让拒答行为随重排开关漂移。
10. **混合检索用 RRF 而不是分数相加**：余弦是 0–1、BM25 能到 30+，直接相加等于让 BM25 独裁。RRF 只看名次，天然免疫尺度差异；两路权重可配（实测 1:0.1 最优）。
11. **权限判断集中在 `core/deps.py`**：路由只写 `Depends(require_teacher)` / `assert_course_access(...)`，
    不在十几个 handler 里各写一句 `if role != 'teacher'`——那种写法加角色必漏。
12. **课件预览接口额外接受 `?token=`**：`<iframe>` 和 `<video>` 由浏览器直接发请求，**带不了 Authorization 头**。
    没有这个例外，一开鉴权课件预览和视频播放会全 401。代价是 token 进 URL（见「已知取舍」）。
13. **按课件检索：过滤放打分之前**：`document_id` 参与构建候选掩码（`scores = np.where(allowed, scores, -1)`），
    而不是"先取 top_k 再筛"。否则要么结果数目莫名变少，要么本该命中的块被别课件挤掉名额。
    BM25 那一路同理，为此给 items 补了 `document_id` 字段（不再从 `chunk_id` 切字符串）。
14. **前端不用 EventSource**：SSE 需要 POST 一个 JSON body，而 `EventSource` 只支持 GET。改为 `fetch` + `ReadableStream` 手工解析 SSE 帧（按 `\n\n` 切帧，`TextDecoder(stream: true)` 处理中文被切断的情况）。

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
8. **路由顺序会咬人**：`/courses/available` 必须定义在 `/courses/{course_id}` **之前**，否则 `"available"` 会被当成 `course_id` 去解析整数，直接 422。

---

## 尝试与取舍

### 查询改写：一个被数据否定的方案

我们尝试在检索前用 LLM 把问题改写成课件措辞（query rewriting），并进一步试验了 HyDE（先生成假设性答案，再用答案去检索）。

结果：Recall@1 保持 85.7% 不变，**拒答正确率从 75% 降到 50%，平均检索耗时从 75ms 增至 971ms**。

原因有二：

1. **无课程上下文的"盲改写"只能做同义词替换**，无法生成课件里的具体术语。实测四个样本中三个原样返回，等于没改。
2. **改写会把无关问题向课程领域拉近**，抬高其检索分数（「这门课的期末考试安排在什么时候」的最高相似度从 0.352 升到 0.400，越过 0.40 的拒答阈值），从而破坏拒答机制。

典型失败案例：「候选分析类可以从哪几类来源识别」——HyDE 把**"分析类"误读为"分析"**，生成了"需求文档、竞品分析、缺陷报告"这类答案，而课件里指的是 UML 的分析类（实体类/边界类/控制类）。该问题本质是**术语歧义**，需引入课程术语表才能解决，非检索层可解。

因此系统默认关闭改写（`QUERY_REWRITE=false`），保留代码与开关以便后续结合术语表复验。

**结论：并非每个环节都值得加 LLM。** 检索链路上每多一次模型调用，都必须用评测集证明其收益大于延迟与副作用。

---

## 已知取舍

**向量库为自实现（numpy 暴力余弦检索），未使用 Chroma。**

初期选用 Chroma，但其 Rust SQLite 后端在本机安全策略下无法打开数据库（`sqlx code 14`，多路径、全新目录均复现），与代码无关。权衡后改为自实现：

- 千级 chunk 规模下延迟 < 1ms，完全够用；
- 零外部依赖、零文件锁，可解释性强（`vectors.npz` + JSON 元数据，可直接打开检查）；
- 代价是万级以上规模需要换成 HNSW 类索引，已封装为 `vector_store.py` 的四个函数，替换成本低。

M5 计划与 FAISS 做一次对比实验，作为「自实现 vs 工业库」的评测素材。

**PPTX/DOCX 走 LibreOffice 转 PDF，而不是自己解析版面。**

- 浏览器不能原生渲染 pptx/docx，转换后三种格式共用同一个 `<iframe>` 查看器，省掉三套前端渲染逻辑；
- 转换出的 PDF 有**真实页码**，与 `location_value` 天然对齐，引用跳转不用换算；
- 代价：安装包约 700MB、单次转换 2–5 秒、复杂版式（动画、SmartArt）会走样。

**视频用本地 ASR（faster-whisper small），而不是调用云端语音识别。**

- 零 API 成本、可离线、隐私不出本机；6 分钟视频约 50 秒转写（CPU int8）；
- 代价：中文同音字错误（"矩形"→"举行"、"用例"→"用力"），用一张术语纠正表缓解；
  根治要靠更大的模型（medium/large），但 CPU 上会慢 3–5 倍，当前不值得。

**转写结果落盘缓存，而不是每次索引都重算。**

- 缓存键 = 源文件 mtime + (模型名 + 术语表) 哈希；参数一变自动失效，不会用到过期结果；
- 效果：视频重建索引从 170 秒降到 1 秒。

**JWT 存在 localStorage，预览接口用 `?token=` 传。**

- 客户端无状态、不用建 session 表，刷新页面不掉登录；
- 代价一：token 可被 XSS 读取（课程项目可接受，生产应改 httpOnly cookie）；
- 代价二：`?token=` 会进浏览器历史与服务器日志。这是 `<iframe>` / `<video>` 无法自定义请求头逼出来的妥协，
  生产环境应换成「后端签发短期一次性 URL」（有效期 1–5 分钟，且只能取单个文件）。

**课程名作为唯一入口，右侧不再放「进入课程」按钮。**

- 学习系统的通用约定是"点课程名进课程"，按钮和链接指向同一页纯属重复；
- 代价：纯文本行的可发现性弱于按钮，所以给课程名加了主色 + 悬停下划线做补偿。
