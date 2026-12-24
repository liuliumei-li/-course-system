<script setup lang="ts">
import Wordmark from './components/Wordmark.vue'
/**
 * 应用外壳：顶栏 + 路由出口。
 * 保持"薄"——只放导航、用户信息和主题开关，业务状态归各页面。
 */
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus'

import { displayName, isLoggedIn, isTeacher, loadMe, logout } from '@/composables/auth'
import { isDark, toggleTheme } from '@/composables/theme'

const route = useRoute()
const router = useRouter()
const ready = ref(false)

// 刷新页面后只有 token、没有用户信息，这里补拉一次
onMounted(async () => {
  try {
    await loadMe()
  } catch {
    // token 失效由 axios 拦截器统一处理，这里不重复提示
  } finally {
    ready.value = true
  }
})

async function onLogout() {
  try {
    await ElMessageBox.confirm('退出后需要重新登录，确定吗？', '退出登录', {
      confirmButtonText: '退出',
      cancelButtonText: '取消',
      type: 'warning',
    })
  } catch {
    return
  }
  logout()
  router.replace('/login')
}
</script>

<template>
  <div class="app">
    <!-- 登录页不显示顶栏，否则会有一个"点了没反应"的导航 -->
    <header v-if="isLoggedIn && route.name !== 'login'" class="app-header">
      <router-link class="brand" to="/courses"><Wordmark /></router-link>
      <nav class="nav">
        <router-link
          to="/courses"
          class="nav-link"
          :class="{ active: route.path.startsWith('/courses') }"
        >
          我的课程
        </router-link>
      </nav>

      <!-- 用户信息 + 角色徽标：一眼看出当前是学生还是老师 -->
      <div class="user">
        <span class="role-tag" :class="isTeacher ? 'teacher' : 'student'">
          {{ isTeacher ? '教师' : '学生' }}
        </span>
        <span class="user-name">{{ ready ? displayName : '' }}</span>
        <button class="text-btn" @click="onLogout">退出</button>
      </div>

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

.brand { color: var(--app-primary); text-decoration: none; display: flex; }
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

/* ---- 用户区 ---- */
.user {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
  margin-right: 8px;
}

.role-tag {
  padding: 1px 7px;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 600;
}

.role-tag.teacher {
  color: #b45309;
  background: #fef3c7;
}

.role-tag.student {
  color: #1d4ed8;
  background: #dbeafe;
}

html.dark .role-tag.teacher {
  color: #fcd34d;
  background: rgba(180, 83, 9, 0.25);
}

html.dark .role-tag.student {
  color: #93c5fd;
  background: rgba(29, 78, 216, 0.25);
}

.user-name {
  font-size: 13px;
  color: var(--app-text-2);
}

.text-btn {
  padding: 4px 8px;
  border: none;
  border-radius: var(--app-r-sm);
  background: transparent;
  color: var(--app-text-3);
  font-size: 12px;
  cursor: pointer;
  transition: all var(--app-dur) var(--app-ease);
}

.text-btn:hover {
  background: var(--app-surface-2);
  color: var(--el-color-danger);
}

.app-main {
  flex: 1;
  min-height: 0; /* 让子元素的 100% 高度生效，聊天页要用 */
}

.app-header { padding: 0 clamp(16px,3vw,44px); box-shadow: none; }
.role-tag.student { background: var(--app-primary-weak); color: var(--app-primary); }
@media(max-width: 660px) {
  .nav { display: none; }
  .app-header { gap: 8px; }
  .user { min-width: 0; margin-right: 0; gap: 4px; }
  .user-name { white-space: nowrap; text-overflow: ellipsis; overflow: hidden; }
  .text-btn, .theme-btn, .role-tag { flex-shrink: 0; }
}
</style>
