import React, { useMemo, useRef, useState } from 'react'
import { View, Text } from '@tarojs/components'
import Taro, { useDidShow } from '@tarojs/taro'
import classnames from 'classnames'
import styles from './index.module.scss'
import AuthGate from '@/components/AuthGate'
import {
  DayPlan,
  ShoppingItem,
  ShoppingList,
  errorMessage,
  getDayPlan,
  getShoppingList,
} from '@/services/api'
import { goBack } from '@/utils/nav'
import { useHideKcal } from '@/utils/preferences'

const NUTRIENTS: Array<{ key: 'kcal' | 'protein' | 'fat' | 'carbs' | 'fiber' | 'sodium'; label: string; unit: string }> = [
  { key: 'kcal', label: '能量', unit: 'kcal' },
  { key: 'protein', label: '蛋白质', unit: 'g' },
  { key: 'fat', label: '脂肪', unit: 'g' },
  { key: 'carbs', label: '碳水', unit: 'g' },
  { key: 'fiber', label: '膳食纤维', unit: 'g' },
  { key: 'sodium', label: '钠', unit: 'mg' },
]

const CATEGORY_ORDER = ['蔬菜', '肉蛋水产', '乳制品', '主食豆制品', '调料', '其他']

function fmt(value: number | null | undefined, unit = ''): string {
  if (value == null) return '—'
  return `${Math.round(value * 10) / 10}${unit}`
}

function ratioText(ratio: number | null | undefined): string {
  if (ratio == null) return ''
  return `${Math.round(ratio * 100)}%`
}

const PlanPage: React.FC = () => {
  const [plan, setPlan] = useState<DayPlan | null>(null)
  const [shopping, setShopping] = useState<ShoppingList | null>(null)
  const [checked, setChecked] = useState<Record<string, boolean>>({})
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [hideKcal] = useHideKcal()
  const loaded = useRef(false)

  const load = async (rotate = false) => {
    if (loading) return
    setLoading(true)
    setError('')
    try {
      const excludeIds = rotate && plan ? plan.meals.map((meal) => meal.recipe.id) : []
      const next = await getDayPlan({ meal_count: 3, exclude_ids: excludeIds })
      setPlan(next)
      setChecked({})
      if (next.meals.length) {
        const list = await getShoppingList(next.meals.map((meal) => meal.recipe.id))
        setShopping(list)
      } else {
        setShopping(null)
      }
    } catch (error: unknown) {
      setError(errorMessage(error, '生成计划失败，请稍后重试'))
    } finally {
      setLoading(false)
    }
  }

  useDidShow(() => {
    if (loaded.current) return
    loaded.current = true
    load()
  })

  const groups = useMemo(() => {
    const map: Record<string, ShoppingItem[]> = {}
    ;(shopping?.items || []).forEach((item) => {
      map[item.category] = [...(map[item.category] || []), item]
    })
    return Object.keys(map)
      .sort((a, b) => CATEGORY_ORDER.indexOf(a) - CATEGORY_ORDER.indexOf(b))
      .map((category) => ({ category, items: map[category] }))
  }, [shopping])

  const toggle = (name: string) => setChecked((prev) => ({ ...prev, [name]: !prev[name] }))

  const restricted = Boolean(plan?.compare.restricted)

  return (
    <View className={styles.page}>
      <View className={styles.header}>
        <View className='app-back' onClick={goBack}>‹ 返回</View>
        <Text className={styles.title}>一日膳食计划</Text>
        <Text className={styles.subtitle}>
          按你的目标与硬约束由规则生成，不调用模型；仅作饮食参考，不构成医疗建议。
        </Text>
      </View>

      <View className={styles.toolbar}>
        <Text className={styles.tag}>规则生成</Text>
        <View className={styles.refreshBtn} onClick={() => load(true)}>
          {loading ? '生成中…' : '换一套'}
        </View>
      </View>

      {error && <Text className={styles.error}>{error}</Text>}

      {plan && (
        <>
          <View className={styles.card}>
            <View className={styles.cardHead}>
              <Text className={styles.cardTitle}>{plan.date} 的目标</Text>
              <Text className={styles.cardHint}>{plan.meal_count} 餐</Text>
            </View>
            {restricted ? (
              <Text className={styles.notice}>
                {plan.compare.note || '当前档案不输出个性化热量目标，仅展示通用浏览结果。'}
              </Text>
            ) : (
              <View className={styles.targetRow}>
                <View className={styles.targetItem}>
                  <Text className={styles.targetValue}>
                    {hideKcal ? '已隐藏' : fmt(plan.targets.kcal, ' kcal')}
                  </Text>
                  <Text className={styles.targetLabel}>能量目标</Text>
                </View>
                <View className={styles.targetItem}>
                  <Text className={styles.targetValue}>{fmt(plan.targets.protein_g, ' g')}</Text>
                  <Text className={styles.targetLabel}>蛋白质目标</Text>
                </View>
                <View className={styles.targetItem}>
                  <Text className={styles.targetValue}>{fmt(plan.targets.fiber_g, ' g')}</Text>
                  <Text className={styles.targetLabel}>膳食纤维目标</Text>
                </View>
              </View>
            )}
          </View>

          {plan.meals.map((meal) => (
            <View
              key={meal.slot}
              className={styles.mealCard}
              onClick={() => Taro.navigateTo({ url: `/pages/recipe/index?id=${meal.recipe.id}` })}
            >
              <View className={styles.mealSide}>
                <Text className={styles.mealSlot}>{meal.label}</Text>
                <Text className={styles.mealShare}>
                  {meal.share == null ? '通用' : `${Math.round(meal.share * 100)}%`}
                </Text>
              </View>
              <View className={styles.mealMain}>
                <Text className={styles.mealName}>{meal.recipe.name}</Text>
                <Text className={styles.mealMeta}>
                  {meal.recipe.minutes} 分钟 · {meal.recipe.category || '家常'}
                  {hideKcal ? '' : ` · ${fmt(meal.nutrition.kcal, ' kcal')}`}
                </Text>
                <Text className={styles.mealReason}>{meal.reason}</Text>
              </View>
              {meal.fit != null && (
                <Text className={styles.fit}>{Math.round(meal.fit * 100)}% 贴合</Text>
              )}
            </View>
          ))}

          {plan.meals.length === 0 && (
            <View className={styles.card}>
              <Text className={styles.notice}>没有找到符合硬约束的菜谱，请放宽时长或调整档案。</Text>
            </View>
          )}

          <View className={styles.card}>
            <View className={styles.cardHead}>
              <Text className={styles.cardTitle}>一日合计</Text>
              <Text className={styles.cardHint}>覆盖度 {Math.round((plan.totals.coverage || 0) * 100)}%</Text>
            </View>
            {NUTRIENTS.map((item) => {
              const value = plan.totals[item.key]
              const ratio = plan.compare.ratios[item.key]
              const hidden = item.key === 'kcal' && hideKcal
              return (
                <View key={item.key} className={styles.nutrientRow}>
                  <Text className={styles.nutrientName}>{item.label}</Text>
                  <Text className={styles.nutrientValue}>
                    {hidden ? '已隐藏' : fmt(value, item.unit)}
                  </Text>
                  <Text className={styles.nutrientRatio}>{hidden ? '' : ratioText(ratio)}</Text>
                </View>
              )
            })}
            {plan.totals.warnings?.map((warning) => (
              <Text key={warning} className={styles.warning}>{warning}</Text>
            ))}
          </View>

          {shopping && (
            <View className={styles.card}>
              <View className={styles.cardHead}>
                <Text className={styles.cardTitle}>采购清单</Text>
                <Text className={styles.cardHint}>{shopping.total} 项</Text>
              </View>
              {groups.map((group) => (
                <View key={group.category} className={styles.group}>
                  <Text className={styles.groupTitle}>{group.category}</Text>
                  {group.items.map((item) => (
                    <View key={item.name} className={styles.shopRow} onClick={() => toggle(item.name)}>
                      <View className={classnames(styles.check, checked[item.name] && styles.checked)}>
                        {checked[item.name] ? '✓' : ''}
                      </View>
                      <Text className={classnames(styles.shopName, checked[item.name] && styles.shopDone)}>
                        {item.name}
                      </Text>
                      <Text className={styles.shopAmount}>{item.display}</Text>
                    </View>
                  ))}
                </View>
              ))}
              {shopping.staples.length > 0 && (
                <Text className={styles.stapleNote}>
                  常备调料未计入：{shopping.staples.join('、')}
                </Text>
              )}
              <Text className={styles.stapleNote}>{shopping.note}</Text>
            </View>
          )}

          <View className={styles.card}>
            <Text className={styles.cardTitle}>生成依据</Text>
            {plan.basis.map((line) => (
              <Text key={line} className={styles.basisLine}>· {line}</Text>
            ))}
            {plan.notes.map((line) => (
              <Text key={line} className={styles.basisLine}>· {line}</Text>
            ))}
          </View>
        </>
      )}

      {loading && !plan && <Text className={styles.loading}>正在按你的档案生成计划…</Text>}
    </View>
  )
}

const AuthorizedPlanPage: React.FC = () => (
  <AuthGate>
    <PlanPage />
  </AuthGate>
)

export default AuthorizedPlanPage
