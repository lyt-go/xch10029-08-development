<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button v-if="meta.canCreate !== false" class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="supportsRecheck && recheckKey(row)"
              class="link"
              type="button"
              :data-testid="`recheck-${row.id}`"
              @click="openRecheck(row)"
            >
              复查对账
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="requiredCreateFields.includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="actionForm.open" class="modal-backdrop" data-testid="action-modal">
      <form class="modal" @submit.prevent="submitActionForm">
        <h3>{{ actionForm.action }} · {{ actionForm.row?.[identificationField] ?? actionForm.row?.id }}</h3>
        <p class="page-desc">{{ actionHint(actionForm.action) }}</p>
        <label v-for="field in actionForm.fields" :key="field.key" class="create-field">
          <span>{{ field.label }}</span>
          <input
            v-model="actionForm.values[field.key]"
            :data-testid="`action-value-${field.key}`"
            :placeholder="field.placeholder || ''"
          />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="closeActionForm">取消</button>
          <button class="btn primary" data-testid="submit-action" type="submit" :disabled="actionForm.submitting">
            {{ actionForm.submitting ? '提交中…' : '确认执行' }}
          </button>
        </div>
        <p v-if="actionForm.error" class="error-text">{{ actionForm.error }}</p>
      </form>
    </div>

    <div v-if="recheck.open" class="modal-backdrop" data-testid="recheck-modal">
      <section class="modal">
        <h3>复查对账 · {{ recheck.inspectionNo }}</h3>
        <p v-if="recheck.error" class="error-text">{{ recheck.error }}</p>
        <p v-if="recheck.message" class="error-text">{{ recheck.message }}</p>
        <p v-if="recheck.data" class="page-desc">
          实际接手人：{{ recheck.data['有效确认']?.账号 ? `${recheck.data['有效确认'].账号}（${recheck.data['有效确认'].班组}）` : (recheck.data['仍具备资格']?.length ? recheck.data['仍具备资格'].map((item) => `${item.账号}（${item.班组}）`).join('、') : '暂无人具备领办资格') }}
        </p>
        <p v-if="recheck.data?.['有效确认']" data-testid="valid-confirm" class="page-desc">
          已有效结果：{{ recheck.data['有效确认'].流水编号 }} · {{ recheck.data['有效确认'].账号 }}：
          {{ recheck.data['有效确认'].结果 }}
        </p>
        <p v-if="recheck.recordsMessage" data-testid="records-message" class="page-desc">{{ recheck.recordsMessage }}</p>
        <h4>交接班与交割明细</h4>
        <div class="table-scroll"><table class="data-table">
          <thead><tr><th>交接班编号</th><th>账号</th><th>班组</th><th>值班区域</th><th>签收状态</th><th>资格说明</th></tr></thead>
          <tbody>
            <tr v-for="item in recheck.data?.['资格'] ?? []" :key="item.交接班编号 + item.账号">
              <td>{{ item.交接班编号 }}</td>
              <td>{{ item.账号 }}</td>
              <td>{{ item.班组 }}</td>
              <td>{{ item.值班区域 }}</td>
              <td>{{ item.签收状态 }}</td>
              <td :class="item.具备资格 ? '' : 'error-text'">{{ item.原因 }}</td>
            </tr>
          </tbody>
        </table></div>
        <h4>各账号拿到了什么</h4>
        <div class="table-scroll"><table class="data-table">
          <thead><tr><th>账号</th><th>班组</th><th>是否仍具备资格</th><th>流水与状态</th><th>有效结果</th></tr></thead>
          <tbody>
            <tr v-for="account in recheck.conflict?.账号 ?? []" :key="account.账号" :data-testid="`conflict-${account.账号}`">
              <td>{{ account.账号 }}</td>
              <td>{{ account.班组 }}</td>
              <td>{{ account.具备资格 ? '是' : '否' }}</td>
              <td>
                <span v-for="move in account.拿到什么" :key="move.流水编号">
                  {{ move.流水编号 }}：{{ move.状态 }}（{{ move.取得结果 }}）
                </span>
              </td>
              <td>{{ account.有效结果 || '—' }}</td>
            </tr>
          </tbody>
        </table></div>
        <div class="page-actions">
          <button class="btn" type="button" data-testid="open-records" @click="openRecords">打开原处理记录</button>
          <button class="btn" type="button" data-testid="close-recheck" @click="recheck.open = false">关闭</button>
        </div>
      </section>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  inspectionConflict,
  inspectionRecords,
  listEntries,
  moduleMeta,
  reconcileInspection,
  runAction as applyAction,
} from '@/api/backend-service'
import type { EntryRow, RecheckConflict, RecheckReconciliation } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const requiredCreateFields = meta.requiredFields ?? meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const supportsRecheck = computed(() => ['site_inspect', 'duty_schedule', 'recheck_sheet'].includes(meta.key))
const identificationField = computed(() => meta.key === 'site_inspect' ? '检查编号' : '交接班编号')

type ActionField = { key: string; label: string; placeholder?: string }
const actionForm = ref<{
  open: boolean
  action: string
  row: EntryRow | null
  fields: ActionField[]
  values: Record<string, string>
  submitting: boolean
  error: string
}>({ open: false, action: '', row: null, fields: [], values: {}, submitting: false, error: '' })

const recheck = ref<{
  open: boolean
  inspectionNo: string
  data: RecheckReconciliation | null
  conflict: RecheckConflict | null
  message: string
  recordsMessage: string
  error: string
}>({ open: false, inspectionNo: '', data: null, conflict: null, message: '', recordsMessage: '', error: '' })

function actionFields(action: string, row: EntryRow): ActionField[] {
  const accountField = { key: '账号', label: '操作账号', placeholder: '例如 孙工' }
  const teamField = { key: '班组', label: '操作班组', placeholder: '例如 宝兴二班' }
  if (action === '签收交班') return [accountField, teamField]
  if (action === '确认领办') return [accountField, teamField]
  if (action === '确认复查结果') {
    return [
      accountField,
      teamField,
      { key: '检查结果', label: '复查结果', placeholder: '填写现场复查结论' },
      { key: '结论', label: '结论（情况稳定/情况恶化/需应急）', placeholder: '可留空自动判断' },
      { key: '结果来源', label: '结果来源（现场/补交）', placeholder: '默认现场' },
      { key: '提交时间', label: '提交时间（补交必填）', placeholder: 'YYYY-MM-DD HH:MM:SS' },
    ]
  }
  if (action === '签发复查交割') {
    return [
      { key: '接班办理人', label: '接班办理人', placeholder: '留空则沿用值班记录' },
      { key: '接班班组', label: '接班班组', placeholder: '留空则沿用值班记录' },
      { key: '留给原办理人', label: '明确留给原办理人（是/否）', placeholder: '否' },
    ]
  }
  if (action === '退回交割') {
    return [{ key: '原因', label: '退回原因', placeholder: '说明交班遗留问题' }]
  }
  return []
}

function actionHint(action: string): string {
  if (action === '签收交班') return '只有复查区域内的接班班组、接班办理人签收后才能继续办理。'
  if (action === '确认领办') return '确认后即取得领办资格；已办理的会打开原处理记录。'
  if (action === '确认复查结果') return '一份检查只能有效确认一次；补交结果不得早于交班签发。'
  if (action === '签发复查交割') return '未办复查必须指定接班人或明确留给原办理人。'
  return ''
}

function isDirectAction(action: string): boolean {
  return !['签收交班', '确认领办', '确认复查结果', '签发复查交割', '退回交割'].includes(action)
}

function openRecheck(row: EntryRow) {
  return loadRecheck(recheckKey(row))
}

function recheckKey(row: EntryRow): string {
  return String(row['检查编号'] ?? row['关联检查编号'] ?? '').trim()
}

async function loadRecheck(no: string) {
  recheck.value = {
    open: true, inspectionNo: no, data: null, conflict: null, message: '', recordsMessage: '', error: '',
  }
  try {
    const [data, conflict] = await Promise.all([reconcileInspection(no), inspectionConflict(no)])
    recheck.value.data = data
    recheck.value.conflict = conflict
  } catch (error) {
    recheck.value.error = error instanceof Error ? error.message : '复查对账读取失败'
  }
}

async function openRecords() {
  const no = recheck.value.inspectionNo
  try {
    const data = await inspectionRecords(no)
    recheck.value.data = data
    const record = (data['原处理记录'] as Record<string, unknown> | undefined) ?? {}
    const valid = (record['有效办理'] as Record<string, unknown> | null) ?? null
    recheck.value.recordsMessage = valid
      ? `原处理记录：${valid['流水编号']} · ${valid['账号']}：${valid['取得结果']}`
      : '原处理记录：暂无有效办理'
  } catch (error) {
    recheck.value.error = error instanceof Error ? error.message : '原处理记录读取失败'
  }
}

async function submitActionForm() {
  const form = actionForm.value
  if (!form.row) return
  form.submitting = true
  form.error = ''
  try {
    const result = await applyAction(meta.key, Number(form.row.id), form.action, form.values)
    if (!result.ok) throw new Error(result.message)
    form.open = false
    await reload()
    const no = String(form.row['检查编号'] ?? form.row['关联检查编号'] ?? '').trim()
    if (no) await loadRecheck(no)
  } catch (error) {
    form.error = error instanceof Error ? error.message : '操作失败'
  } finally {
    form.submitting = false
  }
}

function closeActionForm() {
  actionForm.value.open = false
}

const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  if (!isDirectAction(action)) {
    actionForm.value = {
      open: true, action, row, fields: actionFields(action, row), values: {}, submitting: false, error: '',
    }
    return
  }
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
