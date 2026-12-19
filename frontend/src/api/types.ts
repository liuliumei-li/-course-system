/**
 * 与后端 app/schemas/*.py 一一对应的 TypeScript 类型。
 *
 * 为什么手写而不用工具生成（比如 openapi-typescript）：
 * 项目规模小，手写更快、更可控，而且写的过程会逼你读一遍后端 schema。
 * 如果后端模型涨到 30 个以上，再换自动生成才划算。
 *
 * 约定：改后端字段 → 先改这里 → 再看编译报错 → 顺着报错改组件。
 * 这样类型系统会帮你找出所有需要同步修改的地方。
 */

/** 课程。对应后端 CourseOut。 */
export interface Course {
  id: number
  name: string
  code: string
  /** 可能为空字符串，后端默认值就是 "" */
  description: string
  /** 是否已发布：未发布的课程学生看不到、也不能选 */
  is_published?: boolean
  /**
   * 时间统一用 string 而不是 Date。
   * 原因：JSON 里没有日期类型，axios 解析出来是字符串；
   * 显示时再 new Date(...) 转，需要格式化时再说。
   */
  created_at: string
}

/** 新建课程的入参。对应后端 CourseCreate。 */
export interface CourseCreate {
  name: string
  code: string
  /** 可选：不传后端会用默认值 "" */
  description?: string
}

/**
 * 文档索引状态机。
 * 用联合类型而不是 string，好处是写 switch 时编辑器会提示所有可能值，
 * 也防止把 'indexd' 这种拼写错误悄悄放过。
 */
export type DocumentStatus =
  | 'pending'   // 已上传，等后台任务开始
  | 'parsing'   // 正在解析 PDF
  | 'indexing'  // 正在向量化并写入向量库
  | 'indexed'   // 完成，可被检索
  | 'failed'    // 失败，原因在 error_msg

/** 文档。对应后端 DocumentOut。 */
export interface DocumentItem {
  id: number
  course_id: number
  /** 用户上传时的原始文件名，引用里显示的就是它 */
  filename: string
  file_type: string
  /** pdf / pptx / docx / video —— 决定用哪种查看器 */
  media_type?: string
  page_count: number
  /** 视频时长（秒），非视频为 null */
  duration_sec?: number | null
  chunk_count: number
  status: DocumentStatus
  /** 失败原因，成功时是空字符串 */
  error_msg: string
  created_at: string
  /**
   * 只有索引成功才有值。
   * 用 `| null` 而不是可选 `?`：后端明确返回 null（JSON 里有这个键），
   * 而不是这个键不存在。两者的区别在严格模式下会被检查出来。
   */
  indexed_at: string | null
}

/** 引用来源。对应后端 SourceRef。 */
export interface SourceRef {
  /** 形如 "1:23"，即 文档id:块序号，可用于精确定位 */
  chunk_id: string
  /**
   * 文档 id，用于拼 /api/documents/{id}/file 打开原文。
   * 可空：早期入库的历史消息里没有这个字段，前端会用 chunk_id 兜底解析。
   */
  document_id?: number | null
  /** 文档名（不含 .pdf 后缀），用于显示《xxx》第N页 */
  doc_name: string
  /** 出处页码，1-based */
  page_no: number
  /**
   * 位置类型：page（页码）或 time（视频起始秒数）。
   * 老消息里没有这个字段，渲染时按 page 处理。
   */
  location_type?: 'page' | 'time'
  /** 页码或起始秒数 */
  location_value?: number
  /**
   * 该片段原文（已去前缀、截断到 300 字）。
   * 老历史消息没有这个字段，为空字符串——面板据此决定要不要显示"原文"块。
   */
  text?: string
  /** 余弦相似度，0–1，越大越相关。M4-3 会用它画相关度条 */
  score: number
}

/** 非流式问答的返回。对应后端 AskResponse。 */
export interface AskResponse {
  conversation_id: number
  message_id: number
  answer: string
  /** true 表示"资料里没有"，此时 answer 是固定拒答文案 */
  refused: boolean
  latency_ms: number
  /** 拒答时为空数组 */
  sources: SourceRef[]
}

/** 检索命中的一个片段。对应后端 SearchHit。 */
export interface SearchHit {
  bm25?: number | null
  rerank_score?: number | null
  rrf?: number | null
  /** 形如 "1:23"，即 文档id:块序号 */
  chunk_id: string
  doc_name: string
  page_no: number
  /** page（页码）或 time（视频起始秒数） */
  location_type: string
  location_value: number
  score: number
  /** 片段原文，带《文档名》位置 前缀 */
  text: string
}

/** 检索结果。对应后端 SearchResponse。 */
export interface SearchResult {
  terms: string[]
  elapsed_ms: number
  query: string
  course_id: number
  /** 实际命中条数，可能少于请求的 top_k */
  total: number
  hits: SearchHit[]
  /** 本次限定的课件 id；整课程检索时为 null */
  document_id?: number | null
}

/** 学情：高频词 */
export interface AnalyticsKeyword {
  word: string
  count: number
}

/** 学情：一条学生提问 */
export interface AnalyticsQuestion {
  message_id: number
  conversation_id: number
  student: string
  question: string
  asked_at: string
  /** true 表示这个问题被拒答了（资料里没有） */
  refused: boolean | null
}

/** 学情：按天统计 */
export interface AnalyticsDaily {
  date: string
  count: number
}

/** 学情监控整体数据。对应后端 AnalyticsOut。 */
export interface CourseAnalytics {
  course_id: number
  course_name: string
  student_count: number
  conversation_count: number
  question_count: number
  refused_count: number
  /** 0–1 */
  refuse_rate: number
  keywords: AnalyticsKeyword[]
  recent_questions: AnalyticsQuestion[]
  daily: AnalyticsDaily[]
}

/** 登录用户。对应后端 UserOut。 */
export interface User {
  id: number
  username: string
  role: 'student' | 'teacher'
  display_name: string
  created_at: string
}

/** 会话。对应后端 ConversationOut。 */
export interface Conversation {
  scope?: {document_ids?:number[];chunk_id?:string;position?:number}
  read_only: boolean
  id: number
  course_id: number
  /** 标题取首次提问的前 20 字 */
  title: string
  created_at: string
}

/** 消息。对应后端 MessageOut。 */
export interface Message {
  id: number
  /**
   * 只有两个值。用字面量联合类型，模板里 v-if="m.role === 'assistant'" 时
   * TypeScript 能帮你排除拼错的情况。
   */
  role: 'user' | 'assistant'
  content: string
  /** assistant 才有；拒答或用户消息时为 null */
  sources: SourceRef[] | null
  latency_ms: number | null
  created_at: string
}
