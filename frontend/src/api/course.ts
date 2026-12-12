/**
 * 课程相关的 HTTP 调用。
 *
 * 单独包一层的原因：组件里不出现 URL 字符串，后端改路径只改这里；
 * 返回值直接标注成业务类型，组件不用断言；多处复用时不会各写一遍。
 *
 * 这里不 try/catch，让 Promise 往上抛——client.ts 的拦截器会把
 * error.response.data.detail 提成 message，组件 catch 到一个干净的 Error。
 */

import { http } from './client'
import type { Course, CourseCreate, DocumentItem } from './types'

/** 课程列表，后端按 id 正序返回 */
export async function listCourses(): Promise<Course[]> {
  const { data } = await http.get<Course[]>('/courses')
  return data
}

/** 单个课程详情。资料页要显示课程名，不必为此拉整个列表 */
export async function getCourse(courseId: number): Promise<Course> {
  const { data } = await http.get<Course>(`/courses/${courseId}`)
  return data
}

/**
 * 新建课程。
 * 失败场景：409（课程代码重复）、422（字段不合规），
 * 都会被拦截器转成带中文信息的 Error。
 */
export async function createCourse(payload: CourseCreate): Promise<Course> {
  const { data } = await http.post<Course>('/courses', payload)
  return data
}

/** 某课程下的文档列表，后端按上传时间倒序 */
export async function listDocuments(courseId: number): Promise<DocumentItem[]> {
  const { data } = await http.get<DocumentItem[]>(`/courses/${courseId}/documents`)
  return data
}

/**
 * 删除课程：连带该课程下所有课件、知识块、向量与会话。
 * 属于不可恢复操作，调用前务必让用户二次确认。
 */
export async function deleteCourse(courseId: number): Promise<void> {
  await http.delete(`/courses/${courseId}`)
}

/** 学生可选但尚未选修的课程 */
export async function listAvailable(): Promise<Course[]> {
  const { data } = await http.get<Course[]>('/courses/available')
  return data
}

/** 学生选课 */
export async function enrollCourse(courseId: number): Promise<void> {
  await http.post(`/courses/${courseId}/enroll`)
}

/** 学生退课 */
export async function unenrollCourse(courseId: number): Promise<void> {
  await http.delete(`/courses/${courseId}/enroll`)
}

/**
 * 修改课程（教师）：改名、改简介、发布/取消发布。
 * 只传要改的字段，其余保持不动。
 */
export async function updateCourse(
  courseId: number,
  payload: { name?: string; description?: string; is_published?: boolean },
): Promise<Course> {
  const { data } = await http.patch<Course>(`/courses/${courseId}`, payload)
  return data
}