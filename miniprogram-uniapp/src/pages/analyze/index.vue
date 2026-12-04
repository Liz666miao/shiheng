<template>
  <AuthGate>
    <view class="page">
      <view class="header">
        <view class="app-back" @click="goBack">‹ 返回</view>
        <text class="title">文本食谱分析</text>
        <text class="subtitle">AI 辅助识别食材，确认后由程序估算营养</text>
      </view>

      <text class="disclaimer">
        AI 内容仅供参考，不构成医疗建议。主动发送的文本可能由模型服务商处理，请勿填写无关敏感信息。
      </text>
      <view class="card">
        <textarea
          class="textarea"
          :value="text"
          :disabled="loading || calculating"
          placeholder="例如：西红柿炒鸡蛋。西红柿 200 克，鸡蛋 2 个，食用油 10 克……"
          placeholder-class="placeholder"
          :maxlength="2000"
          @input="onTextInput"
        />
        <view class="actions">
          <view v-if="extracted" class="ghostBtn" @click="reset">清空</view>
          <view class="primaryBtn" @click="onAnalyze">
            {{ loading ? '识别中…' : '识别食材' }}
          </view>
        </view>
      </view>

      <text v-if="error" class="error">{{ error }}</text>

      <view v-if="extracted && !result" class="card">
        <view class="cardHead">
          <text class="cardTitle">{{ extracted.name || '识别结果' }}</text>
          <text class="cardHint">第 1 步 · 确认食材</text>
        </view>

        <text class="notice">{{ extracted.notice }}</text>

        <view class="servingsRow">
          <text class="label">份数</text>
          <view class="chipRow">
            <text
              v-for="n in SERVINGS"
              :key="n"
              :class="['chip', { chipActive: servings === n }]"
              @click="selectServings(n)"
            >
              {{ n }} 份
            </text>
          </view>
        </view>

        <view v-for="(item, idx) in extracted.items" :key="`${item.name}-${idx}`" class="itemRow">
          <view class="itemMain">
            <text class="itemName">{{ item.name }}</text>
            <text :class="['itemStatus', { itemUnresolved: item.status === 'unresolved' }]">
              {{ item.status === 'resolved'
                ? '已匹配'
                : item.status === 'assumed'
                  ? '按常备用量估算'
                  : '未匹配，不参与计算' }}
            </text>
          </view>
          <input
            class="gramsInput"
            :disabled="calculating"
            type="number"
            :value="item.grams == null ? '' : String(item.grams)"
            placeholder="克"
            placeholder-class="placeholder"
            @input="onGramsInput(idx, $event)"
          />
        </view>

        <view class="primaryBtnWide" @click="onConfirm">
          {{ calculating ? '计算中…' : '确认并计算营养' }}
        </view>
      </view>

      <view v-if="result">
        <view class="card">
          <view class="cardHead">
            <text class="cardTitle">{{ result.name }}</text>
            <text class="cardHint">{{ servings }} 份 · 每份</text>
          </view>

          <view v-if="!hideKcal" class="kcalRow">
            <text class="kcalValue">{{ fmt(result.nutrition.kcal) }}</text>
            <text class="kcalUnit">kcal</text>
          </view>

          <view class="macroRow">
            <text class="macro">蛋白 {{ fmt(result.nutrition.protein, 'g') }}</text>
            <text class="macro">脂肪 {{ fmt(result.nutrition.fat, 'g') }}</text>
            <text class="macro">碳水 {{ fmt(result.nutrition.carbs, 'g') }}</text>
            <text class="macro">钠 {{ fmt(result.nutrition.sodium, 'mg') }}</text>
          </view>

          <text class="coverage">
            数据覆盖 {{ Math.round((result.nutrition.coverage || 0) * 100) }}%
            {{ result.nutrition.coverage < 0.99 ? '（部分食材无成分数据）' : '' }}
          </text>

          <template v-if="!hideKcal">
            <text v-for="flag in result.flags" :key="flag.code" class="flag">
              · {{ flag.detail }}
            </text>
          </template>
        </view>

        <text v-if="hideKcal" class="disclaimer">
          已隐藏热量及可能含热量数值的文字解读。
        </text>
        <view v-if="!hideKcal && result.blocks.length > 0" class="card">
          <text class="cardTitle">
            {{ result.ai_generated ? 'AI 辅助解读' : '规则解读' }} · 仅供参考
          </text>
          <text v-for="(block, idx) in result.blocks" :key="idx" class="block">
            {{ block.text }}
          </text>
        </view>

        <text class="disclaimer">{{ result.notice }}</text>
      </view>
    </view>
  </AuthGate>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import AuthGate from '@/components/AuthGate.vue'
import {
  type AnalyzeResult,
  type Interpretation,
  analyzeText,
  confirmText,
  errorMessage,
} from '@/services/api'
import { goBack } from '@/utils/nav'
import { useHideKcal } from '@/utils/preferences'
import { eventValue } from '@/utils/events'

const SERVINGS = [1, 2, 3, 4]

function fmt(value: number | null | undefined, unit = ''): string {
  if (value == null) return '—'
  return `${Math.round(value * 10) / 10}${unit}`
}

const text = ref('')
const extracted = ref<AnalyzeResult | null>(null)
const servings = ref(2)
const result = ref<Interpretation | null>(null)
const [hideKcal] = useHideKcal()
const loading = ref(false)
const calculating = ref(false)
const error = ref('')

async function onAnalyze() {
  if (loading.value || calculating.value) return
  const content = text.value.trim()
  if (content.length < 6) {
    uni.showToast({ title: '请粘贴完整的食谱文字', icon: 'none' })
    return
  }
  loading.value = true
  error.value = ''
  result.value = null
  try {
    const res = await analyzeText(content)
    extracted.value = res
    servings.value = res.servings || 2
  } catch (err: unknown) {
    error.value = errorMessage(err, '识别失败，请检查格式')
    extracted.value = null
  } finally {
    loading.value = false
  }
}

function updateGrams(index: number, value: string) {
  if (!extracted.value) return
  const items = extracted.value.items.map((item, idx) =>
    idx === index ? { ...item, grams: value === '' ? null : Number(value) } : item
  )
  extracted.value = { ...extracted.value, items }
}

async function onConfirm() {
  if (!extracted.value || loading.value || calculating.value) return
  if (
    !extracted.value.items.length ||
    extracted.value.items.some(
      (item) => item.grams == null || !Number.isFinite(item.grams) || item.grams <= 0
    )
  ) {
    error.value = '请为每项食材填写有效的正数克数'
    return
  }
  calculating.value = true
  error.value = ''
  try {
    const res = await confirmText({
      name: extracted.value.name,
      servings: servings.value,
      items: extracted.value.items.map(({ name, grams, status }) => ({ name, grams, status })),
    })
    result.value = res
  } catch (err: unknown) {
    error.value = errorMessage(err, '计算失败，请稍后重试')
  } finally {
    calculating.value = false
  }
}

function reset() {
  if (loading.value || calculating.value) return
  text.value = ''
  extracted.value = null
  result.value = null
  error.value = ''
}

function onTextInput(event: Event) {
  text.value = eventValue(event)
  extracted.value = null
  result.value = null
  error.value = ''
}

function onGramsInput(index: number, event: Event) {
  updateGrams(index, eventValue(event))
}

function selectServings(n: number) {
  if (calculating.value) return
  servings.value = n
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
  line-height: 1.5;
  color: $color-text-tertiary;
}

.card {
  margin: 24rpx 32rpx 0;
  padding: 28rpx;
  background-color: $color-bg-card;
  border-radius: $radius-lg;
  box-shadow: $shadow-card;
}

.textarea {
  width: 100%;
  height: 240rpx;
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

.actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 20rpx;
}

.ghostBtn {
  padding: 14rpx 32rpx;
  font-size: $font-size-sm;
  color: $color-text-secondary;
  background-color: $color-bg-hover;
  border-radius: $radius-round;
}

.primaryBtn {
  margin-left: 16rpx;
  padding: 14rpx 40rpx;
  font-size: $font-size-sm;
  font-weight: $font-weight-semibold;
  color: $color-text-white;
  background-color: $color-primary;
  border-radius: $radius-round;
}

.primaryBtnWide {
  margin-top: 24rpx;
  height: 84rpx;
  line-height: 84rpx;
  text-align: center;
  font-size: $font-size-md;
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

.cardHead {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}

.cardTitle {
  flex: 1;
  min-width: 0;
  font-size: $font-size-lg;
  font-weight: $font-weight-semibold;
  color: $color-text-primary;
  @include text-ellipsis;
}

.cardHint {
  flex-shrink: 0;
  margin-left: 12rpx;
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.notice {
  display: block;
  margin-top: 14rpx;
  padding: 14rpx 18rpx;
  font-size: $font-size-xs;
  line-height: 1.6;
  color: #b25e09;
  background-color: #fff7e8;
  border-radius: $radius-sm;
}

.servingsRow {
  display: flex;
  align-items: center;
  margin-top: 18rpx;
}

.label {
  flex-shrink: 0;
  margin-right: 16rpx;
  font-size: $font-size-sm;
  color: $color-text-secondary;
}

.chipRow {
  display: flex;
  flex-wrap: wrap;
}

.chip {
  margin-right: 12rpx;
  padding: 8rpx 22rpx;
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

.itemRow {
  display: flex;
  align-items: center;
  padding: 18rpx 0;
  border-bottom: 1rpx solid $color-divider;

  &:last-of-type {
    border-bottom: none;
  }
}

.itemMain {
  flex: 1;
  min-width: 0;
}

.itemName {
  display: block;
  font-size: $font-size-sm;
  color: $color-text-primary;
  @include text-ellipsis;
}

.itemStatus {
  display: block;
  margin-top: 4rpx;
  font-size: 18rpx;
  color: $color-text-tertiary;
}

.itemUnresolved {
  color: $color-error;
}

.gramsInput {
  flex-shrink: 0;
  width: 140rpx;
  height: 64rpx;
  margin-left: 16rpx;
  padding: 0 16rpx;
  font-size: $font-size-sm;
  text-align: center;
  background-color: $color-bg-hover;
  border-radius: $radius-sm;
}

.kcalRow {
  display: flex;
  align-items: baseline;
  margin-top: 16rpx;
}

.kcalValue {
  font-size: 60rpx;
  font-weight: $font-weight-bold;
  color: $color-primary-dark;
  line-height: 1;
}

.kcalUnit {
  margin-left: 10rpx;
  font-size: $font-size-sm;
  color: $color-text-tertiary;
}

.macroRow {
  display: flex;
  flex-wrap: wrap;
  margin-top: 16rpx;
}

.macro {
  margin-right: 24rpx;
  font-size: $font-size-xs;
  color: $color-text-secondary;
}

.coverage {
  display: block;
  margin-top: 14rpx;
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.flag {
  display: block;
  margin-top: 10rpx;
  font-size: $font-size-xs;
  line-height: 1.5;
  color: $color-warning;
}

.block {
  display: block;
  margin-top: 12rpx;
  font-size: $font-size-sm;
  line-height: 1.7;
  color: $color-text-secondary;
}

.disclaimer {
  display: block;
  padding: 24rpx 40rpx 0;
  font-size: 20rpx;
  line-height: 1.6;
  color: $color-text-tertiary;
  text-align: center;
}
</style>
