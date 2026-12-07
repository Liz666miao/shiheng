import React, { useCallback, useRef, useState } from 'react'
import { View, Text, Picker, Input } from '@tarojs/components'
import Taro, { useDidShow } from '@tarojs/taro'
import classnames from 'classnames'
import styles from './index.module.scss'
import AuthGate from '@/components/AuthGate'
import TrendChart, { TrendMetric } from '@/components/TrendChart'
import { VanEmpty, VanProgress } from '@/components/Van'
import {
  DaySummary,
  DiaryStats,
  errorMessage,
  DiaryEntry,
  addDiary,
  deleteDiary,
  getDiaryDay,
  getDiaryTrend,
} from '@/services/api'

const MEALS = [
  { key: 'breakfast', label: '早餐', icon: '🌅' },
  { key: 'lunch', label: '午餐', icon: '🍚' },
  { key: 'dinner', label: '晚餐', icon: '🌙' },
  { key: 'snack', label: '加餐', icon: '🍎' },
]

const RANGES: Array<{ key: '7' | '30' | 'month'; label: string }> = [
  { key: '7', label: '近 7 天' },
  { key: '30', label: '近 30 天' },
  { key: 'month', label: '本月' },
]

const METRICS: Array<{ key: TrendMetric; label: string }> = [
  { key: 'kcal', label: '热量' },
  { key: 'protein', label: '蛋白质' },
  { key: 'fat', label: '脂肪' },
  { key: 'carbs', label: '碳水' },
]

import { useHideKcal } from '@/utils/preferences'

function today(): string {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${now.getFullYear()}-${month}-${day}`
}

function fmt(value: number | null | undefined, unit = ''): string {
  if (value == null) return '—'
  return `${Math.round(value * 10) / 10}${unit}`
}

const DiaryPage: React.FC = () => {
  const [date, setDate] = useState(today())
  const [summary, setSummary] = useState<DaySummary | null>(null)
  const [stats, setStats] = useState<DiaryStats | null>(null)
  const [statsRange, setStatsRange] = useState<'7' | '30' | 'month'>('7')
  const [trendMetric, setTrendMetric] = useState<TrendMetric>('kcal')
  const [hideKcal, setHideKcal] = useHideKcal()
  const loadId = useRef(0)
  const saving = useRef(false)
  const [savingEntry, setSavingEntry] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const [adding, setAdding] = useState(false)
  const [mealType, setMealType] = useState('lunch')
  const [foodName, setFoodName] = useState('')
  const [grams, setGrams] = useState('100')

  const load = useCallback(
    async (targetDate: string, range: '7' | '30' | 'month' = statsRange) => {
      const id = ++loadId.current
      setLoading(true)
      setError('')
      try {
        const [day, stat] = await Promise.all([
          getDiaryDay(targetDate),
          getDiaryTrend(range),
        ])
        if (id !== loadId.current) return
        setSummary(day)
        setStats(stat)
      } catch (error: unknown) {
        if (id === loadId.current) setError(errorMessage(error, '加载失败'))
      } finally {
        if (id === loadId.current) setLoading(false)
      }
    },
    [statsRange]
  )

  const onRangeChange = (range: '7' | '30' | 'month') => {
    setStatsRange(range)
    setStats(null)
    load(date, range)
  }

  const toggleHideKcal = () => setHideKcal(!hideKcal)

  useDidShow(() => {
    load(date)
  })

  const onDateChange = (value: string) => {
    setDate(value)
    setSummary(null)
    load(value)
  }

  const onDelete = async (entry: DiaryEntry) => {
    const res = await Taro.showModal({
      title: '删除记录',
      content: `确定删除「${entry.food_name}」吗？`,
    })
    if (!res.confirm) return
    try {
      await deleteDiary(entry.id)
      Taro.showToast({ title: '已删除', icon: 'success' })
      load(date)
    } catch (error: unknown) {
      Taro.showToast({ title: errorMessage(error, '删除失败'), icon: 'none' })
    }
  }

  const onAdd = async () => {
    if (saving.current) return
    const name = foodName.trim()
    const gram = Number(grams)
    if (!name) {
      Taro.showToast({ title: '请填写食物名称', icon: 'none' })
      return
    }
    if (!gram || gram <= 0 || gram > 3000) {
      Taro.showToast({ title: '请输入 1-3000 的克数', icon: 'none' })
      return
    }
    saving.current = true
    setSavingEntry(true)
    try {
      await addDiary({
        date,
        meal_type: mealType,
        food_name: name,
        grams: gram,
        idem_key: `manual:${date}:${mealType}:${name}:${gram}:${Date.now()}`,
      })
      Taro.showToast({ title: '已添加', icon: 'success' })
      setAdding(false)
      setFoodName('')
      load(date)
    } catch (error: unknown) {
      Taro.showToast({ title: errorMessage(error, '添加失败'), icon: 'none' })
    } finally { saving.current = false; setSavingEntry(false) }
  }

  const startAdd = (mealKey?: string) => {
    if (mealKey) setMealType(mealKey)
    setAdding(true)
    setTimeout(() => {
      Taro.pageScrollTo({ scrollTop: 999999, duration: 200 }).catch(() => {})
    }, 80)
  }

  const totals = summary?.totals
  const emptyDiary = summary?.entries.length === 0
  const totalKcal = emptyDiary ? 0 : totals?.kcal
  const targets = summary?.targets
  const compare = summary?.compare || {}
  const kcalRatio = compare.kcal_ratio ?? 0
  const restricted = Boolean(summary?.restricted)
  const shown = (value: number | null | undefined) =>
    summary ? fmt(emptyDiary ? 0 : value, '') : '—'

  return (
    <View className={styles.page}>
      <View className={styles.header}>
        <View>
          <Text className={styles.title}>我的餐盘</Text>
          <Text className={styles.subtitle}>记录吃了什么，自动汇总当日营养</Text>
        </View>
        <View className={styles.headerRight}>
          <Text className={styles.hideToggle} onClick={toggleHideKcal}>
            {hideKcal ? '显示热量' : '隐藏热量'}
          </Text>
          <Picker
            mode="date"
            value={date}
            end={today()}
            onChange={(e) => onDateChange(e.detail.value)}
          >
            <View className={styles.datePick}>
              {date === today() ? '今天' : date.slice(5)}
            </View>
          </Picker>
        </View>
      </View>

      {loading && !summary && (
        <View className={styles.stateBox}>
          <Text className={styles.stateText}>正在加载…</Text>
        </View>
      )}

      {error && (
        <View className={styles.stateBox}>
          <Text className={styles.stateText}>{error}</Text>
          <View className={styles.stateBtn} onClick={() => load(date)}>
            重试
          </View>
        </View>
      )}

      {summary && (
        <View className={styles.card}>
          <View className={styles.kcalRow}>
            <Text className={styles.kcalValue}>{hideKcal ? '•••' : shown(totals?.kcal)}</Text>
            <Text className={styles.kcalUnit}>
              {hideKcal
                ? '已隐藏热量'
                : `kcal ${targets?.kcal ? ` / ${Math.round(targets.kcal)}` : ''}`}
            </Text>
            {!hideKcal && targets?.kcal != null && totalKcal != null && (
              <Text className={styles.remain}>
                {targets.kcal - totalKcal >= 0
                  ? `还可 ${Math.round(targets.kcal - totalKcal)}`
                  : `超出 ${Math.round(totalKcal - targets.kcal)}`}
              </Text>
            )}
          </View>

          {!restricted && targets?.kcal && !hideKcal ? (
            <VanProgress percentage={kcalRatio * 100} showPivot />
          ) : null}

          <View className={styles.macroRow}>
            <Text className={styles.macro}>蛋白 {shown(totals?.protein)}g</Text>
            <Text className={styles.macro}>脂肪 {shown(totals?.fat)}g</Text>
            <Text className={styles.macro}>碳水 {shown(totals?.carbs)}g</Text>
            <Text className={styles.macro}>钠 {shown(totals?.sodium)}mg</Text>
          </View>

          {targets && !hideKcal && (
            <View className={styles.macroRow}>
              {[
                { label: '蛋白', value: totals?.protein, target: targets.protein_g },
                { label: '脂肪', value: totals?.fat, target: targets.fat_g },
                { label: '碳水', value: totals?.carbs, target: targets.carbs_g },
              ].map((row) => {
                const percent = row.target
                  ? Math.round(((row.value || 0) / row.target) * 100)
                  : null
                return (
                  <Text key={row.label} className={styles.macro}>
                    {row.label}达成 {percent == null ? '—' : `${percent}%`}
                  </Text>
                )
              })}
            </View>
          )}

          {restricted ? (
            <Text className={styles.warnText}>
              当前档案不适用个性化热量目标，这里只做摄入汇总。
            </Text>
          ) : (
            !hideKcal && compare.balance && <Text className={styles.balance}>{compare.balance}</Text>
          )}
        </View>
      )}

      {summary && summary.entries.length === 0 && (
        <View className={styles.card}>
          <VanEmpty description="今天还没有记录，点下方加号或去挑一道菜" />
        </View>
      )}

      {summary &&
        MEALS.map((meal) => {
          const entries = summary.by_meal?.[meal.key] || []
          return (
            <View key={meal.key} className={styles.card}>
              <View className={styles.mealHead}>
                <View className={styles.mealHeadLeft}>
                  <Text className={styles.mealIcon}>{meal.icon}</Text>
                  <Text className={styles.mealTitle}>{meal.label}</Text>
                </View>
                <View className={styles.mealHeadRight}>
                  <Text className={styles.mealKcal}>
                    {entries.length === 0
                      ? '未记录'
                      : hideKcal
                        ? '已记录'
                        : `${fmt(
                            entries.reduce(
                              (sum, item) => sum + (item.nutrition?.kcal || 0),
                              0
                            )
                          )} kcal`}
                  </Text>
                  <View className={styles.mealAdd} onClick={() => startAdd(meal.key)}>
                    +
                  </View>
                </View>
              </View>

              {entries.map((entry) => (
                <View key={entry.id} className={styles.entryRow}>
                  <View className={styles.entryMain}>
                    <Text className={styles.entryName}>{entry.food_name}</Text>
                    <Text className={styles.entryMeta}>
                      {entry.grams ? `${entry.grams} g` : ''}
                      {hideKcal ? '' : `${entry.grams ? ' · ' : ''}${fmt(entry.nutrition?.kcal)} kcal`}
                    </Text>
                  </View>
                  <Text className={styles.entryDelete} onClick={() => onDelete(entry)}>
                    删除
                  </Text>
                </View>
              ))}
            </View>
          )
        })}

      {adding ? (
        <View className={styles.card}>
          <Text className={styles.mealTitle}>
            手动添加到{MEALS.find((m) => m.key === mealType)?.label || '餐盘'}
          </Text>
          <View className={styles.chipRow}>
            {MEALS.map((meal) => (
              <Text
                key={meal.key}
                className={classnames(styles.chip, mealType === meal.key && styles.chipActive)}
                onClick={() => setMealType(meal.key)}
              >
                {meal.label}
              </Text>
            ))}
          </View>
          <View className={styles.formRow}>
            <Input
              className={styles.input}
              value={foodName}
              placeholder="食物名称，如：苹果"
              placeholderClass={styles.placeholder}
              onInput={(e) => setFoodName(e.detail.value)}
            />
            <Input
              className={styles.inputSmall}
              type="number"
              value={grams}
              placeholder="克数"
              placeholderClass={styles.placeholder}
              onInput={(e) => setGrams(e.detail.value)}
            />
          </View>
          <View className={styles.formActions}>
            <View className={styles.ghostBtn} onClick={() => setAdding(false)}>
              取消
            </View>
            <View className={styles.primaryBtn} onClick={onAdd}>
              {savingEntry ? '保存中…' : '保存'}
            </View>
          </View>
        </View>
      ) : (
        <View className={styles.addRow}>
          <View className={styles.addBtn} onClick={() => startAdd()}>
            + 手动添加
          </View>
          <View
            className={styles.addBtnGhost}
            onClick={() => Taro.switchTab({ url: '/pages/index/index' })}
          >
            去挑菜
          </View>
        </View>
      )}

      {stats && stats.series?.length > 0 && (
        <View className={styles.card}>
          <View className={styles.mealHead}>
            <Text className={styles.mealTitle}>摄入趋势</Text>
            <Text className={styles.mealKcal}>
              {hideKcal
                ? '已隐藏'
                : `平均 ${stats.avg_kcal == null ? '—' : Math.round(stats.avg_kcal)} kcal`}
            </Text>
          </View>

          <View className={styles.rangeRow}>
            {RANGES.map((range) => (
              <Text
                key={range.key}
                className={classnames(
                  styles.rangeChip,
                  statsRange === range.key && styles.rangeChipActive
                )}
                onClick={() => onRangeChange(range.key)}
              >
                {range.label}
              </Text>
            ))}
          </View>

          <View className={styles.rangeRow}>
            {METRICS.map((item) => (
              <Text
                key={item.key}
                className={classnames(
                  styles.rangeChip,
                  trendMetric === item.key && styles.rangeChipActive
                )}
                onClick={() => setTrendMetric(item.key)}
              >
                {item.label}
                {hideKcal && item.key === 'kcal' ? '（已隐藏）' : ''}
              </Text>
            ))}
          </View>

          {hideKcal && trendMetric === 'kcal' ? (
            <Text className={styles.warnText}>
              已隐藏热量数字：{compare.balance || '本日摄入已记录，可切换蛋白质、脂肪或碳水查看趋势。'}
            </Text>
          ) : (
            <TrendChart series={stats.series} metric={trendMetric} />
          )}
        </View>
      )}
    </View>
  )
}

const AuthorizedDiaryPage: React.FC = () => <AuthGate><DiaryPage /></AuthGate>

export default AuthorizedDiaryPage
