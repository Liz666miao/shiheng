import React, { useState } from 'react'
import { View, Text, Textarea } from '@tarojs/components'
import Taro from '@tarojs/taro'
import classnames from 'classnames'
import styles from './index.module.scss'
import AuthGate from '@/components/AuthGate'
import { MatchItem, matchByIngredients } from '@/services/api'
import { goBack } from '@/utils/nav'

const TIMES = [
  { label: '不限', value: 0 },
  { label: '15 分钟', value: 15 },
  { label: '30 分钟', value: 30 },
  { label: '60 分钟', value: 60 },
]

interface MatchResult {
  items: any[]
  unresolved: any[]
  assumed: any[]
  matches: MatchItem[]
  total: number
}

const PantryPage: React.FC = () => {
  const [text, setText] = useState('')
  const [minutes, setMinutes] = useState(0)
  const [assumeStaples, setAssumeStaples] = useState(true)
  const [result, setResult] = useState<MatchResult | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const onSubmit = async () => {
    const names = text
      .split(/[,，、\s\n]+/)
      .map((s) => s.trim())
      .filter(Boolean)
    if (names.length === 0) {
      Taro.showToast({ title: '先写下手头的食材', icon: 'none' })
      return
    }
    setLoading(true)
    setError('')
    try {
      const res = await matchByIngredients({
        items: names.map((name) => ({ name, amount: 0, unit: '适量' })),
        assume_staples: assumeStaples,
        max_minutes: minutes || undefined,
        top_k: 8,
      })
      setResult(res)
    } catch (e: any) {
      setError(e?.message || '匹配失败，请稍后重试')
      setResult(null)
    } finally {
      setLoading(false)
    }
  }

  return (
    <View className={styles.page}>
      <View className={styles.header}>
        <View className='app-back' onClick={goBack}>‹ 返回</View>
        <Text className={styles.title}>食材找菜</Text>
        <Text className={styles.subtitle}>写下手头食材，找出能做的菜</Text>
      </View>

      <View className={styles.card}>
        <Text className={styles.label}>现有食材</Text>
        <Textarea
          className={styles.textarea}
          value={text}
          placeholder="用逗号分隔，例如：鸡胸肉、西兰花、鸡蛋"
          placeholderClass={styles.placeholder}
          maxlength={300}
          onInput={(e) => setText(e.detail.value)}
        />

        <Text className={styles.label}>最多耗时</Text>
        <View className={styles.chipRow}>
          {TIMES.map((t) => (
            <Text
              key={t.value}
              className={classnames(styles.chip, minutes === t.value && styles.chipActive)}
              onClick={() => setMinutes(t.value)}
            >
              {t.label}
            </Text>
          ))}
        </View>

        <View className={styles.switchRow} onClick={() => setAssumeStaples(!assumeStaples)}>
          <View>
            <Text className={styles.switchText}>常备调料视为已有</Text>
            <Text className={styles.switchHint}>油、盐、生抽等默认算作家里有</Text>
          </View>
          <View className={classnames(styles.switch, assumeStaples && styles.switchOn)}>
            <View className={styles.switchDot} />
          </View>
        </View>

        <View className={styles.submitBtn} onClick={onSubmit}>
          {loading ? '匹配中…' : '看看能做什么'}
        </View>
      </View>

      {error && <Text className={styles.error}>{error}</Text>}

      {result && (
        <View>
          {result.unresolved.length > 0 && (
            <View className={styles.notice}>
              <Text className={styles.noticeText}>
                未识别：{result.unresolved.map((i) => i.name || i.raw).join('、')}，已跳过
              </Text>
            </View>
          )}

          <View className={styles.resultHead}>
            <Text className={styles.resultTitle}>匹配结果</Text>
            <Text className={styles.resultCount}>{result.matches.length} 道</Text>
          </View>

          {result.matches.length === 0 && (
            <View className={styles.stateBox}>
              <Text className={styles.stateEmoji}>🥬</Text>
              <Text className={styles.stateText}>这些食材暂时没有匹配到菜谱</Text>
              <Text className={styles.stateHint}>可以少填几样，或放宽时间限制</Text>
            </View>
          )}

          {result.matches.map((item) => (
            <View
              key={item.recipe_id}
              className={styles.matchCard}
              onClick={() => Taro.navigateTo({ url: `/pages/recipe/index?id=${item.recipe_id}` })}
            >
              <View className={styles.matchHead}>
                <Text className={styles.matchName}>{item.name}</Text>
                <Text className={styles.matchCoverage}>
                  {Math.round(item.coverage * 100)}%
                </Text>
              </View>
              <Text className={styles.matchMeta}>
                {item.category} · {item.minutes} 分钟 · {item.difficulty}
              </Text>

              <View className={styles.coverageTrack}>
                <View
                  className={styles.coverageBar}
                  style={{ width: `${Math.round(item.coverage * 100)}%` }}
                />
              </View>

              {item.have.length > 0 && (
                <Text className={styles.have}>已有：{item.have.join('、')}</Text>
              )}
              {item.missing.length > 0 && (
                <Text className={styles.missing}>
                  还缺：{item.missing.slice(0, 5).join('、')}
                  {item.seasoning_missing.length > 0 ? '（含调料）' : ''}
                </Text>
              )}
              {item.substitutes.slice(0, 2).map((s) => (
                <Text key={s.missing} className={styles.swap}>
                  {s.missing} 可用 {s.options.slice(0, 2).join(' / ')} 替代
                </Text>
              ))}
            </View>
          ))}
        </View>
      )}
    </View>
  )
}

const AuthorizedPantryPage: React.FC = () => <AuthGate><PantryPage /></AuthGate>

export default AuthorizedPantryPage
