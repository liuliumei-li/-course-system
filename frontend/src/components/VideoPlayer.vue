<script setup lang="ts">
/**
 * 视频播放器：支持"从指定秒数开始播放"。
 *
 * 关键点是 seek 的时机：metadata 没加载完时设置 currentTime 无效，
 * 所以要么等 loadedmetadata 事件，要么在已经就绪（readyState >= 1）时直接设。
 * 另外自动播放常被浏览器策略拦截，这里 catch 掉，不弹错误。
 */
import { onMounted, ref } from 'vue'

const props = defineProps<{
  src: string
  /** 起始秒数；0 表示从头播 */
  start?: number
}>()

const video = ref<HTMLVideoElement | null>(null)

function seekToStart() {
  const el = video.value
  if (!el) return
  const seconds = props.start ?? 0
  if (seconds > 0) {
    el.currentTime = seconds
    // 浏览器可能因为"没有用户手势"拒绝自动播放，静默忽略即可
    el.play().catch(() => undefined)
  }
}

onMounted(() => {
  const el = video.value
  if (!el) return
  if (el.readyState >= 1) {
    seekToStart()
  } else {
    el.addEventListener('loadedmetadata', seekToStart, { once: true })
  }
})
</script>

<template>
  <div class="player-wrap">
    <video ref="video" :src="src" controls preload="metadata" class="player" />
    <p class="hint">可从引用时间点继续播放，也可拖动进度条</p>
  </div>
</template>

<style scoped>
.player-wrap {
  height: 100%;
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 16px;
  background: #0b0d10;
}

.player {
  width: 100%;
  max-height: calc(100% - 32px);
  border-radius: var(--app-r);
  background: #000;
  outline: none;
}

.hint {
  margin: 12px 0 0;
  text-align: center;
  font-size: 12px;
  color: #8a929c;
}
</style>
