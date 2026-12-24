<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { House, Collection, Search, FolderOpened, ChatDotRound, EditPen, Notebook, DataAnalysis,
  Moon, Sunny, SwitchButton, Expand, Reading, Histogram } from '@element-plus/icons-vue'
import { currentUser, displayName, isLoggedIn, isTeacher, loadMe, logout } from '@/composables/auth'
import { isDark, toggleTheme } from '@/composables/theme'
import { courses, chooseCourse, refreshCourses } from '@/composables/workspace'
import NotificationBell from '@/components/NotificationBell.vue'
import {countFor,unread} from '@/composables/notices'

const route = useRoute()
const router = useRouter()
const ready = ref(false)
const menu = ref(false)
const visible = computed(() => isLoggedIn.value && route.name !== 'login')
const course = computed(() => courses.value.find(c => c.id === Number(route.params.id)))
const root = computed(() => '/courses/' + route.params.id)
const items = computed(() => [
  { title: isTeacher.value ? '教学工作台' : '学习首页', icon: House, path: '/' },
  { title: isTeacher.value ? '课程管理' : '我的课程', icon: Collection, path: '/courses' },
  ...(course.value ? [
    { title: '课件知识库', icon: FolderOpened, path: root.value },
    { title: '知识检索', icon: Search, path: root.value + '/search' },
    { title: isTeacher.value ? 'AI 教学助手' : '智能问答', icon: ChatDotRound, path: root.value + '/chat' },
    { title: isTeacher.value ? '作业管理' : '我的作业', icon: Notebook, path: root.value + '/assignments' },
    ...(isTeacher.value ? [
      { title: '学情监控', icon: Histogram, path: root.value + '/analytics' },
    ] : [
      { title: '智能练习', icon: EditPen, path: root.value + '/practice' },
      { title: '我的错题', icon: Notebook, path: root.value + '/learning' },
      { title: '学习分析', icon: DataAnalysis, path: root.value + '/learning?tab=analysis' },
    ]),
  ] : []),
])
const active = computed(() => route.path + (route.name === 'learning' && ['analysis','report'].includes(String(route.query.tab)) ? '?tab=analysis' : ''))
const heading = computed(() => {
  if (route.name === 'learning' && route.query.tab === 'report') return '学习诊断'
  if (route.name === 'learning' && route.query.tab === 'training') return '专项训练'
  return items.value.find(i => i.path === active.value)?.title
})
watch(() => route.fullPath, () => {
  menu.value = false
  if (visible.value && route.params.id) chooseCourse(Number(route.params.id))
})
async function sync() {
  if (!visible.value) { courses.value = []; return }
  if (route.params.id) chooseCourse(Number(route.params.id))
  try { await refreshCourses() } catch(e) { ElMessage.error((e as Error).message) }
}
onMounted(async () => {
  await router.isReady()
  try { if (!currentUser()) await loadMe() } catch { /* 401 由请求拦截器处理 */ }
  await sync()
  ready.value = true
})
watch(visible, () => { if (ready.value) sync() })
function change(id: number) {
  chooseCourse(id)
  if (route.params.id) router.push({name: route.name!, params:{id}, query: route.name === 'learning' ? {tab: route.query.tab} : {}})
}
async function leave() {
  try { await ElMessageBox.confirm('退出后需要重新登录。','退出登录',{confirmButtonText:'退出',cancelButtonText:'取消'}) }
  catch { return }
  logout()
  router.replace('/login')
}
</script>

<template>
  <div v-if="ready" :class="{ workspace: visible, compact: route.name==='chat' }" @keydown.esc="menu=false">
    <template v-if="visible">
      <button v-if="menu" class="veil" aria-label="关闭菜单" @click="menu=false"/>
      <aside class="rail" :class="{ open:menu }">
        <router-link class="brand" to="/" @click="menu=false">
          <span class="symbol"><el-icon><Reading/></el-icon></span>知学 <em>AI</em>
        </router-link>
        <nav aria-label="主导航">
          <template v-for="(item,i) in items" :key="item.path">
            <small v-if="i===0">工作空间</small>
            <div v-if="i===2" class="course-heading">{{ course?.name }}</div>
            <router-link :to="item.path" :class="{ current: active===item.path }" @click="menu=false">
              <el-icon><component :is="item.icon"/></el-icon>{{ item.title }}
              <span class="dot" v-if="item.path==='/courses'&&unread.length || item.path.endsWith('/assignments')&&course&&countFor(course.id)" aria-label="有未读作业消息"/>
            </router-link>
          </template>
        </nav>
        <button class="logout" @click="leave"><el-icon><SwitchButton/></el-icon>退出登录</button>
      </aside>
      <header class="top">
        <button class="icon menu" aria-label="展开导航" :aria-expanded="menu" @click="menu=true"><el-icon><Expand/></el-icon></button>
        <el-select v-if="course" :model-value="course.id" aria-label="切换课程" @change="change">
          <el-option v-for="c in courses" :key="c.id" :label="c.name" :value="c.id"/>
        </el-select>
        <b :class="{ scoped: course }">{{ heading }}</b>
        <NotificationBell/>
        <button class="icon theme" :aria-label="isDark?'浅色模式':'深色模式'" @click="toggleTheme">
          <el-icon><Sunny v-if="isDark"/><Moon v-else/></el-icon>
        </button>
        <span class="avatar">{{ displayName.slice(0,1) }}</span>
        <span class="user">{{ displayName }}<small>{{ isTeacher?'教师':'学生' }}</small></span>
      </header>
    </template>
    <router-view :key="route.name==='assignments'?route.fullPath:route.path"/>
  </div>
</template>

<style scoped>
.workspace { --rail:218px; min-height:100vh; padding-left:var(--rail) }
.rail { position:fixed; inset:0 auto 0 0; width:var(--rail); padding:0 16px 18px; background:var(--app-surface); border-right:1px solid var(--app-border); display:flex; flex-direction:column; overflow:auto; z-index:1000 }
a,button { color:inherit; font:inherit; text-decoration:none; display:flex; align-items:center; border:0; background:none; cursor:pointer }
.brand { min-height:86px; padding-left:12px; font-weight:800; font-size:23px; letter-spacing:1px }
.brand em { font-style:normal; color:var(--app-primary); margin-left:5px }
.symbol,.avatar { display:grid; place-items:center; background:var(--ai-gradient); color:white; border-radius:12px; width:38px; height:38px; margin-right:11px; box-shadow:0 5px 12px #4054e329 }
nav small { display:block; padding:22px 16px 9px; color:var(--app-text-3); font-size:12px; letter-spacing:1px }
nav small:first-child { padding-top:6px }
.course-heading { margin:18px 8px 10px; padding:20px 6px 2px; border-top:1px solid var(--app-border); font-weight:700; font-size:15px; overflow-wrap:anywhere }
.course-heading ~ a { margin-left:12px; font-size:14px; padding-inline:12px }
.top b.scoped::before {content:'/'; margin-right:14px; color:var(--app-text-3); font-weight:400}
nav a,.logout { height:46px; gap:13px; padding:0 16px; font-size:15px; color:var(--app-text-2); border-radius:11px; margin-bottom:4px }
nav a:hover,.logout:hover,.icon:hover { background:var(--app-surface-2) }
nav .current { color:var(--app-primary); background:var(--app-primary-weak); font-weight:650 }
nav .current::after { content:''; width:5px; height:5px; margin-left:auto; background:currentColor; border-radius:50% }
.logout { margin-top:auto; flex-shrink:0 }
.top { display:flex; align-items:center; padding:0 3%; gap:14px; height:var(--app-header-h); background:var(--app-surface); border-bottom:1px solid var(--app-border); position:sticky; top:0; z-index:100 }
.top b { font-size:17px; white-space:nowrap }
.top .el-select { width:175px; min-width:0 }
.top :deep(.bell){margin-left:auto}
.dot{width:8px;height:8px;background:var(--el-color-danger);border-radius:50%;margin-left:auto;flex:none}
nav .current:has(.dot)::after{display:none}
.icon { justify-content:center; height:44px; width:44px; border-radius:12px; flex-shrink:0 }
.el-icon { font-size:20px }
.symbol .el-icon { font-size:25px }
.avatar { border-radius:50%; margin:0; width:35px; height:35px; flex-shrink:0; font-size:15px }
.user { font-size:14px; max-width:130px; overflow:hidden; white-space:nowrap; text-overflow:ellipsis }
.user small { color:var(--app-text-2); display:block; font-size:12px }
.menu,.veil { display:none }
@media(max-width:1120px){.workspace { --rail:186px } .rail{padding-inline:10px} }
@media(max-width:960px){.workspace{padding-left:0}.rail{display:none;width:218px}.rail.open,.menu,.veil{display:flex}.veil{position:fixed;inset:0;z-index:999;background:#10183370;width:100%}.top{gap:6px;padding:0 12px}}
@media(max-width:600px){.top b.scoped,.user{display:none}.top .el-select{width:150px}}
</style>
