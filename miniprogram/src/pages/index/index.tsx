import React, { useCallback, useEffect, useRef, useState } from 'react'
import { View, Text, Input } from '@tarojs/components'
import Taro, { useDidShow } from '@tarojs/taro'
import classnames from 'classnames'
import styles from './index.module.scss'
import {
  DaySummary,
  errorMessage,
  ProfileData,
  getDiaryDay,
  getProfile,
  listRecipes,
  recommendRecipes,
  recommendRecipesStream,
  RecommendRequest,
  RecipeBrief,
} from '@/services/api'
import { hasLoginSession } from '@/services/auth'
import { dishEmoji, dishTint, greeting } from '@/utils/dish'
import { requireAuth } from '@/utils/nav'
import { useHideKcal } from '@/utils/preferences'

const TASTES = ['清淡', '辣', '下饭', '高蛋白']
const TIMES = [
  { label: '不限', value: 0 },
  { label: '15 分钟', value: 15 },
  { label: '30 分钟', value: 30 },
  { label: '60 分钟', value: 60 },
]
const CATEGORIES = ['家常菜', '主食', '凉菜', '汤羹']
const GOAL_TEXT: Record<string, string> = {
  lose: '减脂',
  maintain: '维持',
  gain: '增肌',
  control_sugar: '控糖',
}

function today(): string {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${now.getFullYear()}-${month}-${day}`
}

function num(value: number | null | undefined): string {
  return value == null ? '—' : String(Math.round(value))
}

const Index: React.FC = () => {
  const [taste, setTaste] = useState('')
  const [minutes, setMinutes] = useState(0)
  const [category, setCategory] = useState('')
  const [ingredientsInput, setIngredientsInput] = useState('')
  const [useLlm, setUseLlm] = useState(false)
  const [showFilter, setShowFilter] = useState(false)

  const [recipes, setRecipes] = useState<RecipeBrief[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [target, setTarget] = useState<ProfileData | null>(null)
  const [summary, setSummary] = useState<DaySummary | null>(null)
  const [authenticated, setAuthenticated] = useState(hasLoginSession)

  const [hideKcal] = useHideKcal()
  const [overviewLoading, setOverviewLoading] = useState(true)
  const [overviewError, setOverviewError] = useState('')
  const requestId = useRef(0)
  const overviewId = useRef(0)
  const loadOverview = async (allowed = authenticated) => {
    const id = ++overviewId.current
    if (!allowed) {
      setTarget(null)
      setSummary(null)
      setOverviewError('')
      setOverviewLoading(false)
      return
    }
    setOverviewLoading(true)
    setOverviewError('')
    try {
      const [profile, day] = await Promise.all([getProfile(), getDiaryDay(today())])
      if (id !== overviewId.current) return
      setTarget(profile)
      setSummary(day)
    } catch (error: unknown) {
      if (id !== overviewId.current) return
      setOverviewError(errorMessage(error, '今日概览暂未加载'))
      setTarget(null)
      setSummary(null)
    } finally { if (id === overviewId.current) setOverviewLoading(false) }
  }
  useDidShow(() => {
    const allowed = hasLoginSession()
    setAuthenticated(allowed)
    if (!allowed) {
      setTaste('')
      setMinutes(0)
      setCategory('')
      setIngredientsInput('')
      setUseLlm(false)
      setShowFilter(false)
    }
    void loadOverview(allowed)
  })

  const fetchList = useCallback(async () => {
    const id = ++requestId.current
    setLoading(true)
    setError('')
    try {
      const req: RecommendRequest = { top_k: 8, use_llm: useLlm }
      if (taste) req.taste = taste
      if (minutes) req.max_minutes = minutes
      if (category) req.category = category
      const parts = ingredientsInput
        .split(/[,，、\s]+/)
        .map((s) => s.trim())
        .filter(Boolean)
      if (parts.length) req.ingredients_have = parts
      if (authenticated) {
        // 先出菜谱，再逐条补理由；不支持流式时回退到一次性请求。
        let received = false
        try {
          await recommendRecipesStream(req, {
            onRecipes: (list) => {
              received = true
              if (id === requestId.current) {
                setRecipes(list)
                setLoading(false)
              }
            },
            onReason: (update) => {
              if (id !== requestId.current) return
              setRecipes((prev) =>
                prev.map((item) =>
                  item.id === update.recipe_id
                    ? {
                        ...item,
                        description: update.description,
                        reason_source: update.reason_source,
                        ai_generated: update.ai_generated,
                      }
                    : item
                )
              )
            },
          })
        } catch {
          if (!received) {
            const list = await recommendRecipes(req)
            if (id === requestId.current) setRecipes(list)
          }
        }
      } else {
        const list = await listRecipes({ page_size: 8 })
        if (id === requestId.current) setRecipes(list)
      }
    } catch (error: unknown) {
      if (id !== requestId.current) return
      setError(errorMessage(error, authenticated ? '推荐失败，请稍后重试' : '菜谱加载失败，请稍后重试'))
      setRecipes([])
    } finally {
      if (id === requestId.current) setLoading(false)
    }
  }, [authenticated, taste, minutes, category, ingredientsInput, useLlm])

  useEffect(() => {
    setLoading(true)
    const timer = setTimeout(fetchList, 350)
    return () => { clearTimeout(timer); requestId.current += 1 }
  }, [fetchList])

  const goDetail = (id: number) => {
    Taro.navigateTo({ url: `/pages/recipe/index?id=${id}` })
  }

  const resetFilters = () => {
    setTaste('')
    setMinutes(0)
    setCategory('')
    setIngredientsInput('')
  }

  const activeCount =
    (taste ? 1 : 0) +
    (minutes ? 1 : 0) +
    (category ? 1 : 0) +
    (ingredientsInput.trim() ? 1 : 0)

  const targets = target?.targets
  const emptyDiary = summary?.entries.length === 0
  const totalKcal = emptyDiary ? 0 : summary?.totals?.kcal
  const shown = (value: number | null | undefined) =>
    summary ? num(emptyDiary ? 0 : value) : '—'
  const kcalTarget = targets?.kcal
  const ratio =
    kcalTarget && summary ? Math.min((totalKcal || 0) / kcalTarget, 1) : 0
  const remain =
    kcalTarget && totalKcal != null ? Math.round(kcalTarget - totalKcal) : null
  const restricted = Boolean(targets?.restricted)

  const openPrivate = (url: string, tab = false) => {
    if (!requireAuth(url)) return
    if (tab) Taro.switchTab({ url })
    else Taro.navigateTo({ url })
  }

  const quickItems = [
    {
      emoji: '🤖',
      label: 'AI 选菜',
      desc: '聊两句就开饭',
      tint: '#e8f4ec',
      onClick: () => openPrivate('/pages/chat/index', true),
    },
    {
      emoji: '🥕',
      label: '食材找菜',
      desc: '看看能做什么',
      tint: '#fdf1e5',
      onClick: () => openPrivate('/pages/pantry/index'),
    },
    {
      emoji: '🍚',
      label: '记一餐',
      desc: '算算今天吃了多少',
      tint: '#fbf4dc',
      onClick: () => openPrivate('/pages/diary/index', true),
    },
  ]

  return (
    <View className={styles.page}>
      <View className={styles.hero}>
        <View className={styles.heroTop}>
          <View>
            <Text className={styles.greeting}>{greeting()}</Text>
            <Text className={styles.heroTitle}>今天想吃点什么？</Text>
          </View>
          <View
            className={styles.avatar}
            onClick={() => openPrivate('/pages/mine/index', true)}
          >
            衡
          </View>
        </View>

        <View
          className={styles.intakeCard}
          onClick={() => openPrivate('/pages/diary/index', true)}
        >
          {!authenticated ? (
            <View>
              <Text className={styles.intakeEmptyTitle}>当前为通用浏览</Text>
              <Text className={styles.intakeEmptySub}>授权登录后，可建立饮食档案、记录餐盘并获得个性化推荐。</Text>
              <View
                className={styles.intakeCta}
                onClick={(e) => {
                  e.stopPropagation()
                  openPrivate('/pages/diary/index', true)
                }}
              >
                授权登录
              </View>
            </View>
          ) : overviewLoading && !target && !summary ? (
            <View><Text className={styles.intakeEmptyTitle}>正在整理今日餐盘…</Text><Text className={styles.intakeEmptySub}>先看看今天想吃什么</Text></View>
          ) : overviewError ? (
            <View>
              <Text className={styles.intakeEmptyTitle}>今日概览暂未加载</Text>
              <Text className={styles.intakeEmptySub}>{overviewError}</Text>
              <View className={styles.intakeCta} onClick={(e) => { e.stopPropagation(); void loadOverview() }}>重新加载</View>
            </View>
          ) : hideKcal ? (
            <View><Text className={styles.intakeEmptyTitle}>好好吃饭，不必关注数字</Text><Text className={styles.intakeEmptySub}>已隐藏热量 · 今天已记录 {summary?.entries.length || 0} 项食物</Text></View>
          ) : kcalTarget ? (
            <View>
              <View className={styles.intakeHead}>
                <Text className={styles.intakeLabel}>今日已摄入</Text>
                <Text className={styles.intakeGoal}>
                  {GOAL_TEXT[target?.goal || ''] || '维持'} · 目标 {Math.round(kcalTarget)} kcal
                </Text>
              </View>
              <View className={styles.intakeValueRow}>
                <Text className={styles.intakeValue}>
                  {shown(totalKcal)}
                </Text>
                <Text className={styles.intakeUnit}>kcal</Text>
                {remain != null && (
                  <Text
                    className={classnames(
                      styles.intakeRemain,
                      remain < 0 && styles.intakeOver
                    )}
                  >
                    {remain >= 0 ? `还可摄入 ${remain}` : `超出 ${Math.abs(remain)}`} kcal
                  </Text>
                )}
              </View>
              <View className={styles.progress}>
                <View className={styles.progressBar} style={{ width: `${ratio * 100}%` }} />
              </View>
              <View className={styles.macroRow}>
                <Text className={styles.macro}>
                  蛋白 {shown(summary?.totals?.protein)}/{num(targets?.protein_g)}g
                </Text>
                <Text className={styles.macro}>
                  脂肪 {shown(summary?.totals?.fat)}/{num(targets?.fat_g)}g
                </Text>
                <Text className={styles.macro}>
                  碳水 {shown(summary?.totals?.carbs)}/{num(targets?.carbs_g)}g
                </Text>
              </View>
            </View>
          ) : restricted ? (
            <View>
              <Text className={styles.intakeEmptyTitle}>今天先记录吃得怎么样</Text>
              <Text className={styles.intakeEmptySub}>
                {targets?.reason || '当前档案不适用个性化热量目标'}
              </Text>
            </View>
          ) : (
            <View>
              <Text className={styles.intakeEmptyTitle}>{targets?.browse_only ? '按自己的节奏，好好吃饭' : '从一餐开始，了解自己的饮食'}</Text>
              <Text className={styles.intakeEmptySub}>{targets?.browse_only ? '当前为只浏览模式，不展示个性化目标' : '可自愿填写档案，获得营养需求估算'}</Text>
              <View
                className={styles.intakeCta}
                onClick={(e) => {
                  e.stopPropagation()
                  Taro.navigateTo({ url: '/pages/profile/index' })
                }}
              >
                去设置
              </View>
            </View>
          )}
        </View>

        <View className={styles.quickRow}>
          {quickItems.map((item) => (
            <View key={item.label} className={styles.quickItem} onClick={item.onClick}>
              <View className={styles.quickIcon} style={{ backgroundColor: item.tint }}>
                {item.emoji}
              </View>
              <Text className={styles.quickLabel}>{item.label}</Text>
              <Text className={styles.quickDesc}>{item.desc}</Text>
            </View>
          ))}
        </View>
      </View>

      <View className={styles.sectionHead}>
        <View>
          <Text className={styles.sectionTitle}>{authenticated ? '为你推荐' : '通用菜谱'}</Text>
          <Text className={styles.sectionSub}>
            {authenticated
              ? useLlm ? 'AI 辅助推荐 · 理由仅供参考' : activeCount > 0 ? '按你的筛选条件，慢慢挑' : '从一份适合的家常菜开始'
              : '无需登录即可浏览，营养数值为估算'}
          </Text>
        </View>
        {authenticated && (
          <View
            className={classnames(styles.filterBtn, showFilter && styles.filterBtnActive)}
            onClick={() => setShowFilter(!showFilter)}
          >
            筛选{activeCount > 0 ? ` ${activeCount}` : ''}
          </View>
        )}
      </View>

      <Text className={styles.aiNotice}>{authenticated ? 'AI 内容仅供饮食参考，不构成医疗建议；营养数值为估算。' : '菜谱与营养内容仅供一般饮食参考，不构成医疗建议。'}</Text>
      {authenticated && activeCount > 0 && (
        <View className={styles.activeRow}>
          {taste ? (
            <Text className={styles.activeChip} onClick={() => setTaste('')}>
              {taste} ×
            </Text>
          ) : null}
          {minutes ? (
            <Text className={styles.activeChip} onClick={() => setMinutes(0)}>
              {minutes} 分钟 ×
            </Text>
          ) : null}
          {category ? (
            <Text className={styles.activeChip} onClick={() => setCategory('')}>
              {category} ×
            </Text>
          ) : null}
          {ingredientsInput.trim() ? (
            <Text className={styles.activeChip} onClick={() => setIngredientsInput('')}>
              已有食材 ×
            </Text>
          ) : null}
          <Text className={styles.clearAll} onClick={resetFilters}>
            清空
          </Text>
        </View>
      )}

      {authenticated && showFilter && (
        <View className={styles.panel}>
          <View className={styles.filterGroup}>
            <Text className={styles.filterLabel}>口味</Text>
            <View className={styles.chipRow}>
              {TASTES.map((t) => (
                <View
                  key={t}
                  className={classnames(styles.chip, taste === t && styles.chipActive)}
                  onClick={() => setTaste(taste === t ? '' : t)}
                >
                  {t}
                </View>
              ))}
            </View>
          </View>

          <View className={styles.filterGroup}>
            <Text className={styles.filterLabel}>耗时</Text>
            <View className={styles.chipRow}>
              {TIMES.map((t) => (
                <View
                  key={t.value}
                  className={classnames(styles.chip, minutes === t.value && styles.chipActive)}
                  onClick={() => setMinutes(t.value)}
                >
                  {t.label}
                </View>
              ))}
            </View>
          </View>

          <View className={styles.filterGroup}>
            <Text className={styles.filterLabel}>类型</Text>
            <View className={styles.chipRow}>
              {CATEGORIES.map((c) => (
                <View
                  key={c}
                  className={classnames(styles.chip, category === c && styles.chipActive)}
                  onClick={() => setCategory(category === c ? '' : c)}
                >
                  {c}
                </View>
              ))}
            </View>
          </View>

          <View className={styles.filterGroup}>
            <Text className={styles.filterLabel}>已有食材</Text>
            <Input
              className={styles.input}
              value={ingredientsInput}
              placeholder="用逗号分隔，如：鸡蛋,番茄"
              placeholderClass={styles.placeholder}
              onInput={(e) => setIngredientsInput(e.detail.value)}
            />
          </View>

          <View className={styles.llmRow} onClick={() => setUseLlm(!useLlm)}>
            <View>
              <Text className={styles.llmText}>AI 生成推荐理由</Text>
              <Text className={styles.llmHint}>需要多等十几秒</Text>
            </View>
            <View className={classnames(styles.switch, useLlm && styles.switchOn)}>
              <View className={styles.switchDot} />
            </View>
          </View>

          <View className={styles.panelActions}>
            <View className={styles.resetBtn} onClick={resetFilters}>
              重置
            </View>
            <View className={styles.doneBtn} onClick={() => setShowFilter(false)}>
              完成
            </View>
          </View>
        </View>
      )}

      {loading && (
        <View className={styles.list}>
          {[1, 2, 3].map((i) => (
            <View key={i} className={styles.skeleton}>
              <View className={styles.skeletonThumb} />
              <View className={styles.skeletonBody}>
                <View className={styles.skeletonLine} />
                <View className={styles.skeletonLineShort} />
              </View>
            </View>
          ))}
        </View>
      )}

      {!loading && error && (
        <View className={styles.stateBox}>
          <Text className={styles.stateTitle}>加载失败</Text>
          <Text className={styles.stateDesc}>{error}</Text>
          <View className={styles.stateBtn} onClick={fetchList}>
            重试
          </View>
        </View>
      )}

      {!loading && !error && recipes.length === 0 && (
        <View className={styles.stateBox}>
          <Text className={styles.stateEmoji}>🍽️</Text>
          <Text className={styles.stateTitle}>没有符合条件的菜谱</Text>
          <Text className={styles.stateDesc}>{authenticated ? '试试放宽口味或时间限制' : '暂时没有可浏览的菜谱'}</Text>
          <View className={styles.stateBtn} onClick={authenticated ? resetFilters : fetchList}>
            {authenticated ? '清空条件' : '重新加载'}
          </View>
        </View>
      )}

      {!loading && !error && recipes.length > 0 && (
        <View className={styles.list}>
          {recipes.map((r) => (
            <View key={r.id} className={styles.card} onClick={() => goDetail(r.id)}>
              <View className={styles.thumb} style={{ backgroundColor: dishTint(r.category) }}>
                <Text className={styles.thumbEmoji}>{dishEmoji(r.name, r.category)}</Text>
              </View>
              <View className={styles.cardBody}>
                <View className={styles.nameRow}>
                  <Text className={styles.name}>{r.name}</Text>
                  {!hideKcal && r.nutrition?.kcal != null && (
                    <View className={styles.kcalBadge}>
                      <Text className={styles.kcalValue}>{Math.round(r.nutrition.kcal)}</Text>
                      <Text className={styles.kcalUnit}>kcal</Text>
                    </View>
                  )}
                </View>
                <Text className={styles.meta}>
                  {r.category} · {r.minutes} 分钟 · {r.difficulty} · {r.servings} 人份
                </Text>
                <View className={styles.tags}>
                  {r.tags.slice(0, 3).map((t) => (
                    <Text key={t} className={styles.tag}>
                      {t}
                    </Text>
                  ))}
                </View>
                {r.description && !hideKcal ? <Text className={styles.reason}>{r.ai_generated ? 'AI 生成 · ' : r.reason_source === 'template' ? '规则说明 · ' : ''}{r.description}</Text> : null}
              </View>
            </View>
          ))}
        </View>
      )}
    </View>
  )
}

export default Index
