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
import { watch, computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'

import { askStream, deleteConversation, listConversations, listMessages } from '@/api/chat'
import type { DocumentItem, Conversation, SourceRef } from '@/api/types'
import {defineAsyncComponent} from 'vue'
const AnswerBody=defineAsyncComponent(()=>import('@/components/AnswerBody.vue'))
const mode=ref('qa')
import SourceReader from '@/components/SourceReader.vue'
import { listDocuments } from '@/api/course'
import { courses } from '@/composables/workspace'
import {http} from '@/api/client'
import { currentUser,isTeacher } from '@/composables/auth'
import {
  formatLocation,
  formatLocationShort,
  shortDocName,
} from '@/utils/location'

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
const courseName = computed(() => courses.value.find(c => c.id === courseId.value)?.name ?? '本课程')
const files=ref<DocumentItem[]>([])
const selected=ref<number[]>([])
const chunk=ref<string>()
const position=ref<number>()
const focusLabel=computed(()=>{
  const name=files.value.find(d=>d.id===selected.value[0])?.filename||'指定资料'
  return name+(chunk.value?' · 片段 '+(Number(chunk.value.split(':')[1])+1):' · 第 '+position.value+' 页')
})
function changeRange(){
  chunk.value=undefined
  position.value=undefined
  resetToNewChat()
}
function applyLink(){
  if(streaming.value)return
  startNew()
  const q=route.query
  if(typeof q.chunk==='string'){
    chunk.value=q.chunk
    selected.value=[Number(q.chunk.split(':')[0])]
  }else if(q.doc && q.position!=null){
    selected.value=[Number(q.doc)]
    position.value=Number(q.position)
  }
  if(chunk.value||position.value!=null)input.value='请讲解这部分的核心知识点。'
  const excerpt=window.history.state?.readerSelection
  if(position.value!=null && typeof excerpt==='string' && excerpt){
    input.value='请结合本页上下文解释“'+excerpt.slice(0,400)+'”。'
    nextTick(autoGrow)
  }
  if(typeof q.topic==='string')input.value='请结合课件举例讲解：'+q.topic.slice(0,80)
}
watch(()=>route.fullPath,()=>{if(route.path.endsWith('/chat'))applyLink()})
const chapters = ref<string[]>([])
const examples = computed(() => {
  const subject = chapters.value[0] || courseName.value
  const next = chapters.value[1] || subject
  return isTeacher.value ? [
    '梳理《' + subject + '》的教学重点',
    '为《' + next + '》设计一个课堂案例',
    '讲解《' + subject + '》时有哪些易混概念？',
  ] : [
    '《' + subject + '》有哪些核心概念？',
    '请结合例子讲解《' + next + '》',
    '如何复习《' + subject + '》？',
  ]
})

const messages = ref<ChatMessage[]>([])
const conversations = ref<Conversation[]>([])
const input = ref('')
const streaming = ref(false)
const historyOpen = ref(false)
const conversationId = ref<number | null>(null)
const readOnly = computed(() =>
  conversations.value.some(c => c.id === conversationId.value && c.read_only),
)
const listRef = ref<HTMLDivElement | null>(null)
const inputRef = ref<HTMLTextAreaElement | null>(null)
const activeIndex = ref<number | null>(null)

// ---- 原文预览抽屉 ----
const preview=ref<SourceRef>()
let controller: AbortController | null = null

// 保留模型原始编号。检索候选只有在正文确实标注时才列为引用。
function citedSources(m: ChatMessage) {
  const refs = new Set(Array.from(m.content.matchAll(/\[(\d+)\]/g), match => Number(match[1])))
  return m.sources.map((s, index) => ({ ...s, refNumber: index + 1 }))
    .filter(s => refs.has(s.refNumber))
}

const activeMessage = computed(() => messages.value[activeIndex.value ?? messages.value.length - 1])
const activeSources = computed(() => activeMessage.value ? citedSources(activeMessage.value) : [])

async function scrollToBottom(smooth = false) {
  await nextTick()
  const el = listRef.value
  if (!el) return
  el.scrollTo({ top: el.scrollHeight, behavior: smooth ? 'smooth' : 'auto' })
}

function shortTime(iso: string): string {
  return iso.slice(5, 16).replace('T', ' ')
}

const filter=ref('')
const visibleList=computed(()=>conversations.value.filter(c=>c.title.toLowerCase().includes(filter.value.trim().toLowerCase())))
const savedKey='answers:'+currentUser()?.id+':'+courseId.value
const saved=ref<ChatMessage[]>(JSON.parse(localStorage.getItem(savedKey)||'[]'))
const showSaved=ref(false)
function pin(m:ChatMessage){
  saved.value=saved.value.some(x=>x.content===m.content)?saved.value.filter(x=>x.content!==m.content):[m,...saved.value].slice(0,30)
  localStorage.setItem(savedKey,JSON.stringify(saved.value))
}
async function rename(c:Conversation){
  try{
    const {value}=await ElMessageBox.prompt('输入新标题','重命名',{inputValue:c.title,inputPattern:/^(?=.{1,80}$).*\S.*$/,inputErrorMessage:'请输入 1 至 80 个字符'})
    await http.patch('/conversations/'+c.id,{title:value})
    await loadConversations()
  }catch(e){if(e instanceof Error)ElMessage.error(e.message)}
}
function markdown(m:ChatMessage){
  return m.content+'\n\n'+citedSources(m).map(s=>'['+s.refNumber+'] '+s.doc_name+' · '+formatLocation(s)).join('\n')
}
async function copy(m:ChatMessage){
  try{await navigator.clipboard.writeText(markdown(m));ElMessage.success('已复制回答及出处')}
  catch{ElMessage.warning('请手动选择回答复制')}
}
function download(){
  const text=messages.value.map(m=>'## '+(m.role==='user'?'提问':'回答')+'\n\n'+markdown(m)).join('\n\n')
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([text],{type:'text/markdown'}))
  a.download=courseName.value+'-问答.md'
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
function retry(i:number){
  const text=messages.value[i-1]?.content
  if(!text||streaming.value||readOnly.value)return
  resetToNewChat()
  input.value=text
  void send()
}
async function loadConversations() {
  try {
    conversations.value = await listConversations(courseId.value)
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
}

async function openConversation(id: number) {
  historyOpen.value = false
  if (streaming.value) return
  try {
    const history = await listMessages(id)
    messages.value = history.map((m) => ({
      role: m.role,
      content: m.content,
      sources: m.sources ?? [],
      refused: m.role === 'assistant' && m.sources === null,
      latency: m.latency_ms ?? undefined,
    }))
    const scope=conversations.value.find(c=>c.id===id)?.scope
    selected.value=scope?.document_ids??[]
    chunk.value=scope?.chunk_id
    position.value=scope?.position
    input.value=''
    conversationId.value = id
    activeIndex.value = null
    scrollToBottom()
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
}

function startNew() {
  historyOpen.value = false
  if (streaming.value) return
  selected.value=[]
  changeRange()
  activeIndex.value = null
  input.value = ''
  nextTick(() => inputRef.value?.focus())
}

/** 点击气泡：右栏切到这条消息的引用 */
function selectMessage(index: number) {
  activeIndex.value = index
}

/** 点正文里的 [n]：打开对应出处 */
function openCitation(m: ChatMessage, ref: number) {
  const s = m.sources[ref - 1]
  if (s) openSource(s)
}

function openSource(source: SourceRef) {
  const docId = source.document_id ?? Number(String(source.chunk_id).split(':', 1)[0])
  if (!docId || Number.isNaN(docId)) {
    ElMessage.warning('这条引用缺少文档信息，无法打开原文')
    return
  }

  preview.value={...source,document_id:docId}
}

function autoGrow() {
  const el = inputRef.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 160)}px`
}

async function send() {
  const text = input.value.trim() || (mode.value==='summary'?'总结所选资料的核心内容':'')
  if (!text || streaming.value || readOnly.value) return

  messages.value.push({ role: 'user', content: text, sources: [] })
  messages.value.push({ role: 'assistant', content: '', sources: [] })
  const assistant = messages.value[messages.value.length - 1]!
  activeIndex.value = null

  input.value = ''
  await nextTick()
  autoGrow()

  streaming.value = true
  scrollToBottom()

  controller = new AbortController()

  try {
    await askStream(
      { mode:mode.value,document_ids:selected.value.length?selected.value:undefined,chunk_id:chunk.value,position:position.value,query: text, course_id: courseId.value, conversation_id: conversationId.value },
      {
        onSources: (sources) => {
          assistant.sources = sources
        },
        onDelta: (delta) => {
          assistant.content += delta
          scrollToBottom()
        },
        onDone: (info) => {
          if(info.answer)assistant.content=info.answer
          assistant.refused = info.refused
          if (info.refused) assistant.sources = []
          assistant.latency = info.latency_ms
          conversationId.value = info.conversation_id
        },
      },
      controller.signal,
    )
  } catch (e) {
    if ((e as Error).name === 'AbortError') {
      assistant.content += '\n\n（已停止生成，内容可能不完整）'
    } else {
      if(assistant.content)assistant.content += '\n\n（回答中断，内容可能不完整）'
      ElMessage.error((e as Error).message)
      if (!assistant.content) assistant.content='本次生成失败，可在新对话中重试。'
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

/**
 * 删除一个会话。
 *
 * 如果删的正是当前打开的会话，要顺手把主区域清空回到"新对话"状态——
 * 否则页面还显示着已经不存在了的对话，再提问会 404。
 */
async function removeConversation(c: Conversation) {
  try {
    await ElMessageBox.confirm(
      `将删除会话「${c.title}」及其全部问答记录，不可恢复。`,
      '删除会话',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }

  try {
    await deleteConversation(c.id)
    if (conversationId.value === c.id) resetToNewChat()
    await loadConversations()
    ElMessage.success('已删除')
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
}

/** 回到"新对话"：清空消息、清空引用面板、取消当前会话绑定 */
function resetToNewChat() {
  conversationId.value = null
  messages.value = []
  activeIndex.value = null
}

function onEnter() {
  send()
}

onMounted(async () => {
  void listDocuments(courseId.value).then(docs => {
    files.value=docs.filter(d=>d.status==="indexed")
    chapters.value = docs.filter(d => d.status === 'indexed').slice(0, 2)
      .map(d => d.filename.replace(/\.[^.]+$/, '').slice(0, 45))
  }).catch(() => { chapters.value = [] })
  await loadConversations()
  applyLink()
  // 从学情监控页点「查看」进来时带着 ?conversation=N，直接打开那条会话
  const target = route.query.conversation
  if (typeof target === 'string' && target) {
    await openConversation(Number(target))
  }
  nextTick(() => inputRef.value?.focus())
})

onUnmounted(() => controller?.abort())
</script>

<template>
  <div class="chat-layout">
    <!-- ========== 左栏：会话历史 ========== -->
    <button v-if="historyOpen" class="history-mask" aria-label="关闭历史记录" @click="historyOpen=false"/>
    <aside class="sidebar" :class="{ expanded: historyOpen }" @keydown.esc="historyOpen=false">
      <button class="new-chat" @click="startNew">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
          <path d="M12 5v14M5 12h14" />
        </svg>
        新对话
      </button>

      <el-input v-model="filter" placeholder="搜索会话标题" clearable/>
      <el-button text @click="showSaved=true">收藏回答 · {{saved.length}}</el-button>
      <el-dialog v-model="showSaved" title="本机收藏" append-to-body width="min(90vw,720px)">
        <p v-if="!saved.length">暂未收藏回答</p>
        <section v-for="m in saved" :key="m.content"><AnswerBody :content="m.content" :sources="m.sources" @cite="openCitation(m,$event)"/><el-button text @click="pin(m)">取消收藏</el-button></section>
      </el-dialog>
      <div class="conv-list">
        <div
          v-for="c in visibleList"
          :key="c.id"
          class="conv-row"
          :class="{ active: c.id === conversationId }"
        >
          <button type="button" class="conv-item" @click="openConversation(c.id)">
            <span class="conv-title">{{ c.title }}</span>
            <span class="conv-time">{{ c.read_only ? '学生 · 只读 · ' : '' }}{{ shortTime(c.created_at) }}</span>
          </button>
          <button v-if="!c.read_only" class="conv-del" title="重命名" @click="rename(c)">✎</button>
          <!-- 删除入口：平时隐藏，悬停该行才出现，避免侧栏太吵 -->
          <button
            type="button"
            v-if="!c.read_only"
            class="conv-del"
            title="删除这个会话"
            @click.stop="removeConversation(c)"
          >
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
              <path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14" />
            </svg>
          </button>
        </div>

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
        <el-button class="show-history" @click="historyOpen=true">历史会话</el-button>
        <div class="conv-title-wrap">
          <h1>{{ isTeacher ? 'AI 教学助手' : '课程问答' }}</h1>
          <span class="conv-sub">基于本课程资料作答，回答均标注出处</span>
        </div>
        <el-button v-if="messages.length&&!streaming&&!readOnly" text @click="download">导出 Markdown</el-button>
      </header>

      <div ref="listRef" class="messages">
        <!-- 空态：不要用 el-empty，那个插画太"组件库味"，自己画一个轻的 -->
        <div v-if="messages.length === 0 && !readOnly" class="empty">
          <div class="empty-orb">
            <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
              <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
            </svg>
          </div>
          <h2>{{ isTeacher ? '结合课件准备下一堂课' : '就这门课的资料提个问题' }}</h2>
          <p>{{ courseName }} · {{ isTeacher ? '备课参考，请核对原文' : '选择示例填入问题，可修改后发送' }}</p>
          <div class="examples">
            <button v-for="item in examples" :key="item" class="example"
              @click="input = item; inputRef?.focus()">{{ item }}</button>
          </div>
        </div>

        <TransitionGroup v-else name="msg" tag="div" class="msg-group">
          <div
            v-for="(m, i) in messages"
            :key="i"
            class="msg-row"
            :class="[m.role, { selected: activeIndex === i && m.sources.length }]"
            @click="m.role === 'assistant' && selectMessage(i)"
          >
            <div class="bubble">
              <!-- 回答正文：把 [1][2] 拆成可点的引用标记，
                   读到哪里想核对，直接点那个编号即可 -->
              <div class="content">
                <span v-if="m.role==='user'">{{m.content}}</span>
                <AnswerBody v-else :content="m.content" :sources="m.sources" @cite="openCitation(m,$event)"/>
                <span
                  v-if="m.role === 'assistant' && streaming && i === messages.length - 1"
                  class="caret"
                />
              </div>

              <div v-if="m.role==='assistant'&&!streaming&&!readOnly" class="actions">
                <el-button text size="small" @click="copy(m)">复制</el-button>
                <el-button text size="small" @click="pin(m)">{{saved.some(x=>x.content===m.content)?'取消收藏':'收藏'}}</el-button>
                <el-button text size="small" @click="retry(i)">新对话重试</el-button>
                <el-button v-if="!m.refused&&i===messages.length-1" text size="small" @click="input='其中有哪些易混淆的概念？';inputRef?.focus()">追问易混点</el-button>
              </div>
              <!-- 出处只放小标签，详细列表在右栏。
                   标签里带上文档简称，否则五个「第21页」并排看不出是哪份课件。 -->
              <div v-if="m.sources.length && citedSources(m).length" class="source-row">
                <span class="source-label">出处</span>
                <button
                  v-for="s in citedSources(m)"
                  :key="s.chunk_id"
                  type="button"
                  class="source-chip"
                  :title="`《${s.doc_name}》${formatLocation(s)}`"
                  @click.stop="openSource(s)"
                >
                  [{{ s.refNumber }}] {{ shortDocName(s.doc_name) }} · {{ formatLocationShort(s) }}
                </button>
              </div>

              <div v-if="m.refused" class="refused">未获得可核对的回答</div>
              <div v-if="m.latency" class="meta">{{ (m.latency / 1000).toFixed(1) }}s</div>
            </div>
          </div>
        </TransitionGroup>
      </div>

      <!-- 输入区 -->
      <div v-if="readOnly" class="composer">
        <el-tag type="info">学生会话 · 只读</el-tag>
        <el-button link type="primary" @click="router.push(`/courses/${courseId}/analytics`)">
          返回学情监控
        </el-button>
      </div>
      <div v-else class="composer">
        <div class="scope-bar">
          <el-select v-model="mode" aria-label="回答模式" :disabled="streaming" style="width:106px">
            <el-option v-for="(label,k) in {qa:'问答',explain:'讲解',compare:'对比',summary:'总结'}" :key="k" :value="k" :label="label"/>
          </el-select>
          <el-tag v-if="chunk||position!=null" :closable="!streaming" @close="changeRange">{{focusLabel}}</el-tag>
          <el-select v-else v-model="selected" multiple collapse-tags collapse-tags-tooltip clearable filterable :disabled="streaming" placeholder="全部已索引课件" aria-label="问答范围" style="max-width:340px" @change="changeRange">
            <el-option v-for="f in files" :key="f.id" :value="f.id" :label="f.filename"/>
          </el-select>
          <small>切换范围将开启新对话</small>
        </div>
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
            :disabled="!input.trim()&&mode!=='summary'"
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
            v-for="s in activeSources"
            :key="s.chunk_id"
            type="button"
            class="citation-card"
            @click="openSource(s)"
          >
            <div class="citation-top">
              <span class="citation-idx">{{ s.refNumber }}</span>
              <span class="citation-doc">{{ s.doc_name }}</span>
            </div>
            <div class="citation-meta">
              <span>{{ formatLocation(s) }}</span>
              <span class="score">{{s.score===0?'指定原文':'相似度 '+s.score.toFixed(3)}}</span>
            </div>

            <!-- 原文片段：回答到底依据了哪段话，用户可以自己判读 -->
            <p v-if="s.text" class="citation-text">{{ s.text }}</p>
            <p v-else class="citation-text muted">（历史消息未保存原文片段）</p>

            <!-- 相关度条：让"为什么引用这一页"变得可见 -->
            <div v-if="s.score>0" class="score-bar"><i :style="{ width: `${Math.min(s.score, 1) * 100}%` }" /></div>
          </button>
        </template>

        <p v-else-if="activeMessage?.refused" class="panel-empty">本次未找到足够依据，没有可引用的资料。</p>
        <p v-else-if="activeMessage?.sources.length && !streaming" class="panel-empty">本次回答未标注有效出处，请核对课件原文。</p>
        <p v-else class="panel-empty">提问后，回答引用的资料页会显示在这里，点击可直接打开原文。</p>
      </div>
    </aside>

    <!-- 原文预览：PDF 用内嵌查看器，视频用播放器并跳到引用时间点 -->
    <SourceReader v-if="preview" :course="courseId" :doc="preview.document_id!" :position="preview.location_value ?? preview.page_no" :video="preview.location_type==='time'" :title="preview.doc_name" :text="preview.text" @close="preview=undefined"/>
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
  flex: 1;
  min-width: 0;
  transition: background-color var(--app-dur) var(--app-ease);
}

/* 行容器负责 hover 高亮和"删除按钮出现在右侧" */
.conv-row {
  position: relative;
  display: flex;
  align-items: stretch;
  border-radius: var(--app-r-sm);
}

.conv-row:hover {
  background: var(--app-surface-2);
}

.conv-row.active {
  background: var(--app-primary-weak);
}

/* 删除按钮：默认透明，悬停该行才显现，避免侧栏视觉噪音 */
.conv-del {
  position: absolute;
  right: 6px;
  top: 50%;
  transform: translateY(-50%);
  display: flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  padding: 0;
  border: none;
  border-radius: var(--app-r-sm);
  background: transparent;
  color: var(--app-text-3);
  opacity: 0;
  cursor: pointer;
  transition: opacity var(--app-dur) var(--app-ease), color var(--app-dur) var(--app-ease);
}

.conv-row:hover .conv-del {
  opacity: 1;
}

.conv-del:hover {
  color: var(--el-color-danger);
  background: var(--el-color-danger-light-9);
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

/* 悬停时给删除按钮让出位置，标题不至于被盖住 */
.conv-row:hover .conv-title {
  padding-right: 22px;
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
  /* 标签里现在有文档简称，别让它被挤成两行 */
  white-space: nowrap;
  transition: all var(--app-dur) var(--app-ease);
}

.source-chip:hover {
  background: var(--app-primary-weak);
  color: var(--app-primary);
}

/* 正文里的 [n]：看起来像上标标记，点开就是对应出处 */
.cite-inline {
  padding: 0 4px;
  min-width: 24px;
  min-height: 24px;
  border: none;
  background: transparent;
  color: var(--app-primary);
  font: inherit;
  font-size: 0.86em;
  vertical-align: baseline;
  line-height: 1.35;
  cursor: pointer;
  border-radius: 3px;
  transition: background var(--app-dur) var(--app-ease);
}

.cite-inline:hover {
  background: var(--app-primary-weak);
  text-decoration: underline;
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
.scope-bar{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-bottom:8px;color:var(--el-text-color-secondary)}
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

/* 原文片段：默认三行，超出省略——面板要能一屏看到多条引用 */
.citation-text {
  margin: 8px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--app-text-2);
  text-align: left;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.citation-text.muted {
  color: var(--app-text-3);
  font-style: italic;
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
.show-history,.history-mask {display:none}
@media (max-width: 1360px) {
  .chat-layout {
    grid-template-columns: var(--app-sidebar-w) minmax(0, 1fr);
  }
  .citations {
    display: none;
  }
}

@media (max-width: 1060px) {
  .show-history {display:inline-flex}
  .history-mask {display:block;position:fixed;inset:0;z-index:1030;background:#14214166;border:none}
  .sidebar.expanded {display:flex;position:fixed;inset:0 auto 0 0;z-index:1040;width:min(300px,85vw)}
  .conv-sub {display:none}
  .conv-header {gap:10px}
  .chat-layout {height:calc(100dvh - var(--app-header-h))}
  .chat-layout {
    grid-template-columns: minmax(0, 1fr);
  }
  .sidebar {
    display: none;
  }
  .messages,
  .scope-bar{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-bottom:8px;color:var(--el-text-color-secondary)}
.composer {
    padding-left: 16px;
    padding-right: 16px;
  }
}
</style>
