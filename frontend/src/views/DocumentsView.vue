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
import { searchDocuments } from '@/api/search'
import type { Course, DocumentItem, DocumentStatus, SearchHit } from '@/api/types'
import VideoPlayer from '@/components/VideoPlayer.vue'
import { formatLocation, formatSeconds } from '@/utils/location'
import { isTeacher, withToken } from '@/composables/auth'

const route = useRoute()
const router = useRouter()

// 路由参数是字符串，转成数字；页面里一直用这个
const courseId = computed(() => Number(route.params.id))

const course = ref<Course | null>(null)
const docs = ref<DocumentItem[]>([])
const loading = ref(false)
const uploading = ref(false)

// ---- 上传进度 ----
const uploadName = ref('')
const uploadPercent = ref(0)
const uploadLoaded = ref(0)
const uploadTotal = ref(0)

// ---- 索引用时 ----
/** 每秒滴答一次，驱动"已等待 N 秒"的显示；不刷新数据，只触发重渲染 */
const now = ref(Date.now())
/** 记录每个文档第一次被看到处于"进行中"的时刻（本地时间戳） */
const activeSince = new Map<number, number>()
let tickTimer: number | undefined

function startTicker() {
  if (tickTimer !== undefined) return
  tickTimer = window.setInterval(() => {
    now.value = Date.now()
  }, 1000)
}

function stopTicker() {
  if (tickTimer !== undefined) {
    window.clearInterval(tickTimer)
    tickTimer = undefined
  }
}

/** 该文档已经"进行中"多少秒；不在进行中返回 0 */
function elapsedOf(doc: DocumentItem): number {
  const since = activeSince.get(doc.id)
  if (since === undefined) return 0
  return Math.max(0, Math.floor((now.value - since) / 1000))
}

/** 进度卡片的补充说明：让用户知道"慢是正常的" */
function progressHint(doc: DocumentItem): string {
  if (doc.media_type === 'video' && (doc.status === 'parsing' || doc.status === 'indexing')) {
    return '视频需要先转写音频，约需 1 分钟'
  }
  return ''
}

// ---- 知识检索 ----
const searchQuery = ref('')
const searching = ref(false)
/** null 表示"还没搜过"，区别于"搜过但没命中" */
const searchHits = ref<SearchHit[] | null>(null)
const searchElapsed = ref(0)
/** 检索范围：null = 全课程；数字 = 只搜这一份课件 */
const searchScope = ref<number | null>(null)
/** 记录本次结果实际用的范围，避免用户改了下拉框但结果还是旧的却显示错标签 */
const resultScope = ref<number | null>(null)

/** 已索引完成的课件才可作为检索范围 */
const indexedDocs = computed(() => docs.value.filter((d) => d.status === 'indexed'))

/** 当前范围的名字，用于结果区提示 */
const scopeName = computed(() => {
  if (resultScope.value === null) return ''
  return indexedDocs.value.find((d) => d.id === resultScope.value)?.filename ?? '该课件'
})

/**
 * 检索结果里的片段原文带《文档名》位置 的前缀，
 * 显示时去掉，因为卡片上已经单独显示来源了，重复一遍很吵。
 */
function snippet(text: string): string {
  const [first, ...rest] = text.split('\n')
  if (rest.length && first.startsWith('《')) return rest.join('\n').trim()
  return text.trim()
}

async function doSearch() {
  const q = searchQuery.value.trim()
  if (!q) {
    ElMessage.warning('请输入要检索的内容')
    return
  }
  searching.value = true
  const started = performance.now()
  const scope = searchScope.value
  try {
    const result = await searchDocuments(q, courseId.value, 8, scope)
    searchHits.value = result.hits
    resultScope.value = scope
    searchElapsed.value = Math.round(performance.now() - started)
    if (!result.hits.length) {
      ElMessage.info(
        scope === null ? '没有匹配的片段，换个说法试试' : '这份课件里没有匹配的片段',
      )
    }
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    searching.value = false
  }
}

function clearSearch() {
  searchQuery.value = ''
  searchHits.value = null
  resultScope.value = null
}

// ---- 课件预览 ----
const previewVisible = ref(false)
const previewKind = ref<'pdf' | 'video'>('pdf')
const previewDocId = ref<number | null>(null)
const previewTitle = ref('')
/** PDF 要打开的页（1-based） */
const previewPage = ref(1)
/** 视频起始秒数 */
const previewStart = ref(0)

/** 从课件卡片打开：不定位，PDF 从头，视频从头 */
function openPreview(doc: DocumentItem) {
  previewDocId.value = doc.id
  previewTitle.value = doc.filename
  previewKind.value = doc.media_type === 'video' ? 'video' : 'pdf'
  previewPage.value = 1
  previewStart.value = 0
  previewVisible.value = true
}

/**
 * 从检索结果打开：定位到该片段的位置。
 * 命中项的 chunk_id 形如 "6:23"，前半段就是文档 id。
 */
function openHit(hit: SearchHit) {
  const docId = Number(String(hit.chunk_id).split(':', 1)[0])
  if (!docId || Number.isNaN(docId)) {
    ElMessage.warning('这条片段缺少文档信息，无法打开')
    return
  }
  previewDocId.value = docId
  previewKind.value = hit.location_type === 'time' ? 'video' : 'pdf'
  previewPage.value = hit.location_value || 1
  previewStart.value = hit.location_value || 0
  previewTitle.value = `《${hit.doc_name}》${formatLocation({
    location_type: hit.location_type as 'page' | 'time',
    location_value: hit.location_value,
    page_no: hit.page_no,
  })}`
  previewVisible.value = true
}

/**
 * PDF 预览地址：带 #page 锚点，浏览器查看器会跳页。
 *
 * 必须用 withToken 拼 query：iframe / video 由浏览器自己发请求，
 * 带不了 Authorization 头，只能把 token 放 URL 里。
 */
const previewFileUrl = computed(() => {
  if (previewDocId.value === null) return ''
  const base = withToken(`/api/documents/${previewDocId.value}/file`)
  return previewKind.value === 'video' ? base : `${base}#page=${previewPage.value}&zoom=page-width`
})

/** 这些状态表示"后台还在干活"，需要继续轮询 */
const ACTIVE_STATUS: DocumentStatus[] = ['pending', 'parsing', 'indexing']

/**
 * 是否至少有一份课件索引完成。
 *
 * 没有已索引的课件时，"开始问答"和"检索"一定是空转：
 * 检索不到任何片段 → 每问一句都是拒答。与其让用户白问，
 * 不如先禁用，并把"为什么"说清楚。
 */
const hasIndexed = computed(() => docs.value.some((d) => d.status === 'indexed'))

/** 禁用按钮时给出的解释，按角色不同 */
const noContentHint = computed(() =>
  isTeacher ? '先上传课件，等索引完成后再提问' : '老师还没有上传课件',
)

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

    // 维护"从什么时候开始等待"：新进入进行中状态的记下当前时刻，
    // 已经结束的把记录删掉，避免长大后误用旧时间戳
    for (const doc of docs.value) {
      if (ACTIVE_STATUS.includes(doc.status)) {
        if (!activeSince.has(doc.id)) activeSince.set(doc.id, Date.now())
      } else {
        activeSince.delete(doc.id)
      }
    }
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
}

/** 开始轮询：每 2 秒刷一次，直到没有"进行中"的文档 */
function startPolling() {
  if (pollTimer !== undefined) return // 已经在轮询，别重复开
  startTicker() // 面板上的"已等待 N 秒"要每秒动，比轮询更细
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
  stopTicker()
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
  const file = options.file as File
  uploading.value = true
  uploadName.value = file.name
  uploadPercent.value = 0
  uploadLoaded.value = 0
  uploadTotal.value = file.size
  try {
    const doc = await uploadDocument(courseId.value, file, (percent, loaded, total) => {
      uploadPercent.value = percent
      uploadLoaded.value = loaded
      uploadTotal.value = total
    })
    ElMessage.success(`${doc.filename} 已上传，正在后台索引`)

    // 立刻刷新一次，让用户马上看到"排队中"这条记录
    await loadDocs()
    startPolling()
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    uploading.value = false
    uploadPercent.value = 0
  }
}

/** 字节 → 人类可读的 MB，上传进度用 */
function formatMB(bytes: number): string {
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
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
      <div class="actions">
        <!-- 学情监控是教师专属 -->
        <el-button
          v-if="isTeacher"
          @click="router.push(`/courses/${courseId}/analytics`)"
        >
          学情监控
        </el-button>
        <!-- 没有已索引课件时禁用：否则每问一句都会被拒答 -->
        <el-tooltip :disabled="hasIndexed" :content="noContentHint" placement="bottom">
          <span>
            <el-button
              type="primary"
              :disabled="!hasIndexed"
              @click="router.push(`/courses/${courseId}/chat`)"
            >
              开始问答
            </el-button>
          </span>
        </el-tooltip>
      </div>
    </div>

    <!-- 知识检索：只查片段、不调大模型，约 150ms 返回 -->
    <div class="search-bar">
      <!-- 范围选择：默认整个课程，也可以只搜某一份课件 -->
      <el-select
        v-model="searchScope"
        class="scope-select"
        :disabled="!hasIndexed"
        placeholder="检索范围"
      >
        <el-option label="全部课件" :value="null" />
        <el-option
          v-for="d in indexedDocs"
          :key="d.id"
          :label="d.filename"
          :value="d.id"
        />
      </el-select>

      <el-input
        v-model="searchQuery"
        class="scope-input"
        :placeholder="
          hasIndexed
            ? searchScope === null
              ? '搜索课程中的知识点'
              : '只在这份课件里检索'
            : noContentHint
        "
        :disabled="!hasIndexed"
        clearable
        @keyup.enter="doSearch"
      >
        <template #append>
          <el-button :loading="searching" :disabled="!hasIndexed" @click="doSearch">
            检索
          </el-button>
        </template>
      </el-input>
    </div>

    <!-- 检索结果：命中片段列表，点一条直接跳到对应页 / 时间点 -->
    <section v-if="searchHits" class="hit-panel">
      <header class="hit-head">
        <span>
          命中 <strong>{{ searchHits.length }}</strong> 个片段
          <!-- 限定了课件就把范围标出来，否则用户不知道"为什么比上次少" -->
          <el-tag v-if="resultScope !== null" size="small" type="warning" class="scope-tag">
            仅《{{ scopeName }}》
          </el-tag>
          <span class="hit-elapsed">· {{ searchElapsed }}ms · 纯检索，未调用大模型</span>
        </span>
        <el-button link type="primary" @click="clearSearch">清空结果</el-button>
      </header>

      <ul class="hit-list">
        <li v-for="hit in searchHits" :key="hit.chunk_id" class="hit-item" @click="openHit(hit)">
          <div class="hit-meta">
            <span class="hit-doc">{{ hit.doc_name }}</span>
            <span class="hit-loc">
              {{ formatLocation({ location_type: hit.location_type as 'page' | 'time', location_value: hit.location_value, page_no: hit.page_no }) }}
            </span>
            <span class="hit-score">{{ hit.score.toFixed(3) }}</span>
          </div>
          <p class="hit-text">{{ snippet(hit.text) }}</p>
        </li>
      </ul>

      <el-empty v-if="!searchHits.length" description="没有匹配的片段，换个说法试试" />
    </section>

    <!-- drag：支持拖拽；show-file-list=false：文件列表交给下面的表格显示
         只有教师能上传课件，学生看不到这个入口（后端也会返回 403） -->
    <el-upload
      v-if="isTeacher"
      class="uploader"
      drag
      :show-file-list="false"
      :before-upload="beforeUpload"
      :http-request="handleUpload"
      accept=".pdf,.pptx,.docx,.mp4,.webm,.mov"
    >
      <!-- 上传中显示真实进度；空闲时显示提示文案 -->
      <div class="uploader-inner">
        <template v-if="uploading">
          <p class="uploader-title uploading-name">{{ uploadName }}</p>
          <el-progress
            :percentage="uploadPercent"
            :stroke-width="6"
            :show-text="false"
            class="upload-progress"
          />
          <p class="uploader-tip">
            正在上传 {{ uploadPercent }}% ·
            {{ formatMB(uploadLoaded) }} / {{ formatMB(uploadTotal) }}
          </p>
        </template>
        <template v-else>
          <p class="uploader-title">把课件拖到这里，或点击选择文件</p>
          <p class="uploader-tip">
            支持 PDF / PPTX / DOCX / MP4；课件 50MB 以内，视频 500MB 以内
          </p>
        </template>
      </div>
    </el-upload>

    <!-- 课件库：卡片而不是表格。
         表格在"列多 + 内容长"时会被横向挤压（错误信息那列就被挤出去了），
         卡片可以自然换行，也更容易放类型图标和操作。 -->
    <h3 class="catalog">课程资料 <span>{{ docs.length }}</span></h3>
    <div v-loading="loading" class="doc-grid">
      <article v-for="doc in docs" :key="doc.id" class="doc-card">
        <header class="card-head">
          <span class="type-badge" :class="`type-${doc.media_type ?? 'pdf'}`">
            {{ typeLabel(doc) }}
          </span>
          <el-tag :type="STATUS_META[doc.status as DocumentStatus].type" size="small">
            {{ STATUS_META[doc.status as DocumentStatus].text
            }}<template v-if="elapsedOf(doc) > 0"> · {{ elapsedOf(doc) }}s</template>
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

        <!-- 视频索引慢是正常的，提前说明，避免用户以为卡死 -->
        <p v-if="progressHint(doc)" class="doc-hint">{{ progressHint(doc) }}</p>

        <p class="doc-time">{{ new Date(doc.created_at).toLocaleString() }}</p>

        <!-- failed 时把原因显示出来，否则用户只能干瞪眼 -->
        <p v-if="doc.error_msg" class="doc-error">{{ doc.error_msg }}</p>

        <footer class="card-actions">
          <el-button link type="primary" @click="openPreview(doc)">
            {{ doc.media_type === 'video' ? '播放' : '查看' }}
          </el-button>
          <!-- 删除课件是教师专属；学生只读 -->
          <el-button v-if="isTeacher" link type="danger" @click="handleDelete(doc)">
            删除
          </el-button>
        </footer>
      </article>
    </div>

    <!-- 空状态要分角色：学生没有上传权限，提示"拖到上面"是错的 -->
    <el-empty
      v-if="!loading && docs.length === 0"
      :description="
        isTeacher
          ? '还没有课件，把 PDF / PPTX / DOCX / MP4 拖到上面试试'
          : '老师还没有上传课件，等课件发布后这里就能查看和检索了'
      "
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

      <VideoPlayer v-if="previewKind === 'video'" :src="previewFileUrl" :start="previewStart" />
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

/* 右上角可能有两个按钮（学情监控 + 开始问答），保持同一行不换行 */
.actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

/* ---- 检索 ---- */

.search-bar {
  display: flex;
  gap: 8px;
  margin-bottom: 16px;
}

/* 范围下拉固定宽度，输入框占满剩余空间 */
.scope-select {
  width: 190px;
  flex-shrink: 0;
}

.scope-input {
  flex: 1;
  min-width: 0;
}

/* 结果区里的"仅《xxx》"标签 */
.scope-tag {
  margin-left: 6px;
  vertical-align: middle;
}

.hit-panel {
  margin-bottom: 20px;
  padding: 14px 16px;
  border: 1px solid var(--app-border);
  border-radius: var(--app-r);
  background: var(--app-surface);
  box-shadow: var(--app-shadow);
}

.hit-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
  font-size: 13px;
  color: var(--app-text-2);
}

.hit-elapsed {
  color: var(--app-text-3);
}

.hit-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.hit-item {
  padding: 10px 12px;
  border: 1px solid var(--app-border);
  border-radius: 8px;
  cursor: pointer;
  transition: border-color 0.15s ease, background 0.15s ease;
}

.hit-item:hover {
  border-color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}

.hit-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 6px;
  font-size: 12px;
}

.hit-doc {
  font-weight: 600;
  color: var(--app-text);
}

.hit-loc {
  color: var(--el-color-primary);
}

.hit-score {
  margin-left: auto;
  color: var(--app-text-3);
  font-variant-numeric: tabular-nums;
}

.hit-text {
  margin: 0;
  font-size: 13px;
  line-height: 1.65;
  color: var(--app-text-2);
  display: -webkit-box;
  -webkit-line-clamp: 3;
  line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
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

/* 上传中的文件名：可能很长，单行省略 */
.uploading-name {
  max-width: 420px;
  margin-left: auto;
  margin-right: auto;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.upload-progress {
  max-width: 420px;
  margin: 0 auto 10px;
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

/* 索引进度提示：告诉用户"慢是正常的"，比单纯转圈更有安抚作用 */
.doc-hint {
  margin: 0;
  font-size: 11px;
  color: var(--el-color-warning);
}

.card-actions {
  display: flex;
  gap: 4px;
  margin-top: auto;
  padding-top: 6px;
  border-top: 1px solid var(--app-border);
}

.catalog { margin: 32px 0 14px; font-size: 17px; }
.catalog span { color: var(--app-primary); margin-left: 6px; }
.search-bar { background: var(--app-surface); border-radius: 12px; padding: 16px; }
.doc-grid { display: block; background: var(--app-surface); border-radius: 14px; }
.doc-card, .doc-card:hover {
  display: grid;
  grid-template-columns: 120px minmax(0,1fr) auto;
  gap: 5px 20px;
  align-items: center;
  padding: 20px 24px;
  border: 0;
  box-shadow: none;
  transform: none;
}
.doc-card + .doc-card { border-top: 1px solid var(--app-border); }
.card-head { grid-row: 1 / 4; align-items: start; flex-direction: column; gap: 8px; }
.doc-title, .doc-meta, .doc-error, .doc-time, .doc-hint { grid-column: 2; margin: 0; overflow-wrap: anywhere; }
.doc-title { font-size: 17px; }
.card-actions { grid-column: 3; grid-row: 1 / 4; margin: 0; padding: 0; border: 0; }
@media(max-width: 720px) {
  .search-bar { flex-wrap: wrap; padding: 10px; }
  .scope-select { width: 100%; }
  .scope-input { flex-basis: 55%; }
  .doc-card, .doc-card:hover { display: flex; align-items: stretch; padding: 16px; gap: 10px; }
  .card-head { flex-direction: row; }
}


.toolbar .left h2 { font-size: clamp(22px, 2.5vw, 29px); line-height: 1.4; }
.toolbar .left { min-width: 0; }

</style>