import React, { useState } from 'react'
import { View, Text, Textarea, Input } from '@tarojs/components'
import Taro from '@tarojs/taro'
import classnames from 'classnames'
import styles from './index.module.scss'
import AuthGate from '@/components/AuthGate'
import { AnalyzeResult, Interpretation, errorMessage, analyzeText, confirmText } from '@/services/api'
import { goBack } from '@/utils/nav'
import { useHideKcal } from '@/utils/preferences'

const SERVINGS = [1, 2, 3, 4]

function fmt(value: number | null | undefined, unit = ''): string {
  if (value == null) return '—'
  return `${Math.round(value * 10) / 10}${unit}`
}

const AnalyzePage: React.FC = () => {
  const [text, setText] = useState('')
  const [extracted, setExtracted] = useState<AnalyzeResult | null>(null)
  const [servings, setServings] = useState(2)
  const [result, setResult] = useState<Interpretation | null>(null)
  const [hideKcal] = useHideKcal()
  const [loading, setLoading] = useState(false)
  const [calculating, setCalculating] = useState(false)
  const [error, setError] = useState('')

  const onAnalyze = async () => {
    if (loading || calculating) return
    const content = text.trim()
    if (content.length < 6) {
      Taro.showToast({ title: '请粘贴完整的食谱文字', icon: 'none' })
      return
    }
    setLoading(true)
    setError('')
    setResult(null)
    try {
      const res = await analyzeText(content)
      setExtracted(res)
      setServings(res.servings || 2)
    } catch (error: unknown) {
      setError(errorMessage(error, '识别失败，请检查格式'))
      setExtracted(null)
    } finally {
      setLoading(false)
    }
  }

  const updateGrams = (index: number, value: string) => {
    if (!extracted) return
    const items = extracted.items.map((item, idx) =>
      idx === index ? { ...item, grams: value === '' ? null : Number(value) } : item
    )
    setExtracted({ ...extracted, items })
  }

  const onConfirm = async () => {
    if (!extracted || loading || calculating) return
    if (!extracted.items.length || extracted.items.some((item) => item.grams == null || !Number.isFinite(item.grams) || item.grams <= 0)) {
      setError('请为每项食材填写有效的正数克数'); return
    }
    setCalculating(true)
    setError('')
    try {
      const res = await confirmText({
        name: extracted.name,
        servings,
        items: extracted.items.map(({ name, grams, status }) => ({ name, grams, status })),
      })
      setResult(res)
    } catch (error: unknown) {
      setError(errorMessage(error, '计算失败，请稍后重试'))
    } finally {
      setCalculating(false)
    }
  }

  const reset = () => {
    if (loading || calculating) return
    setText('')
    setExtracted(null)
    setResult(null)
    setError('')
  }

  return (
    <View className={styles.page}>
      <View className={styles.header}>
        <View className='app-back' onClick={goBack}>‹ 返回</View>
        <Text className={styles.title}>文本食谱分析</Text>
        <Text className={styles.subtitle}>
          AI 辅助识别食材，确认后由程序估算营养
        </Text>
      </View>

      <Text className={styles.disclaimer}>AI 内容仅供参考，不构成医疗建议。主动发送的文本可能由模型服务商处理，请勿填写无关敏感信息。</Text>
      <View className={styles.card}>
        <Textarea
          className={styles.textarea}
          value={text}
          disabled={loading || calculating}
          placeholder="例如：西红柿炒鸡蛋。西红柿 200 克，鸡蛋 2 个，食用油 10 克……"
          placeholderClass={styles.placeholder}
          maxlength={2000}
          onInput={(e) => { setText(e.detail.value); setExtracted(null); setResult(null); setError('') }}
        />
        <View className={styles.actions}>
          {extracted && (
            <View className={styles.ghostBtn} onClick={reset}>
              清空
            </View>
          )}
          <View className={styles.primaryBtn} onClick={onAnalyze}>
            {loading ? '识别中…' : '识别食材'}
          </View>
        </View>
      </View>

      {error && <Text className={styles.error}>{error}</Text>}

      {extracted && !result && (
        <View className={styles.card}>
          <View className={styles.cardHead}>
            <Text className={styles.cardTitle}>{extracted.name || '识别结果'}</Text>
            <Text className={styles.cardHint}>第 1 步 · 确认食材</Text>
          </View>

          <Text className={styles.notice}>{extracted.notice}</Text>

          <View className={styles.servingsRow}>
            <Text className={styles.label}>份数</Text>
            <View className={styles.chipRow}>
              {SERVINGS.map((n) => (
                <Text
                  key={n}
                  className={classnames(styles.chip, servings === n && styles.chipActive)}
                  onClick={() => { if (!calculating) setServings(n) }}
                >
                  {n} 份
                </Text>
              ))}
            </View>
          </View>

          {extracted.items.map((item, idx) => (
            <View key={`${item.name}-${idx}`} className={styles.itemRow}>
              <View className={styles.itemMain}>
                <Text className={styles.itemName}>{item.name}</Text>
                <Text
                  className={classnames(
                    styles.itemStatus,
                    item.status === 'unresolved' && styles.itemUnresolved
                  )}
                >
                  {item.status === 'resolved'
                    ? '已匹配'
                    : item.status === 'assumed'
                      ? '按常备用量估算'
                      : '未匹配，不参与计算'}
                </Text>
              </View>
              <Input
                className={styles.gramsInput}
                disabled={calculating}
                type="number"
                value={item.grams == null ? '' : String(item.grams)}
                placeholder="克"
                placeholderClass={styles.placeholder}
                onInput={(e) => updateGrams(idx, e.detail.value)}
              />
            </View>
          ))}

          <View className={styles.primaryBtnWide} onClick={onConfirm}>
            {calculating ? '计算中…' : '确认并计算营养'}
          </View>
        </View>
      )}

      {result && (
        <View>
          <View className={styles.card}>
            <View className={styles.cardHead}>
              <Text className={styles.cardTitle}>{result.name}</Text>
              <Text className={styles.cardHint}>{servings} 份 · 每份</Text>
            </View>

            {!hideKcal && <View className={styles.kcalRow}>
              <Text className={styles.kcalValue}>{fmt(result.nutrition.kcal)}</Text>
              <Text className={styles.kcalUnit}>kcal</Text>
            </View>}

            <View className={styles.macroRow}>
              <Text className={styles.macro}>蛋白 {fmt(result.nutrition.protein, 'g')}</Text>
              <Text className={styles.macro}>脂肪 {fmt(result.nutrition.fat, 'g')}</Text>
              <Text className={styles.macro}>碳水 {fmt(result.nutrition.carbs, 'g')}</Text>
              <Text className={styles.macro}>钠 {fmt(result.nutrition.sodium, 'mg')}</Text>
            </View>

            <Text className={styles.coverage}>
              数据覆盖 {Math.round((result.nutrition.coverage || 0) * 100)}%
              {result.nutrition.coverage < 0.99 ? '（部分食材无成分数据）' : ''}
            </Text>

            {!hideKcal && result.flags.map((flag) => (
              <Text key={flag.code} className={styles.flag}>
                · {flag.detail}
              </Text>
            ))}
          </View>

          {hideKcal && <Text className={styles.disclaimer}>已隐藏热量及可能含热量数值的文字解读。</Text>}
          {!hideKcal && result.blocks.length > 0 && (
            <View className={styles.card}>
              <Text className={styles.cardTitle}>{result.ai_generated ? 'AI 辅助解读' : '规则解读'} · 仅供参考</Text>
              {result.blocks.map((block, idx) => (
                <Text key={idx} className={styles.block}>
                  {block.text}
                </Text>
              ))}
            </View>
          )}

          <Text className={styles.disclaimer}>{result.notice}</Text>
        </View>
      )}
    </View>
  )
}

const AuthorizedAnalyzePage: React.FC = () => <AuthGate><AnalyzePage /></AuthGate>

export default AuthorizedAnalyzePage
