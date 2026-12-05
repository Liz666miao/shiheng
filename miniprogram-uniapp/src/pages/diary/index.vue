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
        <text class="mealTitle">添加到{{ MEALS.find((m) => m.key === mealType)?.label || '餐盘' }}</text>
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

        <view class="modeRow">
          <text :class="['modeTab', { modeTabActive: !manualMode }]" @click="manualMode = false">智能解析</text>
          <text :class="['modeTab', { modeTabActive: manualMode }]" @click="manualMode = true">手动输入</text>
        </view>

        <!-- 智能解析：说一句话，自动拆出食材并算出热量 -->
        <block v-if="!manualMode">
          <textarea
            class="parseArea"
            :value="parseText"
            placeholder="说一句话，例如：一个苹果，两根香蕉，鸡胸肉200克"
            placeholder-class="placeholder"
            :auto-height="true"
            @input="onParseTextInput"
          />
          <view class="formActions">
            <view class="ghostBtn" @click="adding = false">取消</view>
            <view :class="['primaryBtn', { disabled: parsing }]" @click="onParse">
              {{ parsing ? '解析中…' : '智能解析' }}
            </view>
          </view>

          <view v-if="parseItems.length" class="parseList">
            <view v-for="(row, idx) in parseItems" :key="idx" class="parseItem">
              <view class="parseItemMain">
                <text class="parseName">{{ row.food_name }}</text>
                <text v-if="row.raw && row.raw !== row.food_name" class="parseRaw">识别自「{{ row.raw }}」</text>
                <view class="parseMeta">
                  <input
                    class="gramsInput"
                    type="digit"
                    :value="String(row.grams)"
                    @input="(e) => onItemGrams(idx, e)"
                  />
                  <text class="gUnit">g</text>
                  <text v-if="row.matched && !hideKcal" class="parseKcal">{{ itemKcal(row) }} kcal</text>
                  <text v-else-if="!row.matched" class="parseUnmatched">未匹配食材，仅记录克数</text>
                  <text v-if="row.matched && row.estimated" class="parseEst">克数为估算</text>
                </view>
              </view>
              <text class="parseRemove" @click="removeItem(idx)">移除</text>
            </view>
            <text v-if="!hideKcal && parseTotalKcal > 0" class="parseTotal">
              预览合计 {{ fmt(parseTotalKcal) }} kcal
            </text>
            <view class="formActions">
              <view class="ghostBtn" @click="parseItems = []">清空</view>
              <view :class="['primaryBtn', { disabled: savingBatch }]" @click="onSaveBatch">
                {{ savingBatch ? '保存中…' : '保存全部' }}
              </view>
            </view>
          </view>
          <text v-else class="parseHint">
            输入后点「智能解析」，会自动匹配食材库并估算克数和热量，保存前可修改克数。
          </text>
        </block>

        <!-- 手动输入单个食材（兜底） -->
        <block v-else>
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
        </block>
      </view>

      <view v-else class="addRow">
        <view class="addBtn" @click="startAdd()">+ 添加记录</view>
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
  type ParsedFood,
  addDiary,
  addDiaryBatch,
  deleteDiary,
  errorMessage,
  getDiaryDay,
  getDiaryTrend,
  parseDiary,
} from '@/services/api'
import { useHideKcal } from '@/utils/preferences'
import { eventValue } from '@/utils/events'

// 解析预览行：在服务端返回项上补一个解析时的克数，用于改克数后按比例重算热量预览
interface ParseRow extends ParsedFood {
  parsedGrams: number
}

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
const manualMode = ref(false)
const parseText = ref('')
const parseItems = ref<ParseRow[]>([])
const parsing = ref(false)
const savingBatch = ref(false)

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
  // 默认走智能解析，清空上次的预览
  manualMode.value = false
  parseText.value = ''
  parseItems.value = []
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

function onParseTextInput(event: Event) {
  parseText.value = eventValue(event)
}

// 智能解析：一句话 → 食材列表 + 热量预览
async function onParse() {
  const text = parseText.value.trim()
  if (!text) {
    uni.showToast({ title: '请输入吃了什么', icon: 'none' })
    return
  }
  if (parsing.value) return
  parsing.value = true
  try {
    const res = await parseDiary(text)
    parseItems.value = res.items.map((item) => ({ ...item, parsedGrams: item.grams }))
    if (res.items.length === 0) {
      uni.showToast({ title: '没识别出食材，试试更具体的描述', icon: 'none' })
    }
  } catch (err: unknown) {
    uni.showToast({ title: errorMessage(err, '解析失败'), icon: 'none' })
  } finally {
    parsing.value = false
  }
}

function onItemGrams(idx: number, event: Event) {
  const n = Number(eventValue(event))
  if (Number.isNaN(n) || n < 0) return
  parseItems.value[idx].grams = Math.min(n, 3000)
}

function removeItem(idx: number) {
  parseItems.value.splice(idx, 1)
}

// 改克数后按比例重算热量预览（最终以服务端按克重计算为准）
function itemKcal(row: ParseRow): string {
  if (!row.matched || !row.nutrition || !row.parsedGrams || row.nutrition.kcal == null) return '—'
  return fmt(row.nutrition.kcal * (row.grams / row.parsedGrams))
}

const parseTotalKcal = computed(() =>
  parseItems.value.reduce((acc, row) => {
    if (!row.matched || !row.nutrition || !row.parsedGrams || row.nutrition.kcal == null) return acc
    return acc + row.nutrition.kcal * (row.grams / row.parsedGrams)
  }, 0),
)

// 批量保存：服务端会重新匹配食材并按克重计算营养，不信任前端热量
async function onSaveBatch() {
  if (savingBatch.value || parseItems.value.length === 0) return
  savingBatch.value = true
  try {
    const items = parseItems.value.map((row) => ({
      food_name: row.food_name,
      grams: row.grams,
    }))
    await addDiaryBatch({
      date: date.value,
      meal_type: mealType.value,
      items,
      idem_key: `smart:${date.value}:${mealType.value}:${Date.now()}`,
    })
    uni.showToast({ title: '已保存', icon: 'success' })
    adding.value = false
    parseText.value = ''
    parseItems.value = []
    void load(date.value)
  } catch (err: unknown) {
    uni.showToast({ title: errorMessage(err, '保存失败'), icon: 'none' })
  } finally {
    savingBatch.value = false
  }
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

.disabled {
  opacity: 0.55;
  pointer-events: none;
}

.modeRow {
  display: flex;
  margin-top: 16rpx;
  margin-bottom: 4rpx;
}

.modeTab {
  margin-right: 14rpx;
  padding: 8rpx 24rpx;
  font-size: $font-size-xs;
  color: $color-text-secondary;
  background-color: $color-bg-hover;
  border-radius: $radius-round;
}

.modeTabActive {
  color: $color-primary;
  font-weight: $font-weight-semibold;
  background-color: $color-primary-bg;
}

.parseArea {
  width: 100%;
  min-height: 120rpx;
  margin-top: 16rpx;
  padding: 18rpx 20rpx;
  font-size: $font-size-sm;
  line-height: 1.6;
  background-color: $color-bg-hover;
  border-radius: $radius-md;
  box-sizing: border-box;
}

.parseHint {
  display: block;
  margin-top: 16rpx;
  font-size: 20rpx;
  line-height: 1.6;
  color: $color-text-tertiary;
}

.parseList {
  margin-top: 16rpx;
}

.parseItem {
  display: flex;
  align-items: center;
  padding: 16rpx 0;
  border-bottom: 1rpx solid $color-divider;

  &:last-of-type {
    border-bottom: none;
  }
}

.parseItemMain {
  flex: 1;
  min-width: 0;
}

.parseName {
  display: block;
  font-size: $font-size-sm;
  color: $color-text-primary;
}

.parseRaw {
  display: block;
  margin-top: 2rpx;
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.parseMeta {
  display: flex;
  align-items: center;
  margin-top: 8rpx;
}

.gramsInput {
  width: 130rpx;
  height: 52rpx;
  padding: 0 12rpx;
  font-size: $font-size-xs;
  text-align: center;
  background-color: $color-bg-hover;
  border-radius: $radius-sm;
}

.gUnit {
  margin-left: 8rpx;
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.parseKcal {
  margin-left: 16rpx;
  font-size: $font-size-xs;
  color: $color-primary-dark;
}

.parseUnmatched {
  margin-left: 16rpx;
  font-size: 20rpx;
  color: $color-warning;
}

.parseEst {
  margin-left: 12rpx;
  padding: 2rpx 12rpx;
  font-size: 18rpx;
  color: $color-text-tertiary;
  background-color: $color-bg-hover;
  border-radius: $radius-round;
}

.parseRemove {
  flex-shrink: 0;
  margin-left: 16rpx;
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.parseTotal {
  display: block;
  margin-top: 14rpx;
  padding-top: 12rpx;
  font-size: $font-size-sm;
  font-weight: $font-weight-semibold;
  color: $color-primary-dark;
  border-top: 1rpx dashed $color-divider;
}
</style>
