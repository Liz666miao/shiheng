<template>
  <AuthGate>
    <view class="page">
      <view class="header">
        <view class="app-back" @click="goBack">‹ 返回</view>
        <text class="title">收藏与反馈</text>
        <text class="subtitle">收藏、做过、不喜欢的菜都在这</text>
      </view>

      <view class="tabBar">
        <view
          v-for="t in TABS"
          :key="t.key"
          :class="['tabItem', { tabActive: tab === t.key }]"
          @click="tab = t.key"
        >
          <text class="tabText">{{ t.label }}</text>
          <text class="tabCount">{{ data[t.key]?.length ?? 0 }}</text>
        </view>
      </view>

      <text v-if="loading" class="loading">正在加载…</text>

      <view v-if="!loading && list.length === 0" class="stateBox">
        <text class="stateEmoji">🍽️</text>
        <text class="stateText">{{ EMPTY_TEXT[tab] }}</text>
      </view>

      <view v-for="item in list" :key="item.id" class="card">
        <view class="cardTop">
          <view class="thumb" :style="{ backgroundColor: dishTint(item.category) }">
            <text class="thumbEmoji">{{ dishEmoji(item.name, item.category) }}</text>
          </view>
          <view class="cardMain">
            <view class="cardHead" @click="openRecipe(item.id)">
              <text class="name">{{ item.name }}</text>
              <text class="viewLink">查看 ›</text>
            </view>
            <text class="meta">
              {{ item.category }} · {{ item.minutes }} 分钟 · {{ item.difficulty }}{{
                item.nutrition?.kcal != null ? ` · ${Math.round(item.nutrition.kcal)} kcal` : ''
              }}
            </text>
          </view>
        </view>

        <view class="ratingRow">
          <text
            v-for="n in [1, 2, 3, 4, 5]"
            :key="n"
            :class="['star', { starActive: (item.rating || 0) >= n }]"
            @click="onRating(item, n)"
          >
            ★
          </text>
          <text v-if="tab === 'favorites'" class="unfavorite" @click="onUnfavorite(item)">
            取消收藏
          </text>
        </view>
      </view>
    </view>
  </AuthGate>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import AuthGate from '@/components/AuthGate.vue'
import { type FeedbackRecipe, getFavorites, sendFeedback } from '@/services/api'
import { dishEmoji, dishTint } from '@/utils/dish'
import { goBack } from '@/utils/nav'

type TabKey = 'favorites' | 'cooked' | 'disliked'

const TABS: Array<{ key: TabKey; label: string }> = [
  { key: 'favorites', label: '收藏' },
  { key: 'cooked', label: '做过' },
  { key: 'disliked', label: '不喜欢' },
]

const EMPTY_TEXT: Record<string, string> = {
  favorites: '还没有收藏的菜。在菜谱详情页点「收藏」就能找到。',
  cooked: '还没有标记做过的菜。做完一道菜可以顺手标记。',
  disliked: '没有标记不喜欢的菜。标记后推荐会更懂你。',
}

const tab = ref<TabKey>('favorites')
const data = ref<Record<TabKey, FeedbackRecipe[]>>({
  favorites: [],
  disliked: [],
  cooked: [],
})
const loading = ref(false)

onShow(() => {
  loading.value = true
  getFavorites()
    .then((res) => {
      data.value = res
    })
    .catch((err: unknown) => {
      uni.showToast({ title: (err as { message?: string })?.message || '加载失败', icon: 'none' })
    })
    .finally(() => {
      loading.value = false
    })
})

const list = computed(() => data.value[tab.value] || [])

function openRecipe(id: number) {
  uni.navigateTo({ url: `/pages/recipe/index?id=${id}` })
}

async function onUnfavorite(item: FeedbackRecipe) {
  try {
    await sendFeedback({ recipe_id: item.id, favorite: false })
    uni.showToast({ title: '已取消收藏', icon: 'success' })
    data.value = {
      ...data.value,
      favorites: data.value.favorites.filter((r) => r.id !== item.id),
    }
  } catch (err: unknown) {
    uni.showToast({ title: (err as { message?: string })?.message || '操作失败', icon: 'none' })
  }
}

async function onRating(item: FeedbackRecipe, rating: number) {
  try {
    await sendFeedback({ recipe_id: item.id, rating })
    data.value = {
      ...data.value,
      favorites: data.value.favorites.map((r) => (r.id === item.id ? { ...r, rating } : r)),
      cooked: data.value.cooked.map((r) => (r.id === item.id ? { ...r, rating } : r)),
    }
  } catch (err: unknown) {
    uni.showToast({ title: (err as { message?: string })?.message || '评分失败', icon: 'none' })
  }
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
  font-size: 40rpx;
  font-weight: $font-weight-bold;
  color: $color-text-primary;
}

.subtitle {
  display: block;
  margin-top: 6rpx;
  font-size: 22rpx;
  color: $color-text-tertiary;
}

.tabBar {
  display: flex;
  margin: 0 32rpx;
  background-color: $color-bg-card;
  border-radius: 18rpx;
  overflow: hidden;
  box-shadow: 0 4rpx 18rpx rgba(31, 36, 31, 0.05);
}

.tabItem {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 26rpx 0;
  border-bottom: 4rpx solid transparent;
}

.tabActive {
  border-bottom-color: $color-primary;
}

.tabText {
  font-size: $font-size-md;
  color: $color-text-secondary;
}

.tabActive .tabText {
  color: $color-primary;
  font-weight: $font-weight-semibold;
}

.tabCount {
  margin-left: 8rpx;
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.loading {
  display: block;
  padding: 48rpx;
  text-align: center;
  font-size: $font-size-sm;
  color: $color-text-tertiary;
}

.card {
  margin: 24rpx 32rpx 0;
  padding: 24rpx;
  background-color: $color-bg-card;
  border-radius: 24rpx;
  box-shadow: 0 4rpx 18rpx rgba(31, 36, 31, 0.05);
}

.cardTop {
  display: flex;
  align-items: center;
}

.thumb {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 96rpx;
  height: 96rpx;
  margin-right: 18rpx;
  border-radius: 18rpx;
}

.thumbEmoji {
  font-size: 46rpx;
  line-height: 1;
}

.cardMain {
  flex: 1;
  min-width: 0;
}

.cardHead {
  display: flex;
  align-items: baseline;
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

.viewLink {
  flex-shrink: 0;
  margin-left: 12rpx;
  font-size: $font-size-xs;
  color: $color-primary;
}

.meta {
  display: block;
  margin-top: 8rpx;
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.ratingRow {
  display: flex;
  align-items: center;
  margin-top: 16rpx;
  padding-top: 14rpx;
  border-top: 1rpx solid $color-divider;
}

.star {
  margin-right: 10rpx;
  font-size: 32rpx;
  color: $color-border;
}

.starActive {
  color: #f5a623;
}

.unfavorite {
  margin-left: auto;
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.stateBox {
  margin: 24rpx 32rpx 0;
  padding: 64rpx 40rpx;
  display: flex;
  flex-direction: column;
  align-items: center;
  background-color: $color-bg-card;
  border-radius: $radius-lg;
}

.stateEmoji {
  font-size: 64rpx;
  margin-bottom: 18rpx;
}

.stateText {
  font-size: $font-size-sm;
  line-height: 1.7;
  color: $color-text-tertiary;
  text-align: center;
}
</style>
