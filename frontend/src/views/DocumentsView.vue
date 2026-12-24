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
import { Search, UploadFilled, ChatDotRound, ArrowLeft } from '@element-plus/icons-vue'
import type { UploadRequestOptions } from 'element-plus'

import { getCourse, listDocuments } from '@/api/course'
import { deleteDocument, uploadDocument } from '@/api/document'
import type { Course, DocumentItem, DocumentStatus } from '@/api/types'
import SourceReader from '@/components/SourceReader.vue'
import { formatSeconds } from '@/utils/location'
import { isTeacher } from '@/composables/auth'

const route = useRoute()
const router = useRouter()

// 路由参数是字符串，转成数字；页面里一直用这个
const courseId = computed(() => Number(route.params.id))

const course = ref<Course | null>(null)
const docs = ref<DocumentItem[]>([])
const category = ref('全部')
const videoCount = computed(() => docs.value.filter(d => d.media_type === 'video').length)
const categories = computed(() => ({
  全部: docs.value.length, 文档: docs.value.length - videoCount.value, 视频: videoCount.value,
}))
const visibleDocs = computed(() => docs.value.filter(d =>
  category.value === '全部' || (category.value === '视频') === (d.media_type === 'video')
))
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

// ---- 课件预览 ----
const preview=ref<DocumentItem>()
function openPreview(doc:DocumentItem){preview.value=doc}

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
  isTeacher.value ? '先上传课件，等索引完成后再提问' : '老师还没有上传课件',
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
  const selected = docs.value.find(d => d.id === Number(route.query.preview))
  if (selected) openPreview(selected)
  loading.value = false
  // 进页面时如果还有未完成的文档，直接开始轮询（比如从别的页面切回来）
  if (docs.value.some((d) => ACTIVE_STATUS.includes(d.status))) startPolling()
})

// 关键：离开页面必须停掉定时器，否则会一直请求
onUnmounted(stopPolling)
</script>

<template>
  <div class="page">
    <router-link to="/courses" class="back"><el-icon><ArrowLeft/></el-icon>{{ isTeacher ? '课程管理' : '我的课程' }}</router-link>
    <div class="toolbar">
      <div class="left">
        <h1>{{ course?.name ?? '加载中…' }}</h1>
        <span v-if="course">{{ course.code }}</span>
      </div>
      <div class="actions">
        <el-button @click="router.push({name:'search',params:{id:courseId}})"><el-icon><Search/></el-icon>知识检索</el-button>
        <el-button v-if="!isTeacher" type="primary" plain @click="router.push(`/courses/${courseId}/practice`)">
          智能练习
        </el-button>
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
              <el-icon><ChatDotRound/></el-icon>{{ isTeacher ? 'AI 教学助手' : '智能问答' }}
            </el-button>
          </span>
        </el-tooltip>
      </div>
    </div>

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
          <el-icon class="upload-icon"><UploadFilled/></el-icon>
          <p class="uploader-title">拖入课件，或<strong>选择文件</strong></p>
          <p class="uploader-tip">
            支持 PDF / PPTX / DOCX / MP4；课件 50MB 以内，视频 500MB 以内
          </p>
        </template>
      </div>
    </el-upload>

    <div v-if="docs.length" class="filters" role="group" aria-label="按文件类型筛选">
      <button v-for="(count, name) in categories" :key="name" :aria-pressed="category===name"
        @click="category=name">{{name}} <span>{{count}}</span></button>
    </div>
    <div v-loading="loading" class="library">
      <article v-for="doc in visibleDocs" :key="doc.id" class="doc-card">
          <span class="type-badge" :class="`type-${doc.media_type ?? 'pdf'}`">
            {{ typeLabel(doc) }}
          </span>
          <el-tag class="status" :type="STATUS_META[doc.status as DocumentStatus].type" size="small">
            {{ STATUS_META[doc.status as DocumentStatus].text
            }}<template v-if="elapsedOf(doc) > 0"> · {{ elapsedOf(doc) }}s</template>
          </el-tag>
        <div class="details">
          <button class="doc-title" @click="openPreview(doc)">{{ doc.filename }}</button>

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



        <!-- failed 时把原因显示出来，否则用户只能干瞪眼 -->
        <p v-if="doc.error_msg" class="doc-error">{{ doc.error_msg }}</p>

        </div>
        <time class="doc-time" :title="new Date(doc.created_at).toLocaleString()">{{ new Date(doc.created_at).toLocaleDateString('zh-CN') }}</time>
        <footer class="card-actions">
          <el-button v-if="!isTeacher && doc.status === 'indexed'" link type="primary"
            @click="router.push({ name: 'practice', params: { id: courseId }, query: { doc: doc.id } })">
            练习
          </el-button>
          <el-button link type="primary" @click="openPreview(doc)">
            {{ doc.media_type === 'video' ? '播放' : '查看' }}
          </el-button>
          <!-- 删除课件是教师专属；学生只读 -->
          <el-button v-if="isTeacher" link type="danger" @click="handleDelete(doc)">
            删除
          </el-button>
        </footer>
      </article>
      <el-empty v-if="docs.length && !visibleDocs.length" :description="`暂无${category}`" />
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
    <SourceReader v-if="preview" resume :course="courseId" :doc="preview.id" :video="preview.media_type==='video'" :position="preview.media_type==='video'?0:1" :title="preview.filename" @close="preview=undefined"/>
  </div>
</template>

<style scoped>
.page {
  max-width: 1260px;
  margin: 0 auto;
  /* 布局外壳去掉了 padding（聊天页要贴边），普通页面在这里补回来 */
  padding: 24px;
}

.back,.left,.actions,.toolbar,.filters,.card-actions{display:flex;align-items:center;gap:12px}
.back{width:fit-content;gap:4px;color:var(--app-text-2);text-decoration:none;font-size:14px}
.back:hover,.uploader-title strong{color:var(--app-primary)}
.toolbar{justify-content:space-between;margin:8px 0 20px;flex-wrap:wrap}
.left{flex-wrap:wrap;color:var(--app-text-3);font-size:14px}
h1{margin:0;font-size:28px;color:var(--app-text);overflow-wrap:anywhere}
.actions .el-icon{margin-right:6px}
.uploader :deep(.el-upload) {
  width: 100%;
}

/* :deep() 是 Vue 的样式穿透：el-upload 内部元素不受 scoped 影响，需要它才能改宽高 */
.uploader :deep(.el-upload-dragger) {
  width: 100%;
  padding:16px;
  background:var(--app-surface);
}
.upload-icon{font-size:26px;color:var(--app-primary);margin-right:12px;vertical-align:middle}
.uploader-inner{overflow-wrap:anywhere}
.uploader-inner p:not(.uploading-name){display:inline-block;margin:0 8px;vertical-align:middle
}

.uploader-title {
  margin: 0 0 8px;
  font-size: 15px;
  color: var(--app-text);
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
  color: var(--app-text-2);
}

.filters{margin:24px 0 0;gap:28px}
.filters button,.doc-title{font:inherit;background:none;border:0;cursor:pointer;color:inherit;padding:0}
.filters button{font-size:15px;color:var(--app-text-2);min-height:44px;border-bottom:3px solid transparent}
.filters span{font-size:13px;margin-left:4px;font-variant-numeric:tabular-nums}
.filters button[aria-pressed=true]{color:var(--app-primary);font-weight:700;border-color:currentColor}
.library:not(:empty){background:var(--app-surface);border:1px solid var(--app-border);border-radius:0 12px 12px 12px}
.doc-card{display:grid;grid-template-columns:48px minmax(0,1fr) 100px 120px 116px;align-items:center;gap:16px;padding:16px 24px}
.doc-card+.doc-card{border-top:1px solid var(--app-border)}
.doc-card:hover,.doc-card:focus-within{background:color-mix(in srgb,var(--app-primary) 4%,transparent)}
.type-badge{display:grid;place-items:center;width:46px;height:50px;font-weight:750;font-size:12px;border-radius:6px;clip-path:polygon(0 0,74% 0,100% 24%,100% 100%,0 100%);background:#ffebeb;color:#af303b}
.type-video{background:#efeaff;color:#6330b4}
.type-docx{background:#e5f0ff;color:#1b50bb}
.type-pptx{background:#fff0df;color:#a4470c}
.details{grid-area:1 / 2;overflow-wrap:anywhere}
.doc-title{font-size:15px;font-weight:600;text-align:left}
.doc-title:hover{color:var(--app-primary);text-decoration:underline;text-underline-offset:4px}
.doc-meta,.doc-time{font-size:13px;color:var(--app-text-2);margin:2px 0 0;font-variant-numeric:tabular-nums}
.dot{margin:0 6px}
.status{justify-self:start}
.status.el-tag--success{background:transparent;border:none;color:var(--app-text-2);font-size:13px}
.status.el-tag--success::before{content:'';width:7px;height:7px;background:#199975;border-radius:50%;margin-right:6px}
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

.card-actions{justify-content:flex-end;gap:14px}
.card-actions .el-button{margin:0;min-height:40px}
@media(max-width:1100px){
  .doc-time{display:none}
  .doc-card{grid-template-columns:48px minmax(0,1fr) 100px 116px;padding:14px 16px}
}
@media(max-width:760px){
  .doc-card{grid-template-columns:38px minmax(0,1fr) auto;gap:4px 12px;padding:16px 12px 4px}
  .type-badge{width:38px;height:44px;font-size:11px}
  .details{grid-column:2 / 4;min-width:0}
  .doc-title{max-width:100%}
  .status{grid-area:2 / 1 / 3 / 3;padding:0}
  .card-actions{grid-area:2 / 3;gap:12px}
  .card-actions .el-button{min-height:44px;min-width:44px}
  .filters{margin-top:12px;gap:22px}
  .actions{width:100%;flex-wrap:wrap}
  .toolbar{margin:8px 0 16px}
  h1{font-size:24px}
  .upload-icon{display:none}
}
</style>
