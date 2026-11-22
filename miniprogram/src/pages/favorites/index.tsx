import React, { useState } from 'react'
import { View, Text } from '@tarojs/components'
import Taro, { useDidShow } from '@tarojs/taro'
import classnames from 'classnames'
import styles from './index.module.scss'
import AuthGate from '@/components/AuthGate'
import { FeedbackRecipe, getFavorites, sendFeedback } from '@/services/api'
import { dishEmoji, dishTint } from '@/utils/dish'
import { goBack } from '@/utils/nav'

const TABS = [
  { key: 'favorites', label: '收藏' },
  { key: 'cooked', label: '做过' },
  { key: 'disliked', label: '不喜欢' },
]

const EMPTY_TEXT: Record<string, string> = {
  favorites: '还没有收藏的菜。在菜谱详情页点「收藏」就能找到。',
  cooked: '还没有标记做过的菜。做完一道菜可以顺手标记。',
  disliked: '没有标记不喜欢的菜。标记后推荐会更懂你。',
}

const FavoritesPage: React.FC = () => {
  const [tab, setTab] = useState('favorites')
  const [data, setData] = useState<{ favorites: FeedbackRecipe[]; disliked: FeedbackRecipe[]; cooked: FeedbackRecipe[] }>({
    favorites: [],
    disliked: [],
    cooked: [],
  })
  const [loading, setLoading] = useState(false)

  useDidShow(() => {
    setLoading(true)
    getFavorites()
      .then(setData)
      .catch((e: any) => Taro.showToast({ title: e?.message || '加载失败', icon: 'none' }))
      .finally(() => setLoading(false))
  })

  const list = data[tab as 'favorites' | 'disliked' | 'cooked'] || []

  const onUnfavorite = async (item: FeedbackRecipe) => {
    try {
      await sendFeedback({ recipe_id: item.id, favorite: false })
      Taro.showToast({ title: '已取消收藏', icon: 'success' })
      setData((prev) => ({ ...prev, favorites: prev.favorites.filter((r) => r.id !== item.id) }))
    } catch (e: any) {
      Taro.showToast({ title: e?.message || '操作失败', icon: 'none' })
    }
  }

  const onRating = async (item: FeedbackRecipe, rating: number) => {
    try {
      await sendFeedback({ recipe_id: item.id, rating })
      setData((prev) => ({
        ...prev,
        favorites: prev.favorites.map((r) => (r.id === item.id ? { ...r, rating } : r)),
        cooked: prev.cooked.map((r) => (r.id === item.id ? { ...r, rating } : r)),
      }))
    } catch (e: any) {
      Taro.showToast({ title: e?.message || '评分失败', icon: 'none' })
    }
  }

  return (
    <View className={styles.page}>
      <View className={styles.header}>
        <View className='app-back' onClick={goBack}>‹ 返回</View>
        <Text className={styles.title}>收藏与反馈</Text>
        <Text className={styles.subtitle}>收藏、做过、不喜欢的菜都在这</Text>
      </View>

      <View className={styles.tabBar}>
        {TABS.map((t) => (
          <View
            key={t.key}
            className={classnames(styles.tabItem, tab === t.key && styles.tabActive)}
            onClick={() => setTab(t.key)}
          >
            <Text className={styles.tabText}>{t.label}</Text>
            <Text className={styles.tabCount}>
              {(data as any)[t.key]?.length ?? 0}
            </Text>
          </View>
        ))}
      </View>

      {loading && <Text className={styles.loading}>正在加载…</Text>}

      {!loading && list.length === 0 && (
        <View className={styles.stateBox}>
          <Text className={styles.stateEmoji}>🍽️</Text>
          <Text className={styles.stateText}>{EMPTY_TEXT[tab]}</Text>
        </View>
      )}

      {list.map((item) => (
        <View key={item.id} className={styles.card}>
          <View className={styles.cardTop}>
            <View className={styles.thumb} style={{ backgroundColor: dishTint(item.category) }}>
              <Text className={styles.thumbEmoji}>{dishEmoji(item.name, item.category)}</Text>
            </View>
            <View className={styles.cardMain}>
              <View
                className={styles.cardHead}
                onClick={() => Taro.navigateTo({ url: `/pages/recipe/index?id=${item.id}` })}
              >
                <Text className={styles.name}>{item.name}</Text>
                <Text className={styles.viewLink}>查看 ›</Text>
              </View>
              <Text className={styles.meta}>
                {item.category} · {item.minutes} 分钟 · {item.difficulty}
                {item.nutrition?.kcal != null
                  ? ` · ${Math.round(item.nutrition.kcal)} kcal`
                  : ''}
              </Text>
            </View>
          </View>

          <View className={styles.ratingRow}>
            {[1, 2, 3, 4, 5].map((n) => (
              <Text
                key={n}
                className={classnames(
                  styles.star,
                  (item.rating || 0) >= n && styles.starActive
                )}
                onClick={() => onRating(item, n)}
              >
                ★
              </Text>
            ))}
            {tab === 'favorites' && (
              <Text className={styles.unfavorite} onClick={() => onUnfavorite(item)}>
                取消收藏
              </Text>
            )}
          </View>
        </View>
      ))}
    </View>
  )
}

const AuthorizedFavoritesPage: React.FC = () => <AuthGate><FavoritesPage /></AuthGate>

export default AuthorizedFavoritesPage
