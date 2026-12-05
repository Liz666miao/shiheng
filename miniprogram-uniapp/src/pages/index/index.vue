<template>
  <view class="page">
    <view class="hero">
      <view class="heroTop">
        <view>
          <text class="greeting">{{ greeting() }}</text>
          <text class="heroTitle">今天想吃点什么？</text>
        </view>
        <view class="avatar" @click="openPrivate('/pages/mine/index', true)">衡</view>
      </view>

      <view class="intakeCard" @click="openPrivate('/pages/diary/index', true)">
        <view v-if="!authenticated">
          <text class="intakeEmptyTitle">当前为通用浏览</text>
          <text class="intakeEmptySub">授权登录后，可建立饮食档案、记录餐盘并获得个性化推荐。</text>
          <view class="intakeCta" @click.stop="openPrivate('/pages/diary/index', true)">授权登录</view>
        </view>
        <view v-else-if="overviewLoading && !target && !summary">
          <text class="intakeEmptyTitle">正在整理今日餐盘…</text>
          <text class="intakeEmptySub">先看看今天想吃什么</text>
        </view>
        <view v-else-if="overviewError">
          <text class="intakeEmptyTitle">今日概览暂未加载</text>
          <text class="intakeEmptySub">{{ overviewError }}</text>
          <view class="intakeCta" @click.stop="loadOverview()">重新加载</view>
        </view>
        <view v-else-if="hideKcal">
          <text class="intakeEmptyTitle">好好吃饭，不必关注数字</text>
          <text class="intakeEmptySub">已隐藏热量 · 今天已记录 {{ summary?.entries.length || 0 }} 项食物</text>
        </view>
        <view v-else-if="kcalTarget">
          <view class="intakeHead">
            <text class="intakeLabel">今日已摄入</text>
            <text class="intakeGoal">
              {{ GOAL_TEXT[target?.goal || ''] || '维持' }} · 目标 {{ Math.round(kcalTarget) }} kcal
            </text>
          </view>
          <view class="intakeValueRow">
            <text class="intakeValue">{{ shown(totalKcal) }}</text>
            <text class="intakeUnit">kcal</text>
            <text v-if="remain != null" :class="['intakeRemain', { intakeOver: remain < 0 }]">
              {{ remain >= 0 ? `还可摄入 ${remain}` : `超出 ${Math.abs(remain)}` }} kcal
            </text>
          </view>
          <view class="progress">
            <view class="progressBar" :style="{ width: `${ratio * 100}%` }" />
          </view>
          <view class="macroRow">
            <text class="macro">蛋白 {{ shown(summary?.totals?.protein) }}/{{ num(targets?.protein_g) }}g</text>
            <text class="macro">脂肪 {{ shown(summary?.totals?.fat) }}/{{ num(targets?.fat_g) }}g</text>
            <text class="macro">碳水 {{ shown(summary?.totals?.carbs) }}/{{ num(targets?.carbs_g) }}g</text>
          </view>
        </view>
        <view v-else-if="restricted">
          <text class="intakeEmptyTitle">今天先记录吃得怎么样</text>
          <text class="intakeEmptySub">{{ targets?.reason || '当前档案不适用个性化热量目标' }}</text>
        </view>
        <view v-else>
          <text class="intakeEmptyTitle">
            {{ targets?.browse_only ? '按自己的节奏，好好吃饭' : '从一餐开始，了解自己的饮食' }}
          </text>
          <text class="intakeEmptySub">
            {{ targets?.browse_only ? '当前为只浏览模式，不展示个性化目标' : '可自愿填写档案，获得营养需求估算' }}
          </text>
          <view class="intakeCta" @click.stop="goProfile">去设置</view>
        </view>
      </view>

      <view class="quickRow">
        <view v-for="item in quickItems" :key="item.label" class="quickItem" @click="item.onClick">
          <view class="quickIcon" :style="{ backgroundColor: item.tint }">{{ item.emoji }}</view>
          <text class="quickLabel">{{ item.label }}</text>
          <text class="quickDesc">{{ item.desc }}</text>
        </view>
      </view>
    </view>

    <view class="sectionHead">
      <view>
        <text class="sectionTitle">{{ authenticated ? '为你推荐' : '通用菜谱' }}</text>
        <text class="sectionSub">
          {{ authenticated
            ? useLlm ? 'AI 辅助推荐 · 理由仅供参考' : activeCount > 0 ? '按你的筛选条件，慢慢挑' : '从一份适合的家常菜开始'
            : '无需登录即可浏览，营养数值为估算' }}
        </text>
      </view>
      <view class="sectionActions">
        <view v-if="!loading && recipes.length > 0" class="refreshBtn" @click="refreshList">换一些</view>
        <view
          v-if="authenticated"
          :class="['filterBtn', { filterBtnActive: showFilter }]"
          @click="showFilter = !showFilter"
        >
          筛选{{ activeCount > 0 ? ` ${activeCount}` : '' }}
        </view>
      </view>
    </view>

    <text class="aiNotice">
      {{ authenticated ? 'AI 内容仅供饮食参考，不构成医疗建议；营养数值为估算。' : '菜谱与营养内容仅供一般饮食参考，不构成医疗建议。' }}
    </text>
    <view v-if="authenticated && activeCount > 0" class="activeRow">
      <text v-if="taste" class="activeChip" @click="taste = ''">{{ taste }} ×</text>
      <text v-if="minutes" class="activeChip" @click="minutes = 0">{{ minutes }} 分钟 ×</text>
      <text v-if="category" class="activeChip" @click="category = ''">{{ category }} ×</text>
      <text v-if="ingredientsInput.trim()" class="activeChip" @click="ingredientsInput = ''">已有食材 ×</text>
      <text class="clearAll" @click="resetFilters">清空</text>
    </view>

    <view v-if="authenticated && showFilter" class="panel">
      <view class="filterGroup">
        <text class="filterLabel">口味</text>
        <view class="chipRow">
          <view
            v-for="t in TASTES"
            :key="t"
            :class="['chip', { chipActive: taste === t }]"
            @click="taste = taste === t ? '' : t"
          >
            {{ t }}
          </view>
        </view>
      </view>

      <view class="filterGroup">
        <text class="filterLabel">耗时</text>
        <view class="chipRow">
          <view
            v-for="t in TIMES"
            :key="t.value"
            :class="['chip', { chipActive: minutes === t.value }]"
            @click="minutes = t.value"
          >
            {{ t.label }}
          </view>
        </view>
      </view>

      <view class="filterGroup">
        <text class="filterLabel">类型</text>
        <view class="chipRow">
          <view
            v-for="c in CATEGORIES"
            :key="c"
            :class="['chip', { chipActive: category === c }]"
            @click="category = category === c ? '' : c"
          >
            {{ c }}
          </view>
        </view>
      </view>

      <view class="filterGroup">
        <text class="filterLabel">已有食材</text>
        <input
          class="input"
          :value="ingredientsInput"
          placeholder="用逗号分隔，如：鸡蛋,番茄"
          placeholder-class="placeholder"
          @input="onIngredientsInput"
        />
      </view>

      <view class="llmRow" @click="useLlm = !useLlm">
        <view>
          <text class="llmText">AI 生成推荐理由</text>
          <text class="llmHint">需要多等十几秒</text>
        </view>
        <view :class="['switch', { switchOn: useLlm }]">
          <view class="switchDot" />
        </view>
      </view>

      <view class="panelActions">
        <view class="resetBtn" @click="resetFilters">重置</view>
        <view class="doneBtn" @click="showFilter = false">完成</view>
      </view>
    </view>

    <view v-if="loading" class="list">
      <view v-for="i in [1, 2, 3]" :key="i" class="skeleton">
        <view class="skeletonThumb" />
        <view class="skeletonBody">
          <view class="skeletonLine" />
          <view class="skeletonLineShort" />
        </view>
      </view>
    </view>

    <view v-if="!loading && error" class="stateBox">
      <text class="stateTitle">加载失败</text>
      <text class="stateDesc">{{ error }}</text>
      <view class="stateBtn" @click="fetchList">重试</view>
    </view>

    <view v-if="!loading && !error && recipes.length === 0" class="stateBox">
      <text class="stateEmoji">🍽️</text>
      <text class="stateTitle">没有符合条件的菜谱</text>
      <text class="stateDesc">{{ authenticated ? '试试放宽口味或时间限制' : '暂时没有可浏览的菜谱' }}</text>
      <view class="stateBtn" @click="authenticated ? resetFilters() : fetchList()">
        {{ authenticated ? '清空条件' : '重新加载' }}
      </view>
    </view>

    <view v-if="!loading && !error && recipes.length > 0" class="list">
      <view v-for="r in recipes" :key="r.id" class="card" @click="goDetail(r.id)">
        <view class="thumb" :style="{ backgroundColor: dishTint(r.category) }">
          <text class="thumbEmoji">{{ dishEmoji(r.name, r.category) }}</text>
        </view>
        <view class="cardBody">
          <view class="nameRow">
            <text class="name">{{ r.name }}</text>
            <view v-if="!hideKcal && r.nutrition?.kcal != null" class="kcalBadge">
              <text class="kcalValue">{{ Math.round(r.nutrition.kcal) }}</text>
              <text class="kcalUnit">kcal</text>
            </view>
          </view>
          <text class="meta">
            {{ r.category }} · {{ r.minutes }} 分钟 · {{ r.difficulty }} · {{ r.servings }} 人份
          </text>
          <view class="tags">
            <text v-for="t in r.tags.slice(0, 3)" :key="t" class="tag">{{ t }}</text>
          </view>
          <text v-if="r.description && !hideKcal" class="reason">
            {{ r.ai_generated ? 'AI 生成 · ' : r.reason_source === 'template' ? '规则说明 · ' : '' }}{{ r.description }}
          </text>
        </view>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import {
  type DaySummary,
  type ProfileData,
  type RecipeBrief,
  type RecommendRequest,
  errorMessage,
  getDiaryDay,
  getProfile,
  listRecipes,
  recommendRecipes,
  recommendRecipesStream,
} from '@/services/api'
import { hasLoginSession } from '@/services/auth'
import { dishEmoji, dishTint, greeting } from '@/utils/dish'
import { requireAuth } from '@/utils/nav'
import { useHideKcal } from '@/utils/preferences'
import { eventValue } from '@/utils/events'

const TASTES = ['清淡', '辣', '下饭', '高蛋白']
const TIMES = [
  { label: '不限', value: 0 },
  { label: '15 分钟', value: 15 },
  { label: '30 分钟', value: 30 },
  { label: '60 分钟', value: 60 },
]
const CATEGORIES = ['家常菜', '主食', '凉菜', '汤羹']
const GOAL_TEXT: Record<string, string> = {
  lose: '减脂',
  maintain: '维持',
  gain: '增肌',
  control_sugar: '控糖',
}

function today(): string {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${now.getFullYear()}-${month}-${day}`
}

function num(value: number | null | undefined): string {
  return value == null ? '—' : String(Math.round(value))
}

const taste = ref('')
const minutes = ref(0)
const category = ref('')
const ingredientsInput = ref('')
const useLlm = ref(false)
const showFilter = ref(false)

const recipes = ref<RecipeBrief[]>([])
const loading = ref(true)
const error = ref('')
const target = ref<ProfileData | null>(null)
const summary = ref<DaySummary | null>(null)
const authenticated = ref(hasLoginSession())

const [hideKcal] = useHideKcal()
const overviewLoading = ref(true)
const overviewError = ref('')
// 「换一些」：登录用户排除已展示的菜谱 ID 换一批；游客翻页浏览
const excludedIds = ref<number[]>([])
const browsePage = ref(1)
const MAX_EXCLUDE = 32 // 最多累积排除数，避免把候选池排干
let requestId = 0
let overviewId = 0

async function loadOverview(allowed = authenticated.value) {
  const id = ++overviewId
  if (!allowed) {
    target.value = null
    summary.value = null
    overviewError.value = ''
    overviewLoading.value = false
    return
  }
  overviewLoading.value = true
  overviewError.value = ''
  try {
    const [profile, day] = await Promise.all([getProfile(), getDiaryDay(today())])
    if (id !== overviewId) return
    target.value = profile
    summary.value = day
  } catch (err: unknown) {
    if (id !== overviewId) return
    overviewError.value = errorMessage(err, '今日概览暂未加载')
    target.value = null
    summary.value = null
  } finally {
    if (id === overviewId) overviewLoading.value = false
  }
}

onShow(() => {
  const allowed = hasLoginSession()
  authenticated.value = allowed
  if (!allowed) {
    taste.value = ''
    minutes.value = 0
    category.value = ''
    ingredientsInput.value = ''
    useLlm.value = false
    showFilter.value = false
  }
  void loadOverview(allowed)
})

async function fetchList() {
  const id = ++requestId
  loading.value = true
  error.value = ''
  try {
    const req: RecommendRequest = { top_k: 8, use_llm: useLlm.value }
    if (taste.value) req.taste = taste.value
    if (minutes.value) req.max_minutes = minutes.value
    if (category.value) req.category = category.value
    const parts = ingredientsInput.value
      .split(/[,，、\s]+/)
      .map((s) => s.trim())
      .filter(Boolean)
    if (parts.length) req.ingredients_have = parts
    if (excludedIds.value.length) req.exclude_ids = excludedIds.value
    if (authenticated.value) {
      // 先出菜谱，再逐条补理由；不支持流式时回退到一次性请求。
      let received = false
      try {
        await recommendRecipesStream(req, {
          onRecipes: (list) => {
            received = true
            if (id === requestId) {
              recipes.value = list
              loading.value = false
            }
          },
          onReason: (update) => {
            if (id !== requestId) return
            recipes.value = recipes.value.map((item) =>
              item.id === update.recipe_id
                ? {
                    ...item,
                    description: update.description,
                    reason_source: update.reason_source,
                    ai_generated: update.ai_generated,
                  }
                : item
            )
          },
        })
      } catch {
        if (!received) {
          const list = await recommendRecipes(req)
          if (id === requestId) recipes.value = list
        }
      }
    } else {
      const list = await listRecipes({ page_size: 8, page: browsePage.value })
      if (id === requestId) recipes.value = list
    }
  } catch (err: unknown) {
    if (id !== requestId) return
    error.value = errorMessage(
      err,
      authenticated.value ? '推荐失败，请稍后重试' : '菜谱加载失败，请稍后重试'
    )
    recipes.value = []
  } finally {
    if (id === requestId) loading.value = false
  }
}

let timer: ReturnType<typeof setTimeout> | undefined

// 「换一些」：排除当前这批换一批新的；候选池排干后自动重置
async function refreshList() {
  if (loading.value) return
  if (!authenticated.value) {
    browsePage.value += 1
    await fetchList()
    if (!recipes.value.length) {
      browsePage.value = 1
      uni.showToast({ title: '都看过啦，从前面重新为你挑', icon: 'none' })
      await fetchList()
    }
    return
  }
  excludedIds.value = [
    ...new Set([...excludedIds.value, ...recipes.value.map((r) => r.id)]),
  ].slice(-MAX_EXCLUDE)
  await fetchList()
  if (!recipes.value.length && excludedIds.value.length) {
    excludedIds.value = []
    uni.showToast({ title: '都看过啦，重新为你推荐', icon: 'none' })
    await fetchList()
  }
}

watch(
  [authenticated, taste, minutes, category, ingredientsInput, useLlm],
  () => {
    requestId += 1
    if (timer) clearTimeout(timer)
    // 条件变化时回到第一批，不再保留排除项
    excludedIds.value = []
    browsePage.value = 1
    loading.value = true
    timer = setTimeout(fetchList, 350)
  },
  { immediate: true }
)

onUnmounted(() => {
  if (timer) clearTimeout(timer)
  requestId += 1
})

function goDetail(id: number) {
  uni.navigateTo({ url: `/pages/recipe/index?id=${id}` })
}

function goProfile() {
  uni.navigateTo({ url: '/pages/profile/index' })
}

function resetFilters() {
  taste.value = ''
  minutes.value = 0
  category.value = ''
  ingredientsInput.value = ''
}

const activeCount = computed(
  () =>
    (taste.value ? 1 : 0) +
    (minutes.value ? 1 : 0) +
    (category.value ? 1 : 0) +
    (ingredientsInput.value.trim() ? 1 : 0)
)

const targets = computed(() => target.value?.targets)
const emptyDiary = computed(() => summary.value?.entries.length === 0)
const totalKcal = computed(() => (emptyDiary.value ? 0 : summary.value?.totals?.kcal))
const shown = (value: number | null | undefined) =>
  summary.value ? num(emptyDiary.value ? 0 : value) : '—'
const kcalTarget = computed(() => targets.value?.kcal)
const ratio = computed(() =>
  kcalTarget.value && summary.value ? Math.min((totalKcal.value || 0) / kcalTarget.value, 1) : 0
)
const remain = computed(() => {
  const goal = kcalTarget.value
  const total = totalKcal.value
  return goal && total != null ? Math.round(goal - total) : null
})
const restricted = computed(() => Boolean(targets.value?.restricted))

function openPrivate(url: string, tab = false) {
  if (!requireAuth(url)) return
  if (tab) uni.switchTab({ url })
  else uni.navigateTo({ url })
}

const quickItems = [
  {
    emoji: '🤖',
    label: 'AI 选菜',
    desc: '聊两句就开饭',
    tint: '#e8f4ec',
    onClick: () => openPrivate('/pages/chat/index', true),
  },
  {
    emoji: '🥕',
    label: '食材找菜',
    desc: '看看能做什么',
    tint: '#fdf1e5',
    onClick: () => openPrivate('/pages/pantry/index'),
  },
  {
    emoji: '🍚',
    label: '记一餐',
    desc: '算算今天吃了多少',
    tint: '#fbf4dc',
    onClick: () => openPrivate('/pages/diary/index', true),
  },
]

function onIngredientsInput(event: Event) {
  ingredientsInput.value = eventValue(event)
}
</script>

<style lang="scss" scoped>
.page {
  min-height: 100vh;
  padding-bottom: 40rpx;
  background-color: $color-bg-page;
}

.hero {
  padding: 48rpx 32rpx 16rpx;
  background: linear-gradient(170deg, #edf4ea 0%, $color-bg-page 88%);
}

.heroTop {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
}

.greeting {
  display: block;
  font-size: $font-size-sm;
  color: $color-text-tertiary;
  letter-spacing: 1rpx;
}

.heroTitle {
  display: block;
  margin-top: 8rpx;
  font-size: 44rpx;
  font-weight: $font-weight-bold;
  color: $color-text-primary;
  letter-spacing: 1rpx;
}

.avatar {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 72rpx;
  height: 72rpx;
  font-size: 28rpx;
  font-weight: $font-weight-semibold;
  color: $color-primary-dark;
  background-color: $color-bg-card;
  border: 1rpx solid rgba(24, 122, 75, 0.14);
  border-radius: 50%;
  box-shadow: 0 4rpx 14rpx rgba(24, 122, 75, 0.12);
}

.intakeCard {
  margin-top: 32rpx;
  padding: 32rpx 28rpx;
  min-height: 190rpx;
  background-color: $color-bg-card;
  border-radius: 24rpx;
  box-shadow: 0 6rpx 24rpx rgba(31, 36, 31, 0.06);
}

.intakeHead {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}

.intakeLabel {
  font-size: $font-size-xs;
  color: $color-text-secondary;
}

.intakeGoal {
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.intakeValueRow {
  display: flex;
  align-items: baseline;
  margin-top: 8rpx;
}

.intakeValue {
  font-size: 64rpx;
  font-weight: $font-weight-bold;
  line-height: 1;
  color: $color-text-primary;
  letter-spacing: -1rpx;
}

.intakeUnit {
  margin-left: 8rpx;
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.intakeRemain {
  margin-left: auto;
  font-size: 22rpx;
  color: $color-primary;
}

.intakeOver {
  color: $color-accent;
}

.progress {
  height: 12rpx;
  margin-top: 18rpx;
  background-color: #eff2ec;
  border-radius: $radius-round;
  overflow: hidden;
}

.progressBar {
  height: 100%;
  background: linear-gradient(90deg, $color-primary-light 0%, $color-primary 100%);
  border-radius: $radius-round;
  transition: width $transition-base;
}

.macroRow {
  display: flex;
  justify-content: space-between;
  margin-top: 16rpx;
}

.macro {
  font-size: 20rpx;
  color: $color-text-secondary;
}

.intakeEmptyTitle {
  display: block;
  font-size: $font-size-lg;
  font-weight: $font-weight-semibold;
  color: $color-text-primary;
}

.intakeEmptySub {
  display: block;
  margin-top: 8rpx;
  font-size: 22rpx;
  line-height: 1.5;
  color: $color-text-tertiary;
}

.intakeCta {
  display: inline-flex;
  align-items: center;
  margin-top: 18rpx;
  padding: 10rpx 30rpx;
  font-size: $font-size-xs;
  font-weight: $font-weight-semibold;
  color: $color-text-white;
  background-color: $color-primary;
  border-radius: $radius-round;
}

.quickRow {
  display: flex;
  margin-top: 24rpx;
}

.quickItem {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 20rpx 8rpx 18rpx;
  background-color: rgba(255, 255, 255, 0.78);
  border-radius: 22rpx;

  & + & {
    margin-left: 16rpx;
  }

  &:active {
    background-color: $color-bg-card;
  }
}

.quickIcon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 72rpx;
  height: 72rpx;
  font-size: 36rpx;
  border-radius: 50%;
}

.quickLabel {
  margin-top: 10rpx;
  font-size: $font-size-sm;
  font-weight: $font-weight-semibold;
  color: $color-text-primary;
}

.quickDesc {
  width: 100%;
  margin-top: 4rpx;
  font-size: 20rpx;
  color: $color-text-tertiary;
  text-align: center;
  @include text-ellipsis;
}

.sectionHead {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  padding: 34rpx 32rpx 14rpx;
}

.sectionTitle {
  display: block;
  font-size: $font-size-xl;
  font-weight: $font-weight-bold;
  color: $color-text-primary;
}

.sectionSub {
  display: block;
  margin-top: 4rpx;
  font-size: 22rpx;
  color: $color-text-tertiary;
}

.sectionActions {
  display: flex;
  align-items: center;
}

.filterBtn {
  padding: 10rpx 26rpx;
  font-size: $font-size-xs;
  color: $color-text-secondary;
  background-color: $color-bg-card;
  border: 1rpx solid $color-border;
  border-radius: $radius-round;
}

.refreshBtn {
  margin-right: 16rpx;
  padding: 10rpx 26rpx;
  font-size: $font-size-xs;
  color: $color-primary;
  background-color: $color-primary-bg;
  border: 1rpx solid rgba(24, 122, 75, 0.3);
  border-radius: $radius-round;
}

.filterBtnActive {
  color: $color-primary-dark;
  background-color: $color-primary-bg;
  border-color: rgba(24, 122, 75, 0.3);
}

.activeRow {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  padding: 0 32rpx 10rpx;
}

.activeChip {
  margin-right: 12rpx;
  margin-bottom: 8rpx;
  padding: 6rpx 18rpx;
  font-size: 22rpx;
  color: $color-primary-dark;
  background-color: $color-primary-bg;
  border-radius: $radius-round;
}

.clearAll {
  margin-left: auto;
  font-size: 22rpx;
  color: $color-text-tertiary;
}

.panel {
  margin: 0 32rpx 22rpx;
  padding: 26rpx 26rpx 22rpx;
  background-color: $color-bg-card;
  border-radius: 24rpx;
  box-shadow: $shadow-card;
}

.filterGroup {
  margin-bottom: 22rpx;
}

.filterLabel {
  display: block;
  margin-bottom: 12rpx;
  font-size: 22rpx;
  color: $color-text-tertiary;
}

.chipRow {
  display: flex;
  flex-wrap: wrap;
}

.chip {
  margin-right: 14rpx;
  margin-bottom: 10rpx;
  padding: 12rpx 26rpx;
  font-size: $font-size-sm;
  color: $color-text-secondary;
  background-color: $color-bg-hover;
  border: 1rpx solid transparent;
  border-radius: $radius-round;
  transition: all $transition-fast;
}

.chipActive {
  color: $color-primary-dark;
  font-weight: $font-weight-semibold;
  background-color: $color-primary-bg;
  border-color: rgba(24, 122, 75, 0.26);
}

.input {
  height: 76rpx;
  padding: 0 24rpx;
  font-size: $font-size-md;
  color: $color-text-primary;
  background-color: $color-bg-hover;
  border-radius: $radius-md;
}

.placeholder {
  color: $color-text-disabled;
}

.llmRow {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 4rpx 0 18rpx;
}

.llmText {
  display: block;
  font-size: $font-size-sm;
  color: $color-text-secondary;
}

.llmHint {
  display: block;
  margin-top: 2rpx;
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.switch {
  display: flex;
  align-items: center;
  width: 76rpx;
  height: 44rpx;
  padding: 4rpx;
  box-sizing: border-box;
  background-color: $color-border;
  border-radius: $radius-round;
  transition: background-color $transition-fast;
}

.switchOn {
  background-color: $color-primary;
  justify-content: flex-end;
}

.switchDot {
  width: 36rpx;
  height: 36rpx;
  background-color: #fff;
  border-radius: 50%;
}

.panelActions {
  display: flex;
  align-items: center;
}

.resetBtn {
  height: 80rpx;
  padding: 0 36rpx;
  line-height: 80rpx;
  font-size: $font-size-sm;
  color: $color-text-secondary;
  background-color: $color-bg-hover;
  border-radius: $radius-button;
}

.doneBtn {
  flex: 1;
  height: 80rpx;
  margin-left: 18rpx;
  line-height: 80rpx;
  text-align: center;
  font-size: $font-size-md;
  font-weight: $font-weight-semibold;
  color: $color-text-white;
  background-color: $color-primary;
  border-radius: $radius-button;
}

.list {
  padding: 0 32rpx;
}

.card {
  display: flex;
  margin-bottom: 20rpx;
  padding: 22rpx;
  background-color: $color-bg-card;
  border-radius: 24rpx;
  border: 1rpx solid $color-divider;

  &:active {
    background-color: $color-bg-soft;
  }
}

.thumb {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 112rpx;
  height: 112rpx;
  border-radius: 20rpx;
}

.thumbEmoji {
  font-size: 62rpx;
  line-height: 1;
}

.cardBody {
  flex: 1;
  min-width: 0;
  margin-left: 20rpx;
}

.nameRow {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
}

.name {
  flex: 1;
  min-width: 0;
  font-size: $font-size-lg;
  font-weight: $font-weight-semibold;
  color: $color-text-primary;
  @include text-ellipsis;
}

.kcalBadge {
  flex-shrink: 0;
  display: flex;
  align-items: baseline;
  margin-left: 12rpx;
  padding: 4rpx 12rpx;
  background-color: $color-primary-bg;
  border-radius: $radius-round;
}

.kcalValue {
  font-size: 24rpx;
  font-weight: $font-weight-semibold;
  color: $color-primary-dark;
}

.kcalUnit {
  margin-left: 2rpx;
  font-size: 20rpx;
  color: $color-primary-dark;
}

.meta {
  display: block;
  margin-top: 8rpx;
  font-size: 22rpx;
  color: $color-text-tertiary;
}

.tags {
  display: flex;
  flex-wrap: wrap;
  margin-top: 10rpx;
}

.tag {
  margin-right: 10rpx;
  margin-bottom: 4rpx;
  padding: 3rpx 12rpx;
  font-size: 20rpx;
  color: $color-text-secondary;
  background-color: $color-bg-hover;
  border-radius: $radius-xs;
}

.reason {
  display: block;
  margin-top: 10rpx;
  font-size: 22rpx;
  line-height: 1.5;
  color: $color-text-tertiary;
  @include text-ellipsis;
}

.skeleton {
  display: flex;
  margin-bottom: 20rpx;
  padding: 22rpx;
  background-color: $color-bg-card;
  border-radius: 24rpx;
}

.skeletonThumb {
  flex-shrink: 0;
  width: 132rpx;
  height: 132rpx;
  background-color: $color-bg-hover;
  border-radius: 20rpx;
}

.skeletonBody {
  flex: 1;
  padding: 8rpx 0 0 20rpx;
}

.skeletonLine {
  width: 55%;
  height: 32rpx;
  margin-bottom: 20rpx;
  background-color: $color-bg-hover;
  border-radius: $radius-xs;
}

.skeletonLineShort {
  width: 35%;
  height: 24rpx;
  background-color: $color-bg-hover;
  border-radius: $radius-xs;
}

.stateBox {
  margin: 0 32rpx;
  padding: 60rpx 32rpx;
  display: flex;
  flex-direction: column;
  align-items: center;
  background-color: $color-bg-card;
  border-radius: 24rpx;
}

.stateEmoji {
  margin-bottom: 18rpx;
  font-size: 68rpx;
}

.stateTitle {
  font-size: $font-size-lg;
  font-weight: $font-weight-semibold;
  color: $color-text-primary;
}

.stateDesc {
  margin-top: 10rpx;
  font-size: $font-size-sm;
  color: $color-text-tertiary;
  text-align: center;
}

.stateBtn {
  margin-top: 28rpx;
  padding: 14rpx 52rpx;
  font-size: $font-size-sm;
  color: $color-primary;
  border: 1rpx solid $color-primary;
  border-radius: $radius-round;
}

.aiNotice {
  display: block;
  margin: 0 32rpx 24rpx;
  color: $color-text-tertiary;
  font-size: 20rpx;
  line-height: 1.6;
}
.intakeHead, .intakeValueRow { flex-wrap: wrap; gap: 10rpx; }
.intakeRemain { margin-left: 0; }
.macroRow { flex-wrap: wrap; gap: 8rpx; }
.quickItem { min-width: 0; }
.name { white-space: normal; line-height: 1.4; }
.reason { white-space: normal; @include text-ellipsis-multi(2); }

@media (max-width: 360px) {
  .heroTitle { font-size: 38rpx; }
  .card { padding: 18rpx; }
  .thumb { width: 90rpx; height: 90rpx; }
  .nameRow { flex-wrap: wrap; gap: 8rpx; }
  .name { flex-basis: 100%; }
  .kcalBadge { margin-left: 0; }
  .quickDesc { font-size: 20rpx; white-space: normal; }
}
</style>
