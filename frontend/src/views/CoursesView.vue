<script setup lang="ts">
/**
 * 课程页：列表 + 新建。
 *
 * 状态分三类，放的位置不同：
 *   courses / loading → 服务端数据和加载态，用 ref（整体替换）
 *   form              → 表单输入，用 reactive（字段逐个变）
 *   dialogVisible     → 纯 UI 开关
 * 混用不是随意：对象用 reactive 省掉 .value；数组整体替换用 ref 更直观。
 */
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { createCourse, listCourses } from '@/api/course'
import type { Course } from '@/api/types'

/** 课程列表。初始空数组，模板里就不用判 undefined */
const courses = ref<Course[]>([])
/** 表格 loading，交给 v-loading 指令 */
const loading = ref(false)
/** 新建弹窗开关 */
const dialogVisible = ref(false)
/** 提交中：按钮转圈 + 自动禁用，天然防重复提交 */
const submitting = ref(false)

/** 表单。reactive 让 form.name 这种写法不用 .value */
const form = reactive({ name: '', code: '', description: '' })

/**
 * 拉列表。抽成函数是因为"新建成功后"还要再调一次，
 * 复用比复制粘贴好维护。
 */
async function load() {
  loading.value = true
  try {
    courses.value = await listCourses()
  } catch (e) {
    // 这里的 e 已被 client.ts 拦截器处理过，message 是后端 detail 或网络错误描述
    ElMessage.error((e as Error).message)
  } finally {
    // finally 保证异常时也会关掉 loading，否则表格永远在转圈
    loading.value = false
  }
}

/**
 * 提交新建。
 * 前端非空校验不是为了替代后端，而是少发一次无效请求、
 * 并且能立刻告诉用户"哪个字段没填"，不用等 422 解析错误数组。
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

    // 关弹窗 + 清空表单，避免下次打开残留上次输入
    dialogVisible.value = false
    form.name = ''
    form.code = ''
    form.description = ''

    // 重新拉列表，而不是把返回值 push 进去：
    // 前者能拿到后端生成的 created_at 和真实排序，一次请求换数据一致性，值得
    await load()
  } catch (e) {
    // 409 会走到这里，message 就是"课程代码 SE2026 已存在"
    ElMessage.error((e as Error).message)
  } finally {
    submitting.value = false
  }
}

// 挂载时拉一次。M4 阶段没有全局缓存，每次进页面都取最新数据
onMounted(load)
</script>

<template>
  <!-- 限制最大宽度并居中，避免超宽屏上表格被拉得太散 -->
  <div class="page">
    <div class="toolbar">
      <h2>我的课程</h2>
      <el-button type="primary" @click="dialogVisible = true">新建课程</el-button>
    </div>

    <!-- stripe：斑马纹，行多时不看串行；v-loading 是 ElementPlus 注册的指令 -->
    <el-table :data="courses" v-loading="loading" stripe style="width: 100%">
      <el-table-column prop="id" label="ID" width="70" />
      <el-table-column prop="name" label="课程名" min-width="160" />
      <el-table-column prop="code" label="课程代码" width="140" />
      <!-- show-overflow-tooltip：内容超长显示省略号，悬停出完整提示 -->
      <el-table-column prop="description" label="简介" min-width="200" show-overflow-tooltip />

      <!-- 时间用插槽单独处理：后端给 ISO 字符串，这里转成本地可读格式 -->
      <el-table-column label="创建时间" width="180">
        <template #default="{ row }">
          {{ new Date(row.created_at).toLocaleString() }}
        </template>
      </el-table-column>
    </el-table>

    <!-- 只在"加载完且确实为空"时显示空态，否则会和 loading 叠在一起 -->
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
          <!-- 固定 3 行，弹窗高度稳定不跳动 -->
          <el-input v-model="form.description" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>

      <!-- #footer 是 el-dialog 的具名插槽，按钮才会靠右 -->
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submit">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
/* scoped：样式只作用于本组件，不会污染其它页面 */
.page {
  max-width: 1100px;
  margin: 0 auto;
}

.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

/* 清掉 h2 默认外边距，否则它和右侧按钮不在同一水平线上 */
.toolbar h2 {
  margin: 0;
  font-size: 18px;
}
</style>