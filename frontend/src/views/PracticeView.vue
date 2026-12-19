<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { http } from '@/api/client'
import { getCourse, listDocuments } from '@/api/course'
import type { DocumentItem } from '@/api/types'
import { currentUser } from '@/composables/auth'
import { formatSeconds } from '@/utils/location'
import SourceReader from '@/components/SourceReader.vue'
import { EditPen, Clock, CircleCheck, List, ChatLineSquare, MagicStick } from '@element-plus/icons-vue'

const kinds = { single: '单选题', judge: '判断题', short: '简答题' }
type Kind = keyof typeof kinds
interface Material {
  filename: string
  document_id: number
  location_type: 'page' | 'time'
  location_value: number
  text: string
}
interface Question {
  kind: Kind
  stem: string
  options: string[]
  answer?: string
  explanation?: string
  source?: Material
  response?: string
  points?: number
  feedback?: string
}
interface Summary {
  id: number
  scope: string
  difficulty: string
  created_at: string
  score: number | null
}
interface Paper extends Summary { questions: Question[] }

const route = useRoute()
const router = useRouter()
const courseId = Number(route.params.id)
const api = '/courses/' + courseId + '/practice'
const courseName = ref('')
const docs = ref<DocumentItem[]>([])
const history = ref<Summary[]>([])
const hasMore = ref(false)
function loadMore() {
  run('正在读取历史练习…', async () => {
    const before = history.value[history.value.length - 1]?.id
    const { data } = await http.get<Summary[]>(api, { params: { before } })
    history.value.push(...data)
    hasMore.value = data.length === 50
  })
}
function closePaper() {
  paper.value = undefined
  void router.replace({ query: route.query.doc ? { doc: route.query.doc } : {} })
}
watch(() => route.query.paper, id => {
  if (!id) paper.value = undefined
  else if (Number(id) !== paper.value?.id) open(Number(id))
})
const paper = ref<Paper>()
const plan = reactive({ document_id: Number(route.query.doc) || 0, difficulty: '基础', single: 2, judge: 2, short: 1 })
const count = computed(() => plan.single + plan.judge + plan.short)
const answers = ref<string[]>([])
const completed = computed(() => answers.value.filter(a => a.trim()).length)
const graded = computed(() => paper.value?.score != null)
const busy = ref('')
const preview = ref<Material>()
function draftKey(id: number) {
  return ['practice', currentUser()?.id, courseId, id].join(':')
}

watch(answers, value => {
  if (paper.value && !graded.value) sessionStorage.setItem(draftKey(paper.value.id), JSON.stringify(value))
}, { deep: true })

async function run(label: string, action: () => Promise<void>) {
  if (busy.value) return
  busy.value = label
  try {
    await action()
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    busy.value = ''
  }
}

function show(data: Paper) {
  paper.value = data
  const key = draftKey(data.id)
  if (data.score !== null) sessionStorage.removeItem(key)
  const draft = JSON.parse(sessionStorage.getItem(key) || '[]')
  answers.value = data.questions.map((q, i) => q.response ?? draft[i] ?? '')
  const index = history.value.findIndex(h => h.id === data.id)
  if (index >= 0) history.value[index] = data
  else if (!history.value.length || data.id > history.value[0].id) history.value.unshift(data)
  if (Number(route.query.paper) !== data.id) {
    void router.replace({ query: { ...route.query, paper: String(data.id) } })
  }
  window.scrollTo(0, 0)
}

function generate() {
  run('正在根据课件出题…', async () => {
    const { data } = await http.post<Paper>(api, { ...plan, document_id: plan.document_id || null }, { timeout: 180000 })
    show(data)
  })
}

async function submit() {
  const active = paper.value
  if (!active || graded.value || busy.value) return
  const left = active.questions.length - completed.value
  try {
    await ElMessageBox.confirm((left ? '还有 ' + left + ' 道未答，将计为零分。' : '') + '交卷后无法修改答案。', '确认交卷', {
      confirmButtonText: '交卷并批改', cancelButtonText: '继续检查',
    })
  } catch { return }
  run('正在批改，请稍候…', async () => {
    const { data } = await http.post<Paper>(api + '/' + active.id + '/submit', { answers: answers.value }, { timeout: 180000 })
    show(data)
  })
}

function open(id: number) {
  run('正在读取练习…', async () => show((await http.get<Paper>(api + '/' + id)).data))
}

function choice(q: Question, i: number) {
  return q.kind === 'single' ? 'ABCD'[i] : q.options[i]
}

function original(m: Material) {
  if (!docs.value.some(d => d.id === m.document_id && d.filename === m.filename)) {
    ElMessage.warning('原课件已不可用，可查看下方保留的原文。')
    return
  }
  preview.value = m
}

onMounted(() => run('正在读取课件…', async () => {
  const [course, files, past] = await Promise.all([getCourse(courseId), listDocuments(courseId), http.get<Summary[]>(api)])
  courseName.value = course.name
  docs.value = files.filter(d => d.status === 'indexed')
  if (!docs.value.some(d => d.id === plan.document_id)) plan.document_id = 0
  history.value = past.data
  hasMore.value = past.data.length === 50
  if (route.query.paper) show((await http.get<Paper>(api + '/' + Number(route.query.paper))).data)
}))
</script>

<template>
  <div class="practice" v-loading="!!busy" :element-loading-text="busy">
    <nav>
      <el-button text @click="router.push('/courses/' + courseId)">← 返回资料</el-button>
      <span>{{ courseName }}</span>
      <el-button text type="primary" @click="router.push('/courses/' + courseId + '/learning')">错题与分析</el-button>
      <el-button v-if="paper" plain @click="closePaper">练习首页</el-button>
    </nav>
    <section v-if="!paper" class="layout">
      <main>
        <div class="intro">
          <el-icon><MagicStick/></el-icon>
          <div><h1>AI 智能练习</h1><p>按课件出题，交卷后查看逐题解析与原文出处。</p></div>
        </div>
        <h3>出题范围</h3>
        <el-select v-model="plan.document_id" aria-label="出题范围" size="large">
          <el-option label="全部已索引课件" :value="0" />
          <el-option v-for="d in docs" :key="d.id" :value="d.id" :label="d.filename" />
        </el-select>
        <h3>难度</h3>
        <el-radio-group v-model="plan.difficulty" class="levels">
          <el-radio-button v-for="(hint,level) in {基础:'概念理解',进阶:'辨析应用',挑战:'情境推理'}" :key="level" :value="level">
            <b>{{ level }}</b><small>{{ hint }}</small>
          </el-radio-button>
        </el-radio-group>
        <h3>题型与数量</h3>
        <div v-for="(label, kind) in kinds" :key="kind" class="row">
          <el-icon class="kind-icon"><component :is="kind==='short'?ChatLineSquare:kind==='judge'?CircleCheck:List"/></el-icon>
          <div class="kind-name">{{ label }} <small>{{ kind === 'short' ? 'AI 按要点给分' : '自动判分' }}</small></div>
          <el-input-number v-model="plan[kind]" :aria-label="label" :min="0" :max="kind === 'short' ? 3 : 8" :precision="0" :value-on-clear="0" />
        </div>
        <p v-if="!docs.length">暂无可用课件，请等待课件索引完成。</p>
        <p v-else-if="count < 1 || count > 10">请把总题量调整为 1 至 10 道。</p>
        <p v-else>每题 10 分，最终成绩换算为百分制。简答题评分供复习参考。</p>
        <el-button class="generate" size="large" type="primary" :disabled="!docs.length || !count || count > 10" @click="generate">
          <el-icon><EditPen/></el-icon>　生成练习 · {{ count }} 题
        </el-button>
      </main>
      <aside>
        <h2><el-icon><Clock/></el-icon> 我的练习 <small>已加载 {{ history.length }} 套</small></h2>
        <p v-if="!history.length">生成的练习会保存在这里，可以继续答题或回看解析。</p>
        <button v-for="h in history" :key="h.id" class="past row" @click="open(h.id)">
          <div>{{ h.scope }}<small>{{ h.difficulty }} · {{ h.created_at.slice(0,16).replace('T',' ') + '（北京时间）' }}</small></div>
          <strong>{{ h.score === null ? '继续答题' : h.score + ' 分' }}</strong>
        </button>
        <el-button v-if="hasMore" text type="primary" @click="loadMore">加载更多练习</el-button>
      </aside>
    </section>
    <section v-else class="sheet">
      <header>
        <div class="row">
          <div><h2>{{ paper.scope }}</h2><small>{{ paper.difficulty }} · 共 {{ paper.questions.length }} 题 · 每题 10 分</small></div>
          <strong v-if="graded" class="score">{{ paper.score }} 分</strong>
          <strong v-else>已答 {{ completed }}/{{ paper.questions.length }}</strong>
        </div>
        <el-progress v-if="!graded" :percentage="Math.round(completed * 100 / paper.questions.length)" :show-text="false" />
        <p v-else>满分 100 分 · {{ paper.questions.filter(q => q.points === 10).length }} 道满分题 · 简答题由 AI 评阅</p>
        <div class="index">
          <a v-for="(q,i) in paper.questions" :key="i" :href="'#item-' + i"
            :class="{ done: graded ? q.points === 10 : answers[i]?.trim(), missed: graded && q.points !== 10 }">{{ i+1 }}</a>
        </div>
      </header>
      <article v-for="(q,i) in paper.questions" :id="'item-' + i" :key="paper.id + '-' + i">
        <div class="row">
          <strong>{{ i+1 }} · {{ kinds[q.kind] }}</strong>
          <el-tag v-if="graded" :type="q.points === 10 ? 'success' : 'warning'">{{ q.points }} / 10 分</el-tag>
        </div>
        <h3>{{ q.stem }}</h3>
        <template v-if="q.kind === 'short'">
          <p v-if="graded" class="answer">我的回答 · {{ q.response || '未作答' }}</p>
          <el-input v-else v-model="answers[i]" type="textarea" :rows="4" maxlength="1500" show-word-limit placeholder="写下你的理解和依据" />
        </template>
        <label v-for="(opt,j) in q.options" :key="j" class="option"
          :class="{ chosen: answers[i] === choice(q,j), correct: graded && q.answer === choice(q,j) }">
          <input v-model="answers[i]" :name="'question-' + i" type="radio" :value="choice(q,j)" :disabled="graded" />
          <span>{{ q.kind === 'single' ? choice(q,j) + '. ' : '' }}{{ opt }}</span>
        </label>
        <div v-if="graded && q.source" class="review">
          <p v-if="q.kind !== 'short'">我的选择 · {{ q.response || '未作答' }}</p>
          <b>参考答案</b>　{{ q.answer }}
          <p v-if="q.feedback"><b>批改反馈</b>　{{ q.feedback }}</p>
          <p><b>解析</b>　{{ q.explanation }}</p>
          <button class="source" @click="original(q.source)">
            {{ q.source.filename }} · {{ q.source.location_type === 'time' ? formatSeconds(q.source.location_value) : '第 ' + q.source.location_value + ' 页' }} ↗
          </button>
          <details><summary>查看出题原文</summary>{{ q.source.text }}</details>
        </div>
      </article>
      <footer>
        <span>{{ graded ? '成绩已保存' : '未答题按零分计 · 草稿仅保留在当前标签页' }}</span>
        <el-button v-if="graded" type="primary" @click="closePaper">再练一套</el-button>
        <el-button v-else type="primary" :disabled="!completed" @click="submit">交卷并批改</el-button>
      </footer>
    </section>
    <SourceReader v-if="preview" :course="courseId" :doc="preview.document_id" :position="preview.location_value" :video="preview.location_type==='time'" :title="preview.filename" :text="preview.text" @close="preview=undefined"/>
  </div>
</template>

<style scoped>
.practice { max-width: 1080px; min-height: 380px; margin: auto; padding: 20px; color: var(--app-text); line-height: 1.65; }
nav,.row,footer,.index,.option { display:flex; align-items:center; gap:12px }
nav { margin-bottom:20px; color:var(--app-text-2) }
nav span { flex:1 }
.layout { display:grid; grid-template-columns: minmax(0,1.6fr) minmax(0,1fr); align-items:start; gap:22px }
main,aside,header,article,footer { background:var(--app-surface); border:1px solid var(--app-border); border-radius:16px; padding:26px; min-width:0; overflow-wrap:anywhere }
h1,h2 { margin:0; font-size:21px }
h1 { font-size:26px }
h3 { font-size:16px; margin:22px 0 12px }
p,small,footer { color:var(--app-text-2); font-size:14px }
small { font-size:12px; display:block }
.row,footer { justify-content:space-between }
main .row,.past { padding:12px 0; border-bottom:1px solid var(--app-border) }
.generate { width:100%; margin-top:8px }
.past,.source { cursor:pointer; border:none; background:none; font:inherit; text-align:left; color:inherit }
.past { width:100%; font-size:14px; gap:8px }
.past:hover,.source,strong { color:var(--app-primary) }
strong { white-space:nowrap }
aside { max-height:75vh; overflow:auto }
.sheet { max-width:800px; margin:auto }
.score { font-size:30px }
.index { flex-wrap:wrap; margin-top:16px; gap:8px }
.index a { width:32px; text-align:center; border-radius:8px; background:var(--app-surface-2); color:var(--app-text-2); text-decoration:none }
.index .done { background:var(--app-primary); color:white }
.index .missed { background:var(--el-color-warning-light-9); color:var(--el-color-warning) }
.el-progress,article,footer { margin-top:16px }
article { scroll-margin-top:75px }
article h3 { margin:12px 0 18px }
.option { cursor:pointer; border:1px solid var(--app-border-strong); padding:12px; border-radius:10px; margin:8px 0; font-size:15px }
.chosen { background:var(--app-primary-weak); border-color:var(--app-primary) }
.correct { border-color:var(--el-color-success); background:var(--el-color-success-light-9) }
.review { background:var(--app-surface-2); padding:16px; border-radius:10px; font-size:14px; margin-top:18px }
.review p { color:inherit; margin:8px 0 }
.source { padding:0; overflow-wrap:anywhere }
details { font-size:13px; color:var(--app-text-2); margin-top:8px }
details,.answer { white-space:pre-wrap }
summary { cursor:pointer }
footer { position:sticky; bottom:8px; box-shadow:0 4px 16px #0001; padding:16px }
iframe { width:100%; height:100%; border:0 }
.practice{max-width:1200px;padding:22px 3% 40px}
nav{flex-wrap:wrap;gap:8px}
.intro,aside h2{display:flex;align-items:center;gap:12px}
.intro{margin:-26px -26px 20px;padding:24px 26px;background:var(--ai-gradient);color:white;border-radius:16px 16px 0 0}
.intro p{color:white;margin:2px 0 0;font-size:13px}
.intro>.el-icon,.kind-icon{flex-shrink:0;background:#ffffff28;border-radius:14px;width:50px;height:50px;font-size:26px}
.kind-icon{background:var(--app-primary-weak);color:var(--app-primary);width:40px;height:40px;font-size:20px}
.kind-name{margin-right:auto;font-size:15px}
.levels{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}
.levels :deep(.el-radio-button__inner){width:100%;border:1px solid var(--app-border-strong);border-radius:12px;box-shadow:none;line-height:1.5;padding:10px 0}
.levels :deep(.el-radio-button.is-active .el-radio-button__inner){background:var(--ai-gradient);color:white;border-color:transparent}
.levels small{color:inherit}
aside h2{font-size:17px}
aside h2 small{margin-left:auto}
aside h2 .el-icon{color:var(--app-primary)}
.past strong{background:var(--app-primary-weak);padding:4px 9px;border-radius:8px;font-size:13px}
.past div{overflow-wrap:anywhere;min-width:0}
.past small{margin-top:5px}
.past:hover{background:var(--app-surface-2)}
.generate{min-height:48px;font-weight:600}
@media(max-width:870px){ .layout { grid-template-columns:100% } .practice { padding:14px } main,aside,header,article { padding:16px } .intro{margin:-16px -16px 14px;padding:18px 16px}.el-input-number{width:126px} }
@media(max-width:480px){nav span{display:none}.layout main .row{gap:6px}.kind-icon{width:30px;height:32px}.intro>.el-icon{display:none}footer{flex-wrap:wrap} }
</style>
