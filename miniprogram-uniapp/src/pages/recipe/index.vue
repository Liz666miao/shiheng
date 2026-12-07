<template>
  <view class="page">
    <view v-if="loading" class="loadingBox">
      <text class="loadingText">正在加载菜谱…</text>
    </view>

    <template v-else-if="detail && !error">
      <view class="hero">
        <view class="heroNav">
          <text class="navBack" @click="goBack">‹ 返回</text>
          <text class="navHome" @click="goHome">首页</text>
        </view>

        <view class="heroBody">
          <view class="heroThumb" :style="{ backgroundColor: dishTint(detail.category) }">
            <text class="heroEmoji">{{ dishEmoji(detail.name, detail.category) }}</text>
          </view>
          <view class="heroMain">
            <text class="title">{{ detail.name }}</text>
            <text class="meta">
              {{ detail.category }} · {{ detail.minutes }} 分钟 · {{ detail.difficulty }} · {{ detail.servings }} 人份
            </text>
            <view class="tags">
              <text v-for="t in detail.tags" :key="t" class="tag">{{ t }}</text>
            </view>
          </view>
        </view>

        <text v-if="detail.description && !hideKcal" class="desc">{{ detail.description }}</text>
      </view>

      <view class="card">
        <view class="cardHead">
          <text class="cardTitle">营养分析</text>
          <text class="cardHint">每份</text>
        </view>

        <text v-if="hideKcal" class="note">已按偏好隐藏热量</text>
        <view v-else class="kcalRow">
          <text class="kcalValue">{{ fmt(nutrition?.kcal) }}</text>
          <text class="kcalUnit">kcal</text>
        </view>

        <view class="macroGrid">
          <view class="macroItem">
            <text class="macroValue">{{ fmt(nutrition?.protein, 'g') }}</text>
            <text class="macroLabel">蛋白质</text>
          </view>
          <view class="macroItem">
            <text class="macroValue">{{ fmt(nutrition?.fat, 'g') }}</text>
            <text class="macroLabel">脂肪</text>
          </view>
          <view class="macroItem">
            <text class="macroValue">{{ fmt(nutrition?.carbs, 'g') }}</text>
            <text class="macroLabel">碳水</text>
          </view>
          <view class="macroItem">
            <text class="macroValue">{{ fmt(nutrition?.fiber, 'g') }}</text>
            <text class="macroLabel">膳食纤维</text>
          </view>
          <view class="macroItem">
            <text class="macroValue">{{ fmt(nutrition?.sodium, 'mg') }}</text>
            <text class="macroLabel">钠</text>
          </view>
          <view class="macroItem">
            <text class="macroValue">
              {{ nutrition ? `${Math.round(nutrition.coverage * 100)}%` : '—' }}
            </text>
            <text class="macroLabel">数据覆盖</text>
          </view>
        </view>

        <view v-if="microItems.length" class="microSection">
          <text class="microTitle">维生素 · 矿物质（每份）</text>
          <view class="macroGrid">
            <view v-for="m in microItems" :key="m.label" class="macroItem">
              <text class="macroValue">{{ m.value }}</text>
              <text class="macroLabel">{{ m.label }}</text>
            </view>
          </view>
        </view>

        <view v-if="coverageLow" class="note">
          部分食材暂无成分数据，营养数值按已有食材统计，仅供参考。
        </view>

        <view v-if="warnings.length > 0" class="warnBox">
          <text v-for="w in warnings" :key="w" class="warnItem">· {{ w }}</text>
        </view>
      </view>

      <view class="card">
        <view class="cardHead">
          <text class="cardTitle">{{ interpretTitle }}</text>
          <text class="cardHint">{{ interpret ? '数值由程序计算' : '按需生成' }}</text>
        </view>

        <text class="interpretNotice">营养解读仅供参考，不构成医疗建议。</text>
        <text v-if="hideKcal" class="interpretNotice">为避免文字中出现热量数值，隐藏模式下暂不展示解读。</text>
        <view v-else-if="interpret">
          <text v-for="(block, idx) in interpret.blocks || []" :key="idx" class="interpretText">
            {{ block.text }}
          </text>
          <text v-for="flag in interpret.flags || []" :key="flag.code" class="interpretFlag">
            · {{ flag.detail }}
          </text>
          <text class="interpretNotice">{{ interpret.notice }}</text>
        </view>
        <text v-else class="interpretBtn" @click="onInterpret">
          {{ interpreting ? '生成中…' : '生成解读' }}
        </text>
      </view>

      <view class="card">
        <view class="cardHead">
          <text class="cardTitle">食材</text>
          <text class="cardHint">{{ detail.ingredients.length }} 种</text>
        </view>
        <view v-for="ing in detail.ingredients" :key="ing.name" class="ingRow">
          <text class="ingName">{{ ing.name }}</text>
          <text class="ingAmount">{{ ing.amount }} {{ ing.unit }}</text>
        </view>
      </view>

      <view class="card">
        <view class="cardHead">
          <text class="cardTitle">做法</text>
          <text class="cardHint">{{ detail.steps.length }} 步</text>
        </view>
        <view v-for="(step, idx) in detail.steps" :key="idx" class="stepRow">
          <view class="stepIndex">
            <text class="stepIndexText">{{ idx + 1 }}</text>
          </view>
          <text class="stepText">{{ step }}</text>
        </view>
      </view>

      <view class="bottomBar">
        <view class="iconAction" @click="toggleFeedback('favorite')">
          <text :class="['iconGlyph', { iconActive: feedback?.favorite }]">
            {{ feedback?.favorite ? '♥' : '♡' }}
          </text>
          <text :class="['iconLabel', { iconLabelActive: feedback?.favorite }]">收藏</text>
        </view>
        <view class="iconAction" @click="toggleFeedback('cooked')">
          <text :class="['iconGlyph', { iconActive: feedback?.cooked }]">✓</text>
          <text :class="['iconLabel', { iconLabelActive: feedback?.cooked }]">做过</text>
        </view>
        <view class="iconAction" @click="toggleFeedback('disliked')">
          <text :class="['iconGlyph', { iconDanger: feedback?.disliked }]">✕</text>
          <text :class="['iconLabel', { iconDanger: feedback?.disliked }]">不喜欢</text>
        </view>
        <view class="addBtn" @click="onAddDiary">+ 加入餐盘</view>
      </view>
    </template>

    <view v-else class="errorBox">
      <text class="errorTitle">加载失败</text>
      <text class="errorDesc">{{ error || '菜谱不存在' }}</text>
      <view class="backBtn" @click="onReload">重新加载</view>
      <view class="backBtn" @click="goBack">返回</view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import {
  addDiary,
  errorMessage,
  getFeedback,
  getRecipe,
  getRecipeNutrition,
  interpretRecipe,
  sendFeedback,
  type FeedbackState,
  type Interpretation,
  type NutritionInfo,
  type RecipeDetail,
} from '@/services/api'
import { hasLoginSession } from '@/services/auth'
import { dishEmoji, dishTint } from '@/utils/dish'
import { requireAuth } from '@/utils/nav'
import { useHideKcal } from '@/utils/preferences'

function fmt(value: number | null | undefined, unit = ''): string {
  if (value == null) return '—'
  return `${Math.round(value * 10) / 10}${unit}`
}

function today(): string {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${now.getFullYear()}-${month}-${day}`
}

const MEALS = ['早餐', '午餐', '晚餐', '加餐']
const MEAL_KEYS = ['breakfast', 'lunch', 'dinner', 'snack']

let recipeId = 0
let mounted = false

const detail = ref<RecipeDetail | null>(null)
const nutrition = ref<NutritionInfo | null>(null)
const feedback = ref<FeedbackState | null>(null)
const interpret = ref<Interpretation | null>(null)
const authenticated = ref(hasLoginSession())
const [hideKcal] = useHideKcal()
const interpreting = ref(false)
const loading = ref(true)
const error = ref('')

onLoad((options) => {
  recipeId = Number(options?.id)
})

onShow(() => {
  const next = hasLoginSession()
  if (next !== authenticated.value) {
    authenticated.value = next
    if (mounted) void load()
  }
})

onMounted(() => {
  mounted = true
  void load()
})

function authReturn(): string {
  return `/pages/recipe/index?id=${recipeId}`
}

async function load() {
  if (!recipeId) {
    error.value = '缺少菜谱参数'
    loading.value = false
    return
  }
  loading.value = true
  error.value = ''
  try {
    const [d, n] = await Promise.all([getRecipe(recipeId), getRecipeNutrition(recipeId)])
    detail.value = d
    nutrition.value = n
  } catch (err: unknown) {
    error.value = errorMessage(err, '加载失败')
  } finally {
    loading.value = false
  }
  if (authenticated.value) {
    try {
      feedback.value = await getFeedback(recipeId)
    } catch {
      feedback.value = null
    }
  } else {
    feedback.value = null
  }
}

async function toggleFeedback(key: 'favorite' | 'disliked' | 'cooked') {
  if (!requireAuth(authReturn())) return
  const current = Boolean(feedback.value?.[key])
  const payload: { recipe_id: number; favorite?: boolean; disliked?: boolean; cooked?: boolean } = {
    recipe_id: recipeId,
  }
  payload[key] = !current
  try {
    const res = await sendFeedback(payload)
    feedback.value = res
    uni.showToast({ title: current ? '已取消' : '已标记', icon: 'success' })
  } catch (err: unknown) {
    uni.showToast({ title: errorMessage(err, '操作失败'), icon: 'none' })
  }
}

function pickMeal(): Promise<{ tapIndex: number } | null> {
  return new Promise((resolve) => {
    uni.showActionSheet({
      itemList: MEALS,
      success: (result) => resolve({ tapIndex: result.tapIndex }),
      fail: () => resolve(null),
    })
  })
}

async function onAddDiary() {
  if (!requireAuth(authReturn())) return
  const res = await pickMeal()
  if (!res) return
  const mealType = MEAL_KEYS[res.tapIndex] || 'lunch'
  try {
    await addDiary({
      date: today(),
      meal_type: mealType,
      recipe_id: recipeId,
      servings: 1,
      idem_key: `recipe:${recipeId}:${today()}:${mealType}`,
    })
    uni.showToast({ title: `已加入${MEALS[res.tapIndex]}`, icon: 'success' })
  } catch (err: unknown) {
    uni.showToast({ title: errorMessage(err, '加入失败'), icon: 'none' })
  }
}

async function onInterpret() {
  if (!requireAuth(authReturn()) || interpreting.value) return
  interpreting.value = true
  try {
    const res = await interpretRecipe(recipeId)
    interpret.value = res
  } catch (err: unknown) {
    uni.showToast({ title: errorMessage(err, '解读失败'), icon: 'none' })
  } finally {
    interpreting.value = false
  }
}

function onReload() {
  void load()
}

function goHome() {
  uni.switchTab({ url: '/pages/index/index' })
}

function goBack() {
  if (getCurrentPages().length > 1) {
    uni.navigateBack()
  } else {
    uni.switchTab({ url: '/pages/index/index' })
  }
}

const coverageLow = computed(() => nutrition.value != null && nutrition.value.coverage < 0.999)
const warnings = computed(() => (nutrition.value?.warnings || []).slice(0, 5))

// 成分表里的维生素/矿物质，全部有值才展示，避免一屏都是“—”。
const microFields: Array<{ key: keyof NutritionInfo; label: string; unit: string }> = [
  { key: 'vitamin_a', label: '维生素A', unit: 'µg' },
  { key: 'vitamin_b1', label: '维生素B1', unit: 'mg' },
  { key: 'vitamin_b2', label: '维生素B2', unit: 'mg' },
  { key: 'vitamin_c', label: '维生素C', unit: 'mg' },
  { key: 'vitamin_e', label: '维生素E', unit: 'mg' },
  { key: 'calcium', label: '钙', unit: 'mg' },
  { key: 'iron', label: '铁', unit: 'mg' },
  { key: 'zinc', label: '锌', unit: 'mg' },
  { key: 'selenium', label: '硒', unit: 'µg' },
]
const microItems = computed(() => {
  const source = nutrition.value
  if (!source) return []
  const list = microFields
    .filter((f) => source[f.key] != null)
    .map((f) => ({ label: f.label, value: fmt(source[f.key] as number | null, f.unit) }))
  return list
})
const interpretTitle = computed(() => {
  if (!interpret.value) return '营养解读'
  return interpret.value.ai_generated ? 'AI 营养解读' : '规则营养解读'
})
</script>

<style lang="scss" scoped>
.page {
  min-height: 100vh;
  padding-bottom: 200rpx;
  background-color: $color-bg-page;
}

.loadingBox,
.errorBox {
  margin: 48rpx 32rpx;
  padding: 64rpx 32rpx;
  display: flex;
  flex-direction: column;
  align-items: center;
  background-color: $color-bg-card;
  border-radius: 24rpx;
}

.loadingText,
.errorDesc {
  font-size: $font-size-md;
  color: $color-text-tertiary;
}

.errorTitle {
  margin-bottom: 12rpx;
  font-size: $font-size-lg;
  font-weight: $font-weight-semibold;
  color: $color-text-primary;
}

.backBtn {
  margin-top: 32rpx;
  padding: 16rpx 56rpx;
  font-size: $font-size-sm;
  color: $color-primary;
  border: 1rpx solid $color-primary;
  border-radius: $radius-round;
}

.hero {
  padding: 18rpx 32rpx 30rpx;
  background: linear-gradient(170deg, #e6f3ea 0%, $color-bg-page 120%);
}

.heroNav {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.navBack,
.navHome {
  padding: 6rpx 0;
  font-size: $font-size-sm;
  color: $color-text-secondary;
}

.navHome {
  color: $color-primary;
}

.heroBody {
  display: flex;
  align-items: center;
  margin-top: 16rpx;
}

.heroThumb {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 148rpx;
  height: 148rpx;
  border-radius: 26rpx;
}

.heroEmoji {
  font-size: 72rpx;
  line-height: 1;
}

.heroMain {
  flex: 1;
  min-width: 0;
  margin-left: 24rpx;
}

.title {
  display: block;
  font-size: 42rpx;
  font-weight: $font-weight-bold;
  color: $color-text-primary;
  line-height: 1.25;
}

.meta {
  display: block;
  margin-top: 10rpx;
  font-size: 22rpx;
  color: $color-text-tertiary;
}

.tags {
  display: flex;
  flex-wrap: wrap;
  margin-top: 12rpx;
}

.tag {
  margin-right: 10rpx;
  margin-bottom: 6rpx;
  padding: 4rpx 14rpx;
  font-size: 19rpx;
  color: $color-primary-dark;
  background-color: rgba(255, 255, 255, 0.72);
  border-radius: $radius-xs;
}

.desc {
  display: block;
  margin-top: 20rpx;
  font-size: $font-size-sm;
  line-height: 1.65;
  color: $color-text-secondary;
}

.card {
  margin: 24rpx 32rpx 0;
  padding: 28rpx;
  background-color: $color-bg-card;
  border-radius: 24rpx;
  box-shadow: 0 4rpx 18rpx rgba(31, 36, 31, 0.05);
}

.cardHead {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 20rpx;
}

.cardTitle {
  font-size: $font-size-lg;
  font-weight: $font-weight-bold;
  color: $color-text-primary;
}

.cardHint {
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.kcalRow {
  display: flex;
  align-items: baseline;
  margin-bottom: 24rpx;
}

.kcalValue {
  font-size: 72rpx;
  font-weight: $font-weight-bold;
  line-height: 1;
  color: $color-accent;
}

.kcalUnit {
  margin-left: 10rpx;
  font-size: $font-size-sm;
  color: $color-text-tertiary;
}

.macroGrid {
  display: flex;
  flex-wrap: wrap;
  padding-top: 20rpx;
  border-top: 1rpx solid $color-divider;
}

.macroItem {
  width: 33.33%;
  margin-bottom: 24rpx;
}

.macroValue {
  display: block;
  font-size: $font-size-lg;
  font-weight: $font-weight-semibold;
  color: $color-text-primary;
}

.macroLabel {
  display: block;
  margin-top: 4rpx;
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.microSection {
  margin-top: 4rpx;
}

.microTitle {
  display: block;
  margin-bottom: 16rpx;
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.note {
  padding: 16rpx 20rpx;
  font-size: $font-size-xs;
  line-height: 1.6;
  color: #a85a09;
  background-color: $color-accent-soft;
  border-radius: $radius-sm;
}

.warnBox {
  margin-top: 12rpx;
  padding: 16rpx 20rpx;
  background-color: $color-bg-soft;
  border-radius: $radius-sm;
}

.warnItem {
  display: block;
  font-size: 20rpx;
  line-height: 1.7;
  color: $color-text-tertiary;
}

.interpretText {
  display: block;
  margin-top: 12rpx;
  font-size: $font-size-sm;
  line-height: 1.7;
  color: $color-text-secondary;
}

.interpretFlag {
  display: block;
  margin-top: 10rpx;
  font-size: $font-size-xs;
  line-height: 1.5;
  color: $color-warning;
}

.interpretNotice {
  display: block;
  margin-top: 16rpx;
  font-size: 20rpx;
  line-height: 1.6;
  color: $color-text-tertiary;
}

.interpretBtn {
  display: block;
  margin-top: 8rpx;
  padding: 16rpx 0;
  text-align: center;
  font-size: $font-size-sm;
  color: $color-primary;
  border: 1rpx solid $color-primary;
  border-radius: $radius-button;
}

.ingRow {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 20rpx 0;
  border-bottom: 1rpx dashed $color-divider;

  &:last-child {
    border-bottom: none;
  }
}

.ingName {
  font-size: $font-size-md;
  color: $color-text-primary;
}

.ingAmount {
  font-size: $font-size-md;
  color: $color-text-secondary;
}

.stepRow {
  display: flex;
  margin-bottom: 24rpx;

  &:last-child {
    margin-bottom: 0;
  }
}

.stepIndex {
  flex-shrink: 0;
  width: 44rpx;
  height: 44rpx;
  margin-right: 18rpx;
  display: flex;
  align-items: center;
  justify-content: center;
  background-color: $color-primary-bg;
  border-radius: 50%;
}

.stepIndexText {
  font-size: $font-size-xs;
  font-weight: $font-weight-semibold;
  color: $color-primary;
}

.stepText {
  flex: 1;
  font-size: $font-size-md;
  line-height: 1.7;
  color: $color-text-secondary;
}

.bottomBar {
  position: fixed;
  left: 50%;
  bottom: 0;
  transform: translateX(-50%);
  width: 100%;
  max-width: 480PX;
  display: flex;
  align-items: center;
  padding: 12rpx 24rpx;
  padding-bottom: calc(12rpx + env(safe-area-inset-bottom));
  box-sizing: border-box;
  background-color: rgba(255, 255, 255, 0.96);
  border-top: 1rpx solid $color-divider;
  z-index: 10;
}

.iconAction {
  width: 92rpx;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.iconGlyph {
  font-size: 34rpx;
  line-height: 1.1;
  color: $color-text-tertiary;
}

.iconLabel {
  margin-top: 4rpx;
  font-size: 18rpx;
  color: $color-text-tertiary;
}

.iconActive,
.iconLabelActive {
  color: $color-primary;
}

.iconDanger {
  color: $color-error;
}

.addBtn {
  flex: 1;
  height: 84rpx;
  margin-left: 12rpx;
  line-height: 84rpx;
  text-align: center;
  font-size: $font-size-md;
  font-weight: $font-weight-semibold;
  color: $color-text-white;
  background-color: $color-primary;
  border-radius: $radius-button;
}
</style>
