import { createRouter, createWebHistory } from 'vue-router'

import { getToken, currentUser, loadMe } from '@/composables/auth'

const router = createRouter({
  /**
   * createWebHistory：地址是真实的 /courses，不是 /#/courses。
   * 好处是 URL 干净可分享；代价是生产部署时服务器要把未匹配路径回退到 index.html。
   */
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'home', component: () => import('@/views/HomeView.vue') },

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
      path: '/courses/:id/search',
      name: 'search',
      component: () => import('@/views/SearchView.vue'),
    },
    {
      path: '/courses/:id/assignments',
      name: 'assignments',
      component: () => import('@/views/AssignmentsView.vue'),
    },
    {
      path: '/courses/:id/learning',
      name: 'learning',
      meta: { role: 'student' },
      component: () => import('@/views/LearningView.vue'),
    },
    {
      path: '/courses/:id/practice',
      name: 'practice',
      meta: { role: 'student' },
      component: () => import('@/views/PracticeView.vue'),
    },
    {
      path: '/courses/:id/chat',
      name: 'chat',
      component: () => import('@/views/ChatView.vue'),
    },
    {
      path: '/courses/:id/analytics',
      name: 'analytics',
      meta: { role: 'teacher' },
      component: () => import('@/views/AnalyticsView.vue'),
    },

    // 兜底：访问不存在的路径回到课程页，而不是白屏
    { path: '/:pathMatch(.*)*', redirect: '/courses' },
  ],
})

router.beforeEach(async (to) => {
  if (to.meta.public) return true
  const login = { path: '/login', query: { redirect: to.fullPath } }
  if (!getToken()) return login
  if (!to.meta.role) return true
  try {
    const user = currentUser() ?? await loadMe()
    if (!user) return login
    if (user.role !== to.meta.role) return { name: 'documents', params: { id: to.params.id } }
    return true
  } catch {
    return getToken() ? '/courses' : login
  }
})

export default router
