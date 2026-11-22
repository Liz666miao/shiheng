<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchCallDetail, fetchCalls } from '../api/admin'
import { errorText } from '../api/http'
import type { CallDetail, CallLog } from '../api/types'

const rows = ref<CallLog[]>([])
const loading = ref(false)
const limit = ref(100)
const drawerVisible = ref(false)
const detailLoading = ref(false)
const detail = ref<CallDetail | null>(null)

const summary = computed(() => {
  const total = rows.value.length
  const failed = rows.value.filter((row) => !row.ok).length
  return { total, failed }
})

function fmt(value: number | null | undefined, digits = 4): string {
  if (value === null || value === undefined) return '—'
  return Number(value).toFixed(digits)
}

function fmtTime(value: string): string {
  return (value || '').replace('T', ' ').slice(0, 19)
}

async function load() {
  loading.value = true
  try {
    rows.value = await fetchCalls(limit.value)
  } catch (error) {
    ElMessage.error(errorText(error))
  } finally {
    loading.value = false
  }
}

async function openDetail(row: CallLog) {
  drawerVisible.value = true
  detail.value = null
  detailLoading.value = true
  try {
    detail.value = await fetchCallDetail(row.trace_id)
  } catch (error) {
    ElMessage.error(errorText(error))
  } finally {
    detailLoading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">调用日志</h2>
        <p class="page-sub">记录每次对话的输入、输出、意图、工具、耗时与 token</p>
      </div>
      <div>
        <el-select v-model="limit" style="width: 120px" @change="load">
          <el-option :value="50" label="最近 50 条" />
          <el-option :value="100" label="最近 100 条" />
          <el-option :value="200" label="最近 200 条" />
        </el-select>
        <el-button style="margin-left: 8px" @click="load">刷新</el-button>
      </div>
    </div>

    <div class="panel">
      <div class="toolbar">
        <span class="muted">共 {{ summary.total }} 条 · 失败 {{ summary.failed }} 条 · 点击行查看详情</span>
      </div>

      <el-table
        v-loading="loading"
        :data="rows"
        row-key="id"
        stripe
        highlight-current-row
        style="cursor: pointer"
        @row-click="openDetail"
      >
        <el-table-column label="时间" width="170">
          <template #default="{ row }">{{ fmtTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="输入 / 意图" min-width="240">
          <template #default="{ row }">
            <div class="input-text">{{ row.input_text || '—' }}</div>
            <div class="muted">{{ row.intent || '—' }}</div>
          </template>
        </el-table-column>
        <el-table-column label="工具" min-width="150">
          <template #default="{ row }">
            <el-tag v-for="tool in row.tools || []" :key="tool" size="small" class="tag">{{ tool }}</el-tag>
            <span v-if="!(row.tools || []).length" class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="耗时" width="100" align="right">
          <template #default="{ row }">{{ row.latency_ms }} ms</template>
        </el-table-column>
        <el-table-column label="token" width="130" align="right">
          <template #default="{ row }">{{ row.tokens_in || 0 }} / {{ row.tokens_out || 0 }}</template>
        </el-table-column>
        <el-table-column label="成本" width="110" align="right">
          <template #default="{ row }">¥{{ fmt(row.cost) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <el-tag size="small" :type="row.ok ? 'success' : 'danger'">{{ row.ok ? '成功' : '失败' }}</el-tag>
            <div v-if="row.error" class="muted error-text">{{ row.error }}</div>
          </template>
        </el-table-column>
        <el-table-column label="trace" width="140">
          <template #default="{ row }">
            <span class="mono muted">{{ (row.trace_id || '').slice(0, 12) }}</span>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty description="还没有调用记录" />
        </template>
      </el-table>
    </div>

    <el-drawer v-model="drawerVisible" title="调用详情" size="620px">
      <div v-loading="detailLoading">
        <template v-if="detail">
          <el-descriptions :column="2" border size="small">
            <el-descriptions-item label="trace_id" :span="2">
              <span class="mono">{{ detail.trace_id }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="session_id">
              <span class="mono">{{ detail.session_id || '—' }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="user_id">{{ detail.user_id || '—' }}</el-descriptions-item>
            <el-descriptions-item label="意图">{{ detail.intent || '—' }}</el-descriptions-item>
            <el-descriptions-item label="状态">
              <el-tag size="small" :type="detail.ok ? 'success' : 'danger'">
                {{ detail.ok ? '成功' : '失败' }}
              </el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="耗时">{{ detail.latency_ms }} ms</el-descriptions-item>
            <el-descriptions-item label="token">
              {{ detail.tokens_in || 0 }} / {{ detail.tokens_out || 0 }}
            </el-descriptions-item>
            <el-descriptions-item label="成本">¥{{ fmt(detail.cost) }}</el-descriptions-item>
            <el-descriptions-item label="时间">{{ fmtTime(detail.created_at) }}</el-descriptions-item>
            <el-descriptions-item label="工具" :span="2">
              <el-tag v-for="tool in detail.tools || []" :key="tool" size="small" class="tag">{{ tool }}</el-tag>
              <span v-if="!(detail.tools || []).length" class="muted">—</span>
            </el-descriptions-item>
          </el-descriptions>

          <el-alert
            v-if="detail.error"
            type="error"
            :title="detail.error"
            :closable="false"
            style="margin-top: 12px"
          />

          <h4 class="section-title">输入</h4>
          <pre class="pre">{{ detail.input_text || '—' }}</pre>

          <h4 class="section-title">输出</h4>
          <pre class="pre">{{ detail.output_text || '—' }}</pre>

          <h4 class="section-title">detail</h4>
          <pre class="pre">{{ JSON.stringify(detail.detail, null, 2) }}</pre>
        </template>
        <el-empty v-else-if="!detailLoading" description="未加载到详情" />
      </div>
    </el-drawer>
  </div>
</template>

<style scoped>
.input-text {
  overflow: hidden;
  text-overflow: ellipsis;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.tag {
  margin: 0 4px 4px 0;
}

.error-text {
  margin-top: 4px;
  word-break: break-all;
}

.section-title {
  margin: 18px 0 8px;
  font-size: 14px;
}
</style>
