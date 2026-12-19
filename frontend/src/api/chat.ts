/**
 * 问答接口（SSE 流式）。
 *
 * 为什么不能用 EventSource：
 * EventSource 只支持 GET，而我们需要 POST 一个 JSON body（问题 + 课程 id）。
 * 所以用 fetch + ReadableStream 自己解析 SSE 帧。
 */

import { http } from './client'
import { clearToken, getToken } from '@/composables/auth'
import type { Conversation, Message, SourceRef } from './types'

export interface StreamHandlers {
  /** 收到引用列表时调用（通常紧接着 delta 之前） */
  onSources?: (sources: SourceRef[]) => void
  /** 收到一段正文增量时调用，会被调用很多次 */
  onDelta?: (text: string) => void
  /** 流结束时调用，带 message_id 和耗时 */
  onDone?: (info: {
    message_id: number
    conversation_id: number
    latency_ms: number
    answer?: string
    refused: boolean
  }) => void
}
export interface AskPayload {
  mode?:string
  document_ids?:number[];chunk_id?:string;position?:number
  query: string
  course_id: number
  /** 不传则新建会话；传了就在该会话里继续追问 */
  conversation_id?: number | null
}

/** 发起流式提问。resolve 表示整条流正常结束。 */
export async function askStream(
  payload: AskPayload,
  handlers: StreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const token = getToken()
  const resp = await fetch('/api/chat/stream', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      // 这条不走 axios 拦截器，必须手动带 token——漏了就 401 未登录
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(payload),
    signal,
  })

  // 同理：axios 的 401 拦截器管不到 fetch，这里补一份
  if (resp.status === 401) {
    clearToken()
    const current = `${window.location.pathname}${window.location.search}`
    if (!current.startsWith('/login')) {
      window.location.assign(`/login?redirect=${encodeURIComponent(current)}`)
    }
    throw new Error('登录已过期，请重新登录')
  }

  if (!resp.ok || !resp.body) {
    // 流式接口一旦开始返回 200 就没法再改状态码，所以错误都在响应头阶段暴露
    const detail = await resp.text().catch(() => '')
    throw new Error(`请求失败（${resp.status}）：${detail.slice(0, 120)}`)
  }

  const reader = resp.body.getReader()
  // stream: true 很关键：一个中文字符占 3 字节，可能被切在两次 read 之间，
  // 不开流式解码会解出乱码
  const decoder = new TextDecoder('utf-8')
  let completed=false
  const checked={...handlers,onDone(data:Parameters<NonNullable<StreamHandlers['onDone']>>[0]){completed=true;handlers.onDone?.(data)}}
  let buffer = ''

  for (;;) {
    const { done, value } = await reader.read()
    if (done) break

    buffer += decoder.decode(value, { stream: true })

    // SSE 用空行分隔每个事件，所以按 \n\n 切帧
    let sep = buffer.indexOf('\n\n')
    while (sep !== -1) {
      const frame = buffer.slice(0, sep)
      buffer = buffer.slice(sep + 2)
      handleFrame(frame, checked)
      sep = buffer.indexOf('\n\n')
    }
  }
  if(!completed)throw new Error('回答中断，请重试')
}

/** 解析一帧：读取 event 行和 data 行 */
function handleFrame(frame: string, handlers: StreamHandlers): void {
  let event = 'message'
  const dataLines: string[] = []

  for (const line of frame.split('\n')) {
    if (line.startsWith('event: ')) {
      event = line.slice(7).trim()
    } else if (line.startsWith('data: ')) {
      dataLines.push(line.slice(6))
    }
  }
  if (dataLines.length === 0) return

  const data = JSON.parse(dataLines.join('\n'))
  if (event === 'sources') {
    handlers.onSources?.(data.sources ?? [])
  } else if (event === 'delta') {
    handlers.onDelta?.(data.text ?? '')
  } else if (event === 'done') {
    handlers.onDone?.(data)
  }
}

/** 某门课程下的会话列表，后端按 id 倒序（最新的在前） */
export async function listConversations(courseId: number): Promise<Conversation[]> {
  // params 会被 axios 拼成 ?course_id=1，不用手写字符串
  const { data } = await http.get<Conversation[]>('/conversations', {
    params: { course_id: courseId },
  })
  return data
}

/** 某个会话的全部消息，后端按 id 正序返回 */
export async function listMessages(conversationId: number): Promise<Message[]> {
  const { data } = await http.get<Message[]>(`/conversations/${conversationId}/messages`)
  return data
}

/** 删除一个会话（连带其消息），不可恢复 */
export async function deleteConversation(conversationId: number): Promise<void> {
  await http.delete(`/conversations/${conversationId}`)
}