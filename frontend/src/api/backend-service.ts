import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  EntryRow,
  OverviewResult,
  PageResult,
  RecheckConflict,
  RecheckReconciliation,
} from '@/data/types'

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
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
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
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
  values: Record<string, string> = {},
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, values }),
  })
  return await response.json()
}

export async function reconcileInspection(no: string): Promise<RecheckReconciliation> {
  const response = await request(`/api/recheck/${encodeURIComponent(no)}/reconcile`)
  if (!response.ok) throw new Error('复查对账读取失败')
  return await response.json() as RecheckReconciliation
}

export async function inspectionConflict(no: string): Promise<RecheckConflict> {
  const response = await request(`/api/recheck/${encodeURIComponent(no)}/conflict`)
  if (!response.ok) throw new Error('办理冲突读取失败')
  return await response.json() as RecheckConflict
}

export async function inspectionRecords(no: string): Promise<RecheckReconciliation> {
  const response = await request(`/api/recheck/${encodeURIComponent(no)}/records`)
  if (!response.ok) throw new Error('原处理记录读取失败')
  return await response.json() as RecheckReconciliation
}

export async function handoverRecords(handoverNo: string): Promise<Record<string, unknown>> {
  const response = await request(`/api/recheck/handover/${encodeURIComponent(handoverNo)}`)
  if (!response.ok) throw new Error('交接班回查失败')
  return await response.json() as Record<string, unknown>
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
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
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
