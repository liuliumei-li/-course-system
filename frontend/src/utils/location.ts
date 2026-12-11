/**
 * 位置格式化：把「第 3 页」和「12:34」统一在一处渲染。
 *
 * 为什么要单独一个文件：出处会被气泡里的标签、右栏卡片、未来的检索结果页
 * 三处显示，各写一遍迟早出现「第 3 页」和「3:00」混着显示的情况。
 * 后端 prompt.format_location 保持同样规则，两边的文案才对得上。
 */

import type { SourceRef } from '@/api/types'

/** 秒数 → m:ss */
export function formatSeconds(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds))
  return `${Math.floor(safe / 60)}:${String(safe % 60).padStart(2, '0')}`
}

/** 渲染出处位置 */
export function formatLocation(
  source: Pick<SourceRef, 'location_type' | 'location_value' | 'page_no'>,
): string {
  if (source.location_type === 'time') {
    return formatSeconds(source.location_value ?? 0)
  }
  // 老数据没有 location_value 时退回 page_no
  return `第${source.location_value ?? source.page_no}页`
}
