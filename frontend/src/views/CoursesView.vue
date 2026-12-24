<script setup lang="ts">
/**
 * 课程页：列表 + 新建 + 跳转到资料页。
 *
 * 状态分三类，放的位置不同：
 *   courses / loading → 服务端数据和加载态，用 ref（整体替换）
 *   form              → 表单输入，用 reactive（字段逐个变）
 *   dialogVisible     → 纯 UI 开关
 */
import { onMounted, reactive, ref } from 'vue'
import StudyArt from '@/components/StudyArt.vue'
import {countFor} from '@/composables/notices'
import { useRouter } from 'vue-router'        // ← 新增：编程式跳转
import { ElMessage, ElMessageBox } from 'element-plus'

import {
  createCourse,
  deleteCourse,
  enrollCourse,
  listAvailable,
  unenrollCourse,
  updateCourse,
} from '@/api/course'
import { isTeacher } from '@/composables/auth'
import type { Course } from '@/api/types'

const router = useRouter()                     // ← 新增：拿到路由实例

/** 课程列表。初始空数组，模板里就不用判 undefined */
import { courses, refreshCourses } from '@/composables/workspace'
/** 表格 loading，交给 v-loading 指令 */
const loading = ref(false)
/** 新建弹窗开关 */
const dialogVisible = ref(false)
/** 提交中：按钮转圈 + 自动禁用，防重复提交 */
const submitting = ref(false)

/** 表单。reactive 让 form.name 这种写法不用 .value */
const form = reactive({ name: '', code: '', description: '' })

/** 学生专属：已发布但还没选的课程 */
const available = ref<Course[]>([])

// ---- 编辑课程（教师）----
const editVisible = ref(false)
const editing = ref<Course | null>(null)
const editForm = reactive({ name: '', description: '' })

function openEdit(course: Course) {
  editing.value = course
  editForm.name = course.name
  editForm.description = course.description
  editVisible.value = true
}

async function submitEdit() {
  if (!editing.value) return
  if (!editForm.name.trim()) {
    ElMessage.warning('课程名不能为空')
    return
  }
  submitting.value = true
  try {
    await updateCourse(editing.value.id, {
      name: editForm.name.trim(),
      description: editForm.description.trim(),
    })
    ElMessage.success('已保存')
    editVisible.value = false
    await load()
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    submitting.value = false
  }
}

/** 学生退课 */
async function unenroll(course: Course) {
  try {
    await ElMessageBox.confirm(
      `退出「${course.name}」后，将无法再查看它的课件与提问（历史记录会保留，但暂时不可见）。确定退出吗？`,
      '退出课程',
      { type: 'warning', confirmButtonText: '退出', cancelButtonText: '取消' },
    )
  } catch {
    return
  }

  try {
    await unenrollCourse(course.id)
    ElMessage.success('已退出课程')
    await load()
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
}

/**
 * 拉列表。抽成函数是因为"新建成功后"还要再调一次。
 */
async function load() {
  loading.value = true
  try {
    await refreshCourses()
    // 学生额外拉"可选课程"；老师没有这个接口的权限（403），所以不请求
    if (!isTeacher.value) {
      available.value = await listAvailable()
    }
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    // finally 保证异常时也关掉 loading，否则表格永远转圈
    loading.value = false
  }
}

/**
 * 删除课程。
 *
 * 这是全系统破坏性最大的操作：会连带删掉课件、知识块、向量和全部会话记录。
 * 所以确认文案里把"会删掉什么"说清楚，而不是只说"确定删除吗"。
 */
async function removeCourse(course: Course) {
  try {
    await ElMessageBox.confirm(
      `将删除「${course.name}」，以及全部选课关系、课件、知识块、问答记录、练习答卷、成绩、错题、学习分析和模拟档案。删除后无法恢复。若只想暂停访问，请取消发布。`,
      '删除课程',
      { type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消' },
    )
  } catch {
    return // 取消
  }

  try {
    await deleteCourse(course.id)
    ElMessage.success('课程已删除')
    editVisible.value = false
    await load()
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
}

/** 从编辑弹窗里删除当前课程：先关弹窗再走同一套确认流程 */
async function removeFromEdit() {
  if (!editing.value) return
  await removeCourse(editing.value)
}

/**
 * 提交新建。
 * 前端非空校验是为了少发一次无效请求，也能立刻指出"哪个字段没填"。
 */
async function submit() {
  if (!form.name.trim() || !form.code.trim()) {
    ElMessage.warning('课程名和课程代码都要填')
    return
  }

  submitting.value = true
  try {
    await createCourse({ ...form })
    // 新建默认是"未发布"：先让老师把课件传完，再打开发布开关
    ElMessage.success('创建成功（未发布）——传完课件后打开「发布」开关，学生才能看到')

    dialogVisible.value = false
    form.name = ''
    form.code = ''
    form.description = ''

    // 重新拉列表（而不是 push 返回值），能拿到后端的 created_at 和真实排序
    await load()
  } catch (e) {
    // 409 会走到这里，message 是"课程代码 SE2026 已存在"
    ElMessage.error((e as Error).message)
  } finally {
    submitting.value = false
  }
}

/** 学生选课：加入后立刻刷新两个列表（已选 / 可选） */
async function enroll(course: Course) {
  try {
    await enrollCourse(course.id)
    ElMessage.success(`已加入「${course.name}」`)
    await load()
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
}

/**
 * 切换发布状态。
 *
 * 交互细节：先改后端再刷新列表，而不是本地直接翻转——
 * 万一请求失败，开关会自己弹回原位，不会出现"界面说发布了、后端还是草稿"。
 */
async function togglePublish(course: Course, published: boolean) {
  try {
    await updateCourse(course.id, { is_published: published })
    ElMessage.success(published ? '已发布，学生现在可以选这门课' : '已取消发布，学生暂时无法访问，历史记录已保留')
    await load()
  } catch (e) {
    ElMessage.error((e as Error).message)
    await load()
  }
}

// 挂载时拉一次
onMounted(load)
</script>

<template>
  <!-- 限制最大宽度并居中，避免超宽屏上表格被拉得太散 -->
  <div class="page">
    <div class="toolbar">
      <h2>{{ isTeacher ? '我的课程' : '我选的课程' }}</h2>
      <!-- 只有老师能建课；学生看到的是"选课"入口 -->
      <el-button v-if="isTeacher" type="primary" @click="dialogVisible = true">
        新建课程
      </el-button>
    </div>

    <div class="course-grid" v-loading="loading">
      <article v-for="row in courses" :key="row.id" class="course-card">
        <router-link :to="'/courses/' + row.id" class="cover">
          <StudyArt/>
          <div><small>{{row.code}}</small><h3>{{row.name}} <el-badge v-if="countFor(row.id)" is-dot aria-label="有未读作业消息"/></h3></div>
        </router-link>
        <div class="body">
          <p v-if="row.description">{{row.description}}</p>
          <small>创建于 {{new Date(row.created_at).toLocaleDateString()}}</small>
          <div class="ops">
            <router-link :to="'/courses/' + row.id" class="course-link">进入课程 →</router-link>
            <template v-if="isTeacher">
              <el-switch :model-value="row.is_published" aria-label="发布课程" active-text="发布" size="small"
                @change="(v: string | number | boolean) => togglePublish(row, Boolean(v))"/>
              <el-button type="primary" link @click="router.push('/courses/' + row.id + '/analytics')">学情</el-button>
              <el-button type="primary" link @click="openEdit(row)">编辑</el-button>
            </template>
            <el-button v-else type="danger" link @click="unenroll(row)">退课</el-button>
          </div>
        </div>
      </article>
    </div>

    <!-- 空状态：教师提示建课，学生提示选课（可选课程就在下面，不用滚屏） -->
    <el-empty
      v-if="!loading && courses.length === 0"
      :description="
        isTeacher
          ? '还没有课程，点右上角新建一门'
          : available.length
            ? '还没有选课，从下面挑一门加入'
            : '暂时没有可选的课程，等老师发布后再来看看'
      "
    />

    <!-- 学生专属：可选课程。没有这块，学生会陷入"看不到课→没法选课→永远看不到课"的死循环 -->
    <section v-if="!isTeacher && available.length" class="available">
      <h3>可选的课程（{{ available.length }}）</h3>
      <div class="available-grid">
        <article v-for="c in available" :key="c.id" class="available-card">
          <div class="card-head">
            <strong>{{ c.name }}</strong>
            <span class="code">{{ c.code }}</span>
          </div>
          <p class="desc">{{ c.description || '暂无简介' }}</p>
          <el-button size="small" type="primary" @click="enroll(c)">加入课程</el-button>
        </article>
      </div>
    </section>

    <el-dialog v-model="dialogVisible" title="新建课程" width="420px">
      <el-form label-width="80px">
        <el-form-item label="课程名">
          <el-input v-model="form.name" placeholder="例如：软件工程" />
        </el-form-item>
        <el-form-item label="课程代码">
          <el-input v-model="form.code" placeholder="例如：SE2026，需唯一" />
        </el-form-item>
        <el-form-item label="简介">
          <el-input v-model="form.description" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>

      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submit">确定</el-button>
      </template>
    </el-dialog>

    <!-- 编辑课程：只改名字和简介，课程代码不允许改 -->
    <el-dialog v-model="editVisible" title="编辑课程" width="420px">
      <el-form label-width="80px">
        <el-form-item label="课程名">
          <el-input v-model="editForm.name" placeholder="例如：软件工程" />
        </el-form-item>
        <el-form-item label="课程代码">
          <!-- 代码是课程的唯一标识，改它等于换课；真需要换就删了重建 -->
          <el-input :model-value="editing?.code" disabled />
        </el-form-item>
        <el-form-item label="简介">
          <el-input v-model="editForm.description" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>

      <template #footer>
        <div class="edit-footer">
          <!-- 删除放这里而不是表格行内：和"编辑"放在一起，误触概率低得多 -->
          <el-button type="danger" text @click="removeFromEdit">删除课程</el-button>
          <div>
            <el-button @click="editVisible = false">取消</el-button>
            <el-button type="primary" :loading="submitting" @click="submitEdit">
              保存
            </el-button>
          </div>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.page {
  max-width: 1100px;
  margin: 0 auto;
  /* 布局外壳去掉了 padding（聊天页要贴边），普通页面在这里补回来 */
  padding: 24px;
}

/* 编辑弹窗底部：删除在左，取消/保存在右 */
.edit-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

/* 清掉 h2 默认外边距，否则它和右侧按钮不在同一水平线 */
.toolbar h2 {
  margin: 0;
  font-size: 18px;
}

/* 课程名当入口：主色 + 悬停下划线。
   字号比正文略大，让人一眼看出"这是本行的主体，不是普通字段" */
.course-link {
  color: var(--app-primary);
  font-size: 14px;
  font-weight: 500;
  text-decoration: none;
}

.course-link:hover {
  text-decoration: underline;
}

/* ---- 学生：可选课程 ---- */
.available {
  margin-top: 28px;
}

.available h3 {
  margin: 0 0 12px;
  font-size: 15px;
  color: var(--app-text-2);
}

.available-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 12px;
}

.available-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 14px;
  border: 1px solid var(--app-border);
  border-radius: var(--app-r);
  background: var(--app-surface);
  box-shadow: var(--app-shadow);
}

.card-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.code {
  font-size: 11px;
  color: var(--app-text-3);
}

.desc {
  flex: 1;
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--app-text-2);
}
.course-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(310px,100%),1fr));gap:20px}
.course-card{border:1px solid var(--app-border);background:var(--app-surface);border-radius:18px;overflow:hidden;box-shadow:var(--app-shadow-sm)}
.course-card:hover{box-shadow:var(--app-shadow)}
.cover{display:flex;position:relative;align-items:center;padding:22px;color:white;background:var(--ai-gradient);min-height:140px;text-decoration:none}
.course-card:nth-child(3n+2) .cover{background:linear-gradient(130deg,#126680,#3290a4)}
.course-card:nth-child(3n+3) .cover{background:linear-gradient(130deg,#6b3cbb,#ac65da)}
.cover svg{position:absolute;right:-6%;width:60%}
.cover div{width:57%;overflow-wrap:anywhere}
.cover h3{margin:6px 0;font-size:22px}
.body{padding:16px 20px;color:var(--app-text-2);font-size:14px;overflow-wrap:anywhere}
.ops{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-top:12px;border-top:1px solid var(--app-border);padding-top:12px}
.ops a{margin-right:auto}
</style>
