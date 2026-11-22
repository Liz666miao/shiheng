<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import type { EChartsOption } from 'echarts'
import EChart from '../components/EChart.vue'
import { fetchCallStats, fetchStats } from '../api/admin'
import { errorText } from '../api/http'
import type { AdminStats, CallStats } from '../api/types'

const stats = ref<AdminStats | null>(null)
const callStats = ref<CallStats | null>(null)
const days = ref(7)
const loading = ref(false)

const metricCards = computed(() => {
  const s = stats.value
  if (!s) return []
  return [
    { label: '菜谱', value: s.recipes },
    { label: '食材', value: s.ingredients },
    { label: '饮食记录', value: s.meal_logs },
    { label: '待审核', value: s.pending_review },
    { label: '今日调用', value: s.calls_today },
    { label: '反馈数', value: s.feedback },
  ]
})

const callItems = computed(() => callStats.value?.items ?? [])

const trendOption = computed<EChartsOption>(() => ({
  tooltip: { trigger: 'axis' },
  legend: { data: ['调用量', '失败数'], right: 10, top: 0 },
  grid: { left: 48, right: 24, top: 44, bottom: 32 },
  xAxis: {
    type: 'category',
    data: callItems.value.map((item) => item.date.slice(5)),
    axisTick: { alignWithLabel: true },
  },
  yAxis: { type: 'value', minInterval: 1 },
  series: [
    {
      name: '调用量',
      type: 'bar',
      barMaxWidth: 26,
      itemStyle: { color: '#16a34a', borderRadius: [4, 4, 0, 0] },
      data: callItems.value.map((item) => item.calls),
    },
    {
      name: '失败数',
      type: 'bar',
      barMaxWidth: 26,
      itemStyle: { color: '#f56c6c', borderRadius: [4, 4, 0, 0] },
      data: callItems.value.map((item) => item.failed),
    },
  ],
}))

const qualityOption = computed<EChartsOption>(() => ({
  tooltip: { trigger: 'axis' },
  legend: { data: ['平均耗时', '成功率'], right: 10, top: 0 },
  grid: { left: 56, right: 56, top: 44, bottom: 32 },
  xAxis: {
    type: 'category',
    data: callItems.value.map((item) => item.date.slice(5)),
    axisTick: { alignWithLabel: true },
  },
  yAxis: [
    { type: 'value', name: 'ms', min: 0 },
    { type: 'value', name: '%', min: 0, max: 100 },
  ],
  series: [
    {
      name: '平均耗时',
      type: 'line',
      smooth: true,
      symbolSize: 6,
      itemStyle: { color: '#409eff' },
      areaStyle: { opacity: 0.12 },
      data: callItems.value.map((item) => item.avg_latency_ms),
    },
    {
      name: '成功率',
      type: 'line',
      smooth: true,
      symbolSize: 6,
      yAxisIndex: 1,
      itemStyle: { color: '#67c23a' },
      data: callItems.value.map((item) =>
        item.calls ? Number((((item.calls - item.failed) / item.calls) * 100).toFixed(1)) : 100,
      ),
    },
  ],
}))

async function load() {
  loading.value = true
  try {
    const [statsData, callsData] = await Promise.all([fetchStats(), fetchCallStats(days.value)])
    stats.value = statsData
    callStats.value = callsData
  } catch (error) {
    ElMessage.error(errorText(error))
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div v-loading="loading" class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">概览</h2>
        <p class="page-sub">数据规模、待审核量与最近 {{ days }} 天的调用表现</p>
      </div>
      <div class="toolbar" style="margin-bottom: 0">
        <el-radio-group v-model="days" size="small" @change="load">
          <el-radio-button :value="7">7 天</el-radio-button>
          <el-radio-button :value="14">14 天</el-radio-button>
          <el-radio-button :value="30">30 天</el-radio-button>
        </el-radio-group>
        <el-button size="small" @click="load">刷新</el-button>
      </div>
    </div>

    <div class="metric-grid">
      <div v-for="card in metricCards" :key="card.label" class="metric-card">
        <div class="metric-value">{{ card.value }}</div>
        <div class="metric-label">{{ card.label }}</div>
      </div>
    </div>

    <div v-if="callStats" class="call-summary muted">
      近 {{ callStats.days }} 天共 {{ callStats.total.calls }} 次调用 · 输入
      {{ callStats.total.tokens_in }} / 输出 {{ callStats.total.tokens_out }} token · 估算成本 ¥{{
        Number(callStats.total.cost || 0).toFixed(4)
      }}
    </div>

    <el-row :gutter="16">
      <el-col :xs="24" :lg="12">
        <div class="panel">
          <div class="panel-title">调用量趋势</div>
          <EChart v-if="callItems.length" :option="trendOption" />
          <div v-else class="chart-empty">暂无调用数据</div>
        </div>
      </el-col>
      <el-col :xs="24" :lg="12">
        <div class="panel">
          <div class="panel-title">平均耗时与成功率</div>
          <EChart v-if="callItems.length" :option="qualityOption" />
          <div v-else class="chart-empty">暂无调用数据</div>
        </div>
      </el-col>
    </el-row>

    <div class="panel note">
      写操作（新增/修改菜谱）会先进入审核队列，审核通过才写入正式数据；删除与配置修改直接生效并记录审计日志。
    </div>
  </div>
</template>

<style scoped>
.call-summary {
  margin: 14px 0 6px;
}

.panel-title {
  font-size: 14px;
  font-weight: 600;
  margin-bottom: 6px;
}

.note {
  color: #7a8996;
  font-size: 12px;
  line-height: 1.7;
}
</style>
