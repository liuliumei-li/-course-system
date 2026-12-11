<script setup lang="ts">
/**
 * 应用外壳：顶栏 + 路由出口。
 * 保持"薄"——只放导航和主题开关，业务状态归各页面。
 */
import { useRoute } from 'vue-router'

import { isDark, toggleTheme } from '@/composables/theme'

const route = useRoute()
</script>

<template>
  <div class="app">
    <header class="app-header">
      <div class="brand">
        <!-- 一个小小的标识块，比纯文字更像产品 -->
        <span class="logo">课</span>
        <span class="brand-text">课程学习 · 智能问答</span>
      </div>

      <nav class="nav">
        <router-link
          to="/courses"
          class="nav-link"
          :class="{ active: route.path.startsWith('/courses') }"
        >
          课程
        </router-link>
        <router-link to="/status" class="nav-link" :class="{ active: route.path === '/status' }">
          环境状态
        </router-link>
      </nav>

      <button class="theme-btn" :title="isDark ? '切换到浅色' : '切换到深色'" @click="toggleTheme">
        <!-- 太阳 / 月亮，用内联 SVG 免得再引图标库 -->
        <svg v-if="isDark" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">
          <circle cx="12" cy="12" r="4" />
          <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
        </svg>
        <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
          <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" />
        </svg>
      </button>
    </header>

    <main class="app-main">
      <router-view />
    </main>
  </div>
</template>

<style scoped>
.app {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  background: var(--app-bg);
}

.app-header {
  height: var(--app-header-h);
  flex-shrink: 0;
  padding: 0 20px;
  display: flex;
  align-items: center;
  gap: 24px;
  background: var(--app-surface);
  border-bottom: 1px solid var(--app-border);
  /* 轻微投影，让顶栏和内容有层次，但不要重 */
  box-shadow: var(--app-shadow-sm);
  position: relative;
  z-index: 10;
  transition:
    background-color var(--app-dur) var(--app-ease),
    border-color var(--app-dur) var(--app-ease);
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  white-space: nowrap;
}

.logo {
  width: 26px;
  height: 26px;
  border-radius: 8px;
  background: var(--app-primary);
  color: #fff;
  font-size: 13px;
  font-weight: 700;
  display: grid;
  place-items: center;
  box-shadow: 0 2px 8px rgba(51, 112, 255, 0.35);
}

.brand-text {
  font-size: 15px;
  font-weight: 600;
  color: var(--app-text);
}

.nav {
  display: flex;
  gap: 4px;
  flex: 1;
}

.nav-link {
  padding: 6px 12px;
  border-radius: var(--app-r-sm);
  font-size: 14px;
  color: var(--app-text-2);
  text-decoration: none;
  transition:
    background-color var(--app-dur) var(--app-ease),
    color var(--app-dur) var(--app-ease);
}

.nav-link:hover {
  background: var(--app-surface-2);
  color: var(--app-text);
}

/* 当前页：浅主色底 + 主色字，不用下划线，更干净 */
.nav-link.active {
  background: var(--app-primary-weak);
  color: var(--app-primary);
  font-weight: 500;
}

.theme-btn {
  width: 32px;
  height: 32px;
  display: grid;
  place-items: center;
  border: 1px solid var(--app-border);
  border-radius: var(--app-r-sm);
  background: transparent;
  color: var(--app-text-2);
  cursor: pointer;
  transition: all var(--app-dur) var(--app-ease);
}

.theme-btn:hover {
  background: var(--app-surface-2);
  color: var(--app-text);
  border-color: var(--app-border-strong);
}

.app-main {
  flex: 1;
  min-height: 0; /* 让子元素的 100% 高度生效，聊天页要用 */
}
</style>
