<script setup lang="ts">
/**
 * 应用外壳：顶栏 + 路由出口。
 * 刻意保持"薄"——不放业务状态，只放导航。
 * 业务状态归各页面自己管；将来要跨页共享（比如"当前选中的课程"）再上 Pinia。
 */
import { useRoute } from 'vue-router'

// route.path 用于菜单高亮。写死 "/courses" 的话，刷新后高亮会错位
const route = useRoute()
</script>

<template>
  <div class="app">
    <header class="app-header">
      <span class="brand">课程学习 · 智能问答与知识检索</span>

      <!--
        router 属性：el-menu 的 index 直接当路由路径用，点击即跳转，不用写 @select
        :default-active 绑定当前路径，保证刷新/前进后退时高亮跟着变
        :ellipsis="false"：禁用"更多"折叠，只有两项没必要折
      -->
      <el-menu
        mode="horizontal"
        :default-active="route.path"
        router
        :ellipsis="false"
        class="nav"
      >
        <el-menu-item index="/courses">课程</el-menu-item>
        <el-menu-item index="/status">环境状态</el-menu-item>
      </el-menu>
    </header>

    <main class="app-main">
      <router-view />
    </main>
  </div>
</template>

<style scoped>
/* flex 列 + min-height：内容不满屏时布局也不塌（M4-4 加页脚会用到） */
.app {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

.app-header {
  height: 60px;
  padding: 0 24px;
  display: flex;
  align-items: center;
  gap: 32px;
  border-bottom: 1px solid var(--el-border-color-light);
  background: #fff;
}

/* nowrap：窗口变窄时标题不折行、不撑高顶栏 */
.brand {
  font-size: 16px;
  font-weight: 600;
  white-space: nowrap;
}

/* el-menu 自带下边框，会和 header 边框叠成两条线，这里去掉 */
.nav {
  border-bottom: none;
  flex: 1;
}

.app-main {
  flex: 1;
  padding: 24px;
}
</style>