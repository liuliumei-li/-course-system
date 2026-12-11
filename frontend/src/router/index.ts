import { createRouter, createWebHistory } from 'vue-router'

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
      // M0 的环境自检页，排查"后端连不上"时有用
      path: '/status',
      name: 'status',
      component: () => import('@/views/HomeView.vue'),
    },
  ],
})

export default router