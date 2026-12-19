<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'
import { getDocument, GlobalWorkerOptions, TextLayer, type PDFDocumentProxy } from 'pdfjs-dist'
import worker from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import {getToken} from '@/composables/auth'
GlobalWorkerOptions.workerSrc=worker
const props=defineProps<{doc:number;position:number;text?:string;url:string}>()
const emit=defineEmits<{page:[value:number]}>()
const page=ref(Math.max(1,props.position)), pages=ref(0),zoom=ref(1)
const host=ref<HTMLDivElement>(), busy=ref(true),failure=ref(false)
const groups=ref<HTMLElement[][]>([]), current=ref(0)
const job=getDocument({url:'/api/documents/'+props.doc+'/file',httpHeaders:{Authorization:'Bearer '+getToken()},cMapUrl:'/pdf/cmaps/',cMapPacked:true,standardFontDataUrl:'/pdf/standard_fonts/',wasmUrl:'/pdf/wasm/'})
let pdf:PDFDocumentProxy|undefined, sequence=0
function normalize(s:string){return s.normalize('NFKC').toLowerCase().replace(/[\s•·]/gu,'')}
function locate(divs:HTMLElement[]){
  const lines=(props.text||'').split(/\n+/).map(normalize).filter(t=>t.length>=3)
  const spans=divs.map(el=>({el,text:normalize(el.textContent||'')})).filter(x=>x.text)
  const full=spans.map(x=>x.text).join('')
  let cursor=0
  for(const line of lines){
    const at=full.indexOf(line,cursor)
    if(at===-1) continue
    let pos=0
    const group:HTMLElement[]=[]
    for(const {el,text} of spans){
      if(pos<at+line.length && pos+text.length>at) group.push(el)
      pos+=text.length
    }
    if(group.length) groups.value.push(group)
    cursor=at+line.length
  }
  if(groups.value.length) move(0)
}
function move(delta:number){
  const count=groups.value.length
  current.value=(current.value+delta+count)%count
  groups.value.forEach((row,i)=>row.forEach(el=>{el.classList.add('hit');el.classList.toggle('focused',i===current.value)}))
  groups.value[current.value]?.[0]?.scrollIntoView({block:'center',inline:'nearest'})
}
async function render(){
  if(!pdf||!host.value)return
  const seq=++sequence
  busy.value=true; groups.value=[];current.value=0
  try {
    const p=await pdf.getPage(page.value)
    if(seq!==sequence||!host.value)return
    const viewport=p.getViewport({scale:Math.min(2,(host.value.clientWidth-16)/p.getViewport({scale:1}).width)*zoom.value})
    const box=document.createElement('div'),canvas=document.createElement('canvas'),layer=document.createElement('div')
    box.className='paper';layer.className='textLayer'
    const density=Math.min(2,window.devicePixelRatio||1)
    canvas.width=viewport.width*density; canvas.height=viewport.height*density
    box.style.width=viewport.width+'px'; box.style.height=viewport.height+'px'
    box.style.setProperty('--total-scale-factor',String(viewport.scale))
    box.append(canvas,layer)
    await p.render({canvas,viewport,transform:[density,0,0,density,0,0]}).promise
    if(seq!==sequence||!host.value)return
    host.value.replaceChildren(box);host.value.scrollTop=0
    const tl=new TextLayer({textContentSource:p.streamTextContent(),container:layer,viewport})
    try{await tl.render()}catch{return}
    if(seq===sequence&&page.value===props.position)locate(tl.textDivs)
  }catch{if(seq===sequence)failure.value=true}
  finally{if(seq===sequence)busy.value=false}
}
watch([page,zoom],()=>{emit('page',page.value);void render()})
onMounted(async()=>{
  try{pdf=await job.promise;pages.value=pdf.numPages
    if(page.value>pages.value){failure.value=true;busy.value=false;return}
    await render()
  }catch{failure.value=true;busy.value=false}
})
onBeforeUnmount(()=>{sequence++;void job.destroy()})
</script>
<template>
<div class="viewer">
  <div class="controls">
    <el-button :disabled="page<=1" @click="page--">上一页</el-button>
    <span>{{page}} / {{pages||'…'}}</span>
    <el-button :disabled="page>=pages" @click="page++">下一页</el-button>
    <el-button aria-label="缩小" :disabled="zoom<=0.65" @click="zoom-=0.2">−</el-button>
    <el-button aria-label="放大" :disabled="zoom>=2.5" @click="zoom+=0.2">＋</el-button>
    <template v-if="groups.length">
      <el-button @click="move(-1)">上一处</el-button>{{current+1}} / {{groups.length}}<el-button @click="move(1)">下一处</el-button>
    </template>
  </div>
  <small v-if="text && !failure && !groups.length && !busy && page===position">未匹配到可高亮文字，请对照引用片段核对本页。</small>
  <iframe v-if="failure" :src="url+'#page='+page" title="课件原文"/>
  <div v-else class="pages" ref="host" v-loading="busy"/>
</div>
</template>
<style scoped>
.viewer{display:flex;flex-direction:column;height:100%;min-height:0;gap:10px}
.controls{display:flex;gap:6px;flex-wrap:wrap;align-items:center;font-size:14px}
.controls .el-button{margin:0;padding:6px 10px}
.pages,iframe{flex:1;border:none;overflow:auto;background:#e7ebf1;padding:8px}
.pages :deep(.paper){margin:auto;position:relative;background:white}
.pages :deep(canvas){width:100%;height:100%}
.pages :deep(.textLayer){position:absolute;inset:0;overflow:hidden;line-height:1;text-align:initial;text-size-adjust:none;--min-font-size:1}
.pages :deep(.textLayer span){position:absolute;color:transparent;white-space:pre;transform-origin:0 0;font-size:calc(var(--total-scale-factor)*var(--min-font-size)*var(--font-height));transform:rotate(var(--rotate,0deg)) scaleX(var(--scale-x,1)) scale(calc(1 / var(--min-font-size)))}
.pages :deep(.hit){background:#ffdd4166}
.pages :deep(.focused){background:#ff9d3388;outline:1px solid #cf7300}
</style>
