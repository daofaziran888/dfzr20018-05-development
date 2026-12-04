<template>
  <section class="page" data-module="loading-board">
    <header class="page-head">
      <div>
        <h2>装车准备看板</h2>
        <p class="page-desc">
          按已分配垛位逐行展示装车进度：同一发运单的多个垛位分别列出，预扫与实际交付分别留痕，
          车队凭装车拣货单核对已交到车边的箱。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="open-receipt" type="button" @click="openModal('receipt')">
          回执核验
        </button>
        <button class="btn" data-testid="reload" type="button" @click="reload">刷新看板</button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card"><span class="stat-label">垛位行数</span><strong class="stat-value">{{ filteredRows.length }}</strong></article>
      <article class="stat-card"><span class="stat-label">待交接箱</span><strong class="stat-value">{{ sumOf('待交接') }}</strong></article>
      <article class="stat-card"><span class="stat-label">已预扫未交付</span><strong class="stat-value">{{ sumOf('已预扫') }}</strong></article>
      <article class="stat-card"><span class="stat-label">待仓管复核</span><strong class="stat-value">{{ sumOf('待复核') }}</strong></article>
      <article class="stat-card"><span class="stat-label">已交付离库</span><strong class="stat-value">{{ sumOf('已交付') }}</strong></article>
    </div>

    <form class="filter-bar" @submit.prevent="reload">
      <label class="filter-item">
        <span>发运批次</span>
        <input v-model="filterBatch" data-testid="filter-batch" placeholder="按发运批次检索" />
      </label>
      <label class="filter-item checkbox-item">
        <input v-model="showDelivered" type="checkbox" data-testid="toggle-delivered" />
        <span>显示已交付离库箱</span>
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <p v-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>
    <p v-if="notice" class="notice-text" role="status">{{ notice }}</p>

    <div v-for="group in groupedRows" :key="group.batch" class="shipment-group">
      <h3 class="group-title">
        发运批次 {{ group.batch }}
        <span class="group-meta">
          {{ group.rows[0].承运单位 }} · 发运日期 {{ group.rows[0].发运日期 }} · {{ group.rows[0].收货地址 }}
        </span>
      </h3>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>垛位</th><th>装车拣货单</th><th>计划箱数</th><th>待交接</th>
              <th>已预扫</th><th>待复核</th><th>已交付</th><th>可执行动作</th>
            </tr>
          </thead>
          <tbody>
            <template v-for="row in group.rows" :key="`${row.发运批次}-${row.垛位}`">
              <tr :data-testid="`stack-${row.发运批次}-${row.垛位}`">
                <td>{{ row.垛位 }}</td>
                <td>
                  <template v-if="row.拣货单号">{{ row.拣货单号 }}（{{ row.拣货单状态 }}）</template>
                  <template v-else>待领取</template>
                </td>
                <td>{{ row.计划箱数 }}</td>
                <td>{{ row.待交接 }}</td>
                <td>{{ row.已预扫 }}</td>
                <td :class="{ 'warn-cell': row.待复核 > 0 }">{{ row.待复核 }}</td>
                <td>{{ row.已交付 }}</td>
                <td class="row-actions">
                  <button class="link" type="button" :data-testid="`toggle-${row.发运批次}-${row.垛位}`" @click="toggleRow(row)">
                    {{ isExpanded(row) ? '收起明细' : '箱明细' }}
                  </button>
                  <button v-if="!row.拣货单号" class="link" type="button" :data-testid="`claim-${row.发运批次}-${row.垛位}`" @click="openClaim(row)">
                    领取拣货
                  </button>
                  <template v-if="row.拣货单号">
                    <button class="link" type="button" :data-testid="`prescan-${row.发运批次}-${row.垛位}`" @click="openPrescan(row)">车队预扫</button>
                    <button class="link" type="button" :data-testid="`deliver-${row.发运批次}-${row.垛位}`" @click="openDeliver(row)">凭回执签领</button>
                    <button class="link" type="button" :data-testid="`label-${row.发运批次}-${row.垛位}`" @click="openLabel(row)">更正标签</button>
                  </template>
                </td>
              </tr>
              <tr v-if="isExpanded(row)" class="box-row">
                <td colspan="8">
                  <table class="data-table box-table">
                    <thead>
                      <tr>
                        <th>箱号</th><th>状态</th><th>当前标签版本</th>
                        <th>预扫回执 / 时间</th><th>预扫标签版本</th>
                        <th>交付时间 / 签收人</th><th>留痕</th><th>操作</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="box in visibleBoxes(row)" :key="box.箱号" :data-testid="`box-${box.箱号}`" :data-status="box.status">
                        <td>{{ box.箱号 }}</td>
                        <td>{{ box.status }}</td>
                        <td>{{ box.当前标签版本 }}</td>
                        <td>
                          <template v-if="box.预扫回执号">{{ box.预扫回执号 }}<br />{{ box.预扫时间 }}</template>
                          <template v-else>—</template>
                        </td>
                        <td>{{ box.预扫标签版本 || '—' }}</td>
                        <td>
                          <template v-if="box.交付时间">{{ box.交付时间 }}<br />{{ box.签收人 }}</template>
                          <template v-else>—</template>
                        </td>
                        <td>
                          <details>
                            <summary>{{ box.留痕.length }} 条留痕</summary>
                            <ul class="trace-list">
                              <li v-for="(trace, index) in box.留痕" :key="index">
                                {{ trace.时间 }} {{ trace.事件 }}：{{ trace.说明 }}
                              </li>
                            </ul>
                          </details>
                        </td>
                        <td class="row-actions">
                          <button v-if="box.status === '待复核'" class="link" type="button" :data-testid="`recheck-${box.箱号}`" @click="openRecheck(box)">
                            仓管重新核对
                          </button>
                          <button v-if="box.status === '已预扫'" class="link" type="button" :data-testid="`sign-${box.箱号}`" @click="openDeliver(row, box)">
                            签领此箱
                          </button>
                        </td>
                      </tr>
                      <tr v-if="!visibleBoxes(row).length">
                        <td colspan="8" class="empty-state">该垛位暂无在库箱，已交付箱可勾选“显示已交付离库箱”查看</td>
                      </tr>
                    </tbody>
                  </table>
                </td>
              </tr>
            </template>
          </tbody>
        </table>
      </div>
    </div>
    <p v-if="!groupedRows.length" class="empty-state">暂无已分配垛位的发运批次</p>

    <div v-if="modal" class="modal-backdrop" data-testid="board-modal">
      <form class="modal" @submit.prevent="submitModal">
        <h3>{{ modalTitle }}</h3>

        <template v-if="modal === 'claim'">
          <p class="modal-hint">发运批次 {{ form.关联发运批次 }} · 垛位 {{ form.垛位 }} · 计划箱数 {{ form.计划箱数 }}（按垛位已分配箱数领取，拣货单号自动生成）</p>
          <label class="create-field"><span>承运车辆</span><input v-model="form.承运车辆" data-testid="claim-vehicle" required /></label>
          <label class="create-field"><span>司机</span><input v-model="form.司机" data-testid="claim-driver" required /></label>
          <label class="create-field"><span>负责人</span><input v-model="form.负责人" data-testid="claim-owner" required /></label>
          <label class="create-field"><span>备注说明</span><input v-model="form.备注说明" data-testid="claim-remark" /></label>
        </template>

        <template v-else-if="modal === 'prescan'">
          <p class="modal-hint">拣货单 {{ form.拣货单号 }}（{{ form.关联发运批次 }} · {{ form.垛位 }}）。预扫只生成可办理回执，不等于实际交付。</p>
          <label class="create-field"><span>箱号</span><input v-model="form.箱号" data-testid="prescan-box" required /></label>
          <label class="create-field"><span>操作人</span><input v-model="form.操作人" data-testid="prescan-operator" required /></label>
        </template>

        <template v-else-if="modal === 'deliver'">
          <p class="modal-hint">凭预扫回执签领，记录实际垛位和箱号；标签已更正的回执须先请仓管重新核对。</p>
          <label class="create-field"><span>箱号</span><input v-model="form.箱号" data-testid="deliver-box" required /></label>
          <label class="create-field"><span>回执号</span><input v-model="form.回执号" data-testid="deliver-receipt" required /></label>
          <label class="create-field"><span>签收人</span><input v-model="form.签收人" data-testid="deliver-signer" required /></label>
          <label class="create-field"><span>拣货单号（可选）</span><input v-model="form.拣货单号" data-testid="deliver-pick" /></label>
        </template>

        <template v-else-if="modal === 'label'">
          <p class="modal-hint">更正 {{ form.关联发运批次 }} · {{ form.垛位 }} 在库箱标签；已预扫箱转待复核，已离库交接保持原留痕。</p>
          <label class="create-field"><span>新标签版本</span><input v-model="form.新标签版本" data-testid="label-version" placeholder="如 LBL-V2" required /></label>
          <label class="create-field"><span>更正原因</span><input v-model="form.原因" data-testid="label-reason" required /></label>
          <label class="create-field"><span>操作人</span><input v-model="form.操作人" data-testid="label-operator" required /></label>
        </template>

        <template v-else-if="modal === 'recheck'">
          <p class="modal-hint">确认箱 {{ form.箱号 }} 更正后的标签仍对应原计划交接，原预扫回执恢复可兑现。</p>
          <label class="create-field"><span>仓管人</span><input v-model="form.仓管人" data-testid="recheck-keeper" required /></label>
        </template>

        <template v-else-if="modal === 'receipt'">
          <p class="modal-hint">司机恢复后凭预扫回执查询：标签是否仍可兑现为原计划交接，或须请仓管重新核对。</p>
          <label class="create-field"><span>回执号</span><input v-model="form.回执号" data-testid="receipt-no" required /></label>
          <div v-if="receiptResult" class="receipt-result" :data-verdict="receiptResult.判定">
            <p><strong>{{ receiptResult.判定 }}</strong> — {{ receiptResult.处理建议 }}</p>
            <dl class="receipt-detail">
              <dt>箱号</dt><dd>{{ receiptResult.箱号 }}</dd>
              <dt>发运批次 / 垛位</dt><dd>{{ receiptResult.关联发运批次 }} · {{ receiptResult.垛位 }}</dd>
              <dt>预扫标签版本</dt><dd>{{ receiptResult.预扫标签版本 || '—' }}</dd>
              <dt>当前标签版本</dt><dd>{{ receiptResult.当前标签版本 }}</dd>
              <dt>交付时间 / 签收人</dt><dd>{{ receiptResult.交付时间 ? `${receiptResult.交付时间} / ${receiptResult.签收人}` : '—' }}</dd>
            </dl>
          </div>
        </template>

        <div class="page-actions">
          <button class="btn" type="button" @click="closeModal">取消</button>
          <button class="btn primary" data-testid="submit-modal" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : modalSubmitLabel }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ filteredRows.length }} 个垛位行（{{ groupedRows.length }} 张发运单）</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  checkReceipt,
  correctLabel,
  createEntry,
  deliverBox,
  loadBoard,
  prescanBox,
  recheckBox,
} from '@/api/backend-service'
import type { BoardRow, LoadingBox, ReceiptView } from '@/api/backend-service'

type ModalKind = '' | 'claim' | 'prescan' | 'deliver' | 'label' | 'recheck' | 'receipt'

const rows = ref<BoardRow[]>([])
const expanded = ref<Set<string>>(new Set())
const filterBatch = ref('')
const showDelivered = ref(true)
const errorMessage = ref('')
const notice = ref('')
const modal = ref<ModalKind>('')
const form = ref<Record<string, string>>({})
const receiptResult = ref<ReceiptView | null>(null)
const submitting = ref(false)

const modalTitles: Record<Exclude<ModalKind, ''>, string> = {
  claim: '领取拣货（仓管）',
  prescan: '车队预扫',
  deliver: '凭回执签领（确认交付）',
  label: '仓管更正标签',
  recheck: '仓管重新核对',
  receipt: '预扫回执核验',
}
const modalTitle = computed(() => (modal.value ? modalTitles[modal.value] : ''))
const modalSubmitLabel = computed(() => (modal.value === 'receipt' ? '核验回执' : '确认提交'))

const filteredRows = computed(() =>
  rows.value.filter((row) => !filterBatch.value || row.发运批次.includes(filterBatch.value)),
)

const groupedRows = computed(() => {
  const groups: { batch: string; rows: BoardRow[] }[] = []
  for (const row of filteredRows.value) {
    let group = groups.find((item) => item.batch === row.发运批次)
    if (!group) {
      group = { batch: row.发运批次, rows: [] }
      groups.push(group)
    }
    group.rows.push(row)
  }
  return groups
})

function sumOf(field: '待交接' | '已预扫' | '待复核' | '已交付'): number {
  return filteredRows.value.reduce((total, row) => total + row[field], 0)
}

function rowKey(row: BoardRow): string {
  return `${row.发运批次}::${row.垛位}`
}

function isExpanded(row: BoardRow): boolean {
  return expanded.value.has(rowKey(row))
}

function toggleRow(row: BoardRow) {
  const key = rowKey(row)
  const next = new Set(expanded.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  expanded.value = next
}

function visibleBoxes(row: BoardRow): LoadingBox[] {
  if (showDelivered.value) return row.boxes
  return row.boxes.filter((box) => box.status !== '已交付')
}

function resetFilters() {
  filterBatch.value = ''
  showDelivered.value = true
  void reload()
}

function openModal(kind: ModalKind, preset: Record<string, string> = {}) {
  form.value = preset
  receiptResult.value = null
  errorMessage.value = ''
  modal.value = kind
}

function closeModal() {
  modal.value = ''
  receiptResult.value = null
}

function openClaim(row: BoardRow) {
  openModal('claim', {
    关联发运批次: row.发运批次,
    垛位: row.垛位,
    计划箱数: String(row.计划箱数),
    承运车辆: '',
    司机: '',
    负责人: '',
    备注说明: '',
  })
}

function openPrescan(row: BoardRow) {
  openModal('prescan', {
    拣货单号: row.拣货单号,
    关联发运批次: row.发运批次,
    垛位: row.垛位,
    箱号: '',
    操作人: '',
  })
}

function openDeliver(row: BoardRow, box?: LoadingBox) {
  openModal('deliver', {
    箱号: box?.箱号 ?? '',
    回执号: box?.预扫回执号 ?? '',
    签收人: '',
    拣货单号: row.拣货单号,
  })
}

function openLabel(row: BoardRow) {
  openModal('label', {
    关联发运批次: row.发运批次,
    垛位: row.垛位,
    新标签版本: '',
    原因: '',
    操作人: '',
  })
}

function openRecheck(box: LoadingBox) {
  openModal('recheck', { 箱号: box.箱号, 仓管人: '' })
}

async function submitModal() {
  submitting.value = true
  errorMessage.value = ''
  notice.value = ''
  try {
    if (modal.value === 'claim') {
      const result = await createEntry('loading_pick', {
        关联发运批次: form.value.关联发运批次,
        垛位: form.value.垛位,
        计划箱数: form.value.计划箱数,
        承运车辆: form.value.承运车辆,
        司机: form.value.司机,
        负责人: form.value.负责人,
        备注说明: form.value.备注说明,
      })
      if (!result.ok) throw new Error(result.message)
      notice.value = `拣货单已领取：${result.message}`
      closeModal()
    } else if (modal.value === 'prescan') {
      const result = await prescanBox({
        箱号: form.value.箱号,
        拣货单号: form.value.拣货单号,
        操作人: form.value.操作人,
      })
      if (!result.ok) throw new Error(result.message)
      notice.value = result.message
      closeModal()
    } else if (modal.value === 'deliver') {
      const result = await deliverBox({
        箱号: form.value.箱号,
        回执号: form.value.回执号,
        签收人: form.value.签收人,
        拣货单号: form.value.拣货单号,
      })
      if (!result.ok) throw new Error(result.message)
      notice.value = result.message
      closeModal()
    } else if (modal.value === 'label') {
      const result = await correctLabel({
        发运批次: form.value.关联发运批次,
        垛位: form.value.垛位,
        新标签版本: form.value.新标签版本,
        操作人: form.value.操作人,
        原因: form.value.原因,
      })
      if (!result.ok) throw new Error(result.message)
      notice.value = result.message
      closeModal()
    } else if (modal.value === 'recheck') {
      const result = await recheckBox({ 箱号: form.value.箱号, 仓管人: form.value.仓管人 })
      if (!result.ok) throw new Error(result.message)
      notice.value = result.message
      closeModal()
    } else if (modal.value === 'receipt') {
      receiptResult.value = await checkReceipt(form.value.回执号)
    }
    if (modal.value !== 'receipt') await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  } finally {
    submitting.value = false
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await loadBoard()
    rows.value = payload.rows
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '看板读取失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.shipment-group {
  margin-bottom: 18px;
}
.group-title {
  font-size: 15px;
  margin: 14px 0 8px;
}
.group-meta {
  color: var(--muted);
  font-size: 12px;
  font-weight: normal;
  margin-left: 8px;
}
.box-row > td {
  background: #fafcfb;
  padding: 10px 14px;
}
.box-table th,
.box-table td {
  font-size: 12px;
}
.warn-cell {
  color: #b42318;
  font-weight: 700;
}
.trace-list {
  margin: 6px 0 0;
  padding-left: 18px;
  color: var(--muted);
  font-size: 12px;
}
.notice-text {
  color: #175849;
  font-size: 13px;
}
.modal-hint {
  color: var(--muted);
  font-size: 12px;
  margin: 0 0 12px;
}
.checkbox-item {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
}
.receipt-result {
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 10px 12px;
  margin-bottom: 10px;
  background: #f8faf9;
}
.receipt-result[data-verdict='须请仓管重新核对'] {
  border-color: #b42318;
}
.receipt-result[data-verdict='可按原计划交接'] {
  border-color: #175849;
}
.receipt-detail {
  display: grid;
  grid-template-columns: 110px 1fr;
  gap: 4px 10px;
  margin: 8px 0 0;
  font-size: 12px;
}
.receipt-detail dt {
  color: var(--muted);
}
.receipt-detail dd {
  margin: 0;
}
</style>
