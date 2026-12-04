<template>
  <AuthGate>
    <view class="page">
      <view class="header">
        <view class="app-back" @click="goBack">‹ 返回</view>
        <text class="title">食材找菜</text>
        <text class="subtitle">写下手头食材，找出能做的菜</text>
      </view>

      <view class="card">
        <text class="label">现有食材</text>
        <textarea
          class="textarea"
          :value="text"
          placeholder="用逗号分隔，例如：鸡胸肉、西兰花、鸡蛋"
          placeholder-class="placeholder"
          :maxlength="300"
          @input="onTextInput"
        />

        <text class="label">最多耗时</text>
        <view class="chipRow">
          <text
            v-for="t in TIMES"
            :key="t.value"
            :class="['chip', { chipActive: minutes === t.value }]"
            @click="minutes = t.value"
          >
            {{ t.label }}
          </text>
        </view>

        <view class="switchRow" @click="assumeStaples = !assumeStaples">
          <view>
            <text class="switchText">常备调料视为已有</text>
            <text class="switchHint">油、盐、生抽等默认算作家里有</text>
          </view>
          <view :class="['switch', { switchOn: assumeStaples }]">
            <view class="switchDot" />
          </view>
        </view>

        <view class="submitBtn" @click="onSubmit">
          {{ loading ? '匹配中…' : '看看能做什么' }}
        </view>
      </view>

      <text v-if="error" class="error">{{ error }}</text>

      <view v-if="result">
        <view v-if="result.unresolved.length > 0" class="notice">
          <text class="noticeText">未识别：{{ unresolvedText }}，已跳过</text>
        </view>

        <view class="resultHead">
          <text class="resultTitle">匹配结果</text>
          <text class="resultCount">{{ result.matches.length }} 道</text>
        </view>

        <view v-if="result.matches.length === 0" class="stateBox">
          <text class="stateEmoji">🥬</text>
          <text class="stateText">这些食材暂时没有匹配到菜谱</text>
          <text class="stateHint">可以少填几样，或放宽时间限制</text>
        </view>

        <view
          v-for="item in result.matches"
          :key="item.recipe_id"
          class="matchCard"
          @click="openRecipe(item.recipe_id)"
        >
          <view class="matchHead">
            <text class="matchName">{{ item.name }}</text>
            <text class="matchCoverage">{{ Math.round(item.coverage * 100) }}%</text>
          </view>
          <text class="matchMeta">{{ item.category }} · {{ item.minutes }} 分钟 · {{ item.difficulty }}</text>

          <view class="coverageTrack">
            <view
              class="coverageBar"
              :style="{ width: `${Math.round(item.coverage * 100)}%` }"
            />
          </view>

          <text v-if="item.have.length > 0" class="have">已有：{{ item.have.join('、') }}</text>
          <text v-if="item.missing.length > 0" class="missing">
            还缺：{{ item.missing.slice(0, 5).join('、') }}{{ item.seasoning_missing.length > 0 ? '（含调料）' : '' }}
          </text>
          <text v-for="s in item.substitutes.slice(0, 2)" :key="s.missing" class="swap">
            {{ s.missing }} 可用 {{ s.options.slice(0, 2).join(' / ') }} 替代
          </text>
        </view>
      </view>
    </view>
  </AuthGate>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import AuthGate from '@/components/AuthGate.vue'
import { type MatchItem, matchByIngredients } from '@/services/api'
import { goBack } from '@/utils/nav'
import { eventValue } from '@/utils/events'

const TIMES = [
  { label: '不限', value: 0 },
  { label: '15 分钟', value: 15 },
  { label: '30 分钟', value: 30 },
  { label: '60 分钟', value: 60 },
]

interface MatchResult {
  items: any[]
  unresolved: any[]
  assumed: any[]
  matches: MatchItem[]
  total: number
}

const text = ref('')
const minutes = ref(0)
const assumeStaples = ref(true)
const result = ref<MatchResult | null>(null)
const loading = ref(false)
const error = ref('')

const unresolvedText = computed(() =>
  (result.value?.unresolved || []).map((i) => i.name || i.raw).join('、')
)

async function onSubmit() {
  const names = text.value
    .split(/[,，、\s\n]+/)
    .map((s) => s.trim())
    .filter(Boolean)
  if (names.length === 0) {
    uni.showToast({ title: '先写下手头的食材', icon: 'none' })
    return
  }
  loading.value = true
  error.value = ''
  try {
    const res = await matchByIngredients({
      items: names.map((name) => ({ name, amount: 0, unit: '适量' })),
      assume_staples: assumeStaples.value,
      max_minutes: minutes.value || undefined,
      top_k: 8,
    })
    result.value = res
  } catch (e: any) {
    error.value = e?.message || '匹配失败，请稍后重试'
    result.value = null
  } finally {
    loading.value = false
  }
}

function onTextInput(event: Event) {
  text.value = eventValue(event)
}

function openRecipe(recipeId: number) {
  uni.navigateTo({ url: `/pages/recipe/index?id=${recipeId}` })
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

.card {
  margin: 24rpx 32rpx 0;
  padding: 28rpx;
  background-color: $color-bg-card;
  border-radius: $radius-lg;
  box-shadow: $shadow-card;
}

.label {
  display: block;
  margin-bottom: 12rpx;
  font-size: $font-size-sm;
  color: $color-text-secondary;
}

.textarea {
  width: 100%;
  height: 180rpx;
  margin-bottom: 24rpx;
  padding: 20rpx;
  box-sizing: border-box;
  font-size: $font-size-sm;
  line-height: 1.6;
  background-color: $color-bg-hover;
  border-radius: $radius-md;
  resize: none;
}

.placeholder {
  color: $color-text-disabled;
}

.chipRow {
  display: flex;
  flex-wrap: wrap;
  margin-bottom: 8rpx;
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

.switchRow {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16rpx 0;
}

.switchText {
  display: block;
  font-size: $font-size-sm;
  color: $color-text-primary;
}

.switchHint {
  display: block;
  margin-top: 4rpx;
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.switch {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  width: 76rpx;
  height: 44rpx;
  padding: 4rpx;
  box-sizing: border-box;
  background-color: $color-border;
  border-radius: $radius-round;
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

.submitBtn {
  margin-top: 20rpx;
  height: 88rpx;
  line-height: 88rpx;
  text-align: center;
  font-size: $font-size-lg;
  font-weight: $font-weight-semibold;
  color: $color-text-white;
  background-color: $color-primary;
  border-radius: $radius-button;
}

.error {
  display: block;
  padding: 20rpx 32rpx 0;
  font-size: $font-size-xs;
  color: $color-error;
}

.notice {
  margin: 24rpx 32rpx 0;
  padding: 18rpx 24rpx;
  background-color: #fff7e8;
  border-radius: $radius-md;
}

.noticeText {
  font-size: $font-size-xs;
  color: #b25e09;
}

.resultHead {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  padding: 28rpx 32rpx 12rpx;
}

.resultTitle {
  font-size: $font-size-lg;
  font-weight: $font-weight-bold;
  color: $color-text-primary;
}

.resultCount {
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.matchCard {
  margin: 0 32rpx 20rpx;
  padding: 24rpx;
  background-color: $color-bg-card;
  border-radius: $radius-lg;
  box-shadow: $shadow-card;
}

.matchHead {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}

.matchName {
  flex: 1;
  min-width: 0;
  font-size: $font-size-lg;
  font-weight: $font-weight-semibold;
  color: $color-text-primary;
  @include text-ellipsis;
}

.matchCoverage {
  flex-shrink: 0;
  margin-left: 12rpx;
  font-size: $font-size-sm;
  font-weight: $font-weight-semibold;
  color: $color-primary;
}

.matchMeta {
  display: block;
  margin-top: 6rpx;
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.coverageTrack {
  height: 10rpx;
  margin-top: 16rpx;
  background-color: $color-bg-hover;
  border-radius: $radius-round;
  overflow: hidden;
}

.coverageBar {
  height: 100%;
  background-color: $color-primary;
  border-radius: $radius-round;
}

.have,
.missing,
.swap {
  display: block;
  margin-top: 10rpx;
  font-size: 20rpx;
  line-height: 1.5;
  color: $color-text-secondary;
}

.missing {
  color: $color-text-tertiary;
}

.swap {
  color: $color-primary;
}

.stateBox {
  margin: 0 32rpx;
  padding: 56rpx 32rpx;
  display: flex;
  flex-direction: column;
  align-items: center;
  background-color: $color-bg-card;
  border-radius: $radius-lg;
}

.stateEmoji {
  font-size: 64rpx;
  margin-bottom: 16rpx;
}

.stateText {
  font-size: $font-size-md;
  color: $color-text-primary;
}

.stateHint {
  margin-top: 8rpx;
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}
</style>
