<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { http } from '@/api/client'
import { getCourse, listDocuments } from '@/api/course'

import { formatSeconds } from '@/utils/location'
import SourceReader from '@/components/SourceReader.vue'

const kinds = { single: '单选题', judge: '判断题', short: '简答题' }
const states = ['未掌握', '部分掌握', '已掌握']
type Kind = keyof typeof kinds
interface Source {
  filename: string; document_id: number; text: string; location_type: string; location_value: number
}
interface Mistake {
  key: string; topic: string; day: string; streak: number; mastery: string; misses: number
  question: { stem: string; options: string[]; kind: Kind; answer: string; source: Source; explanation: string }
  result: { response: string; feedback: string; points: number }
}
interface Stats { score: number; count: number; rate: number }
interface Overview {
  sample: number; has_demo: boolean; errors: Mistake[]; overall: Stats
  topics: (Stats & { name: string })[]; daily: (Stats & { day: string })[]; types: Partial<Record<Kind, number>>
}
interface Advice { observation: string; steps: string[] }

const router = useRouter()
const route = useRoute()
const id = Number(route.params.id)
const root = '/courses/' + id
const api = '/courses/' + id + '/learning'
const title = ref('')
const files = ref(new Map<number,string>())
const data = ref<Overview>()
const tabs = ['错题本','学习分析','专项训练','学习诊断']
const keys = ['', 'analysis','training','report']
const section = computed({
  get: () => tabs[keys.indexOf(String(route.query.tab ?? ''))] ?? tabs[0],
  set: (name: string) => { router.replace({query:{tab:keys[tabs.indexOf(name)] || undefined}}) }
})
const topic = ref('')
const kind = ref('')
const status = ref(-1)
const busy = ref('')
const reports = ref<Record<string, Advice>>({})

const material = ref<Source>()
const pending = computed(() => data.value?.errors.filter(e => e.streak < 2) ?? [])
const filtered = computed(() => data.value?.errors.filter(e =>
  (!topic.value || topic.value === e.topic) && (!kind.value || e.question.kind === kind.value)
  && (status.value === -1 || e.mastery === states[status.value])) ?? [])
const weak = computed(() => data.value?.topics.filter(t => pending.value.some(e => e.topic === t.name)) ?? [])
const trend = computed(() => data.value?.daily.slice(-14) ?? [])
function point(i: number, value: number) {
  return [trend.value.length === 1 ? 160 : 24 + i * 272 / (trend.value.length - 1), 110 - value * .92]
}
const axes = computed(() => data.value?.topics.slice(0,6) ?? [])
function radar(i: number, rate: number) {
  const angle = 2 * Math.PI * i / axes.value.length
  return [140 + Math.sin(angle)*rate*.72, 100 - Math.cos(angle)*rate*.72]
}
function polygon(rate?: number) {
  return axes.value.map((t,i) => radar(i, rate ?? t.score).join(',')).join(' ')
}
function clearFilters() { topic.value = ''; kind.value = ''; status.value = -1 }
async function run(label: string, fn: () => Promise<void>) {
  if (busy.value) return
  busy.value = label
  try { await fn() } catch(e) { ElMessage.error((e as Error).message) }
  finally { busy.value = '' }
}
async function load(sample = 0) {
  data.value = (await http.get<Overview>(api, { params: { sample } })).data
  reports.value = {}
  clearFilters()
}
function train(mode: string, key?: string, name?: string) {
  run(mode === 'retry' ? '正在整理原题…' : 'AI 正在生成新题…', async () => {
    const res = await http.post(api + '/train', { mode, key, topic: name }, { timeout: 180000 })
    await router.push({ path: root + '/practice', query: { paper: res.data.id } })
  })
}
function diagnose(key?: string) {
  run('AI 正在分析作答记录…', async () => {
    reports.value[key ?? 'report'] = (await http.post<Advice>(api + '/diagnose', null,
      { params: { key, sample: data.value?.sample }, timeout: 180000 })).data
  })
}
function locate(m: Source) {
  if (files.value.get(m.document_id) !== m.filename) return ElMessage.warning('原课件已移除，可阅读留存的原文。')
  material.value = m

}
function ask(name: string) { router.push({path: root + '/chat', query: { topic: name }}) }
function focus(name: string) {
  clearFilters()
  topic.value = name
  section.value = '错题本'
  window.scrollTo(0,0)
}
onMounted(() => run('正在整理记录…', async () => {
  const [course, docs] = await Promise.all([getCourse(id), listDocuments(id)])
  title.value = course.name
  files.value = new Map(docs.map(d => [d.id, d.filename]))
  await load()
}))
</script>
<template>
  <main v-loading="!!busy" :element-loading-text="busy">
    <nav class="row">
      <el-button text @click="router.push(root)">← {{ title || '课程资料' }}</el-button>
      <div class="tools">
        <el-select v-if="data?.has_demo" :model-value="data.sample" style="width:160px" aria-label="学习档案"
          @change="(n:number) => run('切换中…', () => load(n))">
          <el-option label="我的真实记录" :value="0"/>
          <el-option v-for="n in 10" :key="n" :label="'模拟学生 ' + n" :value="n"/>
        </el-select>
        <el-button type="primary" @click="router.push(root + '/practice')">我的练习</el-button>
      </div>
    </nav>
    <template v-if="data">
      <el-alert v-if="data.sample" type="warning" :closable="false"
        :title="'模拟学生 ' + data.sample + ' · 只读演示，数据不计入个人成绩。切回我的真实记录即可训练。'"/>
      <h1>错题与学习分析</h1>
      <div class="stats">
        <section><small>累计作答</small><b>{{ data.overall.count }} 题</b></section>
        <section><small>平均得分 · 百分制</small><b>{{ data.overall.count ? data.overall.score : '—' }}</b></section>
        <section><small>待巩固</small><b>{{ pending.length }} 题</b></section>
        <section><small>已掌握</small><b>{{ data.errors.length - pending.length }} 题</b></section>
      </div>
      <el-tabs v-model="section">
        <el-tab-pane v-for="tab in tabs" :key="tab" :name="tab" :label="tab" />
      </el-tabs>
      <section v-if="!data.overall.count" class="empty">
        <h2>完成一次练习，开始记录学习进度</h2>
        <p>未得满分的题目会自动进入错题本。教师和学生分别保留自己的学习记录。</p>
        <el-button type="primary" @click="router.push(root + '/practice')">开始练习</el-button>
      </section>
      <template v-else-if="section === '错题本'">
        <div class="tools filters">
          <el-select v-model="topic" clearable placeholder="全部知识点" style="width:210px">
            <el-option v-for="name in new Set(data.errors.map(e=>e.topic))" :key="name" :label="name" :value="name"/>
          </el-select>
          <el-select v-model="kind" clearable placeholder="全部题型" style="width:140px">
            <el-option v-for="(label,k) in kinds" :key="k" :label="label" :value="k"/>
          </el-select>
          <el-select v-model="status" style="width:140px">
            <el-option label="全部状态" :value="-1"/>
            <el-option v-for="(label,i) in states" :key="label" :label="label" :value="i"/>
          </el-select>
          <small>共 {{ filtered.length }} 题 · 简答得部分分或重练一次满分为部分掌握，连续两次满分即掌握</small>
        </div>
        <section v-if="!filtered.length" class="empty">{{ data.errors.length ? '没有符合筛选条件的题目' : '已完成的练习全部满分，暂无错题。' }}</section>
        <section v-for="e in filtered" :key="e.key">
          <div class="row">
            <div class="tools">
              <el-tag :type="e.streak === 2 ? 'success' : e.mastery === '部分掌握' ? 'primary' : 'warning'">{{ e.mastery }}</el-tag>
              <strong>{{ e.topic }}</strong><small>{{ kinds[e.question.kind] }} · 错 {{ e.misses }} 次</small>
            </div>
            <small>最近错答 {{ e.day }}</small>
          </div>
          <h3>{{ e.question.stem }}</h3>
          <div v-if="e.question.kind === 'single'" class="options">
            <span v-for="(opt,i) in e.question.options" :key="i">{{ 'ABCD'[i] }}. {{ opt }}</span>
          </div>
          <div class="answer">最近错答 · {{ e.result.response || '未作答' }} （{{ e.result.points }}/10 分）</div>
          <details>
            <summary>参考答案与解析</summary>
            <b>{{ e.question.answer }}</b>
            <p>{{ e.question.explanation }}</p><p>{{ e.result.feedback }}</p>
            <blockquote>{{ e.question.source.text }}</blockquote>
          </details>
          <button v-if="e.question.source.document_id" class="link" @click="locate(e.question.source)">{{ e.question.source.filename }} ·
            {{ e.question.source.location_type === 'time' ? formatSeconds(e.question.source.location_value) : '第 ' + e.question.source.location_value + ' 页' }} ↗</button>
          <div class="tools">
            <template v-if="!data.sample">
              <el-button type="primary" plain @click="train('retry',e.key)">原题重练</el-button>
              <el-button @click="train('variant',e.key)">举一反三</el-button>
            </template>
            <el-button @click="diagnose(e.key)">AI 错因分析</el-button>
            <el-button text @click="ask(e.topic)">向 AI 提问</el-button>
          </div>
          <div v-if="reports[e.key]" class="advice">
            {{ reports[e.key].observation }}
            <ol><li v-for="step in reports[e.key].steps" :key="step">{{ step }}</li></ol>
          </div>
        </section>
      </template>
      <template v-else-if="section === '学习分析'">
        <div class="charts">
          <section>
            <h2>正确率趋势</h2>
            <small>最近 14 个练习日 · 满分题数 / 总题数</small>
            <svg viewBox="0 0 320 145" aria-label="每日正确率">
              <path d="M24 18H296 M24 64H296 M24 110H296" stroke="var(--app-border-strong)" />
              <polyline :points="trend.map((d,i)=>point(i,d.rate).join(',')).join(' ')" fill="none" stroke="var(--app-primary)" stroke-width="2"/>
              <g v-for="(d,i) in trend" :key="d.day" :transform="'translate('+point(i,d.rate)+')'">
                <circle r="4" fill="var(--app-primary)"><title>{{ d.day }} · {{ d.rate }}%</title></circle>
                <text v-if="trend.length < 9 || i % 2 === 0" y="-8">{{ d.rate }}%</text>
                <text v-if="trend.length < 9 || i % 2 === 0" :y="130-point(i,d.rate)[1]">{{ d.day.slice(5) }}</text>
              </g>
            </svg>
            <small v-if="trend.length===1">目前只有一天数据，下一次跨日练习会显示变化。</small>
          </section>
          <section>
            <h2>知识点得分率</h2><small>按下方排名编号，展示前六项 · 含部分得分</small>
            <svg v-if="axes.length >= 3" viewBox="0 0 280 205" aria-label="知识点得分率雷达图">
              <polygon v-for="r in [25,50,75,100]" :key="r" :points="polygon(r)" stroke="var(--app-border-strong)" fill="none"/>
              <polygon :points="polygon()" stroke="var(--app-primary)" fill="var(--app-primary)" fill-opacity=".22" stroke-width="2"/>
              <g v-for="(t,i) in axes" :key="t.name">
                <text :x="radar(i,126)[0]" :y="radar(i,126)[1]+4">{{ i+1 }} · {{ t.score }}%</text>
              </g>
            </svg>
            <p v-else>覆盖至少三个知识点后显示雷达图。</p>
          </section>
          <section>
            <h2>错答分布</h2><small>按错答次数统计，包含重复错答</small>
            <div v-for="(label,k) in kinds" :key="k" class="bar">
              {{ label }} · {{ data.types[k] || 0 }} 次
              <el-progress :percentage="Math.round(100*(data.types[k]||0)/Math.max(1,Object.values(data.types).reduce((a,b)=>a+b,0)))"/>
            </div>
          </section>
        </div>
        <section>
          <h2>知识点排名 · 正确率从低到高</h2><small>含重练记录，样本较少时仅供参考。</small>
          <div v-for="(t,i) in data.topics" :key="t.name" class="rank">
            <span>{{ i+1 }}. {{ t.name }} <small>· {{ t.count }} 题次</small></span>
            <el-progress :percentage="t.rate" :stroke-width="9" :color="t.rate<60?'#d97706':'#258675'"/>
            <el-button v-if="data.errors.some(e=>e.topic===t.name)" link type="primary" @click="focus(t.name)">看错题</el-button>
          </div>
        </section>
      </template>
      <template v-else>
        <section v-if="section === '学习诊断'">
          <h2>个人学习诊断</h2>
          <p>根据 {{ data.overall.count }} 次作答和 {{ data.topics.length }} 个知识点的记录，生成复习建议。</p>
          <el-button type="primary" @click="diagnose()">{{ reports.report ? '更新诊断' : '生成 AI 诊断报告' }}</el-button>
          <div v-if="reports.report" class="advice">
            {{ reports.report.observation }}
            <ol><li v-for="step in reports.report.steps" :key="step">{{ step }}</li></ol>
          </div>
        </section>
        <section v-else>
          <h2>专项训练</h2>
          <p>原题重练优先选取未掌握且反复出错的题目，最多 5 题。薄弱点专项从低正确率知识点中抽取原文，生成 1 至 3 道新题。</p>
          <div v-if="!data.sample" class="tools">
            <el-button :disabled="!pending.length" @click="train('retry')">批量原题重练</el-button>
            <el-button :disabled="!pending.length" type="primary" @click="train('weak')">薄弱点专项训练</el-button>
          </div>
        </section>
        <section>
          <h2>建议优先复习</h2>
          <p v-if="!weak.length">暂无待巩固错题，试试新的练习吧。</p>
          <div class="row recommendation" v-for="t in weak" :key="t.name">
            <div>{{ t.name }} <small>· 正确率 {{ t.rate }}% · {{ t.count }} 题次</small></div>
            <div class="tools">
              <el-button link type="primary" @click="locate(pending.find(e=>e.topic===t.name)!.question.source)">查看课件</el-button>
              <el-button link type="primary" @click="focus(t.name)">复习错题</el-button>
              <el-button link type="primary" @click="ask(t.name)">向 AI 提问</el-button>
              <el-button v-if="!data.sample" @click="train('weak',undefined,t.name)">针对性练习</el-button>
            </div>
          </div>
        </section>
      </template>
    </template>
    <SourceReader v-if="material" :course="id" :doc="material.document_id" :position="material.location_value" :video="material.location_type==='time'" :title="material.filename" :text="material.text" @close="material=undefined"/>
  </main>
</template>

<style scoped>
main { max-width:1120px; margin:auto; padding:20px; min-height:400px; line-height:1.7; color:var(--app-text); font-size:14px; overflow-wrap:anywhere }
.row,.tools { display:flex; align-items:center; gap:12px; flex-wrap:wrap }
.row { justify-content:space-between }
.tools .el-button { margin:0 }
nav { margin-bottom:16px }
h1 { font-size:24px; margin:16px 0 }
h2 { font-size:17px; margin:0 0 6px }
h3 { font-size:16px; margin:16px 0 10px }
.stats,.charts,.options,.rank { display:grid; gap:14px }
.stats { grid-template-columns:repeat(4,1fr) }
.stats b { display:block; font-size:24px; font-variant-numeric:tabular-nums }
.stats section:nth-child(3) b { color:var(--el-color-warning) }
.stats section:nth-child(4) b { color:var(--el-color-success) }
.charts { grid-template-columns:repeat(3,1fr) }
.options { grid-template-columns:repeat(2,1fr); gap:6px }
.rank { grid-template-columns:1fr 1fr 60px; align-items:center }
.rank,.recommendation { border-top:1px solid var(--app-border); padding:12px 0; margin-top:8px }
section { background:var(--app-surface); border:1px solid var(--app-border); border-radius:14px; padding:20px; margin-bottom:16px; min-width:0 }
small,p,.options { color:var(--app-text-2) }
small { font-size:13px }
.filters { margin-bottom:16px }
.advice,.answer,blockquote { background:var(--app-surface-2); padding:12px 16px; margin:12px 0; white-space:pre-wrap; border-radius:8px }
.advice { background:var(--app-primary-weak) }
summary,.link { color:var(--app-primary); cursor:pointer }
.link { padding:0; display:block; margin:10px 0 18px; border:0; background:none; text-align:left; overflow-wrap:anywhere }
.empty { text-align:center; padding:54px 18px }
svg { display:block; margin:16px auto 0; width:100%; max-height:184px }
text { text-anchor:middle; font-size:10px; fill:var(--app-text-2) }
.bar { margin-top:16px }
iframe { width:100%; height:100%; border:0 }
@media(max-width:830px) {
  .stats { grid-template-columns:repeat(2,1fr); gap:8px; margin-bottom:16px }
  .stats section { margin:0 }
  .charts,.options { grid-template-columns:1fr }
  .rank { grid-template-columns:1fr 64px }
  .rank .el-progress { grid-row:2; grid-column:1/-1 }
  main,section { padding:12px }
}
</style>
