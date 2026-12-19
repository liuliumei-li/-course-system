<script setup lang="ts">
import {computed} from 'vue'
import MarkdownIt from 'markdown-it'
import DOMPurify from 'dompurify'
import katex from 'katex'
import 'katex/dist/katex.min.css'
import hljs from 'highlight.js/lib/common'
import 'highlight.js/styles/github.css'
import type {SourceRef} from '@/api/types'
import {formatLocation} from '@/utils/location'
const props=defineProps<{content:string;sources:SourceRef[]}>()
const emit=defineEmits<{cite:[n:number]}>()
const md=new MarkdownIt({html:false,breaks:true,highlight(code,lang){
  return lang && hljs.getLanguage(lang)?hljs.highlight(code,{language:lang}).value:''
}})
md.disable(['image','link','autolink','reference'])
md.renderer.rules.text=(tokens,i)=>{
  const esc=md.utils.escapeHtml
  return tokens[i]!.content.split(/(\[\d+\]|\$\$[^$]+\$\$|\$[^$\n]+\$)/g).map(part=>{
    if(/^\[\d+\]$/.test(part)){
      const n=Number(part.slice(1,-1)),s=props.sources[n-1]
      if(s)return '<button class="cite-inline" data-ref="'+n+'" title="'+esc(s.doc_name+' · '+formatLocation(s))+'">'+part+'</button>'
    }
    if(/^\$[^$]/.test(part)||part.startsWith('$$')){
      const size=part.startsWith('$$')?2:1
      if(part.length>2*size&&part.endsWith('$'.repeat(size)))
        return katex.renderToString(part.slice(size,-size),{throwOnError:false,displayMode:size===2,trust:false,maxSize:10,maxExpand:200,output:'html'})
    }
    return esc(part)
  }).join('')
}
const html=computed(()=>DOMPurify.sanitize(md.render(props.content)))
function click(e:MouseEvent){
  const button=(e.target as HTMLElement).closest('button[data-ref]')
  if(button)emit('cite',Number(button.getAttribute('data-ref')))
}
</script>
<template><div class="rich" v-html="html" @click="click"/></template>
<style scoped>
.rich{white-space:normal;overflow-x:auto;max-width:100%;overflow-wrap:anywhere}
.rich :deep(p){margin:.4em 0}
.rich :deep(pre){overflow:auto;background:#f6f8fa;color:#202432;padding:12px;border-radius:8px}
.rich :deep(table){border-collapse:collapse}
.rich :deep(td),.rich :deep(th){border:1px solid var(--el-border-color);padding:6px 10px}
.rich :deep(.cite-inline){cursor:pointer;color:var(--el-color-primary);background:var(--el-color-primary-light-9);border:0;border-radius:5px}
</style>
