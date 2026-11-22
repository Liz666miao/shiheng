import React from 'react'
import { View, Text } from '@tarojs/components'
import styles from './index.module.scss'

// Vant Weapp 仅在微信小程序端通过 usingComponents 注册，H5 使用等价的自绘样式。
const IS_WEAPP = process.env.TARO_ENV === 'weapp'

export const VanEmpty: React.FC<{ description?: string }> = ({ description = '暂无数据' }) => {
  if (IS_WEAPP) return React.createElement('van-empty', { description, image: 'search' })
  return (
    <View className={styles.empty}>
      <Text className={styles.emptyText}>{description}</Text>
    </View>
  )
}

export const VanProgress: React.FC<{
  percentage: number
  color?: string
  showPivot?: boolean
}> = ({ percentage, color = '#5b8c6e', showPivot = false }) => {
  const safe = Math.max(0, Math.min(100, Math.round(percentage)))
  if (IS_WEAPP) {
    return React.createElement('van-progress', {
      percentage: safe,
      color,
      'show-pivot': showPivot,
      'stroke-width': 8,
      'pivot-text': `${safe}%`,
    })
  }
  return (
    <View className={styles.progress}>
      <View className={styles.progressBar} style={{ width: `${safe}%`, backgroundColor: color }} />
    </View>
  )
}
