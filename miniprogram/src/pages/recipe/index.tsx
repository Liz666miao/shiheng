import React, { useEffect, useState } from 'react'
import { View, Text } from '@tarojs/components'
import Taro, { useDidShow, useRouter } from '@tarojs/taro'
import classnames from 'classnames'
import styles from './index.module.scss'
import {
  addDiary,
  FeedbackState,
  Interpretation,
  errorMessage,
  getFeedback,
  getRecipe,
  getRecipeNutrition,
  interpretRecipe,
  NutritionInfo,
  RecipeDetail,
  sendFeedback,
} from '@/services/api'
import { hasLoginSession } from '@/services/auth'
import { dishEmoji, dishTint } from '@/utils/dish'
import { requireAuth } from '@/utils/nav'
import { useHideKcal } from '@/utils/preferences'

function fmt(value: number | null | undefined, unit = ''): string {
  if (value == null) return '—'
  return `${Math.round(value * 10) / 10}${unit}`
}

function today(): string {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${now.getFullYear()}-${month}-${day}`
}

const MEALS = ['早餐', '午餐', '晚餐', '加餐']
const MEAL_KEYS = ['breakfast', 'lunch', 'dinner', 'snack']

const RecipePage: React.FC = () => {
  const router = useRouter()
  const id = Number(router.params?.id)

  const [detail, setDetail] = useState<RecipeDetail | null>(null)
  const [nutrition, setNutrition] = useState<NutritionInfo | null>(null)
  const [feedback, setFeedback] = useState<FeedbackState | null>(null)
  const [interpret, setInterpret] = useState<Interpretation | null>(null)
  const [authenticated, setAuthenticated] = useState(hasLoginSession)
  const [hideKcal] = useHideKcal()
  const [reload, setReload] = useState(0)
  const [interpreting, setInterpreting] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const authReturn = `/pages/recipe/index?id=${id}`

  useDidShow(() => {
    setAuthenticated(hasLoginSession())
  })

  useEffect(() => {
    if (!id) {
      setError('缺少菜谱参数')
      setLoading(false)
      return
    }
    setLoading(true)
    setError('')
    Promise.all([getRecipe(id), getRecipeNutrition(id)])
      .then(([d, n]) => {
        setDetail(d)
        setNutrition(n)
      })
      .catch((error: unknown) => setError(errorMessage(error, '加载失败')))
      .finally(() => setLoading(false))
    if (authenticated) {
      getFeedback(id)
        .then(setFeedback)
        .catch(() => setFeedback(null))
    } else {
      setFeedback(null)
    }
  }, [id, reload, authenticated])

  const toggleFeedback = async (key: 'favorite' | 'disliked' | 'cooked') => {
    if (!requireAuth(authReturn)) return
    const current = Boolean(feedback?.[key])
    try {
      const res = await sendFeedback({ recipe_id: id, [key]: !current })
      setFeedback(res)
      Taro.showToast({ title: current ? '已取消' : '已标记', icon: 'success' })
    } catch (error: unknown) {
      Taro.showToast({ title: errorMessage(error, '操作失败'), icon: 'none' })
    }
  }

  const onAddDiary = async () => {
    if (!requireAuth(authReturn)) return
    const res = await Taro.showActionSheet({ itemList: MEALS }).catch(() => null)
    if (!res) return
    const mealType = MEAL_KEYS[res.tapIndex] || 'lunch'
    try {
      await addDiary({
        date: today(),
        meal_type: mealType,
        recipe_id: id,
        servings: 1,
        idem_key: `recipe:${id}:${today()}:${mealType}`,
      })
      Taro.showToast({ title: `已加入${MEALS[res.tapIndex]}`, icon: 'success' })
    } catch (error: unknown) {
      Taro.showToast({ title: errorMessage(error, '加入失败'), icon: 'none' })
    }
  }

  const onInterpret = async () => {
    if (!requireAuth(authReturn) || interpreting) return
    setInterpreting(true)
    try {
      const res = await interpretRecipe(id)
      setInterpret(res)
    } catch (error: unknown) {
      Taro.showToast({ title: errorMessage(error, '解读失败'), icon: 'none' })
    } finally {
      setInterpreting(false)
    }
  }

  const goBack = () => {
    if (Taro.getCurrentPages().length > 1) {
      Taro.navigateBack()
    } else {
      Taro.switchTab({ url: '/pages/index/index' })
    }
  }

  if (loading) {
    return (
      <View className={styles.page}>
        <View className={styles.loadingBox}>
          <Text className={styles.loadingText}>正在加载菜谱…</Text>
        </View>
      </View>
    )
  }

  if (error || !detail) {
    return (
      <View className={styles.page}>
        <View className={styles.errorBox}>
          <Text className={styles.errorTitle}>加载失败</Text>
          <Text className={styles.errorDesc}>{error || '菜谱不存在'}</Text>
          <View className={styles.backBtn} onClick={() => setReload((value) => value + 1)}>重新加载</View>
          <View className={styles.backBtn} onClick={goBack}>
            返回
          </View>
        </View>
      </View>
    )
  }

  const coverageLow = nutrition != null && nutrition.coverage < 0.999
  const warnings = (nutrition?.warnings || []).slice(0, 5)

  return (
    <View className={styles.page}>
      <View className={styles.hero}>
        <View className={styles.heroNav}>
          <Text className={styles.navBack} onClick={goBack}>
            ‹ 返回
          </Text>
          <Text
            className={styles.navHome}
            onClick={() => Taro.switchTab({ url: '/pages/index/index' })}
          >
            首页
          </Text>
        </View>

        <View className={styles.heroBody}>
          <View className={styles.heroThumb} style={{ backgroundColor: dishTint(detail.category) }}>
            <Text className={styles.heroEmoji}>{dishEmoji(detail.name, detail.category)}</Text>
          </View>
          <View className={styles.heroMain}>
            <Text className={styles.title}>{detail.name}</Text>
            <Text className={styles.meta}>
              {detail.category} · {detail.minutes} 分钟 · {detail.difficulty} · {detail.servings} 人份
            </Text>
            <View className={styles.tags}>
              {detail.tags.map((t) => (
                <Text key={t} className={styles.tag}>
                  {t}
                </Text>
              ))}
            </View>
          </View>
        </View>

        {detail.description && !hideKcal ? <Text className={styles.desc}>{detail.description}</Text> : null}
      </View>

      <View className={styles.card}>
        <View className={styles.cardHead}>
          <Text className={styles.cardTitle}>营养分析</Text>
          <Text className={styles.cardHint}>每份</Text>
        </View>

        {hideKcal ? <Text className={styles.note}>已按偏好隐藏热量</Text> : <View className={styles.kcalRow}>
          <Text className={styles.kcalValue}>{fmt(nutrition?.kcal)}</Text>
          <Text className={styles.kcalUnit}>kcal</Text>
        </View>}

        <View className={styles.macroGrid}>
          <View className={styles.macroItem}>
            <Text className={styles.macroValue}>{fmt(nutrition?.protein, 'g')}</Text>
            <Text className={styles.macroLabel}>蛋白质</Text>
          </View>
          <View className={styles.macroItem}>
            <Text className={styles.macroValue}>{fmt(nutrition?.fat, 'g')}</Text>
            <Text className={styles.macroLabel}>脂肪</Text>
          </View>
          <View className={styles.macroItem}>
            <Text className={styles.macroValue}>{fmt(nutrition?.carbs, 'g')}</Text>
            <Text className={styles.macroLabel}>碳水</Text>
          </View>
          <View className={styles.macroItem}>
            <Text className={styles.macroValue}>{fmt(nutrition?.fiber, 'g')}</Text>
            <Text className={styles.macroLabel}>膳食纤维</Text>
          </View>
          <View className={styles.macroItem}>
            <Text className={styles.macroValue}>{fmt(nutrition?.sodium, 'mg')}</Text>
            <Text className={styles.macroLabel}>钠</Text>
          </View>
          <View className={styles.macroItem}>
            <Text className={styles.macroValue}>
              {nutrition ? `${Math.round(nutrition.coverage * 100)}%` : '—'}
            </Text>
            <Text className={styles.macroLabel}>数据覆盖</Text>
          </View>
        </View>

        {coverageLow && (
          <View className={styles.note}>
            部分食材暂无成分数据，营养数值按已有食材统计，仅供参考。
          </View>
        )}

        {warnings.length > 0 && (
          <View className={styles.warnBox}>
            {warnings.map((w) => (
              <Text key={w} className={styles.warnItem}>
                · {w}
              </Text>
            ))}
          </View>
        )}
      </View>

      <View className={styles.card}>
        <View className={styles.cardHead}>
          <Text className={styles.cardTitle}>{interpret ? (interpret.ai_generated ? 'AI 营养解读' : '规则营养解读') : '营养解读'}</Text>
          <Text className={styles.cardHint}>{interpret ? '数值由程序计算' : '按需生成'}</Text>
        </View>

        <Text className={styles.interpretNotice}>营养解读仅供参考，不构成医疗建议。</Text>
        {hideKcal ? <Text className={styles.interpretNotice}>为避免文字中出现热量数值，隐藏模式下暂不展示解读。</Text> : interpret ? (
          <View>
            {(interpret.blocks || []).map((block, idx) => (
              <Text key={idx} className={styles.interpretText}>
                {block.text}
              </Text>
            ))}
            {(interpret.flags || []).map((flag) => (
              <Text key={flag.code} className={styles.interpretFlag}>
                · {flag.detail}
              </Text>
            ))}
            <Text className={styles.interpretNotice}>{interpret.notice}</Text>
          </View>
        ) : (
          <Text className={styles.interpretBtn} onClick={onInterpret}>
            {interpreting ? '生成中…' : '生成解读'}
          </Text>
        )}
      </View>

      <View className={styles.card}>
        <View className={styles.cardHead}>
          <Text className={styles.cardTitle}>食材</Text>
          <Text className={styles.cardHint}>{detail.ingredients.length} 种</Text>
        </View>
        {detail.ingredients.map((ing) => (
          <View key={ing.name} className={styles.ingRow}>
            <Text className={styles.ingName}>{ing.name}</Text>
            <Text className={styles.ingAmount}>
              {ing.amount} {ing.unit}
            </Text>
          </View>
        ))}
      </View>

      <View className={styles.card}>
        <View className={styles.cardHead}>
          <Text className={styles.cardTitle}>做法</Text>
          <Text className={styles.cardHint}>{detail.steps.length} 步</Text>
        </View>
        {detail.steps.map((step, idx) => (
          <View key={idx} className={styles.stepRow}>
            <View className={styles.stepIndex}>
              <Text className={styles.stepIndexText}>{idx + 1}</Text>
            </View>
            <Text className={styles.stepText}>{step}</Text>
          </View>
        ))}
      </View>

      <View className={styles.bottomBar}>
        <View className={styles.iconAction} onClick={() => toggleFeedback('favorite')}>
          <Text
            className={classnames(
              styles.iconGlyph,
              feedback?.favorite && styles.iconActive
            )}
          >
            {feedback?.favorite ? '♥' : '♡'}
          </Text>
          <Text
            className={classnames(
              styles.iconLabel,
              feedback?.favorite && styles.iconLabelActive
            )}
          >
            收藏
          </Text>
        </View>
        <View className={styles.iconAction} onClick={() => toggleFeedback('cooked')}>
          <Text
            className={classnames(styles.iconGlyph, feedback?.cooked && styles.iconActive)}
          >
            ✓
          </Text>
          <Text
            className={classnames(
              styles.iconLabel,
              feedback?.cooked && styles.iconLabelActive
            )}
          >
            做过
          </Text>
        </View>
        <View className={styles.iconAction} onClick={() => toggleFeedback('disliked')}>
          <Text
            className={classnames(
              styles.iconGlyph,
              feedback?.disliked && styles.iconDanger
            )}
          >
            ✕
          </Text>
          <Text
            className={classnames(
              styles.iconLabel,
              feedback?.disliked && styles.iconDanger
            )}
          >
            不喜欢
          </Text>
        </View>
        <View className={styles.addBtn} onClick={onAddDiary}>
          + 加入餐盘
        </View>
      </View>
    </View>
  )
}

export default RecipePage
