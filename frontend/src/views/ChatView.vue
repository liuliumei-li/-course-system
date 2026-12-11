<script setup lang="ts">
/**
 * 对话页：三栏布局。
 *
 *   左：会话历史        （浅色侧栏，随时切回旧对话）
 *   中：对话流          （限宽居中，阅读舒适）
 *   右：引用面板        （当前回答用到的资料页，点击打开原文）
 *
 * 状态约定：
 *   messages          对话内容
 *   conversations     左侧列表
 *   conversationId    当前会话；null 表示"新对话"
 *   activeIndex       右侧面板展示哪条消息的引用（默认最后一条）
 *   streaming         是否正在接收，控制光标、按钮、停止
 */
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { askStream, listConversations, listMessages } from '@/api/chat'
import type { Conversation, SourceRef } from '@/api/types'
import VideoPlayer from '@/components/VideoPlayer.vue'
import { formatLocation } from '@/utils/location'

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
const inputRef = ref<HTMLTextAreaElement | null>(null)
const activeIndex = ref<number | null>(null)

// ---- 原文预览抽屉 ----
const previewVisible = ref(false)
/** pdf：用 iframe 内嵌 PDF；video：用 <video> 播放并 seek */
const previewKind = ref<'pdf' | 'video'>('pdf')
const previewDocId = ref<number | null>(null)
const previewPage = ref(1)
/** 视频的起始秒数 */
const previewStart = ref(0)
const previewTitle = ref('')

let controller: AbortController | null = null

/** 当前应该展示在右栏的消息：优先用户点选的那条，否则最后一条有出处的助手消息 */
const activeSources = computed<SourceRef[]>(() => {
  if (activeIndex.value !== null) {
    return messages.value[activeIndex.value]?.sources ?? []
  }
  for (let i = messages.value.length - 1; i >= 0; i -= 1) {
    const item = messages.value[i]
    if (item.role === 'assistant' && item.sources.length) return item.sources
  }
  return []
})

async function scrollToBottom(smooth = false) {
  await nextTick()
  const el = listRef.value
  if (!el) return
  el.scrollTo({ top: el.scrollHeight, behavior: smooth ? 'smooth' : 'auto' })
}

/** "12-11 17:05" 这样的短时间 */
function shortTime(iso: string): string {
  const d = new Date(iso)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

async function loadConversations() {
  try {
    conversations.value = await listConversations(courseId.value)
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
}

async function openConversation(id: number) {
  if (streaming.value) return
  try {
    const history = await listMessages(id)
    messages.value = history.map((m) => ({
      role: m.role,
      content: m.content,
      sources: m.sources ?? [],
      latency: m.latency_ms ?? undefined,
    }))
    conversationId.value = id
    activeIndex.value = null
    scrollToBottom()
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
}

function startNew() {
  if (streaming.value) return
  messages.value = []
  conversationId.value = null
  activeIndex.value = null
  input.value = ''
  nextTick(() => inputRef.value?.focus())
}

/** 点击气泡：右栏切到这条消息的引用 */
function selectMessage(index: number) {
  activeIndex.value = index
}

function openSource(source: SourceRef) {
  const docId = source.document_id ?? Number(String(source.chunk_id).split(':', 1)[0])
  if (!docId || Number.isNaN(docId)) {
    ElMessage.warning('这条引用缺少文档信息，无法打开原文')
    return
  }

  previewDocId.value = docId

  if (source.location_type === 'time') {
    // 视频：跳到该秒开始播
    const start = source.location_value ?? 0
    previewKind.value = 'video'
    previewStart.value = start
    previewTitle.value = `《${source.doc_name}》${formatLocation(source)}`
    previewVisible.value = true
    return
  }

  // PDF / PPT / DOCX：打开对应页
  const page = source.location_value ?? source.page_no
  previewKind.value = 'pdf'
  previewPage.value = page
  previewTitle.value = `《${source.doc_name}》第 ${page} 页`
  previewVisible.value = true
}

/** PDF 的地址：带 #page 锚点，浏览器内置查看器会跳到对应页 */
const previewPdfUrl = computed(() => {
  if (previewDocId.value === null) return ''
  return `/api/documents/${previewDocId.value}/file#page=${previewPage.value}&zoom=page-width`
})

/** 视频的地址：不加锚点，由播放器自己 seek */
const previewVideoUrl = computed(() => {
  if (previewDocId.value === null) return ''
  return `/api/documents/${previewDocId.value}/file`
})

/** textarea 随内容长高，最多 160px，超出滚动 */
function autoGrow() {
  const el = inputRef.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 160)}px`
}

async function send() {
  const text = input.value.trim()
  if (!text || streaming.value) return

  messages.value.push({ role: 'user', content: text, sources: [] })
  messages.value.push({ role: 'assistant', content: '', sources: [] })
  const assistant = messages.value[messages.value.length - 1]
  activeIndex.value = null

  input.value = ''
  await nextTick()
  autoGrow()

  streaming.value = true
  scrollToBottom()

  controller = new AbortController()

  try {
    await askStream(
      { query: text, course_id: courseId.value, conversation_id: conversationId.value },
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
    loadConversations()
  }
}

/** 停止生成：断开 SSE，已收到的内容保留 */
function stop() {
  controller?.abort()
}

function onEnter() {
  send()
}

onMounted(() => {
  loadConversations()
  nextTick(() => inputRef.value?.focus())
})

onUnmounted(() => controller?.abort())
</script>

<template>
  <div class="chat-layout">
    <!-- ========== 左栏：会话历史 ========== -->
    <aside class="sidebar">
      <button class="new-chat" @click="startNew">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
          <path d="M12 5v14M5 12h14" />
        </svg>
        新对话
      </button>

      <div class="conv-list">
        <button
          v-for="c in conversations"
          :key="c.id"
          type="button"
          class="conv-item"
          :class="{ active: c.id === conversationId }"
          @click="openConversation(c.id)"
        >
          <span class="conv-title">{{ c.title }}</span>
          <span class="conv-time">{{ shortTime(c.created_at) }}</span>
        </button>

        <p v-if="conversations.length === 0" class="sidebar-empty">还没有对话记录</p>
      </div>

      <div class="sidebar-foot">
        <el-tooltip content="返回课程资料页" placement="top">
          <button class="ghost-btn" @click="router.push(`/courses/${courseId}`)">← 资料页</button>
        </el-tooltip>
      </div>
    </aside>

    <!-- ========== 中栏：对话流 ========== -->
    <main class="conversation">
      <header class="conv-header">
        <div class="conv-title-wrap">
          <h1>课程问答</h1>
          <span class="conv-sub">基于本课程资料作答，回答均标注出处</span>
        </div>
      </header>

      <div ref="listRef" class="messages">
        <!-- 空态：不要用 el-empty，那个插画太"组件库味"，自己画一个轻的 -->
        <div v-if="messages.length === 0" class="empty">
          <div class="empty-orb">
            <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
              <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
            </svg>
          </div>
          <h2>就这门课的资料提个问题</h2>
          <p>例如：软件需求分析要做什么？ / 瀑布模型和敏捷的区别？</p>

          <div class="examples">
            <button class="example" @click="input = '什么是软件过程'; send()">什么是软件过程</button>
            <button class="example" @click="input = '需求工程包括哪些活动'; send()">
              需求工程包括哪些活动
            </button>
            <button class="example" @click="input = '瀑布模型的核心思想'; send()">
              瀑布模型的核心思想
            </button>
          </div>
        </div>

        <TransitionGroup v-else name="msg" tag="div" class="msg-group">
          <div
            v-for="(m, i) in messages"
            :key="i"
            class="msg-row"
            :class="[m.role, { selected: activeIndex === i && m.sources.length }]"
            @click="m.sources.length && selectMessage(i)"
          >
            <div class="bubble">
              <div class="content">
                {{ m.content
                }}<span
                  v-if="m.role === 'assistant' && streaming && i === messages.length - 1"
                  class="caret"
                />
              </div>

              <!-- 出处只放小标签，详细列表在右栏 -->
              <div v-if="m.sources.length" class="source-row">
                <span class="source-label">出处</span>
                <button
                  v-for="(s, idx) in m.sources"
                  :key="s.chunk_id"
                  type="button"
                  class="source-chip"
                  @click.stop="openSource(s)"
                >
                  [{{ idx + 1 }}] {{ formatLocation(s) }}
                </button>
              </div>

              <div v-if="m.refused" class="refused">未在资料中找到依据，未作回答</div>
              <div v-if="m.latency" class="meta">{{ (m.latency / 1000).toFixed(1) }}s</div>
            </div>
          </div>
        </TransitionGroup>
      </div>

      <!-- 输入区 -->
      <div class="composer">
        <div class="composer-box" :class="{ busy: streaming }">
          <textarea
            ref="inputRef"
            v-model="input"
            rows="1"
            placeholder="输入问题，回车发送"
            :disabled="streaming"
            @input="autoGrow"
            @keydown.enter.exact.prevent="onEnter"
          />
          <button v-if="streaming" class="icon-btn stop" title="停止生成" @click="stop">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor"><rect x="7" y="7" width="10" height="10" rx="2" /></svg>
          </button>
          <button
            v-else
            class="icon-btn send"
            title="发送"
            :disabled="!input.trim()"
            @click="send"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M12 19V5M5 12l7-7 7 7" />
            </svg>
          </button>
        </div>
        <p class="composer-hint">回车发送 · Shift + 回车换行 · 回答基于课程资料并标注页码</p>
      </div>
    </main>

    <!-- ========== 右栏：引用面板 ========== -->
    <aside class="citations">
      <div class="panel-head">
        <span>引用来源</span>
        <span class="panel-count">{{ activeSources.length }}</span>
      </div>

      <div class="panel-body">
        <template v-if="activeSources.length">
          <button
            v-for="(s, idx) in activeSources"
            :key="s.chunk_id"
            type="button"
            class="citation-card"
            @click="openSource(s)"
          >
            <div class="citation-top">
              <span class="citation-idx">{{ idx + 1 }}</span>
              <span class="citation-doc">{{ s.doc_name }}</span>
            </div>
            <div class="citation-meta">
              <span>{{ formatLocation(s) }}</span>
              <span class="score">{{ (s.score * 100).toFixed(0) }}%</span>
            </div>
            <!-- 相关度条：让"为什么引用这一页"变得可见 -->
            <div class="score-bar"><i :style="{ width: `${Math.min(s.score, 1) * 100}%` }" /></div>
          </button>
        </template>

        <p v-else class="panel-empty">提问后，回答引用的资料页会显示在这里，点击可直接打开原文。</p>
      </div>
    </aside>

    <!-- 原文预览：PDF 用内嵌查看器，视频用播放器并跳到引用时间点 -->
    <el-drawer v-model="previewVisible" direction="rtl" size="55%" destroy-on-close>
      <template #header>
        <div class="drawer-header">
          <span>{{ previewTitle }}</span>
          <a
            v-if="previewKind === 'pdf' && previewPdfUrl"
            :href="previewPdfUrl"
            target="_blank"
            rel="noopener"
            class="drawer-link"
          >
            在新标签页打开
          </a>
        </div>
      </template>

      <VideoPlayer
        v-if="previewKind === 'video' && previewVideoUrl"
        :src="previewVideoUrl"
        :start="previewStart"
      />
      <iframe
        v-else-if="previewPdfUrl"
        :src="previewPdfUrl"
        class="pdf-frame"
        :title="previewTitle"
      />
    </el-drawer>
  </div>
</template>

<style scoped>
/* ========== 三栏骨架 ========== */
.chat-layout {
  display: grid;
  grid-template-columns: var(--app-sidebar-w) minmax(0, 1fr) var(--app-citation-w);
  height: calc(100vh - var(--app-header-h));
  background: var(--app-bg);
}

/* ========== 左栏 ========== */
.sidebar {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 16px 12px;
  background: var(--app-surface);
  border-right: 1px solid var(--app-border);
  min-height: 0;
}

.new-chat {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 38px;
  border: 1px dashed var(--app-border-strong);
  border-radius: var(--app-r);
  background: transparent;
  color: var(--app-text-2);
  font-size: 13px;
  cursor: pointer;
  transition: all var(--app-dur) var(--app-ease);
}

.new-chat:hover {
  border-color: var(--app-primary);
  color: var(--app-primary);
  background: var(--app-primary-weak);
}

.conv-list {
  flex: 1;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin-top: 4px;
}

.conv-item {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  padding: 8px 10px;
  border: none;
  border-radius: var(--app-r-sm);
  background: transparent;
  text-align: left;
  cursor: pointer;
  transition: background-color var(--app-dur) var(--app-ease);
}

.conv-item:hover {
  background: var(--app-surface-2);
}

.conv-item.active {
  background: var(--app-primary-weak);
}

.conv-title {
  font-size: 13px;
  color: var(--app-text);
  width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.conv-item.active .conv-title {
  color: var(--app-primary);
  font-weight: 500;
}

.conv-time {
  font-size: 11px;
  color: var(--app-text-3);
}

.sidebar-empty {
  margin: 24px 0;
  text-align: center;
  font-size: 12px;
  color: var(--app-text-3);
}

.sidebar-foot {
  padding-top: 8px;
  border-top: 1px solid var(--app-border);
}

.ghost-btn {
  width: 100%;
  padding: 8px;
  border: none;
  border-radius: var(--app-r-sm);
  background: transparent;
  color: var(--app-text-2);
  font-size: 13px;
  cursor: pointer;
  transition: background-color var(--app-dur) var(--app-ease);
}

.ghost-btn:hover {
  background: var(--app-surface-2);
}

/* ========== 中栏 ========== */
.conversation {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}

.conv-header {
  padding: 18px 32px 10px;
  display: flex;
  justify-content: center;
}

.conv-title-wrap {
  width: 100%;
  max-width: var(--app-content-max);
}

.conv-title-wrap h1 {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  color: var(--app-text);
}

.conv-sub {
  font-size: 12px;
  color: var(--app-text-3);
}

.messages {
  flex: 1;
  overflow-y: auto;
  padding: 12px 32px 8px;
  scroll-behavior: smooth;
}

.msg-group {
  max-width: var(--app-content-max);
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 18px;
  padding-bottom: 8px;
}

.msg-row {
  display: flex;
  transition: opacity var(--app-dur) var(--app-ease);
}

.msg-row.user {
  justify-content: flex-end;
}

.msg-row.assistant {
  justify-content: flex-start;
}

.bubble {
  max-width: 84%;
  padding: 12px 16px;
  font-size: 14.5px;
  line-height: 1.75;
  border-radius: var(--app-r-lg);
  transition:
    background-color var(--app-dur) var(--app-ease),
    box-shadow var(--app-dur) var(--app-ease);
}

/* 用户：主色实底，白字，右下角收角 */
.msg-row.user .bubble {
  background: var(--app-primary);
  color: #fff;
  border-bottom-right-radius: 6px;
  box-shadow: 0 2px 10px rgba(51, 112, 255, 0.25);
}

/* 助手：纯表面色，无边框，仅靠极轻的投影区分层级 */
.msg-row.assistant .bubble {
  background: var(--app-surface);
  color: var(--app-text);
  border-bottom-left-radius: 6px;
  box-shadow: var(--app-shadow-sm);
}

/* 选中某条消息时，给个非常轻的主色描边，提示"右栏在看这条" */
.msg-row.selected .bubble {
  box-shadow: 0 0 0 1px var(--app-primary), var(--app-shadow-sm);
}

.content {
  white-space: pre-wrap;
  word-break: break-word;
}

/* 流式光标：细竖线闪烁，比方块更接近现代产品的表达 */
.caret {
  display: inline-block;
  width: 2px;
  height: 1em;
  margin-left: 2px;
  vertical-align: -2px;
  background: currentColor;
  animation: blink 1s steps(2, start) infinite;
}

@keyframes blink {
  to {
    opacity: 0;
  }
}

.source-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px dashed var(--app-border);
}

.source-label {
  font-size: 12px;
  color: var(--app-text-3);
}

.source-chip {
  padding: 2px 8px;
  border: none;
  border-radius: var(--app-r-full);
  background: var(--app-surface-2);
  color: var(--app-text-2);
  font-size: 12px;
  cursor: pointer;
  transition: all var(--app-dur) var(--app-ease);
}

.source-chip:hover {
  background: var(--app-primary-weak);
  color: var(--app-primary);
}

.refused {
  margin-top: 8px;
  font-size: 12px;
  color: #d48a00;
}

.meta {
  margin-top: 8px;
  font-size: 11px;
  color: var(--app-text-3);
}

/* 消息入场：淡入 + 轻微上移，时长压到 0.28s，不拖沓 */
.msg-enter-from {
  opacity: 0;
  transform: translateY(8px);
}

.msg-enter-active {
  transition:
    opacity var(--app-dur-slow) var(--app-ease),
    transform var(--app-dur-slow) var(--app-ease);
}

/* ========== 空态 ========== */
.empty {
  max-width: var(--app-content-max);
  margin: 8vh auto 0;
  text-align: center;
}

.empty-orb {
  width: 56px;
  height: 56px;
  margin: 0 auto 16px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  color: var(--app-primary);
  background: var(--app-primary-weak);
}

.empty h2 {
  margin: 0 0 6px;
  font-size: 17px;
  font-weight: 600;
  color: var(--app-text);
}

.empty p {
  margin: 0 0 20px;
  font-size: 13px;
  color: var(--app-text-3);
}

.examples {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
}

.example {
  padding: 7px 14px;
  border: 1px solid var(--app-border);
  border-radius: var(--app-r-full);
  background: var(--app-surface);
  color: var(--app-text-2);
  font-size: 12.5px;
  cursor: pointer;
  transition: all var(--app-dur) var(--app-ease);
}

.example:hover {
  border-color: var(--app-primary);
  color: var(--app-primary);
  transform: translateY(-1px);
}

/* ========== 输入区 ========== */
.composer {
  padding: 8px 32px 18px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
}

.composer-box {
  width: 100%;
  max-width: var(--app-content-max);
  display: flex;
  align-items: flex-end;
  gap: 8px;
  padding: 8px 8px 8px 14px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-r-lg);
  box-shadow: var(--app-shadow-sm);
  transition:
    border-color var(--app-dur) var(--app-ease),
    box-shadow var(--app-dur) var(--app-ease);
}

/* 聚焦时给一圈主色光晕，这是"能输入"的最强提示 */
.composer-box:focus-within {
  border-color: var(--app-primary);
  box-shadow: 0 0 0 3px var(--app-primary-weak);
}

.composer-box textarea {
  flex: 1;
  border: none;
  outline: none;
  resize: none;
  background: transparent;
  color: var(--app-text);
  font: inherit;
  font-size: 14px;
  line-height: 1.6;
  max-height: 160px;
  padding: 6px 0;
}

.composer-box textarea::placeholder {
  color: var(--app-text-3);
}

.icon-btn {
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  display: grid;
  place-items: center;
  border: none;
  border-radius: var(--app-r-sm);
  cursor: pointer;
  transition: all var(--app-dur) var(--app-ease);
}

.icon-btn.send {
  background: var(--app-primary);
  color: #fff;
}

.icon-btn.send:hover:not(:disabled) {
  background: var(--app-primary-hover);
}

.icon-btn.send:disabled {
  background: var(--app-surface-2);
  color: var(--app-text-3);
  cursor: not-allowed;
}

.icon-btn.stop {
  background: var(--app-surface-2);
  color: var(--app-text-2);
}

.icon-btn.stop:hover {
  background: var(--app-surface-3);
}

.composer-hint {
  margin: 0;
  font-size: 11.5px;
  color: var(--app-text-3);
}

/* ========== 右栏 ========== */
.citations {
  display: flex;
  flex-direction: column;
  background: var(--app-surface);
  border-left: 1px solid var(--app-border);
  min-height: 0;
}

.panel-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 18px 18px 12px;
  font-size: 13px;
  font-weight: 600;
  color: var(--app-text);
}

.panel-count {
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: var(--app-r-full);
  background: var(--app-surface-2);
  color: var(--app-text-2);
  font-size: 11px;
  font-weight: 500;
  display: grid;
  place-items: center;
}

.panel-body {
  flex: 1;
  overflow-y: auto;
  padding: 0 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.citation-card {
  width: 100%;
  text-align: left;
  padding: 10px 12px;
  border: 1px solid var(--app-border);
  border-radius: var(--app-r);
  background: var(--app-surface);
  cursor: pointer;
  transition: all var(--app-dur) var(--app-ease);
}

.citation-card:hover {
  border-color: var(--app-primary);
  box-shadow: var(--app-shadow-sm);
  transform: translateY(-1px);
}

.citation-top {
  display: flex;
  align-items: center;
  gap: 6px;
}

.citation-idx {
  width: 18px;
  height: 18px;
  border-radius: 6px;
  background: var(--app-primary-weak);
  color: var(--app-primary);
  font-size: 11px;
  font-weight: 600;
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.citation-doc {
  font-size: 12.5px;
  color: var(--app-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.citation-meta {
  display: flex;
  justify-content: space-between;
  margin-top: 6px;
  font-size: 11px;
  color: var(--app-text-3);
}

.score {
  color: var(--app-text-2);
}

/* 相关度条：长度表示余弦相似度，暗色下也清晰 */
.score-bar {
  margin-top: 6px;
  height: 3px;
  border-radius: var(--app-r-full);
  background: var(--app-surface-2);
  overflow: hidden;
}

.score-bar i {
  display: block;
  height: 100%;
  background: var(--app-primary);
  border-radius: var(--app-r-full);
  transition: width var(--app-dur-slow) var(--app-ease);
}

.panel-empty {
  margin: 24px 6px;
  font-size: 12px;
  line-height: 1.8;
  color: var(--app-text-3);
}

/* ========== 抽屉 ========== */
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
  color: var(--app-primary);
  text-decoration: none;
}

.drawer-link:hover {
  text-decoration: underline;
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

/* ========== 响应式：窄屏依次收起右栏、左栏 ========== */
@media (max-width: 1280px) {
  .chat-layout {
    grid-template-columns: var(--app-sidebar-w) minmax(0, 1fr);
  }
  .citations {
    display: none;
  }
}

@media (max-width: 960px) {
  .chat-layout {
    grid-template-columns: minmax(0, 1fr);
  }
  .sidebar {
    display: none;
  }
  .messages,
  .composer {
    padding-left: 16px;
    padding-right: 16px;
  }
}
</style>
