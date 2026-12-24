<script setup lang="ts">
import {computed,ref,onMounted,onBeforeUnmount,watch} from 'vue'
import {notices,unread,refreshNotices} from '@/composables/notices'
import {useRoute} from 'vue-router'
import {onBeforeRouteLeave,onBeforeRouteUpdate} from 'vue-router'
import {ElMessage,ElMessageBox} from 'element-plus'
import {http} from '@/api/client'
import {isTeacher} from '@/composables/auth'
import {currentUser} from '@/composables/auth'
import {UploadFilled,Download} from '@element-plus/icons-vue'
import {listDocuments} from '@/api/course'
import {courses} from '@/composables/workspace'
import type {DocumentItem} from '@/api/types'
import SourceReader from '@/components/SourceReader.vue'
import AssignmentReport,{type Report} from '@/components/AssignmentReport.vue'
const report=ref<Report>()
type Profile={history:{title:string;submitted:boolean;score:number|null;total:number}[];topics:{name:string;rate:number}[];practice:number|null;accuracy:number|null}
const profile=ref<Profile>()
const studentName=ref('')
async function inspect(s:Person){
  studentName.value=s.name
  profile.value=(await http.get(base+'/'+paper.value!.id+'/students/'+s.id)).data
}

type Kind='single'|'judge'|'short'
type Source={document_id:number;filename:string;location_type:string;location_value:number;text:string}
type Question={stem:string;kind:Kind;options:string[];answer:string;max:number;topic:string;explanation:string;source?:Source}
type Row={id:number;title:string;state:string;deadline:string;count:number;total:number;revision:number;demo:boolean;done?:boolean;status?:string;saved?:number;reminder?:boolean;average?:number;submitted?:number;enrolled?:number;pending?:number}
type Mark={points:number|null;feedback:string}
type Person={id:number;name:string;submitted:string|null;progress:number;status:string;score:number|null;accuracy:number|null;answers:string[];marks:Mark[];version:number;reviews:{at:string;previous:Mark[]}[]}
type Paper=Row & {questions:Question[];answers:string[];version:number;people:Person[];marks?:Mark[];attachment?:string}
const fileMode=ref(false)
const pendingFile=ref<File>()
const instructions=ref('')
const points=ref(100)
const accept='.pdf,.docx,.xlsx,.pptx,.jpg,.jpeg,.png,.txt,.zip'
const fileHint='PDF、Word、Excel、PPT（新版格式）、JPG、PNG、TXT 或 ZIP，单个文件不超过 20 MB'
function chooseFile(event:Event){
  const el=event.target as HTMLInputElement
  const file=el.files?.[0]
  el.value=''
  if(!file)return
  if(!file.size||file.size>20*1024*1024||!accept.split(',').some(x=>file.name.toLowerCase().endsWith(x))){
    ElMessage.warning('请上传非空文件。'+fileHint)
    return
  }
  if(isTeacher.value)pendingFile.value=file
  else void task(async()=>{
    const a=paper.value!
    const form=new FormData()
    form.set('upload',file)
    form.set('version',String(a.version))
    const {data}=await http.post(base+'/'+a.id+'/files/answer',form,{timeout:120000})
    a.answers=[data.filename]
    a.version=data.version
    a.status='作答中'
    note.value='已保存文件，请确认交卷'
    ElMessage.success('答卷已上传，点击“提交作业”完成交卷')
  })
}
async function downloadFile(owner:number,name:string){
  try{
    const {data}=await http.get<Blob>(base+'/'+paper.value!.id+'/files/'+owner,{responseType:'blob',timeout:120000})
    const a=document.createElement('a')
    a.href=URL.createObjectURL(data)
    a.download=name
    a.click()
    setTimeout(()=>URL.revokeObjectURL(a.href),30000)
  }catch{ElMessage.error('下载失败，请刷新作业后重试')}
}
async function saveFile(publish:boolean){
  const a=paper.value!
  if(!a.title.trim()||!instructions.value.trim()||!a.deadline||!points.value||(!pendingFile.value&&!a.attachment))
    throw Error('请填写作业标题、要求、满分和截止时间，并上传文件')
  if(publish)await ElMessageBox.confirm('学生需上传一份答卷，由教师评分。发布后题目文件将锁定。','确认发布')
  const form=new FormData()
  for(const [key,value] of Object.entries({title:a.title,instructions:instructions.value,points:points.value,deadline:new Date(a.deadline).toISOString(),aid:a.id,revision:a.revision}))
    form.set(key,String(value))
  if(pendingFile.value)form.set('upload',pendingFile.value)
  const {data}=await http.post(base+'/file-draft',form,{timeout:120000})
  Object.assign(a,data)
  pendingFile.value=undefined
  if(publish)await http.post(base+'/'+a.id+'/publish?revision='+a.revision)
  ElMessage.success(publish?'文件作业已发布':'文件草稿已保存')
  await back()
}
const person=ref<Person>()
const onlyMissing=ref(false)
const roster=computed(()=>paper.value?.people?.filter(s=>!onlyMissing.value||!s.submitted)??[])
function sum(marks:Mark[]){return Number(marks.reduce((s,m)=>s+Number(m.points),0).toFixed(1))}
async function manage(action:string){
  const id=paper.value!.id
  if(action==='close')await ElMessageBox.confirm('立即停止提交并向学生公布已批改成绩及参考答案？','提前截止')
  await http.post(base+'/'+id+'/'+action)
  ElMessage.success(action==='close'?'作业已截止':'未交学生将在首页和作业列表看到提醒')
  await open(id)
}
async function review(action:string){
  const s=person.value!,id=paper.value!.id
  if(action==='review'&&s.marks.some(m=>m.points==null))throw Error('请完成所有题目的评分')
  await http.post(base+'/'+id+'/students/'+s.id+'/'+action,action==='review'?{version:s.version,marks:s.marks}:undefined,{timeout:180000})
  ElMessage.success('已更新批改结果')
  await open(id)
}
function exportGrades(){
  const a=paper.value!
  const lines=[['学生编号','姓名','状态','提交时间','客观题正确率','得分','满分',...a.questions.map((_,i)=>'第'+(i+1)+'题')],
    ...a.people.map(s=>[s.id,s.name,s.status,s.submitted?date(s.submitted):'',s.accuracy==null?'':s.accuracy+'%',s.score,a.total,...(s.marks||[]).map(m=>m.points)])]
  const csv=lines.map(row=>row.map(v=>{
    const str=String(v??'').replaceAll('"','""')
    return '"'+(/^\s*[=+@-]/.test(str)?"'":'')+str+'"'
  }).join(',')).join('\r\n')
  const link=document.createElement('a')
  link.href=URL.createObjectURL(new Blob(['\uFEFF'+csv],{type:'text/csv'}))
  link.download=(demo.value?'演示-':'')+a.title+'.csv'
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),1000)
}
const route=useRoute()
const course=Number(route.params.id),base='/courses/'+course+'/assignments'
const alerts=computed(()=>new Map(unread.value.filter(n=>n.course_id===course).map(n=>[n.id,n.label])))
const kinds={single:'单选题',judge:'判断题',short:'简答题'}
const docs=ref<DocumentItem[]>([]),rows=ref<Row[]>([]),paper=ref<Paper>(),source=ref<Source>()
const demo=ref(false),busy=ref(false),preview=ref(false),filter=ref('')
const plan=ref({document_id:undefined as number|undefined,difficulty:'基础',single:2,judge:2,short:1})
const draft=computed(()=>isTeacher.value&&paper.value?.state==='草稿'&&!demo.value)
const total=computed(()=>paper.value?.questions.reduce((sum,q)=>sum+Number(q.max||0),0))
const visible=computed(()=>rows.value.filter(r=>!filter.value||filter.value===(r.status||r.state)))
const writable=computed(()=>!isTeacher.value&&paper.value?.state==='进行中'&&!paper.value.done)
const note=ref('')
const accuracy=computed(()=>{
  const a=paper.value
  if(!a?.marks)return null
  const objective=a.questions.map((q,i)=>q.kind==='short'?null:q.answer===a.answers[i]).filter(x=>x!==null)
  return objective.length?Math.round(1000*objective.filter(Boolean).length/objective.length)/10:null
})
const syncIssue=ref(false)
let polling=false
const poll=window.setInterval(async()=>{
  const a=paper.value
  if(!isTeacher.value||!a||a.demo||a.state!=='进行中'||busy.value||person.value||polling||document.hidden)return
  polling=true
  try{
    const [sheet,stats]=await Promise.all([http.get(base+'/'+a.id),http.get(base+'/'+a.id+'/report')])
    if(paper.value===a&&!person.value&&!busy.value){
      paper.value=sheet.data
      report.value=stats.data
      syncIssue.value=false
    }
  }catch{syncIssue.value=true}finally{polling=false}
},15000)
let timer:number,dirty=false,queue=Promise.resolve()
function changed(){
  dirty=true
  note.value='待保存'
  clearTimeout(timer)
  timer=window.setTimeout(()=>flush().catch(()=>{}),650)
}
function flush(submit=false){
  clearTimeout(timer)
  const a=paper.value
  if(!a||!writable.value||(!dirty&&!submit))return queue
  const answers=[...a.answers]
  dirty=false
  note.value=submit?'正在交卷':'正在保存'
  queue=queue.catch(()=>{}).then(async()=>{
    const {data}=await http.post(base+'/'+a.id+'/respond',{answers,version:a.version},{params:{submit},timeout:180000})
    a.version=data.version
    a.done=data.done
    if(!dirty)note.value='已自动保存'
  }).catch(e=>{
    dirty=true
    note.value='保存失败，请重试 · '+e.message
    throw e
  })
  return queue
}
async function beforeLeave(){
  if(draft.value&&!window.confirm('离开会丢失未保存的草稿修改，确定离开？'))return false
  try{await flush()}catch{return window.confirm('答案未保存，确定离开？')}
}
onBeforeRouteLeave(beforeLeave)
onBeforeRouteUpdate(beforeLeave)
onBeforeUnmount(()=>{clearTimeout(timer);clearInterval(poll)})
async function submit(){
  const a=paper.value!
  if(a.attachment&&!a.answers[0])throw Error('请先上传答卷文件')
  const left=a.answers.filter(x=>!x.trim()).length
  await ElMessageBox.confirm((a.attachment?'即将提交《'+a.answers[0]+'》。':left?'还有 '+left+' 题未作答。':'')+'提交后不可修改，确认交卷？','提交作业')
  await flush(true)
  await open(a.id)
  ElMessage.success('已交卷，截止后可查看已批改的结果')
}
function jump(i:number){document.getElementById('question-'+i)?.scrollIntoView({block:'center'})}
function date(s:string){return new Date(s).toLocaleString('zh-CN',{hour12:false})}
async function task(action:()=>Promise<void>){
  if(busy.value)return
  busy.value=true
  try{await action()}catch(e){if(e instanceof Error)ElMessage.error(e.message)}
  finally{busy.value=false}
}
async function load(){
  rows.value=(await http.get(base,{params:{demo:demo.value}})).data
}
async function switchClass(value:boolean){
  const {data}=await http.get(base,{params:{demo:value}})
  demo.value=value
  rows.value=data
  filter.value=''
}
async function toggleDemo(){
  if(rows.value.length){
    await ElMessageBox.confirm('仅清除本课程的模拟作业、名单和答卷。真实作业将保留。','清除演示班级')
    await http.delete(base+'/demo')
  }else await http.post(base+'/demo')
  filter.value=''
  await load()
}
watch(()=>notices.value.filter(n=>n.course_id===course).map(n=>n.id+':'+n.event+':'+n.label).join('|'),()=>{
  if(!paper.value&&!demo.value&&!busy.value)void task(load)
})
onMounted(()=>task(async()=>{
  await Promise.all([load(),refreshNotices()])
  const aid=Number(route.query.aid)
  if(aid&&rows.value.some(r=>r.id===aid))await open(aid)
  if(isTeacher.value)docs.value=(await listDocuments(course)).filter(d=>d.status==='indexed')
}))
function create(){
  fileMode.value=false
  pendingFile.value=undefined
  instructions.value=''
  points.value=100
  report.value=undefined
  preview.value=false
  paper.value={id:0,title:'',state:'草稿',revision:0,deadline:new Date(Date.now()+604800000).toISOString(),questions:[],count:0,total:0,demo:false,answers:[],version:0,people:[]}
  add('single')
}
function add(kind:Kind){
  paper.value!.questions.push({kind,stem:'',options:kind==='single'?['','','','']:kind==='judge'?['正确','错误']:[],answer:'',explanation:'',topic:'',max:10})
}
async function open(id:number){
  const seen=unread.value.filter(n=>n.course_id===course&&n.id===id)
  syncIssue.value=false
  onlyMissing.value=false
  person.value=undefined
  note.value=''
  preview.value=false
  paper.value=(await http.get(base+'/'+id)).data
  pendingFile.value=undefined
  fileMode.value=!!paper.value?.attachment
  instructions.value=paper.value?.questions[0]?.stem??''
  points.value=paper.value?.total??100
  report.value=undefined
  if(isTeacher.value&&paper.value?.state!=='草稿')report.value=(await http.get(base+'/'+id+'/report')).data
  if(!demo.value)await refreshNotices(seen)
}
async function back(){
  if(writable.value&&await beforeLeave()===false)return
  dirty=false
  queue=Promise.resolve()
  report.value=undefined
  paper.value=undefined
  await load()
}
async function generate(index?:number){
  const qs=paper.value!.questions
  const counts=index==null?plan.value:{...plan.value,single:0,judge:0,short:0,[qs[index]!.kind]:1}
  const {data}=await http.post(base+'/generate',{...counts,avoid:qs.map(q=>q.stem).filter(Boolean)},{timeout:180000})
  if(index!=null)qs.splice(index,1,{...data[0],max:qs[index]!.max})
  else{
    if(qs.length===1&&!qs[0]!.stem&&!qs[0]!.topic&&!qs[0]!.answer&&!qs[0]!.options.some(Boolean))qs.pop()
    qs.push(...data)
  }
}
async function save(publish=false){
  if(fileMode.value)return saveFile(publish)
  const a=paper.value!
  if(!a.title.trim()||!a.deadline||!a.questions.length||a.questions.length>30||a.questions.some(q=>!q.answer.trim()||!q.topic.trim()||q.stem.trim().length<2||!q.max))
    throw Error('请填写标题、截止时间及 1 至 30 道题的题干、分值、知识点和答案')
  if(publish)await ElMessageBox.confirm('发布给当前选课学生后，题目不可修改。每人仅可提交一次，截止后公布批改结果。','确认发布')
  const payload={...a,deadline:new Date(a.deadline).toISOString()}
  const {data}=a.id?await http.put(base+'/'+a.id,payload):await http.post(base,payload)
  Object.assign(a,data)
  if(publish)await http.post(base+'/'+a.id+'/publish?revision='+a.revision)
  ElMessage.success(publish?'已发布':'草稿已保存')
  await back()
}
function choice(q:Question,i:number){return q.kind==='single'?'ABCD'.charAt(i):q.options[i]!}
</script>
<template>
<main class="assign" v-loading="busy">
<header><h1>{{paper?.title||(paper?'新建作业':isTeacher?'作业管理':'我的作业')}}</h1>
<el-button v-if="paper" @click="task(back)">返回列表</el-button>
<el-button v-else-if="isTeacher&&!demo" type="primary" @click="create">新建作业</el-button>
</header>
<template v-if="!paper">
<div class="line" v-if="isTeacher&&courses.some(c=>c.id===course&&c.code==='SE2026')">
<el-radio-group :model-value="demo" @change="task(()=>switchClass(Boolean($event)))"><el-radio-button :value="false">真实班级</el-radio-button><el-radio-button :value="true">演示班级</el-radio-button></el-radio-group>
<el-button v-if="demo" @click="task(toggleDemo)">{{rows.length?'清除演示班级':'生成演示班级'}}</el-button>
<small v-if="demo">模拟学生与成绩仅供演示，不纳入真实学情。</small>
</div>
<div class="line"><el-radio-group v-model="filter"><el-radio-button v-for="s in isTeacher?['','进行中','已截止','草稿']:['','待完成','作答中','已提交','已批改','已截止']" :key="s" :value="s">{{s||'全部'}}</el-radio-button></el-radio-group></div>
<section v-for="r in visible" :key="r.id">
<header><h2>{{r.title}} <span v-if="!demo&&alerts.has(r.id)" class="unread">{{alerts.get(r.id)}}</span></h2><el-tag>{{r.status||r.state}}</el-tag></header>
<p v-if="!isTeacher">{{r.reminder?'教师提醒 · 请及时提交　':''}}已答 {{r.saved}} / {{r.count}}</p>
<p>{{'attachment' in r&&r.attachment?'文件作业':r.count+' 题'}} · 满分 {{r.total}} 分 · 截止 {{date(r.deadline)}}</p>
<p v-if="isTeacher&&r.state!=='草稿'">已交 {{r.submitted}} / {{r.enrolled}}　平均分 {{r.average??'—'}}　待批改 {{r.pending}}</p>
<el-button type="primary" plain @click="task(()=>open(r.id))">{{r.state==='草稿'&&!demo?'编辑草稿':'查看作业'}}</el-button>
</section>
<el-empty v-if="!visible.length&&!busy" description="暂无作业"/>
</template>
<template v-else>
<el-alert v-if="demo" type="warning" :closable="false" title="演示班级 · 模拟成绩仅供查看，不纳入真实学情"/>
<section v-if="draft&&!preview">
<el-radio-group v-if="!paper.id" v-model="fileMode" aria-label="作业形式">
<el-radio-button :value="false">在线答题</el-radio-button><el-radio-button :value="true">文件作业</el-radio-button>
</el-radio-group>
<div class="line"><el-input v-model="paper.title" maxlength="100" placeholder="作业标题" style="max-width:400px"/>
截止 <el-date-picker type="datetime" v-model="paper.deadline" :clearable="false"/></div>
<template v-if="fileMode">
<el-input type="textarea" :rows="4" maxlength="1500" show-word-limit v-model="instructions" placeholder="作业要求，例如按附件完成实验，上传 PDF 报告"/>
<div class="line">满分 <el-input-number :min="1" :max="1000" :precision="0" v-model="points"/> <small>教师手动评分</small></div>
</template>
<template v-else>
<h2>AI 组卷</h2>
<div class="line">
<el-select clearable v-model="plan.document_id" placeholder="全部已索引课件" style="width:250px"><el-option v-for="d in docs" :key="d.id" :label="d.filename" :value="d.id"/></el-select>
<el-radio-group v-model="plan.difficulty"><el-radio-button v-for="d in ['基础','进阶','挑战']" :key="d" :value="d">{{d}}</el-radio-button></el-radio-group></div>
<div class="line"><label v-for="(name,k) in kinds" :key="k">{{name}} <el-input-number size="small" v-model="plan[k]" :min="0" :max="k==='short'?3:8"/></label>
<el-button @click="task(()=>generate())">AI 添加题目</el-button></div>
<small>每次生成 1 至 10 题。请核对原文、参考答案和评分要点后发布。</small>
</template>
</section>
<div class="line"><b>{{fileMode?'文件作业':paper.questions.length+' 题'}} · 满分 {{fileMode?points:total}} 分</b>
<span>{{date(paper.deadline)}} 截止</span>
<el-button v-if="draft" @click="preview=!preview">{{preview?'继续编辑':'学生视角预览'}}</el-button></div>
<section v-if="fileMode" id="question-0">
<h2>作业文件</h2>
<p v-if="!draft||preview">{{instructions}}</p>
<p v-if="pendingFile">{{pendingFile.name}} · 保存或发布后上传</p>
<el-button v-else-if="paper.attachment" :icon="Download" link type="primary" @click="downloadFile(0,paper.attachment)">{{paper.attachment}}</el-button>
<template v-if="!isTeacher">
<h2 class="answer-heading">我的答卷 · {{paper.status}}</h2>
<el-button v-if="paper.answers[0]" link type="primary" :icon="Download" @click="downloadFile(currentUser()!.id,paper.answers[0])">{{paper.answers[0]}}</el-button>
<p>{{writable?'上传后还需点击“提交作业”。交卷前可更换文件。':'截止后可查看教师评分和评语。'}}</p>
<p v-if="paper.marks">教师评语 · {{paper.marks[0]?.feedback||'暂无评语'}}</p>
</template>
<label v-if="draft&&!preview||writable" class="upload-area">
<input type="file" :accept="accept" :disabled="busy" :aria-label="isTeacher?'上传作业文件':'上传答卷'" @change="chooseFile"/>
<el-icon :size="24"><UploadFilled/></el-icon>
<b>{{isTeacher?(pendingFile||paper.attachment?'更换作业文件':'上传作业文件'):(paper.answers[0]?'更换答卷':'上传答卷')}}</b>
<small>{{fileHint}}</small>
</label>
</section>
<div v-if="!isTeacher&&!fileMode" class="line">
<el-button v-for="(v,i) in paper.answers" :key="i" size="small" :type="v.trim()?'primary':'default'" @click="jump(i)">{{i+1}}</el-button>
<small>{{paper.status}} · {{note||'截止后公布已批改的答案及成绩'}}</small>
<el-button v-if="note.startsWith('保存失败')" @click="task(()=>flush())">重试</el-button>
</div>
<section v-if="report"><AssignmentReport :data="report" @jump="jump"/></section>
<section v-if="isTeacher&&paper.state!=='草稿'">
<header><h2>作答监测 · 已交 {{paper.people.filter(s=>s.submitted).length}} / {{paper.people.length}}</h2>
<el-switch v-model="onlyMissing" active-text="只看未交"/></header>
<div class="line">
<el-button @click="task(()=>open(paper!.id))">刷新进度</el-button>
<small v-if="!demo&&paper.state==='进行中'">{{syncIssue?'更新失败，请手动刷新':'每 15 秒更新一次'}}</small>
<el-button @click="exportGrades">导出成绩</el-button>
<template v-if="!demo&&paper.state==='进行中'">
<el-button @click="task(()=>manage('remind'))">提醒未交学生</el-button>
<el-button @click="task(()=>manage('close'))">提前截止</el-button>
</template>
</div>
<el-table :data="roster" max-height="420" stripe>
<el-table-column label="学生 · 查看学情" min-width="140"><template #default="{row}"><el-button link type="primary" @click="task(()=>inspect(row))">{{row.name}}</el-button></template></el-table-column>
<el-table-column prop="status" label="状态" width="90"/>
<el-table-column label="已答" width="80"><template #default="{row}">{{row.progress}}/{{paper.count}}</template></el-table-column>
<el-table-column label="客观题正确率" width="126"><template #default="{row}">{{row.accuracy==null?'—':row.accuracy+'%'}}</template></el-table-column>
<el-table-column label="成绩" width="70"><template #default="{row}">{{row.score??'—'}}</template></el-table-column>
<el-table-column label="提交时间" min-width="175"><template #default="{row}">{{row.submitted?date(row.submitted):'—'}}</template></el-table-column>
<el-table-column fixed="right" width="90"><template #default="{row}"><el-button v-if="row.submitted" link type="primary" @click="person=JSON.parse(JSON.stringify(row))">查看答卷</el-button></template></el-table-column>
</el-table>
</section>
<el-dialog :model-value="!!profile" width="min(94vw,650px)" :title="studentName+' · 个人学情'" @close="profile=undefined">
<template v-if="profile">
<p v-if="profile.practice!=null">自主练习 {{profile.practice}} 套 · 客观题正确率 {{profile.accuracy==null?'—':profile.accuracy+'%'}}</p>
<h2>正式作业</h2>
<div v-for="(r,i) in profile.history" :key="i">{{r.title}} · {{r.score==null?r.submitted?'待批改':'未提交':r.score+' / '+r.total}}
<el-progress v-if="r.score!=null" :percentage="Math.round(100*r.score/r.total)"/></div>
<h2>知识点得分率</h2>
<div v-for="t in profile.topics" :key="t.name">{{t.name}}<el-progress :percentage="t.rate"/></div>
</template></el-dialog>
<el-drawer :model-value="!!person" size="min(96vw,700px)" :title="person?.name+' · 答卷'" @close="person=undefined">
<template v-if="person">
<article v-for="(m,i) in person.marks" :key="i">
<b>{{i+1}}. {{paper.questions[i]?.stem}}</b>
<div class="line" v-if="fileMode"><el-button type="primary" plain :icon="Download" @click="downloadFile(person!.id,person!.answers[i]!)">下载答卷 · {{person.answers[i]}}</el-button></div>
<p v-else>学生回答 · {{person.answers[i]||'未作答'}}<br/>参考答案 · {{paper.questions[i]?.answer}}</p>
<el-input-number v-model="m.points" :disabled="demo" :min="0" :max="paper.questions[i]?.max" :precision="1"/> / {{paper.questions[i]?.max}} 分
<el-input v-model="m.feedback" :disabled="demo" type="textarea" placeholder="教师评语"/>
</article>
<details v-for="r in person.reviews" :key="r.at"><summary>{{date(r.at)}} 复核前记录</summary>
<div v-for="(m,i) in r.previous" :key="i">第 {{i+1}} 题 · {{m.points??'待批'}} 分 · {{m.feedback}}</div></details>
<div v-if="!demo" class="line"><el-button type="primary" @click="task(()=>review('review'))">保存复核</el-button>
<el-button v-if="!fileMode&&person.status==='待批改'" @click="task(()=>review('retry'))">重试 AI 批改</el-button></div>
</template></el-drawer>
<h2 v-if="paper.marks">成绩 {{sum(paper.marks)}} / {{paper.total}} 分 · 得分率 {{Math.round(sum(paper.marks)*100/paper.total)}}%<template v-if="accuracy!=null"> · 客观题正确率 {{accuracy}}%</template></h2>
<section v-for="(q,i) in fileMode?[]:paper.questions" :key="i" :id="'question-'+i">
<header><h2>{{i+1}}. {{kinds[q.kind]}} · {{q.max}} 分</h2>
<div v-if="draft&&!preview"><el-button text @click="task(()=>generate(i))">AI 换题</el-button><el-button text type="danger" @click="paper.questions.splice(i,1)">删除</el-button></div></header>
<template v-if="draft&&!preview">
<div class="line"><el-input v-model="q.topic" placeholder="知识点" maxlength="60" style="max-width:300px"/>分值 <el-input-number v-model="q.max" :min="1" :max="100" :precision="0"/></div>
<el-input type="textarea" v-model="q.stem" placeholder="题干" maxlength="500"/>
<template v-if="q.kind==='single'"><el-input v-for="(_,j) in q.options" :key="j" v-model="q.options[j]" :placeholder="'选项 '+choice(q,j)" maxlength="500"/></template>
<el-input v-if="q.kind==='short'" type="textarea" v-model="q.answer" placeholder="参考答案与评分要点" maxlength="800"/>
<el-radio-group v-else v-model="q.answer"><el-radio v-for="(_,j) in q.options" :key="j" :value="choice(q,j)">{{choice(q,j)}}</el-radio></el-radio-group>
<el-input v-model="q.explanation" placeholder="答案解析（可选）" maxlength="1200"/>
</template>
<template v-else>
<p>{{q.stem}}</p>
<template v-if="!isTeacher">
<el-input v-if="q.kind==='short'" type="textarea" :rows="4" v-model="paper.answers[i]" :disabled="!writable||busy" maxlength="1500" @input="changed"/>
<el-radio-group v-else v-model="paper.answers[i]" :disabled="!writable||busy" @change="changed" class="choices">
<el-radio v-for="(opt,j) in q.options" :key="j" :value="choice(q,j)">{{q.kind==='single'?choice(q,j)+'. ':''}}{{opt}}</el-radio>
</el-radio-group>
</template>
<template v-else><div v-for="(opt,j) in q.options" :key="j">{{q.kind==='single'?choice(q,j)+'. ':''}}{{opt}}</div></template>
<p v-if="isTeacher&&!preview">参考答案 · {{q.answer}}　{{q.explanation}}</p>
</template>
<p v-if="paper.marks">得分 {{paper.marks[i]?.points}} · {{paper.marks[i]?.feedback}}<br/>参考答案 · {{q.answer}}　{{q.explanation}}</p>
<el-button v-if="q.source&&!preview" link type="primary" @click="source=q.source">课件出处 · {{q.source.filename}}</el-button>
</section>
<el-button v-if="writable" :disabled="fileMode&&!paper.answers[0]" type="primary" @click="task(submit)">提交作业</el-button>
<section v-if="draft" class="line">
<template v-if="!preview&&!fileMode"><el-button v-for="(name,k) in kinds" :key="k" @click="add(k)">＋ {{name}}</el-button></template>
<el-button @click="task(()=>save())">保存草稿</el-button><el-button type="primary" @click="task(()=>save(true))">发布作业</el-button>
</section>
</template>
<SourceReader v-if="source" :course="course" :doc="source.document_id" :position="source.location_value" :video="source.location_type==='time'" :title="source.filename" :text="source.text" @close="source=undefined"/>
</main>
</template>
<style scoped>
.unread{font-size:12px;font-weight:500;color:var(--el-color-danger);white-space:nowrap;margin-left:6px}
.unread:before{content:'';display:inline-block;width:7px;height:7px;border-radius:50%;background:currentColor;margin-right:5px;vertical-align:2px}
.answer-heading{margin-top:24px}
.upload-area{position:relative;display:flex;flex-direction:column;align-items:center;gap:5px;padding:22px 12px;margin-top:14px;border-radius:10px;border:1px dashed var(--el-border-color-darker);color:var(--app-primary);text-align:center}
.upload-area:hover,.upload-area:focus-within{border-color:var(--app-primary);background:var(--el-color-primary-light-9)}
.upload-area input{position:absolute;inset:0;width:100%;height:100%;opacity:0;cursor:pointer}
article{padding:14px 0;line-height:1.8;border-bottom:1px solid var(--app-border)}
article .el-textarea{margin-top:10px}
.choices{display:flex;flex-direction:column;align-items:flex-start;gap:10px}
.choices :deep(.el-radio){height:auto;white-space:normal;max-width:100%}
.assign{max-width:1080px;margin:auto;padding:30px 4%;line-height:1.75;overflow-wrap:anywhere}
h1,h2{margin:0;font-size:24px}h2{font-size:17px}
header,.line{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
header{justify-content:space-between}
.line{margin:12px 0}
section{margin:16px 0;padding:20px;border:1px solid var(--app-border);border-radius:14px;background:var(--app-surface)}
section>.el-input,section>.el-textarea{margin:6px 0}
.line .el-button{margin:0}
p,small{color:var(--app-text-2);white-space:pre-wrap}
</style>
