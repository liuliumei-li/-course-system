<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { ArrowRight, Right, ChatDotRound, EditPen, Notebook, Reading, User, CircleCheck } from '@element-plus/icons-vue'
import { displayName, isTeacher } from '@/composables/auth'
import { activeCourse } from '@/composables/workspace'
import { listDocuments } from '@/api/course'
import { getAnalytics } from '@/api/analytics'
import { http } from '@/api/client'
import type { CourseAnalytics, DocumentItem } from '@/api/types'
import { formatSeconds } from '@/utils/location'
import StudyArt from '@/components/StudyArt.vue'

interface Learning {
  overall: { count:number; score:number; rate:number }
  errors: { streak:number; topic:string }[]
  topics: { name:string; score:number }[]
}
const learning = ref<Learning>()
const due=ref<{deadline:string;title:string;reminder:boolean;done:boolean;state:string}[]>([])
const analytics = ref<CourseAnalytics>()
const docs = ref<DocumentItem[]>([])
const loading = ref(false)
const error = ref('')
const now = new Date()
const greeting = now.getHours()<12 ? '上午好' : now.getHours()<18 ? '下午好' : '晚上好'
const root = computed(() => '/courses/' + activeCourse.value?.id)
const pending = computed(() => learning.value?.errors.filter(e=>e.streak<2).length ?? 0)
const indexed = computed(() => docs.value.filter(d=>d.status==='indexed'))
const stats = computed(() => {
  const a=analytics.value, s=learning.value?.overall
  return isTeacher.value ? [
    {label:'选课学生',value:a?.student_count,icon:User},
    {label:'学生提问',value:a?.question_count,icon:ChatDotRound},
    {label:'已索引课件',value:indexed.value.length,icon:Reading},
  ] : [
    {label:'累计答题',value:s?.count,icon:EditPen},
    {label:'平均得分',value:s?.count?s.score:'—',icon:CircleCheck},
    {label:'待巩固',value:pending.value,icon:Notebook},
  ]
})
const rate = computed(() => isTeacher.value ? Math.round(indexed.value.length * 100 / (docs.value.length || 1)) : learning.value?.overall.rate ?? 0)
watch(activeCourse, async (course,_,onCleanup)=>{
  let stale=false
  onCleanup(()=>{stale=true})
  docs.value=[]; analytics.value=undefined; learning.value=undefined
  due.value=[]
  if(course&&!isTeacher.value)void http.get<typeof due.value>(root.value+'/assignments').then(({data})=>{
    if(!stale)due.value=data.filter(a=>!a.done&&a.state==='进行中').sort((a,b)=>a.deadline.localeCompare(b.deadline))
  }).catch(()=>{if(!stale)ElMessage.warning('作业提醒暂时不可用')})
  error.value=''
  if (!course) return
  loading.value=true
  try {
    const [files, a, s] = await Promise.all([listDocuments(course.id),
      isTeacher.value ? getAnalytics(course.id) : undefined,
      isTeacher.value ? undefined : http.get<Learning>(root.value+'/learning')])
    if (!stale) { docs.value=files; analytics.value=a; learning.value=s?.data }
  } catch(e) { if(!stale) error.value=(e as Error).message }
  finally { if(!stale) loading.value=false }
},{immediate:true})
</script>

<template>
  <main class="dashboard">
    <div class="welcome">
      <StudyArt class="art" />
      <div class="copy">
        <h1>{{ greeting }}，{{ displayName }}</h1>
        <p v-if="activeCourse">{{ activeCourse.name }} · {{ isTeacher ? '查看学生提问，安排今天的教学。' : pending ? '还有 ' + pending + ' 道错题待巩固，继续上次的学习吧。' : '从一份课件开始今天的学习。' }}</p>
        <p v-else>{{ isTeacher ? '创建课程，上传第一份课件。' : '加入课程，开启你的学习空间。' }}</p>
        <router-link :to="activeCourse ? root : '/courses'">
          {{ activeCourse ? '进入课程' : '前往课程' }} <el-icon><Right/></el-icon>
        </router-link>
      </div>
    </div>
    <el-alert v-if="error" type="error" :title="error" :closable="false"/>
    <template v-else-if="activeCourse">
      <header class="course-title">
        <h2>{{ activeCourse.name }} · 课程概览</h2>
        <router-link to="/courses">全部课程 <el-icon><ArrowRight/></el-icon></router-link>
      </header>
      <router-link v-if="due.length" :to="root+'/assignments'">
        <el-alert :closable="false" :type="due.some(d=>d.reminder)?'warning':'info'" :title="(due.some(d=>d.reminder)?'教师提醒 · ':'')+due.length+' 份待交作业 · '+due[0]!.title+' 将于 '+new Date(due[0]!.deadline).toLocaleString('zh-CN')+' 截止 →'"/>
      </router-link>
      <div class="columns" v-loading="loading">
        <section>
          <header><h2>最近课件</h2><router-link :to="root">查看全部 <el-icon><ArrowRight/></el-icon></router-link></header>
          <router-link class="file" v-for="d in docs.slice(0,5)" :key="d.id" :to="{path:root,query:{preview:d.id}}">
            <span :class="['type',d.media_type ?? d.file_type]">{{ d.media_type==='video'?'MP4':d.file_type.toUpperCase().replace('PPTX','PPT').replace('DOCX','DOC') }}</span>
            <div><b>{{ d.filename }}</b><small>{{ d.status==='indexed' ? (d.duration_sec?formatSeconds(d.duration_sec):d.page_count+' 页')+' · '+d.chunk_count+' 个知识块' : '查看处理状态' }}</small></div>
            <el-icon><ArrowRight/></el-icon>
          </router-link>
          <el-empty v-if="!docs.length && !loading" description="此课程还没有课件" :image-size="78"/>
        </section>
        <section>
          <header><h2>{{ isTeacher?'教学概览':'学习概览' }}</h2><router-link :to="root+(isTeacher?'/analytics':'/learning?tab=analysis')">详细分析 <el-icon><ArrowRight/></el-icon></router-link></header>
          <div class="overview">
            <div class="rate"><span>{{isTeacher?'知识库就绪率':'答题正确率'}}</span>
              <strong>{{ (isTeacher ? docs.length : learning?.overall.count) ? rate+'%' : '—' }}</strong>
              <el-progress :percentage="rate" :show-text="false" :stroke-width="6" />
              <small v-if="isTeacher && docs.length">{{ indexed.length }}/{{ docs.length }} 份课件已可用于智能问答</small>
            </div>
            <div class="stats">
              <div v-for="s in stats" :key="s.label"><el-icon><component :is="s.icon"/></el-icon>{{s.label}}<b>{{s.value}}</b></div>
            </div>
          </div>
          <h3>{{ isTeacher ? '最近提问' : '知识点得分率' }}</h3>
          <template v-if="analytics">
            <div class="question" v-for="q in analytics.recent_questions.slice(0,3)" :key="q.message_id">
              <small>{{q.student}}</small>{{ q.question }}
            </div>
            <small v-if="!analytics.recent_questions.length">学生提问后会在这里显示。</small>
          </template>
          <template v-if="learning">
            <div class="topic" v-for="t in learning.topics.slice(0,3)" :key="t.name">
              <div>{{ t.name }}<b>{{ t.score }}%</b></div>
              <el-progress :percentage="t.score" :show-text="false" :stroke-width="7"/>
            </div>
            <small v-if="!learning.topics.length">完成练习后即可查看知识点表现。</small>
          </template>
        </section>
      </div>
    </template>
  </main>
</template>
<style scoped>
.dashboard {max-width:1280px;margin:auto;padding:28px 3% 48px;font-size:14px}
a{color:inherit;text-decoration:none;display:flex;align-items:center;gap:6px}
.welcome{position:relative;overflow:hidden;border-radius:16px;background:linear-gradient(110deg,var(--app-surface),var(--app-primary-weak) 62%,color-mix(in srgb,#9d87eb 34%,var(--app-surface)))}
.art{position:absolute;right:3%;width:34%;height:100%;pointer-events:none}
.copy{position:relative;width:68%;padding:24px 0 24px 32px;overflow-wrap:anywhere}
h1{font-size:clamp(24px,2.2vw,32px);line-height:1.3;margin:0 0 8px}
.copy p{margin:0 0 16px;color:var(--app-text-2);font-size:15px}
.copy a{width:fit-content;padding:10px 18px;border-radius:9px;background:var(--ai-gradient);color:white;font-weight:600;gap:12px}
.copy a:hover{filter:brightness(1.08)}
.course-title{margin:26px 0 14px}
.course-title h2{min-width:0;overflow-wrap:anywhere}
.course-title a{flex-shrink:0}
.columns{display:grid;gap:18px;grid-template-columns:1.3fr 1fr}
section{min-width:0;border:1px solid var(--app-border);background:var(--app-surface);border-radius:14px}
.type{flex-shrink:0;background:#eaf1ff;color:#3062df}
.video{background:#f1eaff;color:#7844d8}
.pptx{background:#fff1dd;color:#b9530c}
.pdf{background:#ffeded;color:#bd3c42}

small{display:block;color:var(--app-text-3);font-size:13px}
.file .el-icon{margin-left:auto;color:var(--app-text-3)}
section{padding:22px 24px 12px}
header,.topic div,.stats>div{display:flex;align-items:center;justify-content:space-between;gap:8px}
header{margin-bottom:10px}
header a{color:var(--app-primary);font-size:13px}
h2,h3{margin:0;font-size:18px}
h3{font-size:15px;margin:16px 0 12px}
.type{display:grid;place-items:center;font-size:12px;font-weight:bold;border-radius:10px;width:42px;height:44px}
.file{padding:14px 0;gap:14px}
.file+.file,.question+.question{border-top:1px solid var(--app-border)}
.file div{min-width:0}
.file b,.question{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;display:block}
.file b{font-size:15px;font-weight:550;margin-bottom:3px}
.question{padding:9px 0}
.file:hover{color:var(--app-primary)}
.overview{display:flex;align-items:center;gap:8%;padding:18px 0 24px;border-bottom:1px solid var(--app-border)}
.rate{width:38%;font-size:14px;color:var(--app-text-2)}
.rate small{display:block;margin-top:8px;font-size:12px;line-height:1.5;text-wrap:balance}
strong{display:block;font-size:32px;color:var(--app-text);line-height:1.5;margin:4px 0 10px}
.stats{flex:1;color:var(--app-text-2)}
.stats>div{margin:8px 0;font-size:13px}
.stats b{margin-left:auto;font-size:17px;color:var(--app-text)}
.stats .el-icon{color:var(--app-primary);font-size:16px}
.topic{margin-bottom:16px}
.topic div{margin-bottom:5px;font-size:13px}
@media(max-width:1230px){.columns{grid-template-columns:1.05fr 1fr}}
@media(max-width:800px){.columns{grid-template-columns:100%}.dashboard{padding:16px}.copy{padding:24px 0 24px 22px}section{padding:18px}}
@media(max-width:560px){.copy{width:70%;padding:18px}.copy p{font-size:13px}.art{right:-8%;width:53%;top:12%}.copy small{font-size:12px}.overview{gap:5%}}
</style>
