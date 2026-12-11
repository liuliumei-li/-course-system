<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { fetchHealth, type HealthResponse } from '@/api/system'

const health = ref<HealthResponse | null>(null)
const error = ref('')
const loading = ref(false)

async function load() {
  loading.value = true
  error.value = ''
  try {
    health.value = await fetchHealth()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    loading.value = false
  }
}

onMounted(load)

const nextSteps = [
  'M1：课程 / 文档 CRUD + 上传，PDF 解析成带页码的文本',
  'M1：切块 → Ollama 批量向量化 → 写入 Chroma',
  'M2：/api/search 返回 top-k 片段（含文档名、页码、分数）',
  'M3：/api/chat 接入 DeepSeek，回答带 [1][2] 引用',
]
</script>

<template>
  <div class="home">
    <el-card shadow="never" class="card">
      <template #header>
        <div class="card-header">
          <span>环境自检</span>
          <el-button :loading="loading" size="small" @click="load">重新检测</el-button>
        </div>
      </template>

      <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />

      <template v-else-if="health">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="后端状态">
            <el-tag :type="health.status === 'ok' ? 'success' : 'warning'">
              {{ health.status }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="版本">
            {{ health.version }} / {{ health.environment }}
          </el-descriptions-item>
          <el-descriptions-item label="关系库">
            <el-tag :type="health.dependencies.database === 'up' ? 'success' : 'danger'">
              {{ health.dependencies.database }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="Ollama">
            <el-tag :type="health.dependencies.ollama === 'up' ? 'success' : 'info'">
              {{ health.dependencies.ollama }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="大模型">
            {{ health.config.llm_model }}
            <el-tag
              class="ml"
              size="small"
              :type="health.config.llm_configured ? 'success' : 'warning'"
            >
              {{ health.config.llm_configured ? '已配置 Key' : '未配置 Key' }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="Embedding">
            {{ health.config.embedding_model }}（{{ health.config.embedding_dim }} 维）
          </el-descriptions-item>
        </el-descriptions>

        <el-alert
          v-if="health.dependencies.ollama !== 'up'"
          class="tip"
          type="warning"
          show-icon
          :closable="false"
          title="Ollama 未连通"
          description="先在终端执行 ollama serve（或启动 Ollama 应用），再执行 ollama list 确认 qwen3-embedding:0.6b 已下载，然后刷新本页。"
        />
      </template>

      <el-skeleton v-else :rows="4" animated />
    </el-card>

    <el-card shadow="never" class="card">
      <template #header><span>下一步</span></template>
      <ol class="steps">
        <li v-for="s in nextSteps" :key="s">{{ s }}</li>
      </ol>
    </el-card>
  </div>
</template>

<style scoped>
.home {
  display: flex;
  flex-direction: column;
  gap: 16px;
  /* 布局外壳去掉了 padding，这里补回来 */
  max-width: 900px;
  margin: 0 auto;
  padding: 24px;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.tip {
  margin-top: 16px;
}

.ml {
  margin-left: 8px;
}

.steps {
  margin: 0;
  padding-left: 20px;
  line-height: 2;
  color: #606266;
}
</style>
