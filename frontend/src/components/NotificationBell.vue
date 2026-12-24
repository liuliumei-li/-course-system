<script setup lang="ts">
import {ref,watch,onMounted,onUnmounted} from 'vue'
import {Bell} from '@element-plus/icons-vue'
import {currentUser} from '@/composables/auth'
import {clearNotices,notices,unread,noticeError,refreshNotices} from '@/composables/notices'
const shown=ref(false)
let timer:number
function refresh(){
  if(!document.hidden)void refreshNotices()
}
watch(()=>currentUser()?.id,()=>{
  clearNotices()
  refresh()
},{immediate:true})
onMounted(()=>{
  timer=window.setInterval(refresh,15000)
  document.addEventListener('visibilitychange',refresh)
  window.addEventListener('focus',refresh)
})
onUnmounted(()=>{
  window.clearInterval(timer)
  document.removeEventListener('visibilitychange',refresh)
  window.removeEventListener('focus',refresh)
  clearNotices()
})
</script>
<template>
<el-popover v-model:visible="shown" placement="bottom-end" width="min(360px,92vw)" trigger="click" @show="refresh">
  <template #reference>
    <button class="bell" :aria-label="'作业消息，'+unread.length+' 条未读'">
      <el-badge :value="unread.length" :max="99" :hidden="!unread.length">
        <el-icon :size="21"><Bell/></el-icon>
      </el-badge>
    </button>
  </template>
  <div class="head"><b>作业消息</b><el-button v-if="unread.length" text size="small" @click="refreshNotices(unread)">全部已读</el-button></div>
  <el-button v-if="noticeError" text @click="refresh">消息更新失败，点击重试</el-button>
  <p v-else-if="!notices.length">暂无作业消息</p>
  <div class="feed">
    <router-link v-for="n in notices" :key="n.id" :class="{fresh:n.unread}"
      :to="{path:'/courses/'+n.course_id+'/assignments',query:{aid:n.id,view:Date.now()}}" @click="shown=false">
      <span>{{n.label}} · {{n.course}}</span>
      <strong>{{n.title}}</strong>
      <small>截止 {{new Date(n.deadline).toLocaleString('zh-CN',{hour12:false})}}</small>
    </router-link>
  </div>
</el-popover>
</template>
<style scoped>
.bell{width:38px;height:42px;display:grid;place-items:center;cursor:pointer;border:none;background:transparent;color:inherit;border-radius:10px;flex-shrink:0}
.bell:hover,.feed a:hover{background:var(--el-fill-color-light)}
.head{display:flex;justify-content:space-between;align-items:center;padding:4px 6px 10px}
.feed{max-height:min(60vh,440px);overflow:auto}
.feed a{display:grid;gap:4px;position:relative;padding:12px 10px 12px 20px;border-top:1px solid var(--el-border-color-lighter);color:inherit;text-decoration:none;overflow-wrap:anywhere}
.fresh:before{content:'';position:absolute;left:5px;top:18px;width:7px;height:7px;border-radius:50%;background:var(--el-color-danger)}
span,small,p{color:var(--el-text-color-secondary);font-size:12px}
.fresh span{color:var(--el-color-primary)}
</style>
