<script setup lang="ts">
/**
 * 课程页：列表 + 新建 + 跳转到资料页。
 *
 * 状态分三类，放的位置不同：
 *   courses / loading → 服务端数据和加载态，用 ref（整体替换）
 *   form              → 表单输入，用 reactive（字段逐个变）
 *   dialogVisible     → 纯 UI 开关
 */
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'        // ← 新增：编程式跳转
import { ElMessage, ElMessageBox } from 'element-plus'

import {
  createCourse,
  deleteCourse,
  enrollCourse,
  listAvailable,
  listCourses,
  unenrollCourse,
  updateCourse,
} from '@/api/course'
import { isTeacher } from '@/composables/auth'
import type { Course } from '@/api/types'

const router = useRouter()                     // ← 新增：拿到路由实例

/** 课程列表。初始空数组，模板里就不用判 undefined */
const courses = ref<Course[]>([])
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
    courses.value = await listCourses()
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
      `将删除「${course.name}」，以及该课程下的全部课件、知识块与问答记录。此操作不可恢复。`,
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
    ElMessage.success(published ? '已发布，学生现在可以选这门课' : '已取消发布')
    await load()
  } catch (e) {
    ElMessage.error((e as Error).message)
    await load()
  }
}

// 挂载时拉一次
onMounted(load)
const query = ref('')
const groups = computed(() => {
  const keyword = query.value.trim().toLowerCase()
  const lists = [{ label: isTeacher.value ? '我创建的' : '已选课程', items: courses.value, joined: true }]
  if (!isTeacher.value && available.value.length) {
    lists.push({ label: '可选课程', items: available.value, joined: false })
  }
  return lists.map(group => ({
    ...group,
    items: group.items.filter(c => [c.name, c.code, c.description].some(v => v?.toLowerCase().includes(keyword))),
  }))
})
</script>

<template>
  <!-- 限制最大宽度并居中，避免超宽屏上表格被拉得太散 -->
  <div class="page">
    <div class="toolbar">
      <h2>课程中心</h2>
      <el-input v-model="query" class="filter" clearable placeholder="搜索课程名称、代码或简介" aria-label="搜索课程" />
      <el-button v-if="isTeacher" type="primary" @click="dialogVisible = true">新建课程</el-button>
    </div>
    <div v-loading="loading" class="library">
      <section v-for="group in groups" :key="group.label">
        <h3>{{ group.label }} <span>{{ group.items.length }}</span></h3>
        <article v-for="c in group.items" :key="c.id">
          <div class="details">
            <router-link v-if="group.joined" :to="`/courses/${c.id}`">{{ c.name }}</router-link>
            <strong v-else>{{ c.name }}</strong>
            <p v-if="c.description">{{ c.description }}</p>
            <small>{{ c.code }} <template v-if="group.joined"> · ID {{ c.id }} · 创建于 {{ new Date(c.created_at).toLocaleString() }}</template></small>
          </div>
          <div class="controls">
            <template v-if="isTeacher">
              <el-switch :model-value="c.is_published" :aria-label="'发布' + c.name" active-text="发布"
                @change="(v: string | number | boolean) => togglePublish(c, Boolean(v))" />
              <el-button link @click="router.push(`/courses/${c.id}/analytics`)">学情</el-button>
              <el-button link @click="openEdit(c)">编辑</el-button>
            </template>
            <el-button v-else-if="group.joined" link @click="unenroll(c)">退课</el-button>
            <el-button v-if="group.joined" type="primary" plain @click="router.push(`/courses/${c.id}`)">进入课程</el-button>
            <el-button v-else type="primary" @click="enroll(c)">加入课程</el-button>
          </div>
        </article>
        <p v-if="!loading && !group.items.length" class="notice">
          {{ query.trim() ? '没有匹配的课程，请换个关键词。' : isTeacher ? '点击「新建课程」创建第一门课。' : available.length ? '从下方选择一门课程加入。' : '还没有课程，等待老师发布后再来看看。' }}
        </p>
      </section>
    </div>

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
.page { margin: auto; }
.toolbar, .controls, article, .edit-footer { display: flex; align-items: center; gap: 16px; }
.toolbar, .controls { flex-wrap: wrap; }
.controls .el-button { margin: 0; }
.edit-footer { justify-content: space-between; }
h2 { margin: 0 auto 0 0; }
.filter { max-width: 325px; --el-input-height: 40px; }
.library { min-height: 120px; }
section { margin-top: 36px; }
h3 { font-size: 16px; margin: 0 0 12px; }
h3 span { margin-left: 6px; font-size: 14px; color: var(--app-primary); }
article, .notice { background: var(--app-surface); padding: 23px 26px; }
article:first-of-type { border-radius: 14px 14px 0 0; }
article:last-of-type { border-end-start-radius: 14px; border-end-end-radius: 14px; }
article + article { border-top: 1px solid var(--app-border); }
.details { flex: 1; overflow-wrap: anywhere; }
a, strong { color: var(--app-text); font-size: 19px; font-weight: 620; text-decoration: none; }
a:hover { color: var(--app-primary); text-decoration: underline; text-underline-offset: 4px; }
p { font-size: 14px; margin: 5px 0; color: var(--app-text-2); }
small { display: block; color: var(--app-text-3); margin-top: 8px; font-size: 13px; }
@media(max-width: 760px) {
  .filter { order: 3; max-width: none; }
  article { flex-direction: column; align-items: stretch; padding: 18px; }
  .controls { justify-content: flex-end; gap: 12px; }
}
</style>
