<script setup lang="ts">
import { withToken } from '@/composables/auth'
import VideoPlayer from './VideoPlayer.vue'
const props=defineProps<{course:number;doc:number;title:string;position:number;video:boolean;text?:string}>()
import {defineAsyncComponent,ref} from 'vue'
import {useRouter} from 'vue-router'
import {ElMessage} from 'element-plus'
const PdfPage=defineAsyncComponent(()=>import('./PdfPage.vue'))
const router=useRouter()
const emit=defineEmits(['close'])
const visible=ref(true),ready=ref(false),page=ref(props.position)
const url=withToken('/api/documents/'+props.doc+'/file')
function ask(chunk?:string){
  visible.value=false
  router.push({path:'/courses/'+props.course+'/chat',query:chunk?{chunk,from:Date.now()}:{doc:props.doc,position:page.value,from:Date.now()}})
}
async function copy(){
  try{await navigator.clipboard.writeText(props.text||'');ElMessage.success('已复制原文')}
  catch{ElMessage.warning('请选中原文手动复制')}
}
</script>
<template>
<el-drawer v-model="visible" size="min(94vw,940px)" :title="title" @opened="ready=true" @closed="emit('close')">
<div style="height:100%;display:flex;flex-direction:column;gap:12px">
  <div>
    <el-button v-if="!video" type="primary" @click="ask()">就本页提问</el-button>
    <el-button v-if="text" @click="copy">复制引用</el-button>
    <a style="margin-left:12px" :href="video?url:url+'#page='+page" target="_blank" rel="noreferrer">新窗口打开</a>
  </div>
  <details v-if="text"><summary>查看引用片段</summary><p style="max-height:16vh;overflow:auto;white-space:pre-wrap">{{text}}</p></details>
  <template v-if="ready">
    <VideoPlayer v-if="video" :src="url" :start="position" :doc="doc" @ask="ask"/>
    <PdfPage v-else :url="url" :doc="doc" :position="position" :text="text" @page="page=$event"/>
  </template>
</div>
</el-drawer>
</template>
