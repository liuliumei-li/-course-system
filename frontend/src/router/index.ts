import { createRouter, createWebHistory } from 'vue-router'

import { getToken } from '@/composables/auth'

const router = createRouter({
  /**
   * createWebHistory：地址是真实的 /courses，不是 /#/courses。
   * 好处是 URL 干净可分享；代价是生产部署时服务器要把未匹配路径回退到 index.html。
   */
  history: createWebHistory(),
  routes: [
    // 根路径重定向到课程页
    { path: '/', redirect: '/courses' },

    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      // meta.public：不需要登录就能访问
      meta: { public: true },
    },

    {
      path: '/courses',
      name: 'courses',
      // 懒加载：访问到才下载该页代码
      component: () => import('@/views/CoursesView.vue'),
    },

    {
      // 注意是 courses（复数），与上面 /courses 保持同一资源前缀
      // :id 是动态段，资料页用 route.params.id 取出来
      path: '/courses/:id',
      name: 'documents',
      component: () => import('@/views/DocumentsView.vue'),
    },
    {
      path: '/courses/:id/chat',
      name: 'chat',
      component: () => import('@/views/ChatView.vue'),
    },
    {
      path: '/courses/:id/analytics',
      name: 'analytics',
      component: () => import('@/views/AnalyticsView.vue'),
    },

    // 兜底：访问不存在的路径回到课程页，而不是白屏
    { path: '/:pathMatch(.*)*', redirect: '/courses' },
  ],
})

/**
 * 全局前置守卫：没登录就踢到登录页，并把原地址记下来。
 *
 * 只判断"有没有 token"，不在这里请求 /auth/me——
 * 守卫里做异步请求会让每次跳转都卡一下，而且 token 过期的情况
 * axios 拦截器（401）已经兜住了。
 */
router.beforeEach((to) => {
  if (to.meta.public) return true
  if (getToken()) return true
  return { path: '/login', query: { redirect: to.fullPath } }
})

export default router
