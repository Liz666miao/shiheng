<template>
  <AuthGate>
    <view class="page">
      <view class="header">
        <view>
          <text class="title">我的餐盘</text>
          <text class="subtitle">记录吃了什么，自动汇总当日营养</text>
        </view>
        <view class="headerRight">
          <text class="hideToggle" @click="toggleHideKcal">{{ hideKcal ? '显示热量' : '隐藏热量' }}</text>
          <picker mode="date" :value="date" :end="today()" @change="onDateChange">
            <view class="datePick">{{ date === today() ? '今天' : date.slice(5) }}</view>
          </picker>
        </view>
      </view>

      <view v-if="loading && !summary" class="stateBox">
        <text class="stateText">正在加载…</text>
      </view>

      <view v-if="error" class="stateBox">
        <text class="stateText">{{ error }}</text>
        <view class="stateBtn" @click="load(date)">重试</view>
      </view>

      <view v-if="summary" class="card">
        <view class="kcalRow">
          <text class="kcalValue">{{ hideKcal ? '•••' : shown(totals?.kcal) }}</text>
          <text class="kcalUnit">
            {{ hideKcal ? '已隐藏热量' : `kcal ${targets?.kcal ? ` / ${Math.round(targets.kcal)}` : ''}` }}
          </text>
          <text v-if="!hideKcal && targets?.kcal != null && totalKcal != null" class="remain">
            {{ targets.kcal - totalKcal >= 0
              ? `还可 ${Math.round(targets.kcal - totalKcal)}`
              : `超出 ${Math.round(totalKcal - targets.kcal)}` }}
          </text>
        </view>

        <wd-progress
          v-if="!restricted && targets?.kcal && !hideKcal"
          :percentage="Math.round(kcalRatio * 100)"
          color="#5b8c6e"
        />

        <view class="macroRow">
          <text class="macro">蛋白 {{ shown(totals?.protein) }}g</text>
          <text class="macro">脂肪 {{ shown(totals?.fat) }}g</text>
          <text class="macro">碳水 {{ shown(totals?.carbs) }}g</text>
          <text class="macro">钠 {{ shown(totals?.sodium) }}mg</text>
        </view>

        <view v-if="targets && !hideKcal" class="macroRow">
          <text v-for="row in macroGoals" :key="row.label" class="macro">
            {{ row.label }}达成 {{ row.percent == null ? '—' : `${row.percent}%` }}
          </text>
        </view>

        <text v-if="restricted" class="warnText">当前档案不适用个性化热量目标，这里只做摄入汇总。</text>
        <text v-else-if="!hideKcal && compare.balance" class="balance">{{ compare.balance }}</text>
      </view>

      <view v-if="summary && summary.entries.length === 0" class="card">
        <view class="empty">
          <text class="emptyText">今天还没有记录，点下方加号或去挑一道菜</text>
        </view>
      </view>

      <view v-if="summary">
        <view v-for="meal in MEALS" :key="meal.key" class="card">
        <view class="mealHead">
          <view class="mealHeadLeft">
            <text class="mealIcon">{{ meal.icon }}</text>
            <text class="mealTitle">{{ meal.label }}</text>
          </view>
          <view class="mealHeadRight">
            <text class="mealKcal">{{ mealKcalText(meal.key) }}</text>
            <view class="mealAdd" @click="startAdd(meal.key)">+</view>
          </view>
        </view>

        <view v-for="entry in summary.by_meal?.[meal.key] || []" :key="entry.id" class="entryRow">
          <view class="entryMain">
            <text class="entryName">{{ entry.food_name }}</text>
            <text class="entryMeta">
              {{ entry.grams ? `${entry.grams} g` : '' }}
              {{ hideKcal ? '' : `${entry.grams ? ' · ' : ''}${fmt(entry.nutrition?.kcal)} kcal` }}
            </text>
          </view>
          <text class="entryDelete" @click="onDelete(entry)">删除</text>
        </view>
        </view>
      </view>

      <view v-if="adding" class="card">
        <text class="mealTitle">手动添加到{{ MEALS.find((m) => m.key === mealType)?.label || '餐盘' }}</text>
        <view class="chipRow">
          <text
            v-for="meal in MEALS"
            :key="meal.key"
            :class="['chip', { chipActive: mealType === meal.key }]"
            @click="mealType = meal.key"
          >
            {{ meal.label }}
          </text>
        </view>
        <view class="formRow">
          <input
            class="input"
            :value="foodName"
            placeholder="食物名称，如：苹果"
            placeholder-class="placeholder"
            @input="onNameInput"
          />
          <input
            class="inputSmall"
            type="number"
            :value="grams"
            placeholder="克数"
            placeholder-class="placeholder"
            @input="onGramsInput"
          />
        </view>
        <view class="formActions">
          <view class="ghostBtn" @click="adding = false">取消</view>
          <view class="primaryBtn" @click="onAdd">{{ savingEntry ? '保存中…' : '保存' }}</view>
        </view>
      </view>

      <view v-else class="addRow">
        <view class="addBtn" @click="startAdd()">+ 手动添加</view>
        <view class="addBtnGhost" @click="goPickDish">去挑菜</view>
      </view>

      <view v-if="stats && stats.series?.length > 0" class="card">
        <view class="mealHead">
          <text class="mealTitle">摄入趋势</text>
          <text class="mealKcal">
            {{ hideKcal ? '已隐藏' : `平均 ${stats.avg_kcal == null ? '—' : Math.round(stats.avg_kcal)} kcal` }}
          </text>
        </view>

        <view class="rangeRow">
          <text
            v-for="range in RANGES"
            :key="range.key"
            :class="['rangeChip', { rangeChipActive: statsRange === range.key }]"
            @click="onRangeChange(range.key)"
          >
            {{ range.label }}
          </text>
        </view>

        <view class="rangeRow">
          <text
            v-for="item in METRICS"
            :key="item.key"
            :class="['rangeChip', { rangeChipActive: trendMetric === item.key }]"
            @click="trendMetric = item.key"
          >
            {{ item.label }}{{ hideKcal && item.key === 'kcal' ? '（已隐藏）' : '' }}
          </text>
        </view>

        <text v-if="hideKcal && trendMetric === 'kcal'" class="warnText">
          已隐藏热量数字：{{ compare.balance || '本日摄入已记录，可切换蛋白质、脂肪或碳水查看趋势。' }}
        </text>
        <TrendChart v-else :series="stats.series" :metric="trendMetric" />
      </view>
    </view>
  </AuthGate>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import AuthGate from '@/components/AuthGate.vue'
import TrendChart, { type TrendMetric } from '@/components/TrendChart.vue'
import {
  type DaySummary,
  type DiaryEntry,
  type DiaryStats,
  addDiary,
  deleteDiary,
  errorMessage,
  getDiaryDay,
  getDiaryTrend,
} from '@/services/api'
import { useHideKcal } from '@/utils/preferences'
import { eventValue } from '@/utils/events'

const MEALS = [
  { key: 'breakfast', label: '早餐', icon: '🌅' },
  { key: 'lunch', label: '午餐', icon: '🍚' },
  { key: 'dinner', label: '晚餐', icon: '🌙' },
  { key: 'snack', label: '加餐', icon: '🍎' },
]

const RANGES: Array<{ key: '7' | '30' | 'month'; label: string }> = [
  { key: '7', label: '近 7 天' },
  { key: '30', label: '近 30 天' },
  { key: 'month', label: '本月' },
]

const METRICS: Array<{ key: TrendMetric; label: string }> = [
  { key: 'kcal', label: '热量' },
  { key: 'protein', label: '蛋白质' },
  { key: 'fat', label: '脂肪' },
  { key: 'carbs', label: '碳水' },
]

function today(): string {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${now.getFullYear()}-${month}-${day}`
}

function fmt(value: number | null | undefined, unit = ''): string {
  if (value == null) return '—'
  return `${Math.round(value * 10) / 10}${unit}`
}

const date = ref(today())
const summary = ref<DaySummary | null>(null)
const stats = ref<DiaryStats | null>(null)
const statsRange = ref<'7' | '30' | 'month'>('7')
const trendMetric = ref<TrendMetric>('kcal')
const [hideKcal, updateHideKcal] = useHideKcal()
const savingEntry = ref(false)
const loading = ref(false)
const error = ref('')
const adding = ref(false)
const mealType = ref('lunch')
const foodName = ref('')
const grams = ref('100')

let loadId = 0
let saving = false

async function load(targetDate: string, range: '7' | '30' | 'month' = statsRange.value) {
  const id = ++loadId
  loading.value = true
  error.value = ''
  try {
    const [day, stat] = await Promise.all([getDiaryDay(targetDate), getDiaryTrend(range)])
    if (id !== loadId) return
    summary.value = day
    stats.value = stat
  } catch (err: unknown) {
    if (id === loadId) error.value = errorMessage(err, '加载失败')
  } finally {
    if (id === loadId) loading.value = false
  }
}

function onRangeChange(range: '7' | '30' | 'month') {
  statsRange.value = range
  stats.value = null
  void load(date.value, range)
}

function toggleHideKcal() {
  updateHideKcal(!hideKcal.value)
}

onShow(() => {
  void load(date.value)
})

function onDateChange(event: Event) {
  const value = eventValue(event)
  date.value = value
  summary.value = null
  void load(value)
}

async function onDelete(entry: DiaryEntry) {
  const res = await new Promise<{ confirm: boolean }>((resolve) => {
    uni.showModal({
      title: '删除记录',
      content: `确定删除「${entry.food_name}」吗？`,
      success: (result) => resolve({ confirm: Boolean(result.confirm) }),
      fail: () => resolve({ confirm: false }),
    })
  })
  if (!res.confirm) return
  try {
    await deleteDiary(entry.id)
    uni.showToast({ title: '已删除', icon: 'success' })
    void load(date.value)
  } catch (err: unknown) {
    uni.showToast({ title: errorMessage(err, '删除失败'), icon: 'none' })
  }
}

async function onAdd() {
  if (saving) return
  const name = foodName.value.trim()
  const gram = Number(grams.value)
  if (!name) {
    uni.showToast({ title: '请填写食物名称', icon: 'none' })
    return
  }
  if (!gram || gram <= 0 || gram > 3000) {
    uni.showToast({ title: '请输入 1-3000 的克数', icon: 'none' })
    return
  }
  saving = true
  savingEntry.value = true
  try {
    await addDiary({
      date: date.value,
      meal_type: mealType.value,
      food_name: name,
      grams: gram,
      idem_key: `manual:${date.value}:${mealType.value}:${name}:${gram}:${Date.now()}`,
    })
    uni.showToast({ title: '已添加', icon: 'success' })
    adding.value = false
    foodName.value = ''
    void load(date.value)
  } catch (err: unknown) {
    uni.showToast({ title: errorMessage(err, '添加失败'), icon: 'none' })
  } finally {
    saving = false
    savingEntry.value = false
  }
}

function startAdd(mealKey?: string) {
  if (mealKey) mealType.value = mealKey
  adding.value = true
  setTimeout(() => {
    uni.pageScrollTo({ scrollTop: 999999, duration: 200 })
  }, 80)
}

function goPickDish() {
  uni.switchTab({ url: '/pages/index/index' })
}

function onNameInput(event: Event) {
  foodName.value = eventValue(event)
}

function onGramsInput(event: Event) {
  grams.value = eventValue(event)
}

const totals = computed(() => summary.value?.totals)
const emptyDiary = computed(() => summary.value?.entries.length === 0)
const totalKcal = computed(() => (emptyDiary.value ? 0 : totals.value?.kcal))
const targets = computed(() => summary.value?.targets)
const compare = computed(() => summary.value?.compare || {})
const kcalRatio = computed(() => compare.value.kcal_ratio ?? 0)
const restricted = computed(() => Boolean(summary.value?.restricted))

const macroGoals = computed(() => {
  const t = targets.value
  return [
    { label: '蛋白', value: totals.value?.protein, target: t?.protein_g },
    { label: '脂肪', value: totals.value?.fat, target: t?.fat_g },
    { label: '碳水', value: totals.value?.carbs, target: t?.carbs_g },
  ].map((row) => ({
    label: row.label,
    percent: row.target ? Math.round(((row.value || 0) / row.target) * 100) : null,
  }))
})

function shown(value: number | null | undefined) {
  return summary.value ? fmt(emptyDiary.value ? 0 : value, '') : '—'
}

function mealKcalText(key: string) {
  const entries = summary.value?.by_meal?.[key] || []
  if (entries.length === 0) return '未记录'
  if (hideKcal.value) return '已记录'
  const sum = entries.reduce((acc, item) => acc + (item.nutrition?.kcal || 0), 0)
  return `${fmt(sum)} kcal`
}
</script>

<style lang="scss" scoped>
.page {
  min-height: 100vh;
  padding-bottom: 48rpx;
  background-color: $color-bg-page;
}

.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 32rpx;
  background: linear-gradient(170deg, #e6f3ea 0%, $color-bg-page 100%);
}

.title {
  display: block;
  font-size: $font-size-xl;
  font-weight: $font-weight-bold;
  color: $color-text-primary;
}

.subtitle {
  display: block;
  margin-top: 6rpx;
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.headerRight {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
}

.hideToggle {
  margin-bottom: 10rpx;
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.datePick {
  padding: 10rpx 24rpx;
  font-size: $font-size-sm;
  color: $color-primary;
  border: 1rpx solid $color-primary;
  border-radius: $radius-round;
}

.card {
  margin: 24rpx 32rpx 0;
  padding: 26rpx;
  background-color: $color-bg-card;
  border-radius: 24rpx;
  box-shadow: 0 4rpx 18rpx rgba(31, 36, 31, 0.05);
}

.kcalRow {
  display: flex;
  align-items: baseline;
}

.kcalValue {
  font-size: 56rpx;
  font-weight: $font-weight-bold;
  color: $color-primary-dark;
  line-height: 1;
}

.kcalUnit {
  margin-left: 10rpx;
  font-size: $font-size-sm;
  color: $color-text-tertiary;
}

.remain {
  margin-left: auto;
  font-size: $font-size-xs;
  color: $color-primary;
}

.macroRow {
  display: flex;
  flex-wrap: wrap;
  margin-top: 18rpx;
}

.macro {
  margin-right: 24rpx;
  font-size: $font-size-xs;
  color: $color-text-secondary;
}

.balance {
  display: block;
  margin-top: 16rpx;
  padding-top: 14rpx;
  font-size: $font-size-xs;
  line-height: 1.6;
  color: $color-text-secondary;
  border-top: 1rpx dashed $color-divider;
}

.warnText {
  display: block;
  margin-top: 16rpx;
  font-size: $font-size-xs;
  line-height: 1.6;
  color: $color-warning;
}

.empty {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 40rpx 0;
}

.emptyText {
  font-size: 24rpx;
  color: #9aa29a;
}

.mealHead {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8rpx;
}

.mealHeadLeft {
  display: flex;
  align-items: center;
}

.mealIcon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 52rpx;
  height: 52rpx;
  margin-right: 12rpx;
  font-size: 26rpx;
  background-color: $color-bg-hover;
  border-radius: 14rpx;
}

.mealHeadRight {
  display: flex;
  align-items: center;
}

.mealAdd {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 52rpx;
  height: 52rpx;
  margin-left: 14rpx;
  font-size: 32rpx;
  line-height: 1;
  color: $color-primary;
  background-color: $color-primary-bg;
  border-radius: 50%;
}

.mealTitle {
  font-size: $font-size-md;
  font-weight: $font-weight-semibold;
  color: $color-text-primary;
}

.mealKcal {
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.entryRow {
  display: flex;
  align-items: center;
  padding: 16rpx 0;
  border-bottom: 1rpx solid $color-divider;

  &:last-child {
    border-bottom: none;
  }
}

.entryMain {
  flex: 1;
  min-width: 0;
}

.entryName {
  display: block;
  font-size: $font-size-sm;
  color: $color-text-primary;
  @include text-ellipsis;
}

.entryMeta {
  display: block;
  margin-top: 4rpx;
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.entryDelete {
  flex-shrink: 0;
  margin-left: 16rpx;
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.addRow {
  display: flex;
  margin: 24rpx 32rpx 0;
}

.addBtn,
.addBtnGhost {
  flex: 1;
  height: 80rpx;
  line-height: 80rpx;
  text-align: center;
  font-size: $font-size-sm;
  color: $color-text-white;
  background-color: $color-primary;
  border-radius: $radius-button;
}

.addBtnGhost {
  margin-left: 20rpx;
  color: $color-primary;
  background-color: $color-bg-card;
  border: 1rpx solid $color-primary;
}

.chipRow {
  display: flex;
  flex-wrap: wrap;
  margin-top: 16rpx;
}

.chip {
  margin-right: 14rpx;
  margin-bottom: 12rpx;
  padding: 10rpx 24rpx;
  font-size: $font-size-xs;
  color: $color-text-secondary;
  background-color: $color-bg-hover;
  border-radius: $radius-round;
}

.chipActive {
  color: $color-primary;
  font-weight: $font-weight-semibold;
  background-color: $color-primary-bg;
}

.formRow {
  display: flex;
  margin-top: 16rpx;
}

.input {
  flex: 1;
  height: 72rpx;
  padding: 0 20rpx;
  font-size: $font-size-sm;
  background-color: $color-bg-hover;
  border-radius: $radius-md;
}

.inputSmall {
  width: 150rpx;
  height: 72rpx;
  margin-left: 16rpx;
  padding: 0 20rpx;
  font-size: $font-size-sm;
  text-align: center;
  background-color: $color-bg-hover;
  border-radius: $radius-md;
}

.placeholder {
  color: $color-text-disabled;
}

.formActions {
  display: flex;
  justify-content: flex-end;
  margin-top: 20rpx;
}

.ghostBtn {
  padding: 12rpx 32rpx;
  font-size: $font-size-sm;
  color: $color-text-secondary;
  background-color: $color-bg-hover;
  border-radius: $radius-round;
}

.primaryBtn {
  margin-left: 16rpx;
  padding: 12rpx 40rpx;
  font-size: $font-size-sm;
  font-weight: $font-weight-semibold;
  color: $color-text-white;
  background-color: $color-primary;
  border-radius: $radius-round;
}

.rangeRow {
  display: flex;
  margin-top: 14rpx;
}

.rangeChip,
.rangeChipActive {
  margin-right: 14rpx;
  padding: 8rpx 22rpx;
  font-size: 22rpx;
  color: $color-text-secondary;
  background-color: $color-bg-hover;
  border: 1rpx solid $color-border;
  border-radius: $radius-round;
}

.rangeChipActive {
  color: $color-primary-dark;
  background-color: $color-primary-bg;
  border-color: $color-primary;
}

.stateBox {
  margin: 24rpx 32rpx 0;
  padding: 56rpx 32rpx;
  display: flex;
  flex-direction: column;
  align-items: center;
  background-color: $color-bg-card;
  border-radius: $radius-lg;
}

.stateText {
  font-size: $font-size-sm;
  color: $color-text-tertiary;
}

.stateBtn {
  margin-top: 24rpx;
  padding: 12rpx 48rpx;
  font-size: $font-size-sm;
  color: $color-primary;
  border: 1rpx solid $color-primary;
  border-radius: $radius-round;
}
</style>
