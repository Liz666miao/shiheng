<template>
  <AuthGate>
    <view class="page">
      <view class="hero">
        <view class="heroTop">
          <view class="avatar">衡</view>
          <view class="heroMain">
            <text class="name">我的食衡</text>
            <text class="sub">{{ subText }}</text>
          </view>
          <text class="edit" @click="go('/pages/profile/index')">编辑</text>
        </view>

        <view class="targetCard">
          <view v-if="hideKcal">
            <text class="cardTitle">已隐藏热量</text>
            <text class="macro">首页、餐盘与菜谱详情同步生效</text>
          </view>
          <view v-else-if="targets?.restricted || targets?.browse_only">
            <text class="cardTitle">暂不提供个性化热量目标</text>
            <text class="warn">{{ targets.reason }}</text>
            <text v-if="targets.bmi != null" class="bmi">BMI {{ targets.bmi }}</text>
          </view>
          <view v-else>
            <view class="targetRow">
              <text class="targetKcal">{{ targets?.kcal == null ? '—' : Math.round(targets.kcal) }}</text>
              <text class="targetUnit">kcal / 天</text>
              <text v-if="targets?.bmi != null" class="bmiPill">BMI {{ targets.bmi }}</text>
            </view>
            <text class="macro">
              蛋白 {{ targets?.protein_g ?? '—' }}g · 脂肪 {{ targets?.fat_g ?? '—' }}g · 碳水 {{ targets?.carbs_g ?? '—' }}g
            </text>
          </view>
        </view>
      </view>

      <view v-if="error" class="error" @click="load">{{ error }} · 点击重试</view>

      <view class="statRow">
        <view class="statItem">
          <text class="statValue">{{ stats?.logged_days ?? '—' }}</text>
          <text class="statLabel">近 7 天记录</text>
        </view>
        <view class="statDivider" />
        <view class="statItem">
          <text class="statValue">
            {{ hideKcal ? '已隐藏' : stats?.avg_kcal == null ? '—' : Math.round(stats.avg_kcal) }}
          </text>
          <text class="statLabel">{{ hideKcal ? '热量显示' : '日均 kcal' }}</text>
        </view>
        <view class="statDivider" />
        <view class="statItem">
          <text class="statValue">{{ profile?.allergy_codes?.length ?? '—' }}</text>
          <text class="statLabel">已设过敏原</text>
        </view>
      </view>

      <view class="menu">
        <view class="menuItem" @click="toggleHideKcal">
          <view class="menuMain">
            <text class="menuLabel">{{ hideKcal ? '显示热量' : '隐藏热量' }}</text>
            <text class="menuDesc">只影响显示，不改变饮食记录与营养计算</text>
          </view>
          <text class="menuArrow">{{ hideKcal ? '已隐藏' : '已显示' }}</text>
        </view>
        <view v-for="item in menus" :key="item.url" class="menuItem" @click="go(item.url)">
          <view class="menuIcon" :style="{ backgroundColor: item.tint }">{{ item.icon }}</view>
          <view class="menuMain">
            <text class="menuLabel">{{ item.label }}</text>
            <text class="menuDesc">{{ item.desc }}</text>
          </view>
          <text class="menuArrow">›</text>
        </view>
      </view>

      <text class="footer">
        食衡提供 AI 辅助选菜与营养估算，不构成医疗建议。数据处理方式请查看「隐私与数据」。
      </text>
    </view>
  </AuthGate>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import AuthGate from '@/components/AuthGate.vue'
import {
  type DiaryStats,
  type ProfileData,
  errorMessage,
  getDiaryStats,
  getProfile,
} from '@/services/api'
import { useHideKcal } from '@/utils/preferences'

const GOAL_TEXT: Record<string, string> = {
  lose: '减脂',
  maintain: '维持',
  gain: '增肌',
  control_sugar: '控糖偏好',
}

const DIET_TEXT: Record<string, string> = {
  normal: '普通饮食',
  vegetarian: '素食',
  vegan: '纯素',
}

const profile = ref<ProfileData | null>(null)
const stats = ref<DiaryStats | null>(null)
const [hideKcal, updateHideKcal] = useHideKcal()
const loading = ref(true)
const error = ref('')

function load() {
  loading.value = true
  error.value = ''
  Promise.all([getProfile(), getDiaryStats(7)])
    .then(([p, s]) => {
      profile.value = p
      stats.value = s
      error.value = ''
    })
    .catch((err: unknown) => {
      error.value = errorMessage(err, '加载失败')
    })
    .finally(() => {
      loading.value = false
    })
}

onShow(load)

function go(url: string) {
  uni.navigateTo({ url })
}

const targets = computed(() => profile.value?.targets)

const subText = computed(() => {
  if (profile.value) {
    return `${DIET_TEXT[profile.value.diet_type] || '普通饮食'} · ${GOAL_TEXT[profile.value.goal] || '维持'}`
  }
  return loading.value ? '正在读取档案…' : '档案暂未加载'
})

const menus = [
  {
    icon: '🎯',
    tint: '#e8f4ec',
    label: '目标与档案',
    desc: '身高体重、过敏原、忌口',
    url: '/pages/profile/index',
  },
  {
    icon: '⭐',
    tint: '#fbf4dc',
    label: '收藏与反馈',
    desc: '收藏的菜、不喜欢、做过的',
    url: '/pages/favorites/index',
  },
  {
    icon: '🥕',
    tint: '#fdf1e5',
    label: '食材找菜',
    desc: '用现有食材匹配能做的菜',
    url: '/pages/pantry/index',
  },
  {
    icon: '📝',
    tint: '#e9f1fa',
    label: '文本食谱分析',
    desc: '粘贴做法，算一份的营养',
    url: '/pages/analyze/index',
  },
  {
    icon: '🍱',
    tint: '#e8f4ec',
    label: '一日计划与采购',
    desc: '三餐搭配、营养合计、采购清单',
    url: '/pages/plan/index',
  },
  {
    icon: '🔒',
    tint: '#f0f0ea',
    label: '隐私与数据',
    desc: '导出、注销、数据说明',
    url: '/pages/settings/index',
  },
]

function toggleHideKcal() {
  updateHideKcal(!hideKcal.value)
}
</script>

<style lang="scss" scoped>
.page {
  min-height: 100vh;
  padding-bottom: 48rpx;
  background-color: $color-bg-page;
}

.hero {
  padding: 40rpx 32rpx 28rpx;
  background: linear-gradient(170deg, #e6f3ea 0%, $color-bg-page 100%);
}

.heroTop {
  display: flex;
  align-items: center;
}

.avatar {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 96rpx;
  height: 96rpx;
  font-size: 40rpx;
  font-weight: $font-weight-bold;
  color: $color-text-white;
  background: linear-gradient(135deg, $color-primary-light 0%, $color-primary-dark 100%);
  border-radius: 50%;
}

.heroMain {
  flex: 1;
  min-width: 0;
  margin-left: 20rpx;
}

.name {
  display: block;
  font-size: $font-size-xl;
  font-weight: $font-weight-bold;
  color: $color-text-primary;
}

.sub {
  display: block;
  margin-top: 6rpx;
  font-size: 22rpx;
  color: $color-text-tertiary;
}

.edit {
  flex-shrink: 0;
  padding: 8rpx 24rpx;
  font-size: 22rpx;
  color: $color-primary-dark;
  background-color: rgba(255, 255, 255, 0.7);
  border: 1rpx solid rgba(24, 122, 75, 0.22);
  border-radius: $radius-round;
}

.targetCard {
  margin-top: 26rpx;
  padding: 26rpx 28rpx;
  color: $color-text-white;
  background: linear-gradient(135deg, #187a4b 0%, #2aa365 100%);
  border-radius: 24rpx;
  box-shadow: 0 10rpx 26rpx rgba(24, 122, 75, 0.24);
}

.cardTitle {
  display: block;
  font-size: $font-size-md;
  font-weight: $font-weight-semibold;
  color: $color-text-white;
}

.warn {
  display: block;
  margin-top: 10rpx;
  font-size: 22rpx;
  line-height: 1.6;
  color: rgba(255, 255, 255, 0.82);
}

.targetRow {
  display: flex;
  align-items: baseline;
}

.targetKcal {
  font-size: 60rpx;
  font-weight: $font-weight-bold;
  line-height: 1;
  color: $color-text-white;
}

.targetUnit {
  margin-left: 10rpx;
  font-size: 22rpx;
  color: rgba(255, 255, 255, 0.78);
}

.bmiPill {
  margin-left: auto;
  padding: 4rpx 16rpx;
  font-size: 20rpx;
  color: $color-text-white;
  background-color: rgba(255, 255, 255, 0.18);
  border-radius: $radius-round;
}

.bmi {
  display: block;
  margin-top: 10rpx;
  font-size: 20rpx;
  color: rgba(255, 255, 255, 0.75);
}

.macro {
  display: block;
  margin-top: 14rpx;
  font-size: 22rpx;
  color: rgba(255, 255, 255, 0.82);
}

.error {
  display: block;
  padding: 16rpx 32rpx 0;
  font-size: 22rpx;
  color: $color-error;
}

.statRow {
  display: flex;
  align-items: center;
  margin: 0 32rpx;
  padding: 26rpx 0;
  background-color: $color-bg-card;
  border-radius: 24rpx;
  box-shadow: 0 4rpx 18rpx rgba(31, 36, 31, 0.05);
}

.statItem {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.statValue {
  font-size: $font-size-xl;
  font-weight: $font-weight-bold;
  color: $color-text-primary;
}

.statLabel {
  margin-top: 6rpx;
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.statDivider {
  width: 1rpx;
  height: 48rpx;
  background-color: $color-divider;
}

.menu {
  margin: 24rpx 32rpx 0;
  padding: 6rpx 0;
  background-color: $color-bg-card;
  border-radius: 24rpx;
  box-shadow: 0 4rpx 18rpx rgba(31, 36, 31, 0.05);
  overflow: hidden;
}

.menuItem {
  display: flex;
  align-items: center;
  padding: 22rpx 26rpx;
  border-bottom: 1rpx solid $color-divider;

  &:last-child {
    border-bottom: none;
  }

  &:active {
    background-color: $color-bg-soft;
  }
}

.menuIcon {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 64rpx;
  height: 64rpx;
  margin-right: 18rpx;
  font-size: 30rpx;
  border-radius: 18rpx;
}

.menuMain {
  flex: 1;
  min-width: 0;
}

.menuLabel {
  display: block;
  font-size: $font-size-md;
  font-weight: $font-weight-medium;
  color: $color-text-primary;
}

.menuDesc {
  display: block;
  margin-top: 4rpx;
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.menuArrow {
  margin-left: 12rpx;
  font-size: 34rpx;
  color: $color-text-disabled;
}

.footer {
  display: block;
  padding: 32rpx 48rpx 0;
  font-size: 20rpx;
  line-height: 1.6;
  color: $color-text-tertiary;
  text-align: center;
}
</style>
