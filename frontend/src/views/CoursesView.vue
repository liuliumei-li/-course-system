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
import { useRouter } from 'vue-router'        // ← 新增：编程式跳转
import { ElMessage, ElMessageBox } from 'element-plus'

import { createCourse, deleteCourse, listCourses } from '@/api/course'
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

/**
 * 拉列表。抽成函数是因为"新建成功后"还要再调一次。
 */
async function load() {
  loading.value = true
  try {
    courses.value = await listCourses()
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
    await load()
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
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
    ElMessage.success('创建成功')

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

// 挂载时拉一次
onMounted(load)
</script>

<template>
  <!-- 限制最大宽度并居中，避免超宽屏上表格被拉得太散 -->
  <div class="page">
    <div class="toolbar">
      <h2>我的课程</h2>
      <el-button type="primary" @click="dialogVisible = true">新建课程</el-button>
    </div>

    <el-table :data="courses" v-loading="loading" stripe style="width: 100%">
      <el-table-column prop="id" label="ID" width="70" />
      <el-table-column prop="name" label="课程名" min-width="160" />
      <el-table-column prop="code" label="课程代码" width="140" />
      <el-table-column prop="description" label="简介" min-width="200" show-overflow-tooltip />

      <el-table-column label="创建时间" width="180">
        <template #default="{ row }">
          {{ new Date(row.created_at).toLocaleString() }}
        </template>
      </el-table-column>

      <!-- ← 新增这一列：点击跳到 /courses/{id} 的资料页 -->
      <el-table-column label="操作" width="140" fixed="right">
        <template #default="{ row }">
          <!--
            type="primary" link：显示成蓝色文字按钮，不撑高行高
            row.id 是当前行的课程 id，拼进路由就是资料页地址
          -->
          <el-button type="primary" link @click="router.push(`/courses/${row.id}`)">
            资料
          </el-button>
          <el-button type="danger" link @click="removeCourse(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-empty v-if="!loading && courses.length === 0" description="还没有课程，先新建一个" />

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
  </div>
</template>

<style scoped>
.page {
  max-width: 1100px;
  margin: 0 auto;
  /* 布局外壳去掉了 padding（聊天页要贴边），普通页面在这里补回来 */
  padding: 24px;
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
</style>