/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  canCreate?: boolean
  requiredFields?: string[]
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow & { 交割?: RecheckReconciliation }
}

export type RecheckAttempt = {
  流水编号?: string
  账号?: string
  班组?: string
  动作?: string
  状态?: string
  取得结果?: string
  提交时间?: string
  生效?: boolean
  [key: string]: unknown
}

export type EligibilityItem = {
  交接班编号?: string
  账号: string
  班组: string
  值班区域: string
  签收状态: string
  具备资格: boolean
  原因: string
}

export type RecheckReconciliation = {
  检查编号?: string
  检查?: EntryRow | null
  交割单?: EntryRow | null
  交接班?: EntryRow[]
  办理流水?: RecheckAttempt[]
  资格?: EligibilityItem[]
  仍具备资格?: EligibilityItem[]
  有效确认?: {
    流水编号: string
    账号: string
    班组: string
    结果: string
    确认时间: string
  } | null
  [key: string]: unknown
}

export type RecheckConflict = {
  检查编号: string
  有效确认: RecheckReconciliation['有效确认']
  仍具备资格: EligibilityItem[]
  账号: {
    账号: string
    班组: string
    流水: string[]
    拿到什么: {
      流水编号: string
      动作: string
      状态: string
      取得结果: string
      生效: boolean
      提交时间: string
    }[]
    具备资格: boolean
    有效结果?: string
    资格说明?: string
    交接班编号?: string
  }[]
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
