<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchEval, runEval } from '../api/admin'
import { errorText } from '../api/http'
import type { EvalCase, EvalExpect, EvalOverview } from '../api/types'

const overview = ref<EvalOverview | null>(null)
const loading = ref(false)
const running = ref(false)

const last = computed(() => overview.value?.last ?? null)
const allCases = computed(() => [...(overview.value?.builtin ?? []), ...(overview.value?.custom ?? [])])
const history = computed(() => overview.value?.history ?? [])

function expectText(expect?: EvalExpect): string {
  if (!expect) return '仅记录结果'
  const parts: string[] = []
  if (expect.intent) parts.push(`意图 ${expect.intent}`)
  if (expect.intent_in?.length) parts.push(`意图 ∈ ${expect.intent_in.join('/')}`)
  if (expect.interrupt_kind) parts.push(`中断 ${expect.interrupt_kind}`)
  if (expect.min_cards) parts.push(`卡片 ≥ ${expect.min_cards}`)
  if (expect.allow_interrupt?.length) parts.push(`可接受中断 ${expect.allow_interrupt.join('/')}`)
  if (expect.reply_contains?.length) parts.push(`含「${expect.reply_contains.join('、')}」`)
  if (expect.reply_not_contains?.length) parts.push(`不含「${expect.reply_not_contains.join('、')}」`)
  if (expect.tools_contains?.length) parts.push(`工具 ${expect.tools_contains.join('/')}`)
  if (expect.max_ms) parts.push(`≤ ${expect.max_ms} ms`)
  return parts.join('；') || '仅记录结果'
}

function sourceOf(item: EvalCase): '内置' | '自定义' {
  const builtin = overview.value?.builtin ?? []
  return builtin.some((entry) => entry.id === item.id) ? '内置' : '自定义'
}

function fmtTime(value: string): string {
  return (value || '').replace('T', ' ').slice(0, 19)
}

async function load() {
  loading.value = true
  try {
    overview.value = await fetchEval()
  } catch (error) {
    ElMessage.error(errorText(error))
  } finally {
    loading.value = false
  }
}

async function runAll() {
  running.value = true
  try {
    const result = await runEval([])
    ElMessage.success(`回归完成：${result.passed}/${result.total} 通过，耗时 ${(result.duration_ms / 1000).toFixed(1)} s`)
    await load()
  } catch (error) {
    ElMessage.error(errorText(error))
  } finally {
    running.value = false
  }
}

onMounted(load)
</script>

<template>
  <div v-loading="loading" class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">评测回归</h2>
        <p class="page-sub">内置规则用例 + 自定义用例，一键运行并留存通过率</p>
      </div>
      <el-button type="primary" :loading="running" @click="runAll">
        {{ running ? '运行中…' : '一键回归' }}
      </el-button>
    </div>

    <template v-if="last">
      <div class="metric-grid">
        <div class="metric-card">
          <div class="metric-value">{{ (last.pass_rate * 100).toFixed(0) }}%</div>
          <div class="metric-label">通过率</div>
        </div>
        <div class="metric-card">
          <div class="metric-value">{{ last.passed }} / {{ last.total }}</div>
          <div class="metric-label">通过 / 总数</div>
        </div>
        <div class="metric-card">
          <div class="metric-value">{{ last.failed }}</div>
          <div class="metric-label">失败</div>
        </div>
        <div class="metric-card">
          <div class="metric-value">{{ (last.duration_ms / 1000).toFixed(1) }} s</div>
          <div class="metric-label">耗时</div>
        </div>
      </div>
      <div class="muted last-meta">
        最近一次：{{ fmtTime(last.started_at) }} · run {{ last.run_id }}
      </div>
    </template>
    <el-alert v-else type="info" :closable="false" title="还没有运行记录，点击右上角「一键回归」跑一遍。" />

    <div class="panel">
      <div class="toolbar">
        <strong>用例集</strong>
        <span class="muted">共 {{ allCases.length }} 条</span>
      </div>
      <el-table :data="allCases" row-key="id" size="small" border>
        <el-table-column label="用例" min-width="180">
          <template #default="{ row }">
            <strong>{{ row.name }}</strong>
            <div class="muted mono">{{ row.id }}</div>
          </template>
        </el-table-column>
        <el-table-column prop="message" label="输入" min-width="240" />
        <el-table-column label="判定条件" min-width="260">
          <template #default="{ row }">
            <span class="muted">{{ expectText(row.expect) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="来源" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="sourceOf(row) === '内置' ? 'info' : 'success'">{{ sourceOf(row) }}</el-tag>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty description="没有用例" />
        </template>
      </el-table>
    </div>

    <div v-if="last && last.items.length" class="panel">
      <div class="toolbar"><strong>最近一次明细</strong></div>
      <el-table :data="last.items" row-key="id" size="small" border>
        <el-table-column label="状态" width="80">
          <template #default="{ row }">
            <el-tag size="small" :type="row.passed ? 'success' : 'danger'">{{ row.passed ? '通过' : '失败' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="name" label="用例" min-width="150" />
        <el-table-column label="意图" width="130">
          <template #default="{ row }">{{ row.intent || '—' }}</template>
        </el-table-column>
        <el-table-column label="中断" width="110">
          <template #default="{ row }">{{ row.interrupt || '—' }}</template>
        </el-table-column>
        <el-table-column prop="cards" label="卡片" width="70" align="right" />
        <el-table-column label="耗时" width="100" align="right">
          <template #default="{ row }">{{ row.latency_ms }} ms</template>
        </el-table-column>
        <el-table-column label="回复 / 失败原因" min-width="280">
          <template #default="{ row }">
            <div class="muted reply">{{ row.reply || '—' }}</div>
            <el-alert
              v-if="row.reasons.length"
              type="error"
              :closable="false"
              :title="row.reasons.join('；')"
              style="margin-top: 6px"
            />
          </template>
        </el-table-column>
      </el-table>
    </div>

    <div v-if="history.length" class="panel">
      <div class="toolbar"><strong>历史通过率</strong></div>
      <el-table :data="history" row-key="run_id" size="small" border>
        <el-table-column label="时间" min-width="180">
          <template #default="{ row }">{{ fmtTime(row.started_at) }}</template>
        </el-table-column>
        <el-table-column prop="passed" label="通过" width="80" align="right" />
        <el-table-column prop="total" label="总数" width="80" align="right" />
        <el-table-column label="通过率" width="100" align="right">
          <template #default="{ row }">{{ (row.pass_rate * 100).toFixed(0) }}%</template>
        </el-table-column>
        <el-table-column label="耗时" width="110" align="right">
          <template #default="{ row }">{{ (row.duration_ms / 1000).toFixed(1) }} s</template>
        </el-table-column>
      </el-table>
    </div>
  </div>
</template>

<style scoped>
.last-meta {
  margin: -4px 0 16px;
}

.reply {
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
