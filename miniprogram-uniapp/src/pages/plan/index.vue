<template>
  <AuthGate>
    <view class="page">
      <view class="header">
        <view class="app-back" @click="goBack">‹ 返回</view>
        <text class="title">一日膳食计划</text>
        <text class="subtitle">
          按你的目标与硬约束由规则生成，不调用模型；仅作饮食参考，不构成医疗建议。
        </text>
      </view>

      <view class="toolbar">
        <text class="tag">规则生成</text>
        <view class="refreshBtn" @click="load(true)">
          {{ loading ? '生成中…' : '换一套' }}
        </view>
      </view>

      <text v-if="error" class="error">{{ error }}</text>

      <template v-if="plan">
        <view class="card">
          <view class="cardHead">
            <text class="cardTitle">{{ plan.date }} 的目标</text>
            <text class="cardHint">{{ plan.meal_count }} 餐</text>
          </view>
          <text v-if="restricted" class="notice">
            {{ plan.compare.note || '当前档案不输出个性化热量目标，仅展示通用浏览结果。' }}
          </text>
          <view v-else class="targetRow">
            <view class="targetItem">
              <text class="targetValue">
                {{ hideKcal ? '已隐藏' : fmt(plan.targets.kcal, ' kcal') }}
              </text>
              <text class="targetLabel">能量目标</text>
            </view>
            <view class="targetItem">
              <text class="targetValue">{{ fmt(plan.targets.protein_g, ' g') }}</text>
              <text class="targetLabel">蛋白质目标</text>
            </view>
            <view class="targetItem">
              <text class="targetValue">{{ fmt(plan.targets.fiber_g, ' g') }}</text>
              <text class="targetLabel">膳食纤维目标</text>
            </view>
          </view>
        </view>

        <view
          v-for="meal in plan.meals"
          :key="meal.slot"
          class="mealCard"
          @click="openRecipe(meal.recipe.id)"
        >
          <view class="mealSide">
            <text class="mealSlot">{{ meal.label }}</text>
            <text class="mealShare">
              {{ meal.share == null ? '通用' : `${Math.round(meal.share * 100)}%` }}
            </text>
          </view>
          <view class="mealMain">
            <text class="mealName">{{ meal.recipe.name }}</text>
            <text class="mealMeta">
              {{ meal.recipe.minutes }} 分钟 · {{ meal.recipe.category || '家常' }}
              {{ hideKcal ? '' : ` · ${fmt(meal.nutrition.kcal, ' kcal')}` }}
            </text>
            <text class="mealReason">{{ meal.reason }}</text>
          </view>
          <text v-if="meal.fit != null" class="fit">{{ Math.round(meal.fit * 100) }}% 贴合</text>
        </view>

        <view v-if="plan.meals.length === 0" class="card">
          <text class="notice">没有找到符合硬约束的菜谱，请放宽时长或调整档案。</text>
        </view>

        <view class="card">
          <view class="cardHead">
            <text class="cardTitle">一日合计</text>
            <text class="cardHint">
              覆盖度 {{ Math.round((plan.totals.coverage || 0) * 100) }}%
            </text>
          </view>
          <view v-for="item in NUTRIENTS" :key="item.key" class="nutrientRow">
            <text class="nutrientName">{{ item.label }}</text>
            <text class="nutrientValue">
              {{ item.key === 'kcal' && hideKcal ? '已隐藏' : fmt(plan.totals[item.key], item.unit) }}
            </text>
            <text class="nutrientRatio">
              {{ item.key === 'kcal' && hideKcal ? '' : ratioText(plan.compare.ratios[item.key]) }}
            </text>
          </view>
          <text v-for="warning in plan.totals.warnings" :key="warning" class="warning">
            {{ warning }}
          </text>
        </view>

        <view v-if="shopping" class="card">
          <view class="cardHead">
            <text class="cardTitle">采购清单</text>
            <text class="cardHint">{{ shopping.total }} 项</text>
          </view>
          <view v-for="group in groups" :key="group.category" class="group">
            <text class="groupTitle">{{ group.category }}</text>
            <view
              v-for="item in group.items"
              :key="item.name"
              class="shopRow"
              @click="toggle(item.name)"
            >
              <view :class="['check', { checked: checked[item.name] }]">
                {{ checked[item.name] ? '✓' : '' }}
              </view>
              <text :class="['shopName', { shopDone: checked[item.name] }]">
                {{ item.name }}
              </text>
              <text class="shopAmount">{{ item.display }}</text>
            </view>
          </view>
          <text v-if="shopping.staples.length > 0" class="stapleNote">
            常备调料未计入：{{ shopping.staples.join('、') }}
          </text>
          <text class="stapleNote">{{ shopping.note }}</text>
        </view>

        <view class="card">
          <text class="cardTitle">生成依据</text>
          <text v-for="line in plan.basis" :key="line" class="basisLine">· {{ line }}</text>
          <text v-for="line in plan.notes" :key="line" class="basisLine">· {{ line }}</text>
        </view>
      </template>

      <text v-if="loading && !plan" class="loading">正在按你的档案生成计划…</text>
    </view>
  </AuthGate>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import AuthGate from '@/components/AuthGate.vue'
import {
  type DayPlan,
  type ShoppingItem,
  type ShoppingList,
  errorMessage,
  getDayPlan,
  getShoppingList,
} from '@/services/api'
import { goBack } from '@/utils/nav'
import { useHideKcal } from '@/utils/preferences'

const NUTRIENTS: Array<{
  key: 'kcal' | 'protein' | 'fat' | 'carbs' | 'fiber' | 'sodium'
  label: string
  unit: string
}> = [
  { key: 'kcal', label: '能量', unit: 'kcal' },
  { key: 'protein', label: '蛋白质', unit: 'g' },
  { key: 'fat', label: '脂肪', unit: 'g' },
  { key: 'carbs', label: '碳水', unit: 'g' },
  { key: 'fiber', label: '膳食纤维', unit: 'g' },
  { key: 'sodium', label: '钠', unit: 'mg' },
]

const CATEGORY_ORDER = ['蔬菜', '肉蛋水产', '乳制品', '主食豆制品', '调料', '其他']

function fmt(value: number | null | undefined, unit = ''): string {
  if (value == null) return '—'
  return `${Math.round(value * 10) / 10}${unit}`
}

function ratioText(ratio: number | null | undefined): string {
  if (ratio == null) return ''
  return `${Math.round(ratio * 100)}%`
}

const plan = ref<DayPlan | null>(null)
const shopping = ref<ShoppingList | null>(null)
const checked = ref<Record<string, boolean>>({})
const loading = ref(false)
const error = ref('')
const [hideKcal] = useHideKcal()
let loaded = false

async function load(rotate = false) {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    const excludeIds = rotate && plan.value ? plan.value.meals.map((meal) => meal.recipe.id) : []
    const next = await getDayPlan({ meal_count: 3, exclude_ids: excludeIds })
    plan.value = next
    checked.value = {}
    if (next.meals.length) {
      const list = await getShoppingList(next.meals.map((meal) => meal.recipe.id))
      shopping.value = list
    } else {
      shopping.value = null
    }
  } catch (err: unknown) {
    error.value = errorMessage(err, '生成计划失败，请稍后重试')
  } finally {
    loading.value = false
  }
}

onShow(() => {
  if (loaded) return
  loaded = true
  void load()
})

const groups = computed(() => {
  const map: Record<string, ShoppingItem[]> = {}
  ;(shopping.value?.items || []).forEach((item) => {
    map[item.category] = [...(map[item.category] || []), item]
  })
  return Object.keys(map)
    .sort((a, b) => CATEGORY_ORDER.indexOf(a) - CATEGORY_ORDER.indexOf(b))
    .map((category) => ({ category, items: map[category] }))
})

const restricted = computed(() => Boolean(plan.value?.compare.restricted))

function toggle(name: string) {
  checked.value = { ...checked.value, [name]: !checked.value[name] }
}

function openRecipe(id: number) {
  uni.navigateTo({ url: `/pages/recipe/index?id=${id}` })
}
</script>

<style lang="scss" scoped>
.page {
  min-height: 100vh;
  padding-bottom: 48rpx;
  background-color: $color-bg-page;
}

.header {
  padding: 32rpx;
  background: linear-gradient(170deg, #e6f3ea 0%, $color-bg-page 100%);
}

.title {
  display: block;
  margin-top: 8rpx;
  font-size: $font-size-xl;
  font-weight: $font-weight-bold;
  color: $color-text-primary;
}

.subtitle {
  display: block;
  margin-top: 8rpx;
  font-size: $font-size-xs;
  line-height: 1.6;
  color: $color-text-tertiary;
}

.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 32rpx;
  margin-top: 8rpx;
}

.tag {
  padding: 6rpx 18rpx;
  font-size: $font-size-xs;
  color: #187a4b;
  background-color: #e8f4ec;
  border-radius: $radius-round;
}

.refreshBtn {
  padding: 12rpx 32rpx;
  font-size: $font-size-sm;
  color: #fff;
  background-color: #187a4b;
  border-radius: $radius-round;
}

.error {
  display: block;
  margin: 20rpx 32rpx 0;
  font-size: $font-size-sm;
  color: $color-error;
}

.card {
  margin: 24rpx 32rpx 0;
  padding: 28rpx;
  background-color: $color-bg-card;
  border-radius: $radius-lg;
  box-shadow: $shadow-card;
}

.cardHead {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.cardTitle {
  font-size: $font-size-md;
  font-weight: $font-weight-bold;
  color: $color-text-primary;
}

.cardHint {
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.notice {
  display: block;
  margin-top: 16rpx;
  font-size: $font-size-sm;
  line-height: 1.6;
  color: $color-text-secondary;
}

.targetRow {
  display: flex;
  margin-top: 20rpx;
}

.targetItem {
  flex: 1;
}

.targetValue {
  display: block;
  font-size: $font-size-md;
  font-weight: $font-weight-bold;
  color: #187a4b;
}

.targetLabel {
  display: block;
  margin-top: 4rpx;
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.mealCard {
  display: flex;
  align-items: center;
  margin: 20rpx 32rpx 0;
  padding: 24rpx;
  background-color: $color-bg-card;
  border-radius: $radius-lg;
  box-shadow: $shadow-card;
}

.mealSide {
  width: 96rpx;
  flex-shrink: 0;
  padding-right: 16rpx;
  border-right: 2rpx solid $color-bg-hover;
}

.mealSlot {
  display: block;
  font-size: $font-size-sm;
  font-weight: $font-weight-bold;
  color: $color-text-primary;
}

.mealShare {
  display: block;
  margin-top: 6rpx;
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.mealMain {
  flex: 1;
  padding-left: 20rpx;
  min-width: 0;
}

.mealName {
  display: block;
  font-size: $font-size-md;
  font-weight: $font-weight-medium;
  color: $color-text-primary;
}

.mealMeta {
  display: block;
  margin-top: 6rpx;
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.mealReason {
  display: block;
  margin-top: 6rpx;
  font-size: $font-size-xs;
  color: $color-text-secondary;
}

.fit {
  flex-shrink: 0;
  margin-left: 12rpx;
  font-size: $font-size-xs;
  color: #187a4b;
}

.nutrientRow {
  display: flex;
  align-items: center;
  padding: 14rpx 0;
  border-bottom: 2rpx solid $color-bg-hover;
}

.nutrientName {
  flex: 1;
  font-size: $font-size-sm;
  color: $color-text-secondary;
}

.nutrientValue {
  width: 180rpx;
  text-align: right;
  font-size: $font-size-sm;
  color: $color-text-primary;
}

.nutrientRatio {
  width: 100rpx;
  text-align: right;
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.warning {
  display: block;
  margin-top: 12rpx;
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.group {
  margin-top: 20rpx;
}

.groupTitle {
  display: block;
  margin-bottom: 8rpx;
  font-size: $font-size-xs;
  font-weight: $font-weight-bold;
  color: $color-text-tertiary;
}

.shopRow {
  display: flex;
  align-items: center;
  padding: 14rpx 0;
  border-bottom: 2rpx solid $color-bg-hover;
}

.check {
  width: 34rpx;
  height: 34rpx;
  margin-right: 16rpx;
  flex-shrink: 0;
  font-size: 22rpx;
  line-height: 34rpx;
  text-align: center;
  color: #fff;
  border: 2rpx solid #c7d2c9;
  border-radius: 8rpx;
}

.checked {
  background-color: #187a4b;
  border-color: #187a4b;
}

.shopName {
  flex: 1;
  font-size: $font-size-sm;
  color: $color-text-primary;
}

.shopDone {
  color: $color-text-disabled;
  text-decoration: line-through;
}

.shopAmount {
  font-size: $font-size-sm;
  color: $color-text-secondary;
}

.stapleNote {
  display: block;
  margin-top: 14rpx;
  font-size: $font-size-xs;
  line-height: 1.6;
  color: $color-text-tertiary;
}

.basisLine {
  display: block;
  margin-top: 10rpx;
  font-size: $font-size-xs;
  line-height: 1.6;
  color: $color-text-tertiary;
}

.loading {
  display: block;
  padding: 60rpx 32rpx;
  text-align: center;
  font-size: $font-size-sm;
  color: $color-text-tertiary;
}
</style>
