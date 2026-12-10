import axios from 'axios'

/** 统一的 HTTP 客户端：baseURL 走相对路径，由 vite proxy 转发到后端 */
export const http = axios.create({
  baseURL: '/api',
  timeout: 30_000,
})

http.interceptors.response.use(
  (resp) => resp,
  (error) => {
    const detail = error?.response?.data?.detail
    const message = typeof detail === 'string' ? detail : error.message
    return Promise.reject(new Error(message))
  },
)
