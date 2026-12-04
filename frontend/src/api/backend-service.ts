import { fetchJson, postJson } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult, CrossModuleResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const result: PageResult = await fetchJson(`/api/${key}?${query}`)
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  return await postJson(`/api/${key}`, { values })
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  return await postJson(`/api/${key}/${id}/actions`, { action })
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await fetch(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  return await fetchJson('/api/overview')
}

/** 跨模块关联查询：查询 target 模块中引用 source 模块中 sourceId 的记录 */
export async function crossModuleQuery(
  sourceModule: string,
  sourceId: number,
  targetModule: string,
  linkField?: string,
): Promise<CrossModuleResult> {
  const params = new URLSearchParams()
  if (linkField) params.set('link_field', linkField)
  const query = params.toString()
  return await fetchJson(`/api/cross/${sourceModule}/${sourceId}/${targetModule}${query ? '?' + query : ''}`)
}

/** 查看模块的跨模块引用关系 */
export async function moduleReferences(module: string): Promise<{
  module: string
  entity: string
  references_out: Record<string, string>
  referenced_by: { module: string; via_field: string }[]
}> {
  return await fetchJson(`/api/refs/${module}`)
}

/** 全程链路追踪：从任意模块的记录出发，获取完整上下游链路 */
export async function traceEntryChain(
  module: string,
  entryId: number,
): Promise<{
  entry: { module: string; id: number; data: Record<string, unknown> }
  upstream: { module: string; field: string; value: string; data: Record<string, unknown> }[]
  downstream: { module: string; field: string; value: string; data: Record<string, unknown> }[]
  upstream_count: number
  downstream_count: number
}> {
  return await fetchJson(`/api/trace/${module}/${entryId}`)
}

/** 全链路完整性校验：检查所有三条业务链路的跨模块引用是否都有效 */
export async function checkChains(): Promise<{
  [variety: string]:
    | { entries: number; errors: string[]; status: string }
    | { total_chains: number; total_errors: number; all_valid: boolean }
  _summary: { total_chains: number; total_errors: number; all_valid: boolean }
}> {
  return await fetchJson('/api/chains/check')
}

/* ---------- 装车准备看板 ---------- */

export type LoadingTrace = { 时间: string; 事件: string; 说明: string }

export type LoadingBox = {
  箱号: string
  关联发运批次: string
  垛位: string
  关联拣货单: string
  当前标签版本: string
  预扫回执号: string
  预扫时间: string
  预扫标签版本: string
  交付时间: string
  签收人: string
  交付回执号: string
  status: string
  留痕: LoadingTrace[]
}

/** 看板行：一行一个 发运批次×垛位，分别列出，不做跨垛位合并 */
export type BoardRow = {
  发运批次: string
  垛位: string
  承运单位: string
  发运日期: string
  收货地址: string
  发运单状态: string
  拣货单号: string
  拣货单状态: string
  计划箱数: number
  待交接: number
  已预扫: number
  待复核: number
  已交付: number
  boxes: LoadingBox[]
}

export type ReceiptView = {
  回执号: string
  箱号: string
  关联发运批次: string
  垛位: string
  关联拣货单: string
  预扫时间: string
  预扫标签版本: string
  当前标签版本: string
  交付时间: string
  签收人: string
  状态: string
  判定?: string
  处理建议?: string
}

export async function loadBoard(): Promise<{ rows: BoardRow[] }> {
  return await fetchJson('/api/loading/board')
}

export async function prescanBox(payload: {
  箱号: string
  拣货单号: string
  操作人: string
}): Promise<ActionResult> {
  return await postJson('/api/loading/prescan', payload)
}

export async function deliverBox(payload: {
  箱号: string
  回执号: string
  签收人: string
  拣货单号?: string
}): Promise<ActionResult> {
  return await postJson('/api/loading/deliver', payload)
}

export async function recheckBox(payload: {
  箱号: string
  仓管人: string
}): Promise<ActionResult> {
  return await postJson('/api/loading/recheck', payload)
}

export async function correctLabel(payload: {
  发运批次: string
  垛位: string
  新标签版本: string
  操作人: string
  原因: string
}): Promise<ActionResult> {
  return await postJson('/api/loading/label-corrections', payload)
}

export async function checkReceipt(receiptNo: string): Promise<ReceiptView> {
  return await fetchJson(`/api/loading/receipts/${encodeURIComponent(receiptNo)}`)
}