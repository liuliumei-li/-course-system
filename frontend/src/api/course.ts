/**
 * 课程相关的 HTTP 调用。
 *
 * 为什么要单独包一层，而不是在 .vue 里直接 http.get：
 * 1. 组件里不出现 URL 字符串，后端改路径时只改这个文件；
 * 2. 返回值直接标注成业务类型（Course[]），组件里不用再断言；
 * 3. 多个页面复用同一个接口时（M4-2 的资料页也要课程信息），不会各写一遍。
 *
 * 关于错误：这里不 try/catch，让 Promise 往上抛。
 * 统一在 client.ts 的拦截器里把 error.response.data.detail 提成 message，
 * 组件 catch 到的就是一个干净的 Error，直接 ElMessage.error(e.message) 即可。
 */

import { http } from './client'
import type { Course, CourseCreate, DocumentItem } from './types'

/** 课程列表。后端按 id 正序返回，前端不再排序。 */
export async function listCourses(): Promise<Course[]> {
  const { data } = await http.get<Course[]>('/courses')
  return data
}

/**
 * 新建课程。
 * 失败场景：409（课程代码重复）、422（字段长度不合规）。
 * 两种都会被拦截器转成带中文信息的 Error，组件里直接展示。
 */
export async function createCourse(payload: CourseCreate): Promise<Course> {
  const { data } = await http.post<Course>('/courses', payload)
  return data
}

/**
 * 某课程下的文档列表，后端按上传时间倒序。
 * 加了 encodeURIComponent 是防御性写法：courseId 是数字，理论上不会出问题，
 * 但养成习惯——以后换成字符串 id（如 slug）时不会忘。
 */
export async function listDocuments(courseId: number): Promise<DocumentItem[]> {
  const { data } = await http.get<DocumentItem[]>(
    `/courses/${encodeURIComponent(courseId)}/documents`,
  )
  return data
}