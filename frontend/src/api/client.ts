/**
 * 统一的 HTTP 客户端：baseURL 走相对路径，由 vite proxy 转发到后端。
 *
 * 两件事在这里集中处理，别散到各个 api 文件里：
 *   1. 请求带上 Authorization: Bearer <token>
 *   2. 收到 401 时清掉登录态并跳登录页
 * 散着写的话，早晚有某个请求忘了带 token，或者 401 后停在白屏。
 */
import axios from 'axios'

import { clearToken, getToken } from '@/composables/auth'

export const http = axios.create({
  baseURL: '/api',
  timeout: 60_000,
})

http.interceptors.request.use((config) => {
  const token = getToken()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

http.interceptors.response.use(
  (resp) => resp,
  (error) => {
    const status = error?.response?.status

    // 401：token 过期或无效。清掉本地状态并跳登录页（保留原地址，登录后能回去）
    if (status === 401) {
      clearToken()
      const current = `${window.location.pathname}${window.location.search}`
      if (!current.startsWith('/login')) {
        window.location.assign(`/login?redirect=${encodeURIComponent(current)}`)
      }
    }

    const detail = error?.response?.data?.detail
    const message = typeof detail === 'string' ? detail : error.message
    return Promise.reject(new Error(message))
  },
)
