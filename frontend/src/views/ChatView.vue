<script setup lang="ts">
/**
 * 对话页：左侧会话历史 + 右侧对话区。
 *
 * 状态线：
 *   messages        当前对话内容
 *   conversations   左侧列表
 *   conversationId  当前选中的会话；null 表示"新对话"还没发过消息
 *   streaming       是否正在接收
 */
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { askStream, listConversations, listMessages } from '@/api/chat'
import type { Conversation, SourceRef } from '@/api/types'

interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
  sources: SourceRef[]
  refused?: boolean
  latency?: number
}

const route = useRoute()
const router = useRouter()
const courseId = computed(() => Number(route.params.id))

const messages = ref<ChatMessage[]>([])
const conversations = ref<Conversation[]>([])
const input = ref('')
const streaming = ref(false)
const conversationId = ref<number | null>(null)
const listRef = ref<HTMLDivElement | null>(null)

// ---- 原文预览抽屉 ----
const previewVisible = ref(false)
/** 当前预览的文档 id 与页码，用来拼 iframe 地址 */
const previewDocId = ref<number | null>(null)
const previewPage = ref(1)
const previewTitle = ref('')

/**
 * 点击出处：打开原文并跳到对应页。
 *
 * 用浏览器的内置 PDF 查看器（iframe + #page=N），不引 pdf.js：
 * 省掉一个依赖和 worker 配置，而 Chromium 内核本身就支持 #page 锚点。
 * 代价是不能自定义高亮，但对"看原文"这个需求已经够用。
 */
function openSource(source: SourceRef) {
  // 老消息的 sources 里可能没有 document_id，从 chunk_id（"docId:index"）里兜底解析
  const docId = source.document_id ?? Number(String(source.chunk_id).split(':', 1)[0])
  if (!docId || Number.isNaN(docId)) {
    ElMessage.warning('这条引用缺少文档信息，无法打开原文')
    return
  }
  previewDocId.value = docId
  previewPage.value = source.page_no
  previewTitle.value = `《${source.doc_name}》第 ${source.page_no} 页`
  previewVisible.value = true
}

/** iframe 地址：加 #page 和 zoom 参数，浏览器会自动定位并适配宽度 */
const previewUrl = computed(() => {
  if (previewDocId.value === null) return ''
  return `/api/documents/${previewDocId.value}/file#page=${previewPage.value}&zoom=page-width`
})

let controller: AbortController | null = null

async function scrollToBottom() {
  await nextTick()
  const el = listRef.value
  if (el) el.scrollTop = el.scrollHeight
}

/** 会话列表里的时间显示成 "12-11 17:05" 这种短格式 */
function shortTime(iso: string): string {
  const d = new Date(iso)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

async function loadConversations() {
  try {
    conversations.value = await listConversations(courseId.value)
  } catch (e) {
    // 列表加载失败不打断对话，只提示
    ElMessage.error((e as Error).message)
  }
}

/** 点左侧某条会话：把它的历史消息读出来填进右侧 */
async function openConversation(id: number) {
  if (streaming.value) return // 正在回答时不允许切换，避免状态错乱
  try {
    const history = await listMessages(id)
    // Message -> ChatMessage：sources 可能为 null，统一成空数组
    messages.value = history.map((m) => ({
      role: m.role,
      content: m.content,
      sources: m.sources ?? [],
      latency: m.latency_ms ?? undefined,
    }))
    conversationId.value = id
    // 历史里 assistant 的 refused 没存，靠文案判断，这里不还原标记
    scrollToBottom()
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
}

/** 新对话：清空右侧，conversationId 置空，下次提问会新建会话 */
function startNew() {
  if (streaming.value) return
  messages.value = []
  conversationId.value = null
  input.value = ''
}

async function send() {
  const text = input.value.trim()
  if (!text || streaming.value) return

  messages.value.push({ role: 'user', content: text, sources: [] })
  input.value = ''

  // push 后从数组取引用，拿到响应式代理对象
  messages.value.push({ role: 'assistant', content: '', sources: [] })
  const assistant = messages.value[messages.value.length - 1]

  streaming.value = true
  scrollToBottom()
  controller = new AbortController()

  try {
    await askStream(
      {
        query: text,
        course_id: courseId.value,
        conversation_id: conversationId.value,
      },
      {
        onSources: (sources) => {
          assistant.sources = sources
        },
        onDelta: (delta) => {
          assistant.content += delta
          scrollToBottom()
        },
        onDone: (info) => {
          assistant.refused = info.refused
          assistant.latency = info.latency_ms
          conversationId.value = info.conversation_id
        },
      },
      controller.signal,
    )
  } catch (e) {
    if ((e as Error).name !== 'AbortError') {
      ElMessage.error((e as Error).message)
      if (!assistant.content) messages.value.pop()
    }
  } finally {
    streaming.value = false
    controller = null
    scrollToBottom()
    // 回答结束后刷新列表：新会话要出现，标题也可能刚生成
    loadConversations()
  }
}

function onEnter() {
  send()
}

onMounted(() => {
  loadConversations()
})

onUnmounted(() => {
  controller?.abort()
})
</script>

<template>
  <div class="page">
    <!-- 左侧：会话历史 -->
    <aside class="sidebar">
      <el-button class="new-btn" type="primary" plain @click="startNew">＋ 新对话</el-button>

      <div class="conv-list">
        <div
          v-for="c in conversations"
          :key="c.id"
          :class="['conv-item', { active: c.id === conversationId }]"
          @click="openConversation(c.id)"
        >
          <div class="conv-title">{{ c.title }}</div>
          <div class="conv-time">{{ shortTime(c.created_at) }}</div>
        </div>

        <el-empty
          v-if="conversations.length === 0"
          :image-size="50"
          description="还没有对话"
        />
      </div>
    </aside>

    <!-- 右侧：对话区 -->
    <section class="main">
      <div class="toolbar">
        <el-button text @click="router.push(`/courses/${courseId}`)">← 返回资料</el-button>
        <span class="title">课程问答</span>
      </div>

      <div ref="listRef" class="messages">
        <el-empty
          v-if="messages.length === 0"
          description="就这门课的资料提个问题，例如：软件需求分析要做什么？"
        />

        <div v-for="(m, i) in messages" :key="i" :class="['bubble-row', m.role]">
          <div class="bubble">
            <div class="content">
              {{ m.content
              }}<span
                v-if="m.role === 'assistant' && streaming && i === messages.length - 1"
                class="caret"
                >▍</span
              >
            </div>

            <div v-if="m.sources.length" class="sources">
              <span class="sources-title">出处</span>
              <!-- 点击打开原文：按钮化处理，键盘也能聚焦 -->
              <button
                v-for="(s, idx) in m.sources"
                :key="s.chunk_id"
                type="button"
                class="source-chip"
                :title="`打开《${s.doc_name}》第 ${s.page_no} 页`"
                @click="openSource(s)"
              >
                [{{ idx + 1 }}] {{ s.doc_name }} · 第{{ s.page_no }}页
              </button>
            </div>

            <div v-if="m.refused" class="refused">未在资料中找到依据，未作回答</div>
            <div v-if="m.latency" class="meta">{{ (m.latency / 1000).toFixed(1) }}s</div>
          </div>
        </div>
      </div>

      <div class="composer">
        <el-input
          v-model="input"
          type="textarea"
          :rows="3"
          resize="none"
          placeholder="输入问题，回车发送，Shift+回车换行"
          :disabled="streaming"
          @keydown.enter.exact.prevent="onEnter"
        />
        <el-button type="primary" :loading="streaming" :disabled="!input.trim()" @click="send">
          {{ streaming ? '回答中…' : '发送' }}
        </el-button>
      </div>
    </section>

    <!-- 原文预览：右侧抽屉，宽度够大才看得清 PDF -->
    <el-drawer
      v-model="previewVisible"
      direction="rtl"
      size="55%"
      destroy-on-close
    >
      <template #header>
        <div class="drawer-header">
          <span>{{ previewTitle }}</span>
          <!-- 兜底：个别浏览器在 iframe 里不认 #page 锚点，让它新开标签页 -->
          <a v-if="previewUrl" :href="previewUrl" target="_blank" rel="noopener" class="drawer-link">
            在新标签页打开
          </a>
        </div>
      </template>
      <iframe v-if="previewUrl" :src="previewUrl" class="pdf-frame" :title="previewTitle" />
    </el-drawer>
  </div>
</template>

<style scoped>
/* 左右分栏：侧栏固定宽度，主区自适应 */
.page {
  max-width: 1200px;
  margin: 0 auto;
  display: flex;
  gap: 16px;
  height: calc(100vh - 112px);
}

.sidebar {
  width: 220px;
  flex-shrink: 0; /* 防止被主区挤扁 */
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.new-btn {
  width: 100%;
}

.conv-list {
  flex: 1;
  overflow-y: auto;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  background: #fff;
  padding: 6px;
}

.conv-item {
  padding: 8px 10px;
  border-radius: 6px;
  cursor: pointer;
  margin-bottom: 2px;
}

.conv-item:hover {
  background: var(--el-fill-color-light);
}

/* 当前选中的会话高亮，否则用户不知道自己在看哪个 */
.conv-item.active {
  background: var(--el-color-primary-light-9);
}

.conv-title {
  font-size: 13px;
  color: #303133;
  /* 标题可能很长，单行省略 */
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.conv-time {
  font-size: 11px;
  color: #c0c4cc;
  margin-top: 2px;
}

.main {
  flex: 1;
  min-width: 0; /* flex 子项默认 min-width:auto，会让长内容撑破布局 */
  display: flex;
  flex-direction: column;
}

.toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 12px;
}

.title {
  font-size: 16px;
  font-weight: 600;
}

.messages {
  flex: 1;
  overflow-y: auto;
  padding: 8px 4px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  background: #fff;
}

.bubble-row {
  display: flex;
  margin-bottom: 14px;
}

.bubble-row.user {
  justify-content: flex-end;
}

.bubble {
  max-width: 78%;
  padding: 10px 14px;
  border-radius: 10px;
  background: #f4f5f7;
  font-size: 14px;
  line-height: 1.7;
}

.bubble-row.user .bubble {
  background: var(--el-color-primary-light-9);
}

.content {
  white-space: pre-wrap;
  word-break: break-word;
}

.caret {
  animation: blink 1s steps(2, start) infinite;
  color: var(--el-color-primary);
}

@keyframes blink {
  to {
    visibility: hidden;
  }
}

.sources {
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px dashed var(--el-border-color);
  font-size: 12px;
  line-height: 1.5;
}

.sources-title {
  color: #909399;
  margin-right: 4px;
}

.source-chip {
  display: inline-block;
  margin: 0 6px 4px 0;
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--el-fill-color-light);
  color: #606266;
  /* 现在是 <button>，要清掉浏览器默认的边框和字体，否则会鼓出来一圈 */
  border: none;
  font: inherit;
  font-size: 12px;
  line-height: 1.5;
  cursor: pointer;
  transition: background 0.15s;
}

.source-chip:hover {
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
}

/* 抽屉里的 PDF 占满可用高度 */
.pdf-frame {
  width: 100%;
  height: 100%;
  border: none;
}

/* 去掉 el-drawer body 默认的 20px 内边距，否则 iframe 会缩一圈 */
:deep(.el-drawer__body) {
  padding: 0;
  height: 100%;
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

.drawer-link:hover {
  text-decoration: underline;
}

.refused {
  margin-top: 8px;
  font-size: 12px;
  color: var(--el-color-warning);
}

.meta {
  margin-top: 6px;
  font-size: 11px;
  color: #c0c4cc;
}

.composer {
  display: flex;
  gap: 12px;
  align-items: flex-end;
  margin-top: 12px;
}
</style>