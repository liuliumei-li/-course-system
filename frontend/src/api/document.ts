/** 文档相关：上传与状态查询。 */

import { http } from './client'
import type { DocumentItem } from './types'

/**
 * 上传文件。
 * 关键点：用 FormData，且**不要手动设置 Content-Type**。
 * axios 发现 body 是 FormData 时会自动设成 multipart/form-data 并带上 boundary，
 * 手写 Content-Type 反而会丢掉 boundary，后端解析必失败。
 */
export async function uploadDocument(courseId: number, file: File): Promise<DocumentItem> {
  const form = new FormData()
  form.append('file', file)
  const { data } = await http.post<DocumentItem>(`/courses/${courseId}/documents`, form)
  return data
}

/** 查单个文档的索引状态，前端轮询用这个。 */
export async function getDocument(id: number): Promise<DocumentItem> {
  const { data } = await http.get<DocumentItem>(`/documents/${id}`)
  return data
}