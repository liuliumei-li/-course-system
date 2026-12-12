/** 学情监控（教师专属）。 */

import { http } from './client'
import type { CourseAnalytics } from './types'

/** 某门课的学情数据：学生数、提问数、拒答率、高频词、最近提问 */
export async function getAnalytics(courseId: number): Promise<CourseAnalytics> {
  const { data } = await http.get<CourseAnalytics>(`/courses/${courseId}/analytics`)
  return data
}
