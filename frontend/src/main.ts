import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
// Element Plus 的暗色变量：靠 html.dark 生效，和 tokens.css 的切换同一套机制
import 'element-plus/theme-chalk/dark/css-vars.css'
import { createPinia } from 'pinia'
import { createApp } from 'vue'

import App from './App.vue'
import { initTheme } from './composables/theme'
import router from './router'
import './styles/tokens.css'
import './styles/main.css'

// 先定主题再挂载，避免首屏闪一下白底
initTheme()

createApp(App).use(createPinia()).use(router).use(ElementPlus).mount('#app')
