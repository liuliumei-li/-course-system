import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  /**
   * createWebHistory：地址是真实的 /courses，不是 /#/courses。
   * 好处是 URL 干净可分享；代价是生产部署时服务器要把未匹配路径回退到 index.html。
   * 开发期 vite 已处理，不用管。
   */
  history: createWebHistory(),
  routes: [
    // 根路径没有独立页面，重定向到课程页，用户少点一次
    { path: '/', redirect: '/courses' },
    {
      path: '/courses',
      name: 'courses',
      /**
       * () => import(...) 是懒加载：首屏只下载当前页代码。
       * 现在两个页面看不出差别，但 M4-3 的对话页会引入 markdown 渲染等大依赖，
       * 懒加载那时才显价值。
       */
      component: () => import('@/views/CoursesView.vue'),
    },
    {
      // 保留 M0 的环境自检页，排查"后端连不上"时很好用
      path: '/status',
      name: 'status',
      component: () => import('@/views/HomeView.vue'),
    },
  ],
})

export default router