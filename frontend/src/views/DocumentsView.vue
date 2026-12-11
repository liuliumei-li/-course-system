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
import { deleteDocument, uploadDocument } from '@/api/document'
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

/** 卡片左上角的类型徽标：不引图标库，直接用短文字 + 配色区分 */
const TYPE_LABEL: Record<string, string> = {
  pdf: 'PDF',
  pptx: 'PPT',
  docx: 'DOC',
  video: 'MP4',
}

function typeLabel(doc: DocumentItem): string {
  return TYPE_LABEL[doc.media_type ?? 'pdf'] ?? 'FILE'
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
      accept=".pdf,.pptx,.docx,.mp4,.webm,.mov"
    >
      <div class="uploader-inner" v-loading="uploading">
        <p class="uploader-title">把课件拖到这里，或点击选择文件</p>
        <p class="uploader-tip">
          支持 PDF / PPTX / DOCX / MP4；课件 50MB 以内，视频 500MB 以内
        </p>
      </div>
    </el-upload>

    <!-- 课件库：卡片而不是表格。
         表格在"列多 + 内容长"时会被横向挤压（错误信息那列就被挤出去了），
         卡片可以自然换行，也更容易放类型图标和操作。 -->
    <div v-loading="loading" class="doc-grid">
      <article v-for="doc in docs" :key="doc.id" class="doc-card">
        <header class="card-head">
          <span class="type-badge" :class="`type-${doc.media_type ?? 'pdf'}`">
            {{ typeLabel(doc) }}
          </span>
          <el-tag :type="STATUS_META[doc.status as DocumentStatus].type" size="small">
            {{ STATUS_META[doc.status as DocumentStatus].text }}
          </el-tag>
        </header>

        <h3 class="doc-title" :title="doc.filename">{{ doc.filename }}</h3>

        <p class="doc-meta">
          <span v-if="doc.media_type === 'video'">
            时长 {{ formatSeconds(doc.duration_sec ?? 0) }}
          </span>
          <span v-else>{{ doc.page_count }} 页</span>
          <span class="dot">·</span>
          <span>{{ doc.chunk_count }} 个知识块</span>
        </p>

        <p class="doc-time">{{ new Date(doc.created_at).toLocaleString() }}</p>

        <!-- failed 时把原因显示出来，否则用户只能干瞪眼 -->
        <p v-if="doc.error_msg" class="doc-error">{{ doc.error_msg }}</p>

        <footer class="card-actions">
          <el-button link type="primary" @click="openPreview(doc)">
            {{ doc.media_type === 'video' ? '播放' : '查看' }}
          </el-button>
          <el-button link type="danger" @click="handleDelete(doc)">删除</el-button>
        </footer>
      </article>
    </div>

    <el-empty
      v-if="!loading && docs.length === 0"
      description="还没有资料，把 PDF / PPTX / DOCX / MP4 拖到上面试试"
    />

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

/* ---- 课件卡片 ---- */

.doc-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(268px, 1fr));
  gap: 14px;
  margin-top: 16px;
  min-height: 80px;
}

.doc-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 14px 16px 8px;
  border: 1px solid var(--app-border);
  border-radius: var(--app-r);
  background: var(--app-surface);
  box-shadow: var(--app-shadow);
  transition:
    transform 0.15s ease,
    box-shadow 0.15s ease;
}

.doc-card:hover {
  transform: translateY(-2px);
  box-shadow: var(--app-shadow-lg);
}

.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

/* 类型徽标：用文字而不是图标，省掉一套图标资源，也便于一眼分辨 */
.type-badge {
  padding: 2px 7px;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.4px;
  color: #fff;
}

.type-pdf {
  background: #e5484d;
}

.type-pptx {
  background: #d97706;
}

.type-docx {
  background: #2563eb;
}

.type-video {
  background: #7c3aed;
}

.doc-title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.4;
  /* 文件名可能很长：最多两行，超出省略 */
  display: -webkit-box;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-all;
}

.doc-meta {
  margin: 0;
  font-size: 12px;
  color: var(--app-text-2);
}

.dot {
  margin: 0 6px;
  color: var(--app-text-3);
}

.doc-time {
  margin: 0;
  font-size: 11px;
  color: var(--app-text-3);
}

.doc-error {
  margin: 0;
  padding: 6px 8px;
  border-radius: 4px;
  font-size: 11px;
  line-height: 1.5;
  color: var(--el-color-danger);
  background: var(--el-color-danger-light-9);
  word-break: break-all;
}

.card-actions {
  display: flex;
  gap: 4px;
  margin-top: auto;
  padding-top: 6px;
  border-top: 1px solid var(--app-border);
}
</style>