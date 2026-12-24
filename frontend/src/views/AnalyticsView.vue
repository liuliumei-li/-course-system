<script setup lang="ts">
/**
 * 学情监控（教师）。
 *
 * 回答两个问题：
 *   1. 学生在反复问什么 → 哪些知识点没讲透
 *   2. 哪些问题被拒答了 → 资料里缺什么
 *
 * "提问总数"只说明用得勤，这两个才指向该补什么。
 */
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { getAnalytics } from '@/api/analytics'
import type { CourseAnalytics } from '@/api/types'

const route = useRoute()
const router = useRouter()
const courseId = computed(() => Number(route.params.id))

const data = ref<CourseAnalytics | null>(null)
const loading = ref(false)
const error = ref('')

/** 高频词的相对长度：以最高频为 100%，画成条形 */
const maxKeywordCount = computed(() =>
  Math.max(1, ...(data.value?.keywords.map((k) => k.count) ?? [1])),
)

/** 趋势的最大值，用于画柱子 */
const maxDailyCount = computed(() =>
  Math.max(1, ...(data.value?.daily.map((d) => d.count) ?? [1])),
)

async function load() {
  loading.value = true
  error.value = ''
  try {
    data.value = await getAnalytics(courseId.value)
  } catch (e) {
    const msg = (e as Error).message
    // 后端对学生返回 403，这里给出比"该操作需要教师账号"更清楚的说法
    error.value = msg.includes('教师') ? '学情监控仅对教师开放' : msg
    ElMessage.error(error.value)
  } finally {
    loading.value = false
  }
}

function openConversation(id: number) {
  // 直接跳到对话页并定位到该会话（对话页会从路由 query 读取）
  router.push({ path: `/courses/${courseId.value}/chat`, query: { conversation: String(id) } })
}

onMounted(load)
</script>

<template>
  <div class="page" v-loading="loading">
    <div class="toolbar">
      <div class="left">
        <el-button text @click="router.push(`/courses/${courseId}`)">← 返回资料</el-button>
        <h2>{{ data?.course_name ?? '学情监控' }}</h2>
        <el-tag size="small" type="warning">教师视角</el-tag>
      </div>
      <el-button @click="load">刷新</el-button>
    </div>

    <el-alert v-if="error" :title="error" type="warning" show-icon :closable="false" />

    <template v-if="data">
      <!-- 概览 -->
      <div class="stats">
        <div class="stat">
          <span class="num">{{ data.student_count }}</span>
          <span class="label">选课学生</span>
        </div>
        <div class="stat">
          <span class="num">{{ data.conversation_count }}</span>
          <span class="label">学生会话</span>
        </div>
        <div class="stat">
          <span class="num">{{ data.question_count }}</span>
          <span class="label">提问条数</span>
        </div>
        <div class="stat">
          <span class="num" :class="{ warn: data.refuse_rate > 0.3 }">
            {{ (data.refuse_rate * 100).toFixed(0) }}%
          </span>
          <span class="label">拒答率（{{ data.refused_count }} 条）</span>
        </div>
      </div>

      <div class="columns">
        <!-- 高频提问 -->
        <section class="panel">
          <h3>学生反复问的</h3>
          <p class="hint">出现次数越多，越可能是课件没讲清楚的地方</p>

          <ul v-if="data.keywords.length" class="kw-list">
            <li v-for="k in data.keywords" :key="k.word" class="kw-item">
              <span class="kw-word">{{ k.word }}</span>
              <span class="kw-bar">
                <i :style="{ width: `${(k.count / maxKeywordCount) * 100}%` }" />
              </span>
              <span class="kw-count">{{ k.count }}</span>
            </li>
          </ul>
          <p v-else class="empty">还没有学生提问</p>
        </section>

        <!-- 趋势 -->
        <section class="panel">
          <h3>提问趋势</h3>
          <p class="hint">按天统计学生提问条数</p>

          <div v-if="data.daily.length" class="trend">
            <div v-for="d in data.daily" :key="d.date" class="trend-col">
              <span class="trend-count">{{ d.count }}</span>
              <div class="trend-bar">
                <i :style="{ height: `${Math.max(6, (d.count / maxDailyCount) * 100)}%` }" />
              </div>
              <span class="trend-date">{{ d.date.slice(5) }}</span>
            </div>
          </div>
          <p v-else class="empty">还没有数据</p>
        </section>
      </div>

      <!-- 最近提问 -->
      <section class="panel">
        <h3>最近的学生提问</h3>
        <p class="hint">标记「已拒答」的，说明资料里没找到依据——这些正是该补的内容</p>

        <el-table v-if="data.recent_questions.length" :data="data.recent_questions" stripe>
          <el-table-column prop="student" label="学生" width="110" />
          <el-table-column prop="question" label="问题" min-width="280" show-overflow-tooltip />
          <el-table-column label="结果" width="100">
            <template #default="{ row }">
              <el-tag :type="row.refused ? 'danger' : 'success'" size="small">
                {{ row.refused ? '已拒答' : '已回答' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="时间" width="170">
            <template #default="{ row }">
              {{ new Date(row.asked_at).toLocaleString() }}
            </template>
          </el-table-column>
          <el-table-column label="操作" width="90">
            <template #default="{ row }">
              <el-button link type="primary" @click="openConversation(row.conversation_id)">
                查看
              </el-button>
            </template>
          </el-table-column>
        </el-table>
        <p v-else class="empty">还没有学生提问</p>
      </section>
    </template>
  </div>
</template>

<style scoped>
.page {
  max-width: 1100px;
  margin: 0 auto;
  padding: 24px;
}

.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

.left {
  display: flex;
  align-items: center;
  gap: 10px;
}

.left h2 {
  margin: 0;
  font-size: 18px;
}

/* ---- 概览数字 ---- */
.stats {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
  margin-bottom: 16px;
}

.stat {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 14px 16px;
  border: 1px solid var(--app-border);
  border-radius: var(--app-r);
  background: var(--app-surface);
  box-shadow: var(--app-shadow);
}

.num {
  font-size: 24px;
  font-weight: 700;
  color: var(--app-text);
  font-variant-numeric: tabular-nums;
}

.num.warn {
  color: var(--el-color-danger);
}

.label {
  font-size: 12px;
  color: var(--app-text-3);
}

/* ---- 两列面板 ---- */
.columns {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  margin-bottom: 16px;
}

.panel {
  padding: 16px;
  border: 1px solid var(--app-border);
  border-radius: var(--app-r);
  background: var(--app-surface);
  box-shadow: var(--app-shadow);
}

.panel h3 {
  margin: 0 0 4px;
  font-size: 15px;
}

.hint {
  margin: 0 0 12px;
  font-size: 12px;
  color: var(--app-text-3);
}

.empty {
  margin: 8px 0;
  font-size: 13px;
  color: var(--app-text-3);
}

/* ---- 高频词条 ---- */
.kw-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.kw-item {
  display: grid;
  grid-template-columns: 88px 1fr 28px;
  align-items: center;
  gap: 10px;
  font-size: 13px;
}

.kw-word {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.kw-bar {
  height: 8px;
  border-radius: 4px;
  background: var(--app-surface-2);
  overflow: hidden;
}

.kw-bar i {
  display: block;
  height: 100%;
  border-radius: 4px;
  background: var(--app-primary);
}

.kw-count {
  text-align: right;
  color: var(--app-text-3);
  font-variant-numeric: tabular-nums;
}

/* ---- 趋势柱 ---- */
.trend {
  display: flex;
  align-items: flex-end;
  gap: 10px;
  height: 140px;
  padding-top: 8px;
}

.trend-col {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: flex-end;
  gap: 4px;
  flex: 1;
  height: 100%;
}

.trend-count {
  font-size: 11px;
  color: var(--app-text-3);
}

.trend-bar {
  width: 100%;
  max-width: 36px;
  height: 100%;
  display: flex;
  align-items: flex-end;
  background: var(--app-surface-2);
  border-radius: 4px;
  overflow: hidden;
}

.trend-bar i {
  width: 100%;
  background: var(--app-primary);
  border-radius: 4px;
}

.trend-date {
  font-size: 11px;
  color: var(--app-text-3);
}

.stats { gap: 0; background: var(--app-primary-weak); padding: 10px; border-radius: 14px; margin-bottom: 24px; }
.stat { flex-direction: column-reverse; border: 0; box-shadow: none; background: transparent; }
.num { font-size: 30px; color: var(--app-primary); }
.panel { min-width: 0; padding: 22px; box-shadow: none; border: 0; }
.trend { overflow-x: auto; }
@media(max-width: 740px) {
  .stats { grid-template-columns: repeat(2,minmax(0,1fr)); }
  .columns { grid-template-columns: minmax(0,1fr); }
  .panel { padding: 14px; }
}


.toolbar .left h2 { font-size: clamp(22px, 2.5vw, 29px); line-height: 1.4; }
.toolbar .left { min-width: 0; }

</style>
