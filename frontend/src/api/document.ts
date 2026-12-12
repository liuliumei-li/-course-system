/** 文档相关：上传与状态查询。 */

import { http } from './client'
import type { DocumentItem } from './types'

/** 上传进度回调：百分比、已传字节、总字节 */
export type UploadProgressHandler = (percent: number, loaded: number, total: number) => void

/**
 * 上传文件。
 *
 * 关键点：用 FormData，且**不要手动设置 Content-Type**。
 * axios 发现 body 是 FormData 时会自动设成 multipart/form-data 并带上 boundary，
 * 手写 Content-Type 反而会丢掉 boundary，后端解析必失败。
 *
 * 大文件（视频）需要进度：没有它，用户只能看着转圈猜是不是卡住了。
 */
export async function uploadDocument(
  courseId: number,
  file: File,
  onProgress?: UploadProgressHandler,
): Promise<DocumentItem> {
  const form = new FormData()
  form.append('file', file)
  const { data } = await http.post<DocumentItem>(`/courses/${courseId}/documents`, form, {
    onUploadProgress: (event) => {
      if (!onProgress) return
      // total 在部分浏览器/代理下可能缺失，用文件大小兜底
      const total = event.total ?? file.size
      const loaded = event.loaded
      onProgress(total ? Math.round((loaded / total) * 100) : 0, loaded, total)
    },
  })
  return data
}

/** 查单个文档的索引状态，前端轮询用这个。 */
export async function getDocument(id: number): Promise<DocumentItem> {
  const { data } = await http.get<DocumentItem>(`/documents/${id}`)
  return data
}

/**
 * 重建索引：把文档打回 pending 重跑。
 * 用于"后装了 LibreOffice 要补预览""改了切块参数""上次索引失败"。
 */
export async function reindexDocument(id: number): Promise<DocumentItem> {
  const { data } = await http.post<DocumentItem>(`/documents/${id}/reindex`)
  return data
}

/** 删除文档：后端会同时清掉磁盘文件、知识块和向量。 */
export async function deleteDocument(id: number): Promise<void> {
  // 204 没有响应体，axios 的 data 是空字符串，直接忽略即可
  await http.delete(`/documents/${id}`)
}