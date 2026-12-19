import { computed, ref } from 'vue'
import type { Course } from '@/api/types'
import { listCourses } from '@/api/course'
import { currentUser } from './auth'

export const courses = ref<Course[]>([])
const selected = ref(0)
const key = () => 'workspace-course-' + currentUser()?.id
export const activeCourse = computed(() => courses.value.find(c => c.id === selected.value) ?? courses.value[0])
export function chooseCourse(id: number) {
  selected.value = id
  localStorage.setItem(key(), String(id))
}
export async function refreshCourses() {
  const owner = currentUser()?.id
  const list = await listCourses()
  if (currentUser()?.id !== owner) return
  courses.value = list
  selected.value = Number(localStorage.getItem(key()))
}
