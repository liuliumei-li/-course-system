<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'
import { getDocument, GlobalWorkerOptions, TextLayer, type PDFDocumentProxy } from 'pdfjs-dist'
import worker from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import {getToken} from '@/composables/auth'
GlobalWorkerOptions.workerSrc=worker
const props=defineProps<{doc:number;position:number;text?:string;origin:number;resume?:boolean}>()
const emit=defineEmits<{page:[value:number];ready:[];failed:[reason:string];ask:[text:string]}>()
const page=ref(Math.max(1,props.position)), pages=ref(0),zoom=ref(1)
const host=ref<HTMLDivElement>(), busy=ref(true)
const selected=ref('')
function selectionChanged(){
  const s=window.getSelection()
  selected.value=s && !s.isCollapsed && host.value?.contains(s.anchorNode) && host.value.contains(s.focusNode)
    ? s.toString().trim() : ''
}
function jump(e:Event){
  const field=e.target as HTMLInputElement
  const n=Number(field.value)
  if(Number.isInteger(n)&&n>=1&&n<=pages.value)page.value=n
  field.value=String(page.value)
}
let width=0
let resizing:number
const resize=new ResizeObserver(()=>{
  clearTimeout(resizing)
  if(host.value && width!==host.value.clientWidth)resizing=window.setTimeout(render,120)
})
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
  if(!pdf||!host.value||host.value.clientWidth<=16)return
  width=host.value.clientWidth
  selected.value=''
  const seq=++sequence
  busy.value=true; groups.value=[];current.value=0
  try {
    const p=await pdf.getPage(page.value)
    if(seq!==sequence||!host.value)return
    const viewport=p.getViewport({scale:Math.min(2,(host.value.clientWidth-16)/p.getViewport({scale:1}).width)*zoom.value})
    const box=document.createElement('div'),canvas=document.createElement('canvas'),layer=document.createElement('div')
    box.className='paper';layer.className='textLayer'
    const density=Math.min(2,window.devicePixelRatio||1,Math.sqrt(16000000/(viewport.width*viewport.height)))
    canvas.width=viewport.width*density; canvas.height=viewport.height*density
    box.style.width=viewport.width+'px'; box.style.height=viewport.height+'px'
    box.style.setProperty('--total-scale-factor',String(viewport.scale))
    box.append(canvas,layer)
    await p.render({canvas,viewport,transform:[density,0,0,density,0,0]}).promise
    if(seq!==sequence||!host.value)return
    host.value.replaceChildren(box);host.value.scrollTop=0;host.value.scrollLeft=0
    emit('page',page.value)
    emit('ready')
    const tl=new TextLayer({textContentSource:p.streamTextContent(),container:layer,viewport})
    try{await tl.render()}catch{return}
    if(seq===sequence&&page.value===props.origin)locate(tl.textDivs)
  }catch{if(seq===sequence)emit('failed','第 '+page.value+' 页渲染失败。')}
  finally{if(seq===sequence)busy.value=false}
}
watch([page,zoom],()=>{void render()})
onMounted(async()=>{
  document.addEventListener('selectionchange',selectionChanged)
  if(host.value)resize.observe(host.value)
  try{pdf=await job.promise;pages.value=pdf.numPages
    if(page.value>pages.value){
      if(props.resume)page.value=1
      else emit('failed','引用页码超出当前课件范围。')
      return
    }
    await render()
  }catch{if(host.value)emit('failed','阅读器无法打开此 PDF。')}
})
onBeforeUnmount(()=>{
  sequence++
  clearTimeout(resizing)
  document.removeEventListener('selectionchange',selectionChanged)
  resize.disconnect()
  void job.destroy()
})
</script>
<template>
<div class="viewer">
  <div class="controls">
    <el-button :disabled="page<=1" @click="page--">上一页</el-button>
    <input type="number" aria-label="跳转到页码" min="1" :max="pages" :value="page" @change="jump" @keydown.enter.prevent="jump"/>
    <span>/ {{pages||'…'}} 页</span>
    <el-button :disabled="page>=pages" @click="page++">下一页</el-button>
    <el-button aria-label="缩小" :disabled="zoom<=0.65" @click="zoom-=0.2">−</el-button>
    <el-button text title="恢复适合宽度" @click="zoom=1">{{Math.round(zoom*100)}}%</el-button>
    <el-button aria-label="放大" :disabled="zoom>=2.5" @click="zoom+=0.2">＋</el-button>
    <template v-if="groups.length">
      <el-button @click="move(-1)">上一处</el-button>{{current+1}} / {{groups.length}}<el-button @click="move(1)">下一处</el-button>
    </template>
  </div>
  <small v-if="text && !groups.length && !busy && page===origin">未匹配到可高亮文字，请对照引用片段核对本页。</small>
  <div class="pages" ref="host" v-loading="busy"/>
  <el-button v-if="selected" class="ask-selection" type="primary" @mousedown.prevent @click="emit('ask',selected)">
    {{selected.length>400?'就前 400 字提问':'就选中文字提问'}}
  </el-button>
</div>
</template>
<style scoped>
.viewer{display:flex;flex-direction:column;height:100%;min-height:0;gap:10px;position:relative}
.ask-selection{position:absolute;bottom:18px;left:50%;transform:translateX(-50%);margin:0;box-shadow:0 3px 14px #14214144}
.controls input{width:58px;height:32px;text-align:center;background:var(--el-bg-color);color:inherit;border:1px solid var(--el-border-color);border-radius:6px}
.controls{display:flex;gap:6px;flex-wrap:wrap;align-items:center;font-size:14px}
.controls .el-button{margin:0;padding:6px 10px}
.pages{flex:1;overflow:auto;background:#e7ebf1;padding:8px;border-radius:8px;overscroll-behavior:contain}
.pages :deep(.textLayer span::selection){background:#4579ff66;color:transparent}
.pages :deep(.paper){margin:auto;position:relative;background:white}
.pages :deep(canvas){width:100%;height:100%}
.pages :deep(.textLayer){position:absolute;inset:0;overflow:hidden;line-height:1;text-align:initial;text-size-adjust:none;--min-font-size:1}
.pages :deep(.textLayer span){position:absolute;color:transparent;white-space:pre;transform-origin:0 0;font-size:calc(var(--total-scale-factor)*var(--min-font-size)*var(--font-height));transform:rotate(var(--rotate,0deg)) scaleX(var(--scale-x,1)) scale(calc(1 / var(--min-font-size)))}
.pages :deep(.hit){background:#ffdd4166}
.pages :deep(.focused){background:#ff9d3388;outline:1px solid #cf7300}
</style>
