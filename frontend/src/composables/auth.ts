/**
 * 登录态：token + 当前用户。
 *
 * 为什么用模块级 ref 而不是 pinia：
 * 这个项目只有一个全局状态（谁登录了），引一个状态库属于杀鸡用牛刀。
 * ref 放在模块顶层，任何组件 import 都能拿到同一份，等价于单例。
 *
 * token 存 localStorage：刷新页面不丢；代价是 XSS 可读，
 * 课程项目可接受，生产环境应考虑 httpOnly cookie。
 */
import { computed, ref } from 'vue'

import { http } from '@/api/client'
import type { User } from '@/api/types'

const TOKEN_KEY = 'course-system-token'

const token = ref<string>(localStorage.getItem(TOKEN_KEY) ?? '')
const user = ref<User | null>(null)

export function getToken(): string {
  return token.value
}

export function setToken(value: string): void {
  token.value = value
  localStorage.setItem(TOKEN_KEY, value)
}

export function clearToken(): void {
  token.value = ''
  user.value = null
  localStorage.removeItem(TOKEN_KEY)
}

export function currentUser(): User | null {
  return user.value
}

/** 是否已登录（有 token 就算；用户信息可能还没拉回来） */
export const isLoggedIn = computed(() => Boolean(token.value))

/** 是否教师：模板里用它决定显示哪些按钮 */
export const isTeacher = computed(() => user.value?.role === 'teacher')

/** 展示名：没有 display_name 就退回 username */
export const displayName = computed(
  () => user.value?.display_name || user.value?.username || '',
)

interface AuthResponse {
  access_token: string
  user: User
}

async function applyAuth(data: AuthResponse): Promise<User> {
  setToken(data.access_token)
  user.value = data.user
  return data.user
}

export async function login(username: string, password: string): Promise<User> {
  const { data } = await http.post<AuthResponse>('/auth/login', { username, password })
  return applyAuth(data)
}

export async function register(
  username: string,
  password: string,
  role: 'student' | 'teacher',
  displayName = '',
  inviteCode = '',
): Promise<User> {
  const { data } = await http.post<AuthResponse>('/auth/register', {
    username,
    password,
    role,
    display_name: displayName,
    invite_code: role === 'teacher' ? inviteCode : undefined,
  })
  return applyAuth(data)
}

/** 刷新页面后用 token 换回用户信息；token 失效会抛错，由调用方处理 */
export async function loadMe(): Promise<User | null> {
  if (!token.value) return null
  const { data } = await http.get<User>('/auth/me')
  user.value = data
  return data
}

export function logout(): void {
  clearToken()
}

/**
 * 给 iframe / video 这类"浏览器自己发请求"的 URL 附加 token。
 * 这些标签没法带 Authorization 头，只能走 ?token=
 */
export function withToken(url: string): string {
  if (!token.value) return url
  const sep = url.includes('?') ? '&' : '?'
  return `${url}${sep}token=${encodeURIComponent(token.value)}`
}
