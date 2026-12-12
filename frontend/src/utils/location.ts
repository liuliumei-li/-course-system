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

/**
 * 紧凑位置：给气泡里的小标签用。
 * 「第21页」→「21页」，省两个字，一行能多放一个标签。
 */
export function formatLocationShort(
  source: Pick<SourceRef, 'location_type' | 'location_value' | 'page_no'>,
): string {
  if (source.location_type === 'time') {
    return formatSeconds(source.location_value ?? 0)
  }
  return `${source.location_value ?? source.page_no}页`
}

/**
 * 文档简称：去掉「第N章-」这种章节前缀，太长再截断。
 *
 * 目录里显示全名（《第3章-软件需求》），但气泡里的出处标签宽度有限，
 * 五个标签并排时全名会换行成两行，反而更难读。
 * 章节号在同一个课程里几乎是噪音——学生记的是「软件需求」而不是「第3章」。
 */
export function shortDocName(name: string): string {
  const stripped = name.replace(/^第[0-9一二三四五六七八九十百]+章[\s\-—_·.]*/, '').trim()
  const base = stripped || name
  return base.length > 6 ? `${base.slice(0, 6)}…` : base
}
