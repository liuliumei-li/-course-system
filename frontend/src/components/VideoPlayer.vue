<script setup lang="ts">
import {onMounted,ref,watch,nextTick} from 'vue'
import {http} from '@/api/client'
const props=defineProps<{src:string;doc:number;start:number}>()
const emit=defineEmits<{ask:[id:string];ready:[];failed:[];progress:[value:number]}>()
type Segment={chunk_id:string;start:number;text:string}
const rows=ref<Segment[]>([]),video=ref<HTMLVideoElement>(),list=ref<HTMLElement>()
const active=ref(-1),duration=ref(0),status=ref('正在读取转写…')
function time(n:number){return Math.floor(n/60)+':'+String(Math.floor(n%60)).padStart(2,'0')}
function update(){
  const t=video.value?.currentTime??props.start
  if(video.value?.readyState && Math.floor(t)!==props.start)emit('progress',Math.floor(t))
  active.value=rows.value.reduce((a,r,i)=>r.start<=t?i:a,-1)
}
function seek(seconds:number){
  if(!video.value)return
  duration.value=video.value.duration
  if(!video.value.readyState)return
  video.value.currentTime=seconds>=duration.value?0:seconds
  update()
}
watch(active,async()=>{await nextTick();list.value?.querySelector('.active')?.scrollIntoView({block:'nearest'})})
onMounted(async()=>{
  try{
    rows.value=(await http.get<Segment[]>('/documents/'+props.doc+'/segments')).data
    status.value='此视频暂无可用转写'
    update()
  }catch{status.value='转写加载失败，仍可播放视频'}
})
</script>
<template>
<video ref="video" :src="src" controls preload="metadata" @loadedmetadata="seek(start);emit('ready')" @error="emit('failed')" @timeupdate="update"/>
<div v-if="rows.length">
  <el-button :disabled="active<=0" @click="seek(rows[active-1]!.start)">上一段</el-button>
  <el-button :disabled="active>=rows.length-1" @click="seek(rows[active+1]!.start)">下一段</el-button>
  <el-button type="primary" :disabled="active<0" @click="$emit('ask',rows[active]!.chunk_id)">就此段提问</el-button>
  <p>点击转写跳转，结束时间按下一段起点或片尾估算。</p>
</div>
<p v-else>{{status}}</p>
<div class="transcript" ref="list">
  <button v-for="(r,i) in rows" :key="r.chunk_id" :class="{active:i===active}" @click="seek(r.start)">
    <strong>{{time(r.start)}} – {{time(rows[i+1]?.start??duration)}}</strong> {{r.text}}
  </button>
</div>
</template>
<style scoped>
video{width:100%;max-height:42vh;background:#111}
.transcript{overflow:auto}
button:not(.el-button){display:block;width:100%;padding:12px;border:0;background:transparent;color:inherit;text-align:left;line-height:1.7;cursor:pointer}
button.active,button:hover{background:var(--el-color-primary-light-9);color:var(--el-color-primary)}
</style>
