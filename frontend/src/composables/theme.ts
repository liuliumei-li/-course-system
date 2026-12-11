/**
 * 主题切换：给 <html> 加/去 .dark 类。
 *
 * 同时管两套东西：
 *   1. 我们自己的 CSS 变量（tokens.css 里的 html.dark）
 *   2. Element Plus 的暗色变量（main.ts 里引入了 theme-chalk/dark/css-vars.css）
 * 两者都靠 html.dark 生效，所以只需切换这一个类名。
 */

import { ref } from 'vue'

const STORAGE_KEY = 'course-system-theme'

/** 模块级 ref：整个应用共享同一个状态，不需要 store */
export const isDark = ref(false)

function apply(dark: boolean) {
  isDark.value = dark
  document.documentElement.classList.toggle('dark', dark)
}

/** 在 main.ts 里调一次：优先用上次的选择，其次跟随系统 */
export function initTheme() {
  const saved = localStorage.getItem(STORAGE_KEY)
  if (saved === 'dark' || saved === 'light') {
    apply(saved === 'dark')
  } else {
    apply(window.matchMedia('(prefers-color-scheme: dark)').matches)
  }
}

export function toggleTheme() {
  apply(!isDark.value)
  localStorage.setItem(STORAGE_KEY, isDark.value ? 'dark' : 'light')
}
