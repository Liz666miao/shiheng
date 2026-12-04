<template>
  <view class="trend">
    <view v-for="row in bars" :key="row.date" class="item">
      <view class="track">
        <view class="bar" :style="{ height: `${row.height}%`, backgroundColor: color }" />
      </view>
      <text class="label">{{ row.label }}</text>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { DiaryStats } from '@/services/api'

export type TrendMetric = 'kcal' | 'protein' | 'fat' | 'carbs'

const props = defineProps<{
  series: DiaryStats['series']
  metric: TrendMetric
}>()

const META: Record<TrendMetric, { label: string; color: string }> = {
  kcal: { label: '热量', color: '#5b8c6e' },
  protein: { label: '蛋白质', color: '#d98d4f' },
  fat: { label: '脂肪', color: '#c9756b' },
  carbs: { label: '碳水', color: '#6f8fc4' },
}

const color = computed(() => META[props.metric].color)

// 纯 view 柱状图：避免 canvas 在小程序与 H5 的 DPR、节点查询差异。
const bars = computed(() => {
  const values = props.series.map((row) => Number(row.totals?.[props.metric] || 0))
  const max = Math.max(...values, 1)
  return props.series.map((row, index) => ({
    date: row.date,
    label: row.date.slice(5),
    height: Math.max(2, Math.round((values[index] / max) * 100)),
  }))
})
</script>

<style lang="scss" scoped>
.trend {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  width: 100%;
  margin-top: 20rpx;
}

.item {
  flex: 1 0 32rpx;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.track {
  display: flex;
  align-items: flex-end;
  height: 130rpx;
}

.bar {
  width: 24rpx;
  border-radius: 4rpx 4rpx 0 0;
  transition: height 0.2s ease;
}

.label {
  margin-top: 10rpx;
  font-size: 18rpx;
  color: #687166;
}
</style>
