/** 知识检索：只检索、不生成回答。 */

import { http } from './client'
import type { SearchResult } from './types'

/**
 * 在指定课程内检索片段。
 *
 * 与问答的区别：问答要调大模型（2–6 秒、要花钱），检索只有向量 + BM25（约 150ms）。
 * 学生想"这个词在哪几页出现过"时，走这条路更直接。
 */
export async function searchDocuments(
  query: string,
  courseId: number,
  topK = 8,
): Promise<SearchResult> {
  const { data } = await http.post<SearchResult>('/search', {
    query,
    course_id: courseId,
    top_k: topK,
  })
  return data
}
