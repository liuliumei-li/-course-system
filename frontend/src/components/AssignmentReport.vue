<script setup lang="ts">
import {computed} from 'vue'
type Topic={name:string;rate:number}
export type Report={enrolled:number;submitted:number;graded:number;average:number|null;low:number|null;high:number|null;passed:number|null;excellent:number|null;topics:Topic[];distribution:number[];items:{stem:string;topic:string;number:number;kind:string;rate:number|null;wrong:string[];marked:number;options:Record<string,number>}[]}
const props=defineProps<{data:Report}>()
defineEmits<{jump:[index:number]}>()
const completed=computed(()=>Math.round(100*props.data.submitted/Math.max(props.data.enrolled,1)))
const sorted=computed(()=>[...props.data.items].sort((a,b)=>b.wrong.length-a.wrong.length))
function pct(n:number|null){return n==null?'—':n+'%'}
const axes=computed(()=>props.data.topics.slice(0,6))
function vertex(i:number,r:number){
  const angle=i*2*Math.PI/axes.value.length-Math.PI/2
  return [140+r*Math.cos(angle),118+r*Math.sin(angle)]
}
function polygon(level?:number){
  return axes.value.map((t,i)=>vertex(i,0.88*(level??t.rate)).join(',')).join(' ')
}
</script>
<template>
<div class="metrics">
<div class="grid">
<el-progress type="dashboard" :percentage="completed" :width="105"><b>{{completed}}%</b><small>提交率</small></el-progress>
<div><small>已交 / 应交</small>{{data.submitted}} / {{data.enrolled}}</div>
<div><small>待批改</small>{{data.submitted-data.graded}}</div>
<div><small>平均分</small>{{data.average??'—'}}</div>
<div><small>最低 / 最高</small>{{data.low??'—'}} / {{data.high??'—'}}</div>
<div><small>及格率</small>{{pct(data.passed)}}</div>
<div><small>优秀率</small>{{pct(data.excellent)}}</div>
</div>
<small>成绩统计仅含 {{data.graded}} 份已批改答卷，按得分率 60% 及格、90% 优秀。未交不记零分。</small>
<div v-if="data.graded" class="plots">
<div><h3>成绩分布 · 得分率</h3>
<div class="bars"><div v-for="(n,i) in data.distribution" :key="i">{{n}} 人<i :style="{height:100*n/Math.max(...data.distribution,1)+'px'}"/>{{['＜60','60–69','70–79','80–89','≥90'][i]}}%</div></div></div>
<div><h3>知识点得分率 · 由低到高</h3>
<div class="topics"><div v-for="t in data.topics" :key="t.name">{{t.name}}<el-progress :percentage="t.rate" :color="t.rate<60?'#d97706':'#5266da'"/></div></div></div>
</div>
<details v-if="axes.length>=3"><summary>知识点雷达图 · 查看得分率最低的 {{axes.length}} 项</summary>
<div class="plots"><svg viewBox="0 0 280 240" width="100%" height="230" aria-label="知识点得分率">
<polygon v-for="v in [25,50,75,100]" :key="v" :points="polygon(v)" fill="none" stroke="var(--el-border-color)"/>
<polygon :points="polygon()" stroke="var(--app-primary)" stroke-width="2" fill="var(--app-primary)" fill-opacity=".18"/>
<text v-for="(t,i) in axes" :key="t.name" :x="vertex(i,105)[0]" :y="vertex(i,105)[1]" text-anchor="middle" dominant-baseline="middle" fill="currentColor">{{i+1}}</text>
</svg><div><div v-for="(t,i) in axes" :key="t.name">{{i+1}}. {{t.name}} · {{t.rate}}%</div></div></div></details>
<h3>逐题分析 · 按未满分人数排序</h3>
<details v-for="q in sorted" :key="q.number">
<summary>第 {{q.number}} 题 · {{q.topic}}　{{q.kind==='short'?'得分率':'正确率'}} {{pct(q.rate)}}　{{q.wrong.length}} 人未满分</summary>
<p>{{q.stem}}</p>
<span v-for="(n,key) in q.options" :key="key">{{key}} · {{n}} 人　</span>
<p>已判 {{q.marked}} 份 · 未满分学生 {{q.wrong.join('、')||'无'}}</p>
<el-button link type="primary" @click="$emit('jump',q.number-1)">查看题目与出处</el-button>
</details>
</div>
</template>
<style scoped>
.grid,.plots{display:grid;grid-template-columns:repeat(auto-fit,minmax(105px,1fr));align-items:center;gap:14px}
.grid{text-align:center;font-size:19px;font-weight:650}
.plots{grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));gap:28px}
small{display:block;font-size:13px;color:var(--app-text-2);font-weight:400;margin:6px 0}
h3{font-size:16px}
.bars{height:166px;display:flex;align-items:end;justify-content:space-around;text-align:center;font-size:12px}
i{display:block;width:30px;margin:4px auto;background:var(--app-primary);border-radius:5px 5px 0 0}
.topics{height:166px;overflow:auto;font-size:13px}
details{padding:10px 0;border-top:1px solid var(--app-border);font-size:14px}
summary{cursor:pointer;font-weight:550}
</style>
