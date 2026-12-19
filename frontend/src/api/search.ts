/** 知识检索：只检索、不生成回答。 */

import { http } from './client'
import type { SearchResult } from './types'

/**
 * 检索片段。
 *
 * documentId 非空时只在这一份课件里找（"本课件检索"）。
 * 与问答的区别：问答要调大模型（2–6 秒、要花钱），检索只有向量 + BM25 + 重排。
 */
export async function searchDocuments(
  query: string,
  courseId: number,
  topK = 8,
  documentIds: number[] = [],
  mode: 'hybrid'|'vector'|'keyword' = 'hybrid',
  media = '',
): Promise<SearchResult> {
  const { data } = await http.post<SearchResult>('/search', {
    query,
    course_id: courseId,
    top_k: topK,
    document_ids: documentIds.length ? documentIds : null, mode, media: media || null,
  })
  return data
}
