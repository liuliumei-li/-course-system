<script setup lang="ts">
/**
 * 资料页：某门课程下的文档列表 + 上传 + 索引进度。
 *
 * 这个页面有一个容易忽略的坑：轮询定时器必须在组件卸载时清掉，
 * 否则用户来回切页面会累积出多个 setInterval，请求越飘越多。
 */
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { UploadRequestOptions } from 'element-plus'

import { getCourse, listDocuments } from '@/api/course'
import { deleteDocument, reindexDocument, uploadDocument } from '@/api/document'
import type { Course, DocumentItem, DocumentStatus } from '@/api/types'
import VideoPlayer from '@/components/VideoPlayer.vue'
import { formatSeconds } from '@/utils/location'

const route = useRoute()
const router = useRouter()

// 路由参数是字符串，转成数字；页面里一直用这个
const courseId = computed(() => Number(route.params.id))

const course = ref<Course | null>(null)
const docs = ref<DocumentItem[]>([])
const loading = ref(false)
const uploading = ref(false)

// ---- 课件预览 ----
const previewVisible = ref(false)
const previewKind = ref<'pdf' | 'video'>('pdf')
const previewDocId = ref<number | null>(null)
const previewTitle = ref('')

/** 视频的秒数不需要定位，PDF/PPT/DOCX 从头打开即可 */
function openPreview(doc: DocumentItem) {
  previewDocId.value = doc.id
  previewTitle.value = doc.filename
  previewKind.value = doc.media_type === 'video' ? 'video' : 'pdf'
  previewVisible.value = true
}

const previewFileUrl = computed(() =>
  previewDocId.value === null ? '' : `/api/documents/${previewDocId.value}/file`,
)

/** 这些状态表示"后台还在干活"，需要继续轮询 */
const ACTIVE_STATUS: DocumentStatus[] = ['pending', 'parsing', 'indexing']

/** 状态 → 中文 + 标签颜色。集中在一处，改文案只改这里 */
const STATUS_META: Record<DocumentStatus, { text: string; type: 'info' | 'warning' | 'success' | 'danger' }> = {
  pending: { text: '排队中', type: 'info' },
  parsing: { text: '解析中', type: 'warning' },
  indexing: { text: '向量化中', type: 'warning' },
  indexed: { text: '已完成', type: 'success' },
  failed: { text: '失败', type: 'danger' },
}

// 用 number 存定时器 id，组件卸载或停止轮询时清掉
let pollTimer: number | undefined

/** 拉课程信息（用于显示标题） */
async function loadCourse() {
  try {
    course.value = await getCourse(courseId.value)
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
}

/** 拉文档列表 */
async function loadDocs() {
  try {
    docs.value = await listDocuments(courseId.value)
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
}

/** 开始轮询：每 2 秒刷一次，直到没有"进行中"的文档 */
function startPolling() {
  if (pollTimer !== undefined) return // 已经在轮询，别重复开
  pollTimer = window.setInterval(async () => {
    await loadDocs()
    const stillWorking = docs.value.some((d) => ACTIVE_STATUS.includes(d.status))
    if (!stillWorking) stopPolling()
  }, 2000)
}

function stopPolling() {
  if (pollTimer !== undefined) {
    window.clearInterval(pollTimer)
    pollTimer = undefined
  }
}

/**
 * 上传前的校验：类型和大小。
 * 返回 false 会中断上传，el-upload 不会发请求。
 */
const ALLOWED_EXT = ['.pdf', '.pptx', '.docx', '.mp4', '.webm', '.mov']

function beforeUpload(rawFile: File): boolean {
  const name = rawFile.name.toLowerCase()
  if (!ALLOWED_EXT.some((ext) => name.endsWith(ext))) {
    ElMessage.error('只支持 PDF / PPTX / DOCX / MP4 文件')
    return false
  }
  // 视频体积大得多，单独放宽到 500MB
  const limit = name.endsWith('.mp4') || name.endsWith('.webm') || name.endsWith('.mov')
    ? 500 * 1024 * 1024
    : 50 * 1024 * 1024
  if (rawFile.size > limit) {
    ElMessage.error(`文件超过 ${Math.round(limit / 1024 / 1024)}MB，请压缩或分段后再传`)
    return false
  }
  return true
}

/**
 * 自定义上传：不用 el-upload 默认的 action 表单提交，
 * 而是自己调 axios，这样能复用统一的拦截器（错误提示、超时）。
 */
async function handleUpload(options: UploadRequestOptions) {
  uploading.value = true
  try {
    // options.file 是 Element Plus 包装过的 File，运行时就是 File
    const doc = await uploadDocument(courseId.value, options.file as File)
    ElMessage.success(`${doc.filename} 已上传，正在后台索引`)

    // 立刻刷新一次，让用户马上看到"排队中"这条记录
    await loadDocs()
    startPolling()
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    uploading.value = false
  }
}

/** 重建索引：用于补转换产物、改了切块参数、或上次失败重试 */
async function handleReindex(doc: DocumentItem) {
  try {
    await reindexDocument(doc.id)
    ElMessage.success(`已提交重建：${doc.filename}`)
    await loadDocs()
    startPolling()
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
}

/** 删除：二次确认，因为它会同时删掉文件、知识块和向量 */
async function handleDelete(doc: DocumentItem) {
  try {
    await ElMessageBox.confirm(
      `将删除「${doc.filename}」及其 ${doc.chunk_count} 个知识块，且不可恢复。确定吗？`,
      '删除课件',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
  } catch {
    return // 用户点了取消
  }

  try {
    await deleteDocument(doc.id)
    ElMessage.success('已删除')
    await loadDocs()
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
}

onMounted(async () => {
  loading.value = true
  await Promise.all([loadCourse(), loadDocs()])
  loading.value = false
  // 进页面时如果还有未完成的文档，直接开始轮询（比如从别的页面切回来）
  if (docs.value.some((d) => ACTIVE_STATUS.includes(d.status))) startPolling()
})

// 关键：离开页面必须停掉定时器，否则会一直请求
onUnmounted(stopPolling)
</script>

<template>
  <div class="page">
    <div class="toolbar">
      <div class="left">
        <el-button text @click="router.push('/courses')">← 返回课程</el-button>
        <h2>{{ course?.name ?? '加载中…' }}</h2>
        <el-tag v-if="course" size="small" type="info">{{ course.code }}</el-tag>
      </div>

      <!-- ← 新增：跳到对话页。courseId 在模板里已自动解包成数字 -->
      <el-button type="primary" @click="router.push(`/courses/${courseId}/chat`)">
        开始问答
      </el-button>
    </div>

    <!-- drag：支持拖拽；show-file-list=false：文件列表交给下面的表格显示 -->
    <el-upload
      class="uploader"
      drag
      :show-file-list="false"
      :before-upload="beforeUpload"
      :http-request="handleUpload"
      accept=".pdf,.pptx,.docx"
    >
      <div class="uploader-inner" v-loading="uploading">
        <p class="uploader-title">把课件拖到这里，或点击选择文件</p>
        <p class="uploader-tip">
          支持 PDF / PPTX / DOCX / MP4；课件 50MB 以内，视频 500MB 以内
        </p>
      </div>
    </el-upload>

    <el-table :data="docs" v-loading="loading" stripe style="width: 100%; margin-top: 16px">
      <el-table-column prop="filename" label="文件名" min-width="240" show-overflow-tooltip />

      <el-table-column label="状态" width="120">
        <template #default="{ row }">
          <el-tag :type="STATUS_META[row.status as DocumentStatus].type" size="small">
            {{ STATUS_META[row.status as DocumentStatus].text }}
          </el-tag>
        </template>
      </el-table-column>

      <!-- 视频显示时长，其余显示页数 -->
      <el-table-column label="页数 / 时长" width="110">
        <template #default="{ row }">
          <span v-if="row.media_type === 'video'">
            {{ formatSeconds(row.duration_sec ?? 0) }}
          </span>
          <span v-else>{{ row.page_count }}</span>
        </template>
      </el-table-column>

      <el-table-column prop="chunk_count" label="知识块" width="90" />

      <el-table-column label="操作" width="190">
        <template #default="{ row }">
          <el-button link type="primary" @click="openPreview(row)">
            {{ row.media_type === 'video' ? '播放' : '查看' }}
          </el-button>
          <el-button
            link
            type="primary"
            :disabled="row.status === 'parsing' || row.status === 'indexing'"
            @click="handleReindex(row)"
          >
            重建
          </el-button>
          <el-button link type="danger" @click="handleDelete(row)">删除</el-button>
        </template>
      </el-table-column>

      <el-table-column label="上传时间" width="180">
        <template #default="{ row }">
          {{ new Date(row.created_at).toLocaleString() }}
        </template>
      </el-table-column>

      <!-- failed 时把原因显示出来，否则用户只能干瞪眼 -->
      <el-table-column label="错误信息" min-width="200">
        <template #default="{ row }">
          <span v-if="row.error_msg" class="err">{{ row.error_msg }}</span>
          <span v-else class="muted">—</span>
        </template>
      </el-table-column>
    </el-table>

    <el-empty v-if="!loading && docs.length === 0" description="还没有资料，上传一个 PDF 试试" />

    <!-- 课件预览：视频用播放器，其余用浏览器内置 PDF 查看器 -->
    <el-drawer v-model="previewVisible" direction="rtl" size="60%" destroy-on-close>
      <template #header>
        <div class="drawer-header">
          <span>{{ previewTitle }}</span>
          <a :href="previewFileUrl" target="_blank" rel="noopener" class="drawer-link">
            在新标签页打开
          </a>
        </div>
      </template>

      <VideoPlayer v-if="previewKind === 'video'" :src="previewFileUrl" />
      <iframe v-else :src="previewFileUrl" class="pdf-frame" :title="previewTitle" />
    </el-drawer>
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

.left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.left h2 {
  margin: 0;
  font-size: 18px;
}

.uploader :deep(.el-upload) {
  width: 100%;
}

/* :deep() 是 Vue 的样式穿透：el-upload 内部元素不受 scoped 影响，需要它才能改宽高 */
.uploader :deep(.el-upload-dragger) {
  width: 100%;
  padding: 32px;
}

.uploader-title {
  margin: 0 0 8px;
  font-size: 15px;
  color: #303133;
}

.drawer-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  font-size: 14px;
  font-weight: 600;
}

.drawer-link {
  font-size: 12px;
  font-weight: 400;
  color: var(--el-color-primary);
  text-decoration: none;
}

.pdf-frame {
  width: 100%;
  height: 100%;
  border: none;
}

:deep(.el-drawer__body) {
  padding: 0;
  height: 100%;
}

.uploader-tip {
  margin: 0;
  font-size: 12px;
  color: #909399;
}

.err {
  color: var(--el-color-danger);
  font-size: 12px;
}

.muted {
  color: #c0c4cc;
}
</style>