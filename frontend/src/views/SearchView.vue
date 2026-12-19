<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { Search } from '@element-plus/icons-vue'
import { listDocuments } from '@/api/course'
import { searchDocuments } from '@/api/search'
import { currentUser } from '@/composables/auth'
import type { DocumentItem, SearchHit } from '@/api/types'
import { formatSeconds } from '@/utils/location'
import SourceReader from '@/components/SourceReader.vue'

const courseId = Number(useRoute().params.id)
const docs = ref<DocumentItem[]>([])
const q = ref('')
const scope = ref<number[]>([])
const modes = {hybrid:'混合检索', keyword:'关键词检索', vector:'语义检索'}
const mode = ref<keyof typeof modes>('hybrid')
const media = ref('')
const terms = ref<string[]>([])
const choices = computed(()=>docs.value.filter(d=>!media.value || d.media_type===media.value))
watch(media,()=>{ scope.value=scope.value.filter(id=>choices.value.some(d=>d.id===id)) })
function parts(h:SearchHit) {
  const list=terms.value.filter(Boolean).sort((a,b)=>b.length-a.length)
  const text=snippet(h), result:{text:string;match:boolean}[]=[]
  let start=0
  for(let i=0;i<text.length;) {
    const word=list.find(t=>text.slice(i,i+t.length).toLowerCase()===t.toLowerCase())
    if(!word) { i++; continue }
    if(i>start) result.push({text:text.slice(start,i),match:false})
    result.push({text:text.slice(i,i+word.length),match:true})
    i+=word.length; start=i
  }
  if(start<text.length) result.push({text:text.slice(start),match:false})
  return result
}
function metric(h:SearchHit){
  if(mode.value==='keyword') return 'BM25 '+h.bm25?.toFixed(2)
  if(h.rerank_score!=null) return '重排分 '+h.rerank_score.toFixed(3)
  return h.rrf!=null?'RRF '+h.rrf.toFixed(5):'余弦相似度 '+h.score.toFixed(3)
}
const hits = ref<SearchHit[]>()
watch([q,mode,scope,media],()=>{hits.value=undefined},{deep:true,flush:'sync'})
const busy = ref(false)
const error = ref('')
const elapsed = ref(0)
const selected = ref<SearchHit>()
const root = '/courses/' + courseId
const key = 'queries:' + currentUser()?.id + ':' + courseId
const saved=ref<SearchHit[]>(JSON.parse(localStorage.getItem(key+':saved')||'[]'))
const votes=ref<Record<string,string>>(JSON.parse(localStorage.getItem(key+':votes')||'{}'))
function vote(id:string,label:string){
  const k=q.value+'|'+id
  votes.value[k]=votes.value[k]===label?'':label
  localStorage.setItem(key+':votes',JSON.stringify(votes.value))
}
function pinned(h:SearchHit){return saved.value.some(x=>x.chunk_id===h.chunk_id)}
function pin(h:SearchHit){
  saved.value=pinned(h)?saved.value.filter(x=>x.chunk_id!==h.chunk_id):[h,...saved.value].slice(0,60)
  localStorage.setItem(key+':saved',JSON.stringify(saved.value))
}
const comparison=ref<{name:string;hits:SearchHit[];ms:number}[]>([])
watch([q,scope,media,mode],()=>comparison.value=[],{deep:true})
async function compare(){
  busy.value=true
  error.value=''
  comparison.value=[]
  try{
    comparison.value=await Promise.all((Object.keys(modes) as (keyof typeof modes)[]).map(async k=>{
      const res=await searchDocuments(q.value.trim(),courseId,5,scope.value,k,media.value)
      return {name:modes[k],hits:res.hits,ms:res.elapsed_ms}
    }))
  }catch(e){error.value=(e as Error).message}finally{busy.value=false}
}
const recent = ref<string[]>(JSON.parse(localStorage.getItem(key) || '[]'))
function remember(items:string[]) {
  recent.value = items.slice(0,10)
  localStorage.setItem(key,JSON.stringify(recent.value))
}
function snippet(h:SearchHit) { return h.text.replace(/^《[^\n]+\n/,'') }
const topics = computed(() => [...new Set(hits.value?.map(h=>snippet(h).split('\n')[0]?.trim()).filter(t=>t && t.length <= 28))].slice(0,6))
async function run(term=q.value) {
  if (busy.value || !term.trim()) return
  q.value=term.trim()

  busy.value=true
  error.value=''
  hits.value=undefined
  try {
    const result=await searchDocuments(q.value,courseId,8,scope.value,mode.value,media.value)
    hits.value=result.hits
    terms.value=[q.value,...result.terms]
    elapsed.value=result.elapsed_ms
    remember([q.value,...recent.value.filter(t=>t!==q.value)])
  } catch(e) {error.value=(e as Error).message}
  finally {busy.value=false}
}
onMounted(async()=>{
  try {docs.value=(await listDocuments(courseId)).filter(d=>d.status==='indexed')}
  catch(e) {error.value=(e as Error).message}
})
</script>
<template>
  <main class="find">
    <header><h1>知识检索</h1><router-link :to="root">课件知识库 · {{ docs.length }} 份可检索</router-link></header>
    <form @submit.prevent="run()">
      <el-input v-model="q" aria-label="检索内容" placeholder="输入关键词或描述你想了解的问题" clearable :maxlength="200" size="large" :prefix-icon="Search" :disabled="busy"/>
      <el-button type="primary" native-type="submit" size="large" :loading="busy" :disabled="!docs.length || !q.trim()">检索</el-button>
    </form>
    <div class="options">
      <el-radio-group v-model="mode" :disabled="busy" aria-label="检索方式">
        <el-radio-button v-for="(label,k) in modes" :key="k" :value="k">{{label}}</el-radio-button>
      </el-radio-group>
      <el-select v-model="media" :disabled="busy" clearable placeholder="全部类型" aria-label="文件类型" style="width:132px">
        <el-option v-for="(n,k) in {pdf:'PDF',pptx:'PPT',docx:'Word',video:'视频'}" :key="k" :value="k" :label="n"/>
      </el-select>
      <el-select v-model="scope" multiple collapse-tags collapse-tags-tooltip :disabled="busy" clearable placeholder="全部课件" aria-label="课件范围">
        <el-option v-for="d in choices" :key="d.id" :value="d.id" :label="d.filename"/>
      </el-select>
      <el-button :disabled="busy||!q.trim()||!docs.length" @click="compare">对比三种检索</el-button>
    </div>
    <div v-if="comparison.length" class="compare">
      <section v-for="group in comparison" :key="group.name">
        <header><h2>{{group.name}}</h2><small>{{group.ms}} ms</small></header>
        <button class="file" v-for="(h,i) in group.hits" :key="h.chunk_id" @click="selected=h">{{i+1}}. {{h.doc_name}} · {{h.location_type==='time'?formatSeconds(h.location_value):'第 '+h.location_value+' 页'}}</button>
        <small v-if="!group.hits.length">无匹配</small>
      </section>
    </div>
    <el-alert v-if="error" type="error" :title="error" :closable="false"/>
    <div class="columns">
      <section v-loading="busy" aria-live="polite">
        <template v-if="hits">
          <header><h2>{{hits.length}} 个相关片段</h2><small>{{elapsed}} ms</small></header>
          <p v-if="!hits.length">当前范围没有匹配内容，请更换关键词或扩大课件范围。</p>
          <article v-for="h in hits" :key="h.chunk_id">
            <button class="title" @click="selected=h">{{h.doc_name}} · {{h.location_type==='time'?formatSeconds(h.location_value):'第 '+h.location_value+' 页'}}</button>
            <p><template v-for="(part,i) in parts(h)" :key="i"><mark v-if="part.match">{{part.text}}</mark><template v-else>{{part.text}}</template></template></p>
            <footer><button @click="selected=h">查看原文</button>
              <router-link :to="{path:root+'/chat',query:{topic:q,chunk:h.chunk_id}}">向 AI 提问</router-link>
              <button @click="pin(h)">{{pinned(h)?'取消收藏':'收藏'}}</button>
              <button v-for="label in ['有用','无关']" :key="label" @click="vote(h.chunk_id,label)">{{votes[q+'|'+h.chunk_id]===label?'✓ ':''}}{{label}}</button>
              <small>{{ metric(h) }}</small>
            </footer>
          </article>
        </template>
        <template v-else-if="!busy">
          <h2>可检索的课件</h2>
          <p v-if="!docs.length">暂无已完成索引的课件。</p>
          <button class="file" v-for="d in choices" :key="d.id" @click="scope=[d.id]">{{d.filename}}<small>{{d.chunk_count}} 个片段</small></button>
        </template>
      </section>
      <aside>
        <h2>我的收藏 · {{saved.length}}</h2>
        <small>收藏与反馈仅保存在本机</small>
        <div v-for="h in saved" :key="h.chunk_id">
          <button @click="selected=h">{{h.doc_name}} · {{snippet(h).slice(0,22)}}</button><button @click="pin(h)">移除</button>
        </div>
        <template v-if="topics.length"><h2>相关知识点</h2><button v-for="t in topics" :key="t" @click="run(t)">{{t}}</button></template>
        <header><h2>最近搜索</h2><button v-if="recent.length" @click="remember([])">清空</button></header>
        <small v-if="!recent.length">搜索记录仅保存在本机。</small>
        <button v-for="t in recent" :key="t" @click="run(t)">{{t}}</button>
      </aside>
    </div>
    <SourceReader v-if="selected" :course="courseId" :doc="Number(selected.chunk_id.split(':')[0])" :title="selected.doc_name" :position="selected.location_value" :video="selected.location_type==='time'" :text="snippet(selected)" @close="selected=undefined"/>
  </main>
</template>
<style scoped>
.compare{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(290px,100%),1fr));gap:12px;margin-bottom:20px}footer{flex-wrap:wrap}
mark{background:#ffea94;color:#36280b}footer small{margin-left:auto}.find{max-width:1160px;margin:auto;padding:32px 4%;font-size:15px}
h1,h2{margin:0;font-size:26px}h2{font-size:17px}
header,form,.options,footer,.file{display:flex;align-items:center;gap:12px}
header,.file{justify-content:space-between}
form{margin:24px 0 16px}form .el-input{min-width:0}form button{padding-inline:26px}
.options{flex-wrap:wrap;margin-bottom:28px}.options .el-select{width:min(100%,320px)}
.columns{display:grid;grid-template-columns:minmax(0,1fr) minmax(200px,26%);gap:36px}
section{background:var(--app-surface);border:1px solid var(--app-border);border-radius:14px;padding:20px 24px;min-height:200px}
article,.file{padding:18px 0;border-top:1px solid var(--app-border);width:100%}
section header,section h2{margin-bottom:12px}header h2{margin:0}
article:last-child{padding-bottom:0}
p{line-height:1.85;white-space:pre-line;overflow-wrap:anywhere;color:var(--app-text-2);max-height:11em;overflow:auto}
a,button{font:inherit;font-size:14px;cursor:pointer;color:var(--app-primary);text-decoration:none}
button:not(.el-button){background:none;border:none;text-align:left;overflow-wrap:anywhere}
button:hover:not(.el-button),a:hover{text-decoration:underline;text-underline-offset:4px}
small{color:var(--app-text-2);flex-shrink:0}
.title{font-size:17px;font-weight:600}
aside button:not(.el-button){display:block;padding:8px 0;color:var(--app-text-2)}
aside header{margin:16px 0 8px}aside header:first-child{margin-top:0}
@media(max-width:760px){.columns{grid-template-columns:100%;gap:16px}.find{padding:18px 14px}section{padding:16px}form button{padding-inline:16px}h1{font-size:21px}footer{flex-wrap:wrap}}
</style>
