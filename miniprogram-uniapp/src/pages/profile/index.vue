<template>
  <AuthGate>
    <view v-if="loading && !result" class="page">
      <view class="header">
        <view class="app-back" @click="goBack">‹ 返回</view>
        <text class="subtitle">正在读取档案…</text>
      </view>
    </view>

    <view v-else class="page">
      <view class="header">
        <view class="app-back" @click="goBack">‹ 返回</view>
        <text class="title">我的目标与档案</text>
        <text class="subtitle">
          身体数据只用于服务端计算，不会写进模型提示词
        </text>
      </view>

      <view class="card">
        <text class="sectionTitle">身体数据</text>

        <view class="field">
          <text class="label">性别</text>
          <view class="segment">
            <view
              :class="['segmentItem', { segmentActive: form.gender === 'male' }]"
              @click="patch({ gender: 'male' })"
            >
              男
            </view>
            <view
              :class="['segmentItem', { segmentActive: form.gender === 'female' }]"
              @click="patch({ gender: 'female' })"
            >
              女
            </view>
          </view>
        </view>

        <view class="inputRow">
          <text class="label">年龄</text>
          <view class="inputWrap">
            <input
              class="input"
              type="number"
              :value="fieldText(form.age)"
              @input="onAgeInput"
            />
            <text class="unit">岁</text>
          </view>
        </view>

        <view class="inputRow">
          <text class="label">身高</text>
          <view class="inputWrap">
            <input
              class="input"
              type="number"
              :value="fieldText(form.height_cm)"
              @input="onHeightInput"
            />
            <text class="unit">cm</text>
          </view>
        </view>

        <view class="inputRow">
          <text class="label">体重</text>
          <view class="inputWrap">
            <input
              class="input"
              type="number"
              :value="fieldText(form.weight_kg)"
              @input="onWeightInput"
            />
            <text class="unit">kg</text>
          </view>
        </view>

        <view class="field">
          <text class="label">活动量</text>
          <view class="chipRow">
            <text
              v-for="a in ACTIVITIES"
              :key="a.value"
              :class="['chip', { chipActive: form.activity === a.value }]"
              @click="patch({ activity: a.value })"
            >
              {{ a.label }}
            </text>
          </view>
        </view>

        <view class="field">
          <text class="label">目标</text>
          <view class="segment">
            <text
              v-for="g in GOALS"
              :key="g.value"
              :class="['segmentItem', { segmentActive: form.goal === g.value }]"
              @click="patch({ goal: g.value })"
            >
              {{ g.label }}
            </text>
          </view>
          <text v-if="form.goal === 'control_sugar'" class="hint">
            控糖只作为低糖偏好标签，不构成血糖管理建议。
          </text>
        </view>
      </view>

      <view class="card">
        <text class="sectionTitle">饮食偏好</text>

        <view class="field">
          <text class="label">饮食类型</text>
          <view class="segment">
            <text
              v-for="d in DIETS"
              :key="d.value"
              :class="['segmentItem', { segmentActive: form.diet_type === d.value }]"
              @click="patch({ diet_type: d.value })"
            >
              {{ d.label }}
            </text>
          </view>
        </view>

        <view class="field">
          <text class="label">辣度偏好</text>
          <view class="chipRow">
            <text
              v-for="(label, level) in SPICE_LABELS"
              :key="label"
              :class="['chip', { chipActive: form.spice_level === level }]"
              @click="patch({ spice_level: level })"
            >
              {{ label }}
            </text>
          </view>
        </view>

        <view class="field">
          <text class="label">可接受的最长耗时</text>
          <view class="chipRow">
            <text
              v-for="m in MINUTES"
              :key="m"
              :class="['chip', { chipActive: form.max_minutes === m }]"
              @click="patch({ max_minutes: m })"
            >
              {{ m }} 分钟
            </text>
          </view>
        </view>

        <view class="field">
          <text class="label">菜系偏好</text>
          <view class="chipRow">
            <text
              v-for="c in CUISINES"
              :key="c.value || 'any'"
              :class="['chip', { chipActive: (form.cuisine || '') === c.value }]"
              @click="patch({ cuisine: c.value })"
            >
              {{ c.label }}
            </text>
          </view>
        </view>

        <view class="field">
          <text class="label">常用厨具</text>
          <text class="hint">不选表示不限；只推荐用这些厨具能完成的菜。</text>
          <view class="chipRow">
            <text
              v-for="name in COOKWARE_OPTIONS"
              :key="name"
              :class="['chip', { chipActive: isCookware(name) }]"
              @click="toggleCookware(name)"
            >
              {{ name }}
            </text>
          </view>
        </view>

        <view class="field">
          <text class="label">忌口（用顿号或逗号分隔）</text>
          <input
            class="inputFull"
            :value="dislikesText"
            placeholder="如：香菜、内脏"
            placeholder-class="placeholder"
            @input="onDislikesInput"
          />
        </view>
      </view>

      <view class="card">
        <text class="sectionTitle">过敏原</text>
        <text class="hint">
          选中的过敏原会在数据库查询阶段过滤，模型无法关闭。
        </text>
        <view class="chipRow">
          <text
            v-for="opt in allergyOptions"
            :key="opt.code"
            :class="['chip', { chipDanger: (form.allergy_codes || []).includes(opt.code) }]"
            @click="toggle('allergy_codes', opt.code)"
          >
            {{ opt.label }}
          </text>
        </view>

        <text class="sectionTitle" style="margin-top: 32rpx">
          特殊人群
        </text>
        <text class="hint">
          选中后不生成个性化热量目标，只做摄入汇总。
        </text>
        <view class="chipRow">
          <text
            v-for="item in SPECIALS"
            :key="item.value"
            :class="['chip', { chipDanger: (form.special_flags || []).includes(item.value) }]"
            @click="toggle('special_flags', item.value)"
          >
            {{ item.label }}
          </text>
        </view>
      </view>

      <view class="card">
        <view class="submitRow">
          <wd-button type="primary" block size="large" @click="onSave">
            {{ saving ? '保存中…' : '保存档案' }}
          </wd-button>
        </view>
        <text v-if="error" class="errorText">{{ error }}</text>
      </view>

      <view v-if="result" class="card">
        <view class="resultHead">
          <text class="cardTitle">每日目标</text>
          <text class="bmi">BMI {{ bmiText }}</text>
        </view>

        <view
          v-if="result.options && result.options.length > 0"
          class="warnBox"
          style="margin-bottom: 20rpx"
        >
          <text class="warnTitle">目标触及安全下限</text>
          <text class="warnText">{{ result.floor_reason }}</text>
          <view class="chipRow" style="margin-top: 16rpx">
            <text
              v-for="opt in result.options"
              :key="opt.key"
              class="chip"
              @click="onTargetDecision(opt.key)"
            >
              {{ opt.label }}
            </text>
          </view>
          <text class="warnText">系统不提供低于安全下限的目标。</text>
        </view>

        <view v-if="result.restricted" class="warnBox">
          <text class="warnTitle">
            {{ result.browse_only ? '通用浏览模式' : '暂不提供个性化热量目标' }}
          </text>
          <text class="warnText">{{ result.reason }}</text>
          <view v-if="result.browse_only" class="chipRow" style="margin-top: 16rpx">
            <text class="chip" @click="onTargetDecision('adjust')">
              恢复个性化目标
            </text>
          </view>
        </view>
        <view v-else>
          <view class="kcalRow">
            <text class="kcalValue">{{ num(result.kcal) }}</text>
            <text class="kcalUnit">kcal / 天</text>
          </view>
          <view class="metaRow">
            <text class="metaItem">基础代谢 {{ num(result.bmr) }}</text>
            <text class="metaItem">日常消耗 {{ num(result.tdee) }}</text>
          </view>
          <view class="macroGrid">
            <view class="macroItem">
              <text class="macroValue">{{ num(result.protein_g) }}g</text>
              <text class="macroLabel">蛋白质</text>
            </view>
            <view class="macroItem">
              <text class="macroValue">{{ num(result.fat_g) }}g</text>
              <text class="macroLabel">脂肪</text>
            </view>
            <view class="macroItem">
              <text class="macroValue">{{ num(result.carbs_g) }}g</text>
              <text class="macroLabel">碳水</text>
            </view>
            <view class="macroItem">
              <text class="macroValue">{{ num(result.fiber_g) }}g</text>
              <text class="macroLabel">膳食纤维</text>
            </view>
          </view>
        </view>

        <text class="tip">
          采用 Mifflin-St Jeor 公式估算，结果仅供日常参考，不构成医疗建议。
        </text>
      </view>

      <view class="resetLink" @click="goSettings">
        隐私与数据
      </view>
    </view>
  </AuthGate>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import AuthGate from '@/components/AuthGate.vue'
import {
  type ActivityLevel,
  type EnergyTargets,
  type Goal,
  type ProfileData,
  decideTarget,
  getProfile,
  updateProfile,
} from '@/services/api'
import { goBack } from '@/utils/nav'
import { eventValue } from '@/utils/events'

const ACTIVITIES: Array<{ label: string; value: ActivityLevel }> = [
  { label: '久坐', value: 'sedentary' },
  { label: '轻度', value: 'light' },
  { label: '中度', value: 'moderate' },
  { label: '高度', value: 'active' },
  { label: '极高', value: 'very_active' },
]

const GOALS: Array<{ label: string; value: Goal }> = [
  { label: '减脂', value: 'lose' },
  { label: '维持', value: 'maintain' },
  { label: '增肌', value: 'gain' },
  { label: '控糖', value: 'control_sugar' },
]

const DIETS: Array<{ label: string; value: ProfileData['diet_type'] }> = [
  { label: '普通', value: 'normal' },
  { label: '素食', value: 'vegetarian' },
  { label: '纯素', value: 'vegan' },
]

const SPICE_LABELS = ['不辣', '微辣', '中辣', '重辣']

const MINUTES = [15, 30, 45, 60, 90]

const CUISINES = [
  { label: '不限', value: '' },
  { label: '家常', value: '家常' },
  { label: '川菜', value: '川菜' },
  { label: '粤菜', value: '粤菜' },
]

const COOKWARE_OPTIONS = ['炒锅', '蒸锅', '炖锅', '电饭煲', '烤箱']

const SPECIALS = [
  { label: '孕期', value: 'pregnancy' },
  { label: '哺乳期', value: 'lactation' },
  { label: '已确诊慢性病', value: 'chronic' },
  { label: '饮食失调史', value: 'eating_disorder' },
]

const DEFAULT_FORM: Partial<ProfileData> = {
  gender: 'female',
  age: 25,
  height_cm: 165,
  weight_kg: 55,
  activity: 'light',
  goal: 'maintain',
  allergy_codes: [],
  dislikes: [],
  diet_type: 'normal',
  spice_level: 1,
  max_minutes: 45,
  cookware: [],
  special_flags: [],
}

function num(value: number | null | undefined): string {
  return value == null ? '—' : String(Math.round(value))
}

function fieldText(value: number | null | undefined): string {
  return value == null ? '' : String(value)
}

const form = ref<Partial<ProfileData>>({ ...DEFAULT_FORM })
const result = ref<EnergyTargets | null>(null)
const allergyOptions = ref<Array<{ code: string; label: string }>>([])
const dislikesText = ref('')
const loading = ref(false)
const saving = ref(false)
const error = ref('')

const bmiText = computed(() => form.value.bmi ?? result.value?.bmi ?? '—')

onShow(() => {
  loading.value = true
  getProfile()
    .then((p) => {
      form.value = p
      result.value = p.targets || null
      allergyOptions.value = p.allergy_options || []
      dislikesText.value = (p.dislikes || []).join('、')
      error.value = ''
    })
    .catch((e: any) => {
      error.value = e?.message || '读取档案失败'
    })
    .finally(() => {
      loading.value = false
    })
})

function patch(updates: Partial<ProfileData>) {
  form.value = { ...form.value, ...updates }
}

function toggle(key: 'allergy_codes' | 'special_flags', value: string) {
  const list = (form.value[key] as string[]) || []
  patch({
    [key]: list.includes(value) ? list.filter((v) => v !== value) : [...list, value],
  } as Partial<ProfileData>)
}

function isCookware(name: string): boolean {
  return (form.value.cookware || []).includes(name)
}

function toggleCookware(name: string) {
  const list = form.value.cookware || []
  patch({
    cookware: list.includes(name) ? list.filter((v) => v !== name) : [...list, name],
  })
}

function onAgeInput(event: Event) {
  patch({ age: Number(eventValue(event)) })
}

function onHeightInput(event: Event) {
  patch({ height_cm: Number(eventValue(event)) })
}

function onWeightInput(event: Event) {
  patch({ weight_kg: Number(eventValue(event)) })
}

function onDislikesInput(event: Event) {
  dislikesText.value = eventValue(event)
}

async function onSave() {
  const age = Number(form.value.age)
  const height = Number(form.value.height_cm)
  const weight = Number(form.value.weight_kg)
  if (!age || age < 10 || age > 100) {
    uni.showToast({ title: '年龄需在 10-100 之间', icon: 'none' })
    return
  }
  if (!height || height < 100 || height > 230) {
    uni.showToast({ title: '身高需在 100-230 cm', icon: 'none' })
    return
  }
  if (!weight || weight < 25 || weight > 200) {
    uni.showToast({ title: '体重需在 25-200 kg', icon: 'none' })
    return
  }

  const dislikes = dislikesText.value
    .split(/[,，、\s]+/)
    .map((s) => s.trim())
    .filter(Boolean)

  saving.value = true
  error.value = ''
  try {
    const res = await updateProfile({
      ...DEFAULT_FORM,
      ...form.value,
      age,
      height_cm: height,
      weight_kg: weight,
      dislikes,
    })
    form.value = res
    result.value = res.targets || null
    dislikesText.value = (res.dislikes || []).join('、')
    uni.showToast({ title: '已保存', icon: 'success' })
  } catch (e: any) {
    error.value = e?.message || '保存失败'
  } finally {
    saving.value = false
  }
}

async function onTargetDecision(action: 'adjust' | 'browse') {
  saving.value = true
  try {
    const res = await decideTarget(action)
    form.value = res
    result.value = res.targets || null
    uni.showToast({
      title: action === 'browse' ? '已切换为通用浏览' : '已按安全下限调整',
      icon: 'none',
    })
  } catch (e: any) {
    error.value = e?.message || '操作失败'
  } finally {
    saving.value = false
  }
}

function goSettings() {
  uni.navigateTo({ url: '/pages/settings/index' })
}
</script>

<style lang="scss" scoped>
.page {
  min-height: 100vh;
  padding-bottom: 48rpx;
  background-color: $color-bg-page;
}

.header {
  padding: 40rpx 32rpx 24rpx;
  background: linear-gradient(170deg, #e6f3ea 0%, $color-bg-page 100%);
}

.title {
  display: block;
  font-size: 44rpx;
  font-weight: $font-weight-bold;
  color: $color-text-primary;
}

.subtitle {
  display: block;
  margin-top: 10rpx;
  font-size: $font-size-sm;
  color: $color-text-tertiary;
}

.card {
  margin: 16rpx 32rpx 0;
  padding: 28rpx;
  background-color: $color-bg-card;
  border-radius: $radius-lg;
  box-shadow: $shadow-card;
}

.field {
  margin-bottom: 28rpx;
}

.label {
  display: block;
  margin-bottom: 14rpx;
  font-size: $font-size-sm;
  color: $color-text-tertiary;
}

.segment {
  display: flex;
  padding: 6rpx;
  background-color: $color-bg-hover;
  border-radius: $radius-md;
}

.segmentItem {
  flex: 1;
  height: 68rpx;
  line-height: 68rpx;
  text-align: center;
  font-size: $font-size-md;
  color: $color-text-secondary;
  border-radius: $radius-sm;
  transition: all $transition-fast;
}

.segmentActive {
  font-weight: $font-weight-semibold;
  color: $color-primary;
  background-color: $color-bg-card;
  box-shadow: $shadow-card;
}

.inputRow {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 24rpx;
}

.inputRow .label {
  margin-bottom: 0;
  font-size: $font-size-md;
  color: $color-text-primary;
}

.inputWrap {
  display: flex;
  align-items: center;
  width: 300rpx;
  height: 76rpx;
  padding: 0 24rpx;
  box-sizing: border-box;
  background-color: $color-bg-hover;
  border-radius: $radius-md;
}

.input {
  flex: 1;
  height: 76rpx;
  font-size: $font-size-md;
  color: $color-text-primary;
  text-align: right;
}

.unit {
  margin-left: 12rpx;
  font-size: $font-size-sm;
  color: $color-text-tertiary;
}

.chipRow {
  display: flex;
  flex-wrap: wrap;
}

.chip {
  margin-right: 16rpx;
  margin-bottom: 12rpx;
  padding: 12rpx 28rpx;
  font-size: $font-size-sm;
  color: $color-text-secondary;
  background-color: $color-bg-hover;
  border-radius: $radius-round;
}

.chipActive {
  font-weight: $font-weight-semibold;
  color: $color-primary;
  background-color: $color-primary-bg;
}

.chipDanger {
  font-weight: $font-weight-semibold;
  color: $color-error;
  background-color: #fff1f0;
}

.sectionTitle {
  display: block;
  margin-bottom: 20rpx;
  font-size: $font-size-lg;
  font-weight: $font-weight-bold;
  color: $color-text-primary;
}

.hint {
  display: block;
  margin-top: 4rpx;
  margin-bottom: 14rpx;
  font-size: 20rpx;
  line-height: 1.6;
  color: $color-text-tertiary;
}

.inputFull {
  width: 100%;
  height: 76rpx;
  padding: 0 24rpx;
  box-sizing: border-box;
  font-size: $font-size-md;
  color: $color-text-primary;
  background-color: $color-bg-hover;
  border-radius: $radius-md;
}

.placeholder {
  color: $color-text-disabled;
}

.submitRow {
  --wot-button-primary-bg-color: #{$color-primary};
  --wot-button-large-height: 88rpx;
  --wot-button-large-fs: #{$font-size-lg};

  :deep(.wd-button) {
    width: 100%;
    font-weight: $font-weight-semibold;
  }
}

.errorText {
  display: block;
  margin-top: 20rpx;
  font-size: $font-size-sm;
  color: $color-error;
}

.resultHead {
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

.bmi {
  font-size: $font-size-sm;
  color: $color-text-tertiary;
}

.kcalRow {
  display: flex;
  align-items: baseline;
}

.kcalValue {
  font-size: 72rpx;
  font-weight: $font-weight-bold;
  line-height: 1;
  color: $color-primary;
}

.kcalUnit {
  margin-left: 10rpx;
  font-size: $font-size-sm;
  color: $color-text-tertiary;
}

.metaRow {
  display: flex;
  margin-top: 16rpx;
}

.metaItem {
  margin-right: 32rpx;
  font-size: $font-size-sm;
  color: $color-text-secondary;
}

.macroGrid {
  display: flex;
  flex-wrap: wrap;
  margin-top: 24rpx;
  padding-top: 20rpx;
  border-top: 1rpx solid $color-divider;
}

.macroItem {
  width: 25%;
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

.warnBox {
  padding: 24rpx;
  background-color: #fff5e6;
  border-radius: $radius-md;
}

.warnTitle {
  display: block;
  margin-bottom: 10rpx;
  font-size: $font-size-md;
  font-weight: $font-weight-semibold;
  color: #b25e09;
}

.warnText {
  display: block;
  font-size: $font-size-sm;
  line-height: 1.7;
  color: #b25e09;
}

.tip {
  display: block;
  margin-top: 24rpx;
  font-size: $font-size-xs;
  line-height: 1.6;
  color: $color-text-tertiary;
}

.resetLink {
  margin-top: 20rpx;
  text-align: center;
  font-size: $font-size-sm;
  color: $color-text-tertiary;
}
</style>
