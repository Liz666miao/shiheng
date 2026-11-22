import React, { useState } from 'react'
import { View, Text } from '@tarojs/components'
import Taro, { useDidShow } from '@tarojs/taro'
import styles from './index.module.scss'
import AuthGate from '@/components/AuthGate'
import { ProfileData, DiaryStats, errorMessage, getDiaryStats, getProfile } from '@/services/api'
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

const MinePage: React.FC = () => {
  const [profile, setProfile] = useState<ProfileData | null>(null)
  const [stats, setStats] = useState<DiaryStats | null>(null)
  const [hideKcal, setHideKcal] = useHideKcal()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = () => {
    setLoading(true)
    setError('')
    Promise.all([getProfile(), getDiaryStats(7)])
      .then(([p, s]) => {
        setProfile(p)
        setStats(s)
        setError('')
      })
      .catch((error: unknown) => setError(errorMessage(error, '加载失败')))
      .finally(() => setLoading(false))
  }
  useDidShow(load)

  const go = (url: string) => {
    Taro.navigateTo({ url })
  }

  const targets = profile?.targets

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

  return (
    <View className={styles.page}>
      <View className={styles.hero}>
        <View className={styles.heroTop}>
          <View className={styles.avatar}>衡</View>
          <View className={styles.heroMain}>
            <Text className={styles.name}>我的食衡</Text>
            <Text className={styles.sub}>
              {profile
                ? `${DIET_TEXT[profile.diet_type] || '普通饮食'} · ${GOAL_TEXT[profile.goal] || '维持'}`
                : loading ? '正在读取档案…' : '档案暂未加载'}
            </Text>
          </View>
          <Text className={styles.edit} onClick={() => go('/pages/profile/index')}>
            编辑
          </Text>
        </View>

        <View className={styles.targetCard}>
          {hideKcal ? (
            <View><Text className={styles.cardTitle}>已隐藏热量</Text><Text className={styles.macro}>首页、餐盘与菜谱详情同步生效</Text></View>
          ) : targets?.restricted || targets?.browse_only ? (
            <View>
              <Text className={styles.cardTitle}>暂不提供个性化热量目标</Text>
              <Text className={styles.warn}>{targets.reason}</Text>
              {targets.bmi != null && <Text className={styles.bmi}>BMI {targets.bmi}</Text>}
            </View>
          ) : (
            <View>
              <View className={styles.targetRow}>
                <Text className={styles.targetKcal}>
                  {targets?.kcal == null ? '—' : Math.round(targets.kcal)}
                </Text>
                <Text className={styles.targetUnit}>kcal / 天</Text>
                {targets?.bmi != null && (
                  <Text className={styles.bmiPill}>BMI {targets.bmi}</Text>
                )}
              </View>
              <Text className={styles.macro}>
                蛋白 {targets?.protein_g ?? '—'}g · 脂肪 {targets?.fat_g ?? '—'}g · 碳水{' '}
                {targets?.carbs_g ?? '—'}g
              </Text>
            </View>
          )}
        </View>
      </View>

      {error && <View className={styles.error} onClick={load}>{error} · 点击重试</View>}

      <View className={styles.statRow}>
        <View className={styles.statItem}>
          <Text className={styles.statValue}>{stats?.logged_days ?? '—'}</Text>
          <Text className={styles.statLabel}>近 7 天记录</Text>
        </View>
        <View className={styles.statDivider} />
        <View className={styles.statItem}>
          <Text className={styles.statValue}>
            {hideKcal ? '已隐藏' : stats?.avg_kcal == null ? '—' : Math.round(stats.avg_kcal)}
          </Text>
          <Text className={styles.statLabel}>{hideKcal ? '热量显示' : '日均 kcal'}</Text>
        </View>
        <View className={styles.statDivider} />
        <View className={styles.statItem}>
          <Text className={styles.statValue}>{profile?.allergy_codes?.length ?? '—'}</Text>
          <Text className={styles.statLabel}>已设过敏原</Text>
        </View>
      </View>

      <View className={styles.menu}>
        <View className={styles.menuItem} onClick={() => setHideKcal(!hideKcal)}>
          <View className={styles.menuMain}>
            <Text className={styles.menuLabel}>{hideKcal ? '显示热量' : '隐藏热量'}</Text>
            <Text className={styles.menuDesc}>只影响显示，不改变饮食记录与营养计算</Text>
          </View>
          <Text className={styles.menuArrow}>{hideKcal ? '已隐藏' : '已显示'}</Text>
        </View>
        {menus.map((item) => (
          <View key={item.url} className={styles.menuItem} onClick={() => go(item.url)}>
            <View className={styles.menuIcon} style={{ backgroundColor: item.tint }}>
              {item.icon}
            </View>
            <View className={styles.menuMain}>
              <Text className={styles.menuLabel}>{item.label}</Text>
              <Text className={styles.menuDesc}>{item.desc}</Text>
            </View>
            <Text className={styles.menuArrow}>›</Text>
          </View>
        ))}
      </View>

      <Text className={styles.footer}>
        食衡提供 AI 辅助选菜与营养估算，不构成医疗建议。数据处理方式请查看「隐私与数据」。
      </Text>
    </View>
  )
}

const AuthorizedMinePage: React.FC = () => <AuthGate><MinePage /></AuthGate>

export default AuthorizedMinePage
