<script setup lang="ts">
import { currentUser, withToken } from '@/composables/auth'
import VideoPlayer from './VideoPlayer.vue'
const props=defineProps<{course:number;doc:number;title:string;position:number;video:boolean;text?:string;resume?:boolean}>()
import {ref, shallowRef, onUnmounted} from 'vue'
import {useRouter} from 'vue-router'
import {ElMessage} from 'element-plus'
const PdfPage=shallowRef<typeof import('./PdfPage.vue')['default']>()
const router=useRouter()
const emit=defineEmits(['close'])
const bookmark=['reader',currentUser()?.id,props.course,props.doc,props.title].join(':')
const visible=ref(true),full=ref(false),page=ref(props.position)
const status=ref<'loading'|'ready'|'error'>('loading')
const attempt=ref(0)
const originY=window.scrollY
const originPath=router.currentRoute.value.fullPath
if(props.resume){
  try{
    const saved=Number(localStorage.getItem(bookmark))
    if(Number.isSafeInteger(saved)&&saved>0)page.value=saved
  }catch{ /* 本机存储不可用时从头开始 */ }
}
function remember(value:number){
  page.value=value
  if(!props.resume)return
  try{localStorage.setItem(bookmark,String(value))}catch{ /* 阅读不依赖本机存储 */ }
}
let timer:number
function finish(state:'ready'|'error'){
  clearTimeout(timer)
  status.value=state
}
async function load(){
  const id=++attempt.value
  status.value='loading'
  clearTimeout(timer)
  timer=window.setTimeout(()=>finish('error'),30000)
  if(!props.video){
    try{PdfPage.value=(await import('./PdfPage.vue')).default}
    catch{if(id===attempt.value)finish('error')}
  }
}
void load()
onUnmounted(()=>clearTimeout(timer))
function close(){
  emit('close')
  if(router.currentRoute.value.fullPath===originPath)window.scrollTo(0,originY)
}
const url=withToken('/api/documents/'+props.doc+'/file')
function ask(chunk?:string,selection=''){
  visible.value=false
  router.push({path:'/courses/'+props.course+'/chat',state:{readerSelection:selection},query:chunk?{chunk,from:Date.now()}:{doc:props.doc,position:page.value,from:Date.now()}})
}
async function copy(){
  try{await navigator.clipboard.writeText(props.text||'');ElMessage.success('已复制原文')}
  catch{ElMessage.warning('请选中原文手动复制')}
}
</script>
<template>
<el-drawer v-model="visible" append-to-body class="course-reader" :size="full?'100vw':'min(96vw,940px)'" :title="title" @closed="close">
<div class="reader">
  <div class="actions">
    <el-button v-if="!video" type="primary" :disabled="status!=='ready'" @click="ask()">就本页提问</el-button>
    <el-button v-if="text" @click="copy">复制引用</el-button>
    <el-button @click="full=!full">{{full?'退出全屏':'全屏阅读'}}</el-button>
    <a :href="video?url+'#t='+page:url+'#page='+page" target="_blank" rel="noreferrer">新窗口打开 ↗</a>
  </div>
  <details v-if="text"><summary>查看引用片段</summary><p style="max-height:16vh;overflow:auto;white-space:pre-wrap">{{text}}</p></details>
  <div class="stage">
    <template v-if="status!=='error'">
      <VideoPlayer v-if="video" :key="attempt" :src="url" :start="page" :doc="doc" @ask="ask"
        @ready="finish('ready')" @failed="finish('error')" @progress="remember"/>
      <PdfPage v-else-if="PdfPage" :key="attempt" :position="page" :origin="position" :resume="resume" :doc="doc" :text="text"
        @page="remember" @ready="finish('ready')" @failed="finish('error')" @ask="ask(undefined,$event)"/>
    </template>
    <div v-if="status==='loading'" class="notice" role="status">
      <p>正在加载课件…</p><el-skeleton :rows="6" animated/>
    </div>
    <div v-if="status==='error'" class="notice" role="alert">
      <p>课件预览加载失败，请重试或在新窗口打开。</p>
      <el-button type="primary" @click="load">重新加载</el-button>
    </div>
  </div>
</div>
</el-drawer>
</template>
<style scoped>
:global(.course-reader .el-drawer__header){margin:0;padding:16px 20px;border-bottom:1px solid var(--el-border-color-lighter);overflow-wrap:anywhere}
:global(.course-reader .el-drawer__body){padding:0;min-height:0}
.reader,.stage{display:flex;flex-direction:column;min-height:0;gap:10px}
.reader{height:100%;padding:12px 16px;box-sizing:border-box}
.stage{position:relative;flex:1}
.actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.actions .el-button{margin:0;padding:8px 12px}
.actions a{margin-left:auto;font-size:14px;text-decoration:none;color:var(--el-color-primary)}
.notice{position:absolute;inset:0;background:var(--el-fill-color-light);padding:5%;border-radius:10px;text-align:center;overflow:auto}
.notice p{margin:18px auto;color:var(--el-text-color-regular)}
.notice .el-skeleton{max-width:720px;margin:auto;text-align:left}
@media(max-width:560px){.reader{padding:8px}.actions .el-button{padding:6px 8px}}
</style>
