import React, { useEffect, useRef, useState } from 'react'
import { View, Text, Input, Textarea, Button } from '@tarojs/components'
import Taro from '@tarojs/taro'
import classnames from 'classnames'
import styles from './index.module.scss'
import AuthGate from '@/components/AuthGate'
import {
  AgentCard,
  AgentChatResponse,
  AgentSession,
  InterruptPayload,
  ApiError,
  IDENTITY_CLEARED,
  ResumeAnswer,
  errorMessage,
  chatAgent,
  chatAgentStream,
  listSessions,
  resumeChat,
} from '@/services/api'
import { dishEmoji } from '@/utils/dish'

import { useHideKcal } from '@/utils/preferences'
import {
  Conversation, RetryAction, activeSession, activateSession,
  readConversation, saveConversation, cachedConversations, prepareIngredientAnswer,
} from '@/services/chat-cache'

const IS_H5 = process.env.TARO_ENV === 'h5'
const GREETING = '今天想吃什么？告诉我口味、时间或手头的食材，我们一起选一道合适的菜。也可以估算营养、记录一餐。'
const NO_CACHE = '本机没有这段对话的消息记录，暂时无法恢复原内容和确认卡。为避免混淆，请新建对话；历史索引不代表消息已同步。'
const QUICK_PROMPTS = ['清淡、20 分钟内', '有鸡蛋和番茄能做什么', '土豆炒五花肉', '帮我记一顿午餐']

function createConversation(id = ''): Conversation {
  return {
    sessionId: id, messages: [{ id: Date.now(), role: 'assistant', content: id ? NO_CACHE : GREETING, local: true }],
    pending: null, ingredients: [], servings: '1', meal: 'lunch', entries: [], updatedAt: Date.now(),
  }
}

const MEAL_LABELS: Record<string, string> = {
  breakfast: '早餐',
  lunch: '午餐',
  dinner: '晚餐',
  snack: '加餐',
}

function fmt(value: number | null | undefined, unit = ''): string {
  if (value == null) return '—'
  return `${Math.round(value * 10) / 10}${unit}`
}

const ChatPage: React.FC = () => {
  const [conversation, setConversation] = useState<Conversation>(() => {
    const id = activeSession()
    return readConversation(id) || createConversation(id)
  })
  const { sessionId, messages, pending, ingredients, servings, meal: draftMeal, entries: draftEntries } = conversation
  const [hideKcal] = useHideKcal()
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [sessions, setSessions] = useState<AgentSession[]>([])
  const [showHistory, setShowHistory] = useState(false)
  const [historyLoading, setHistoryLoading] = useState(false)
  const [historyError, setHistoryError] = useState('')
  const [cacheError, setCacheError] = useState(false)
  const [keyboardInset, setKeyboardInset] = useState(0)
  const [expandedTools, setExpandedTools] = useState<Record<number, boolean>>({})
  const [streamHint, setStreamHint] = useState('')
  const [liveTools, setLiveTools] = useState<string[]>([])
  const nextId = useRef(Date.now() + 1)
  const busy = useRef(false)
  const generation = useRef(0)
  const missingCache = Boolean(sessionId && messages.every((m) => m.local))
  const inputBlocked = sending || missingCache || Boolean(pending && pending.kind !== 'clarify')

  useEffect(() => {
    if (!missingCache) setCacheError(!saveConversation(conversation))
  }, [conversation, missingCache])

  useEffect(() => {
    if (!IS_H5 || typeof window === 'undefined' || !window.visualViewport) return
    const viewport = window.visualViewport
    const sync = () => {
      // 兼容只缩小 visual viewport 的移动浏览器，键盘打开时输入区不被遮住。
      const inset = Math.max(0, window.innerHeight - viewport.height - viewport.offsetTop)
      setKeyboardInset(inset > 100 ? inset : 0)
    }
    viewport.addEventListener('resize', sync)
    viewport.addEventListener('scroll', sync)
    return () => { viewport.removeEventListener('resize', sync); viewport.removeEventListener('scroll', sync) }
  }, [])

  useEffect(() => {
    const clear = () => {
      generation.current += 1
      busy.current = false
      setSending(false)
      setConversation(createConversation())
      setInput('')
      setSessions([])
      setShowHistory(false)
      setExpandedTools({})
    }
    Taro.eventCenter.on(IDENTITY_CLEARED, clear)
    return () => { generation.current += 1; Taro.eventCenter.off(IDENTITY_CLEARED, clear) }
  }, [])

  useEffect(() => {
    const timer = setTimeout(() => {
      Taro.pageScrollTo({ scrollTop: 999999, duration: 200 }).catch(() => {})
    }, 60)
    return () => clearTimeout(timer)
  }, [messages, sending, pending])

  const toggleTools = (id: number) => setExpandedTools((prev) => ({ ...prev, [id]: !prev[id] }))
  const setDraftMeal = (meal: string) => { if (!busy.current) setConversation((prev) => ({ ...prev, meal })) }
  const updateDraftEntry = (index: number, key: 'grams' | 'servings', value: string) => {
    setConversation((prev) => ({ ...prev, entries: prev.entries.map((entry, idx) => idx === index ? { ...entry, [key]: value } : entry) }))
  }
  const updateIngredient = (index: number, key: 'name' | 'grams' | 'ignored', value: string | boolean) => {
    if (busy.current) return
    setConversation((prev) => ({ ...prev, ingredients: prev.ingredients.map((item, idx) => idx === index ? { ...item, [key]: value } : item) }))
  }

  const pushAssistant = (res: AgentChatResponse) => {
    const nextPending = res.interrupt || null
    activateSession(res.session_id)
    setConversation((prev) => ({
      ...prev, sessionId: res.session_id, error: '', retry: undefined, updatedAt: Date.now(),
      messages: [...prev.messages, { id: nextId.current++, role: 'assistant', content: res.reply, cards: res.cards, toolCalls: res.tool_calls, aiGenerated: res.ai_generated }],
      pending: nextPending,
      ingredients: (nextPending?.items || []).map((item) => ({
        name: item.name, grams: item.grams == null ? '' : String(item.grams), ignored: item.status === 'ignored',
        originalName: item.name, originalGrams: item.grams ?? null,
      })),
      servings: String(nextPending?.servings || 1), meal: nextPending?.meal_type || 'lunch',
      entries: (nextPending?.entries || []).map((item) => ({ ...item })),
    }))
  }

  const execute = async (action: RetryAction, retry = false) => {
    if (busy.current || missingCache) return
    busy.current = true
    setSending(true)
    setStreamHint('')
    setLiveTools([])
    setConversation((prev) => ({ ...prev, error: '', retry: undefined }))
    const version = generation.current
    let streamId: number | null = null
    try {
      let res: AgentChatResponse | null = null
      if (action.kind === 'answer') res = await resumeChat(sessionId, action.payload)
      else {
        // 重试不再追加用户消息，也不把同一条消息再次装进 history。
        const source = retry ? messages.slice(0, -1) : messages
        const history = source.filter((m) => !m.local).slice(-6).map((m) => ({ role: m.role, content: m.content }))
        const id = nextId.current++
        streamId = id
        let received = false
        const appendDelta = (text: string) => {
          if (version !== generation.current) return
          setConversation((prev) => {
            const exists = prev.messages.some((m) => m.id === id)
            if (!exists) {
              return {
                ...prev,
                messages: [...prev.messages, { id, role: 'assistant', content: text, streaming: true }],
              }
            }
            return {
              ...prev,
              messages: prev.messages.map((m) => (m.id === id ? { ...m, content: m.content + text } : m)),
            }
          })
        }
        try {
          await chatAgentStream(
            { message: action.content, session_id: sessionId || undefined, history },
            {
              onStatus: (label) => {
                if (version !== generation.current) return
                setStreamHint(label)
                setLiveTools([])
              },
              onTool: (label) => {
                if (version !== generation.current) return
                setStreamHint(label)
                setLiveTools((prev) => (prev.includes(label) ? prev : [...prev, label]))
              },
              onDelta: (text) => {
                received = true
                appendDelta(text)
              },
              onResult: (result) => { res = result },
            }
          )
        } catch (error) {
          if (version !== generation.current) return
          setConversation((prev) => ({ ...prev, messages: prev.messages.filter((m) => m.id !== id) }))
          streamId = null
          // 未收到任何增量时才回退到旧版非流式接口，避免重复出话。
          if (received) throw error
          res = await chatAgent({ message: action.content, session_id: sessionId || undefined, history })
        }
      }
      if (version !== generation.current) return
      if (streamId != null) {
        const doneId = streamId
        setConversation((prev) => ({ ...prev, messages: prev.messages.filter((m) => m.id !== doneId) }))
        streamId = null
      }
      if (res) pushAssistant(res)
    } catch (error: unknown) {
      if (version !== generation.current) return
      const expired = error instanceof ApiError && error.code === 'SESSION_EXPIRED'
      setConversation((prev) => ({
        ...prev, error: errorMessage(error, '未能完成请求，请重试。'),
        retry: expired ? undefined : action,
        pending: expired ? null : prev.pending,
      }))
    } finally {
      if (version === generation.current) {
        busy.current = false
        setSending(false)
        setStreamHint('')
        setLiveTools([])
      }
    }
  }

  const send = (text?: string) => {
    const content = (text ?? input).trim()
    if (!content || inputBlocked || busy.current || conversation.error) return
    setConversation((prev) => ({ ...prev, messages: [...prev.messages, { id: nextId.current++, role: 'user', content }] }))
    setInput('')
    void execute(pending ? { kind: 'answer', payload: { text: content } } : { kind: 'send', content })
  }

  const editFailedMessage = () => {
    const action = conversation.retry
    const text = action?.kind === 'send' ? action.content : action?.payload.text
    if (!text || busy.current) return
    setInput(text)
    setConversation((prev) => ({ ...prev, error: '', retry: undefined,
      messages: prev.messages[prev.messages.length - 1]?.role === 'user' ? prev.messages.slice(0, -1) : prev.messages,
    }))
  }

  const answer = (payload: ResumeAnswer) => {
    if (busy.current || !sessionId) return
    void execute({ kind: 'answer', payload })
  }

  const submitIngredients = () => {
    const result = prepareIngredientAnswer(ingredients, servings, (pending?.options || []).includes('确认并计算'))
    if (!result.ok) { Taro.showToast({ title: result.message, icon: 'none' }); return }
    answer(result.answer)
  }

  const submitWrite = () => {
    if (!pending) return
    if (!draftEntries.length || draftEntries.some((entry) => {
      const amount = Number(entry.recipe_id ? entry.servings ?? 1 : entry.grams)
      return !Number.isFinite(amount) || amount <= 0 || (!entry.recipe_id && !entry.food_name?.trim())
    })) {
      Taro.showToast({ title: '请填写有效名称和正数份量', icon: 'none' }); return
    }
    const entries = draftEntries.map((entry) => entry.recipe_id
      ? { recipe_id: entry.recipe_id, servings: Number(entry.servings ?? 1) }
      : { food_name: entry.food_name?.trim(), grams: Number(entry.grams) })
    answer({ meal_type: draftMeal, entries, idem_key: pending.idem_key })
  }

  const resetSession = async () => {
    if (busy.current) return
    if (pending) {
      const res = await Taro.showModal({ title: '开始新对话？', content: '当前未确认内容不会写入餐盘，本机草稿保留在原会话中。', confirmText: '新对话' })
      if (!res.confirm || busy.current) return
    }
    generation.current += 1
    activateSession('')
    setConversation(createConversation())
    setInput('')
    setShowHistory(false)
    setExpandedTools({})
  }

  const loadHistory = async () => {
    if (historyLoading) return
    const version = generation.current
    setHistoryLoading(true)
    setHistoryError('')
    const local = cachedConversations().map((item) => ({
      session_id: item.sessionId, title: item.messages.find((m) => m.role === 'user')?.content.slice(0, 24) || '本机会话',
      summary: '', updated_at: new Date(item.updatedAt).toISOString(),
    }))
    setSessions(local)
    try {
      const res = await listSessions()
      if (version === generation.current) setSessions([...res.sessions, ...local.filter((item) => !res.sessions.some((s) => s.session_id === item.session_id))])
    } catch (error: unknown) {
      if (version === generation.current) setHistoryError(errorMessage(error, '历史索引加载失败，可查看本机缓存。'))
    } finally { setHistoryLoading(false) }
  }
  const openHistory = () => {
    if (busy.current) return
    setShowHistory(!showHistory)
    if (!showHistory) void loadHistory()
  }
  const switchSession = (item: AgentSession) => {
    if (busy.current) return
    generation.current += 1
    activateSession(item.session_id)
    setConversation(readConversation(item.session_id) || createConversation(item.session_id))
    setInput('')
    setShowHistory(false)
    setExpandedTools({})
  }

  const goDetail = (id?: number) => {
    if (!id) return
    Taro.navigateTo({ url: `/pages/recipe/index?id=${id}` })
  }

  const renderCard = (card: AgentCard, index: number) => {
    const key = `${card.type || 'recipe'}-${card.recipe_id || index}-${index}`

    if (card.type === 'diary_saved') {
      return (
        <View key={key} className={styles.card}>
          <Text className={styles.cardTitle}>
            已记入{MEAL_LABELS[card.meal_type || ''] || '餐盘'}
          </Text>
          <Text className={styles.cardMeta}>可以到「餐盘」页查看今天的汇总。</Text>
        </View>
      )
    }

    if (card.type === 'nutrition') {
      return (
        <View key={key} className={styles.card} onClick={() => goDetail(card.recipe_id)}>
          <View className={styles.cardHead}>
            <Text className={styles.cardTitle}>{card.name || '营养结果'}</Text>
            <Text className={styles.cardBadge}>{card.basis || '每份'}</Text>
          </View>
          {!hideKcal && <View className={styles.kcalRow}>
            <Text className={styles.kcalValue}>{fmt(card.nutrition?.kcal)}</Text>
            <Text className={styles.kcalUnit}>kcal</Text>
          </View>}
          <View className={styles.macroRow}>
            <Text className={styles.macro}>蛋白 {fmt(card.nutrition?.protein, 'g')}</Text>
            <Text className={styles.macro}>脂肪 {fmt(card.nutrition?.fat, 'g')}</Text>
            <Text className={styles.macro}>碳水 {fmt(card.nutrition?.carbs, 'g')}</Text>
          </View>
          {(card.warnings || card.nutrition?.warnings || []).map((warning, index) => (
            <Text key={`warning-${index}`} className={styles.flag}>· {warning}</Text>
          ))}
          {(card.flags || []).map((flag) => (
            <Text key={flag.code} className={styles.flag}>
              · {flag.detail}
            </Text>
          ))}
        </View>
      )
    }

    if (card.type === 'composed') {
      const items = card.ingredients || []
      const warnings = card.nutrition?.warnings || []
      return (
        <View key={key} className={styles.card}>
          <View className={styles.cardHead}>
            <Text className={styles.cardTitle}>{card.name || '组合菜'}</Text>
            <Text className={styles.cardBadge}>AI 组合</Text>
          </View>
          <Text className={styles.cardMeta}>
            {[card.category, card.minutes ? `${card.minutes} 分钟` : '', card.servings ? `${card.servings} 人份` : '']
              .filter(Boolean).join(' · ')}
          </Text>
          {!hideKcal && (
            <View className={styles.kcalRow}>
              <Text className={styles.kcalValue}>{fmt(card.nutrition?.kcal)}</Text>
              <Text className={styles.kcalUnit}>kcal</Text>
            </View>
          )}
          <View className={styles.macroRow}>
            <Text className={styles.macro}>蛋白 {fmt(card.nutrition?.protein, 'g')}</Text>
            <Text className={styles.macro}>脂肪 {fmt(card.nutrition?.fat, 'g')}</Text>
            <Text className={styles.macro}>碳水 {fmt(card.nutrition?.carbs, 'g')}</Text>
          </View>
          {card.reason ? <Text className={styles.cardReason}>{card.reason}</Text> : null}
          {items.length > 0 && (
            <View className={styles.composeBlock}>
              <Text className={styles.composeLabel}>食材</Text>
              <Text className={styles.composeItems}>
                {items.map((item) => `${item.name} ${Math.round(item.grams)}g`).join('、')}
              </Text>
            </View>
          )}
          {(card.steps || []).length > 0 && (
            <View className={styles.composeBlock}>
              <Text className={styles.composeLabel}>做法</Text>
              {(card.steps || []).slice(0, 8).map((step, stepIndex) => (
                <Text key={stepIndex} className={styles.composeStep}>{stepIndex + 1}. {step}</Text>
              ))}
            </View>
          )}
          {warnings.map((warning, warningIndex) => (
            <Text key={`warning-${warningIndex}`} className={styles.flag}>· {warning}</Text>
          ))}
        </View>
      )
    }

    return (
      <View key={key} className={styles.card} onClick={() => goDetail(card.recipe_id)}>
        <View className={styles.cardTop}>
          <View className={styles.cardThumb}>
            <Text className={styles.cardEmoji}>{dishEmoji(card.name || '')}</Text>
          </View>
          <View className={styles.cardMain}>
            <View className={styles.cardHead}>
              <Text className={styles.cardTitle}>{card.name}</Text>
              {!hideKcal && card.nutrition?.kcal != null && (
                <Text className={styles.cardKcal}>{Math.round(card.nutrition.kcal)} kcal</Text>
              )}
            </View>
            <Text className={styles.cardMeta}>
              {card.minutes ? `${card.minutes} 分钟` : ''}
              {card.coverage != null ? ` · 主料覆盖 ${Math.round(card.coverage * 100)}%` : ''}
            </Text>
          </View>
        </View>

        {card.reason ? <Text className={styles.cardReason}>{card.reason}</Text> : null}

        {card.have && card.have.length > 0 && (
          <Text className={styles.cardHave}>已有：{card.have.join('、')}</Text>
        )}
        {card.missing && card.missing.length > 0 && (
          <Text className={styles.cardMissing}>还缺：{card.missing.slice(0, 4).join('、')}</Text>
        )}
        {(card.substitutes || []).slice(0, 2).map((s) => (
          <Text key={s.missing} className={styles.cardSwap}>
            {s.missing} 可用 {s.options.slice(0, 2).join(' / ')} 替代
          </Text>
        ))}
      </View>
    )
  }

  const renderInterrupt = (payload: InterruptPayload) => {
    if (payload.kind === 'clarify') {
      return (
        <View className={styles.interrupt}>
          <Text className={styles.interruptTitle}>{payload.question}</Text>
          <View className={styles.optionRow}>
            {(payload.options || []).filter((opt) => !/跳过/.test(opt)).map((opt) => (
              <Button key={opt} className={styles.optionChip} disabled={sending ? true : undefined} onClick={() => answer({ text: opt })}>
                {opt}
              </Button>
            ))}
          </View>
          <Text className={styles.interruptHint}>也可以直接在下方输入回答</Text>
          <Button className={styles.textAction} disabled={sending ? true : undefined} onClick={() => answer({ skip: true })}>跳过，先按已有信息继续</Button>
        </View>
      )
    }

    if (payload.kind === 'confirm_ingredients') {
      return (
        <View className={styles.interrupt}>
          <Text className={styles.stepLabel}>确认食材</Text>
          <Text className={styles.interruptTitle}>{payload.question}</Text>
          <Text className={styles.interruptHint}>名称与克数可直接修改。删除项不参与计算，原重量仍计入数据覆盖率。</Text>
          {ingredients.map((item, index) => (
            <View key={index} className={classnames(styles.ingredientRow, item.ignored && styles.ignoredRow)}>
              <View className={styles.ingredientFields}>
                <Input className={styles.nameInput} value={item.name} disabled={sending || item.ignored}
                  maxlength={80} placeholder='食材名称' onInput={(e) => updateIngredient(index, 'name', e.detail.value)} />
                <View className={styles.writeInputBox}>
                  <Input className={styles.writeInput} type='digit' value={item.grams} disabled={sending || item.ignored}
                    placeholder='克数' onInput={(e) => updateIngredient(index, 'grams', e.detail.value)} />
                  <Text className={styles.writeUnit}>g</Text>
                </View>
              </View>
              <View className={styles.ingredientFoot}>
                <Text className={styles.interruptHint}>{item.ignored ? '已忽略，保留原重量' : payload.items?.[index]?.status === 'unresolved' ? '未匹配，请修改名称后确认' : '按实际食用量填写'}</Text>
                <Button className={styles.textAction} disabled={sending ? true : undefined} onClick={() => updateIngredient(index, 'ignored', !item.ignored)}>{item.ignored ? '恢复' : '删除'}</Button>
              </View>
            </View>
          ))}
          <View className={styles.writeRow}>
            <Text className={styles.itemName}>这些食材共做几份</Text>
            <View className={styles.writeInputBox}>
              <Input className={styles.writeInput} type='digit' value={servings} disabled={sending}
                onInput={(e) => setConversation((prev) => ({ ...prev, servings: e.detail.value }))} />
              <Text className={styles.writeUnit}>份</Text>
            </View>
          </View>
          <View className={styles.actionRow}>
            <Button className={styles.primaryAction} disabled={sending ? true : undefined} onClick={submitIngredients}>确认并继续</Button>
            <Button className={styles.ghostAction} disabled={sending ? true : undefined} onClick={() => answer({ cancel: true })}>取消</Button>
          </View>
        </View>
      )
    }

    if (payload.kind === 'confirm_write') {
      return (
        <View className={styles.interrupt}>
          <Text className={styles.interruptTitle}>{payload.question}</Text>
          <Text className={styles.interruptMeta}>{payload.date} · 可改餐次和份量</Text>

          <View className={styles.writeMealRow}>
            {Object.entries(MEAL_LABELS).map(([key, label]) => (
              <Text
                key={key}
                className={
                  draftMeal === key ? styles.writeMealChipActive : styles.writeMealChip
                }
                onClick={() => setDraftMeal(key)}
              >
                {label}
              </Text>
            ))}
          </View>

          {draftEntries.map((entry, idx) => (
            <View key={idx} className={styles.writeRow}>
              <Text className={styles.itemName}>{entry.name || entry.food_name || '菜谱'}</Text>
              {entry.recipe_id ? (
                <View className={styles.writeInputBox}>
                  <Input
                    className={styles.writeInput}
                    disabled={sending}
                    type="digit"
                    value={String(entry.servings ?? 1)}
                    onInput={(e) => updateDraftEntry(idx, 'servings', e.detail.value)}
                  />
                  <Text className={styles.writeUnit}>份</Text>
                </View>
              ) : (
                <View className={styles.writeInputBox}>
                  <Input
                    className={styles.writeInput}
                    disabled={sending}
                    type="number"
                    value={String(entry.grams ?? 100)}
                    onInput={(e) => updateDraftEntry(idx, 'grams', e.detail.value)}
                  />
                  <Text className={styles.writeUnit}>g</Text>
                </View>
              )}
            </View>
          ))}

          <View className={styles.actionRow}>
            <Button className={styles.primaryAction} disabled={sending ? true : undefined} onClick={submitWrite}>
              确认记录
            </Button>
            <Button className={styles.ghostAction} disabled={sending ? true : undefined} onClick={() => answer({ cancel: true })}>
              取消
            </Button>
          </View>
        </View>
      )
    }

    return null
  }

  return (
    <View className={styles.page}>
      <View className={styles.header}>
        <View className={styles.headerMain}>
          <View className={styles.headerAvatar}>衡</View>
          <View>
            <Text className={styles.headerTitle}>食衡 AI</Text>
            <Text className={styles.headerSub}>选菜 · 算营养 · 记餐盘</Text>
          </View>
        </View>
        <View className={styles.headerActions}>
          <Text className={styles.headerLink} onClick={openHistory}>
            历史
          </Text>
          <Text className={styles.headerLink} onClick={resetSession}>
            新对话
          </Text>
        </View>
      </View>

      {showHistory && (
        <View className={styles.historyPanel}>
          <Text className={styles.interruptHint}>仅恢复本机缓存消息，最多保留最近 20 个会话。</Text>
          {historyLoading && <Text className={styles.historyEmpty}>正在加载历史索引…</Text>}
          {historyError && <View className={styles.errorPanel}><Text>{historyError}</Text><Button className={styles.textAction} onClick={loadHistory}>重新加载</Button></View>}
          {!historyLoading && sessions.length === 0 ? (
            <Text className={styles.historyEmpty}>还没有历史会话</Text>
          ) : (
            sessions.map((item) => (
              <View
                key={item.session_id}
                className={styles.historyItem}
                onClick={() => switchSession(item)}
              >
                <Text className={styles.historyTitle}>{item.session_id === sessionId ? '当前 · ' : ''}{item.title || '未命名会话'}</Text>
                <Text className={styles.historyMeta}>
                  {readConversation(item.session_id) ? '本机缓存 · ' : '仅历史索引 · '}
                  {item.updated_at ? item.updated_at.slice(5, 16).replace('T', ' ') : ''}
                  {item.summary ? ` · ${item.summary.slice(0, 24)}` : ''}
                </Text>
              </View>
            ))
          )}
        </View>
      )}

      <View className={styles.msgList}>
        {cacheError && <Text className={styles.interruptHint}>本机存储空间不足，本次消息可能无法在下次恢复。</Text>}
        {missingCache && <Button className={styles.ghostAction} onClick={resetSession}>新建对话</Button>}
        {messages.map((m) => (
          <View
            key={m.id}
            className={m.role === 'user' ? styles.rowUser : styles.rowAssistant}
          >
            {m.role === 'assistant' && <View className={styles.avatar}>衡</View>}
            <View className={m.role === 'user' ? styles.bubbleUser : styles.bubbleAssistant}>
              <Text className={styles.text}>
                {m.content}
                {m.streaming && sending ? '▍' : ''}
              </Text>

              {m.role === 'assistant' && m.toolCalls && m.toolCalls.length > 0 && (
                <View>
                  <View className={styles.toolToggle} onClick={() => toggleTools(m.id)}>
                    <Text className={styles.toolToggleText}>
                      执行过程 · {Array.from(new Set(m.toolCalls)).length} 步
                    </Text>
                    <Text className={styles.toolToggleAction}>
                      {expandedTools[m.id] ? '收起' : '展开'}
                    </Text>
                  </View>
                  {expandedTools[m.id] && (
                    <View className={styles.toolList}>
                      {Array.from(new Set(m.toolCalls)).map((tool) => (
                        <Text key={tool} className={styles.toolItem}>
                          {tool}
                        </Text>
                      ))}
                    </View>
                  )}
                </View>
              )}

              {m.role === 'assistant' && m.cards && m.cards.length > 0 && (
                <View className={styles.cardList}>
                  {m.cards.map((card, idx) => renderCard(card, idx))}
                </View>
              )}

              {m.role === 'assistant' && !m.local && (
                <Text className={styles.aiHint}>{m.aiGenerated ? 'AI 辅助生成' : '规则处理'} · 数值由程序计算</Text>
              )}
            </View>
          </View>
        ))}

        {messages.length === 1 && !sessionId && !pending && !sending && (
          <View className={styles.starter}>
            <Text className={styles.starterHint}>可以这样说</Text>
            <View className={styles.starterGrid}>
              {QUICK_PROMPTS.map((p) => (
                <Button key={p} className={styles.starterCard} onClick={() => send(p)}>
                  <Text className={styles.starterText}>{p}</Text>
                </Button>
              ))}
            </View>
          </View>
        )}

        {pending && renderInterrupt(pending)}
        {conversation.error && !sending && (
          <View className={styles.errorPanel}>
            <Text className={styles.interruptTitle}>本次未完成</Text>
            <Text className={styles.interruptHint}>{conversation.error}</Text>
            <Text className={styles.interruptHint}>若刚才正在记录餐盘，请先检查记录；网络超时不代表服务端未处理。</Text>
            <View className={styles.actionRow}>
              {conversation.retry && <Button className={styles.primaryAction} onClick={() => conversation.retry && execute(conversation.retry, true)}>重试本次请求</Button>}
              {(conversation.retry?.kind === 'send' || (conversation.retry?.kind === 'answer' && conversation.retry.payload.text)) && <Button className={styles.ghostAction} onClick={editFailedMessage}>修改输入</Button>}
              <Button className={styles.ghostAction} onClick={resetSession}>新对话</Button>
            </View>
          </View>
        )}

        {sending && (
          <View className={styles.rowAssistant}>
            <View className={styles.avatar}>衡</View>
            <View className={styles.bubbleAssistant}>
              <Text className={styles.typing}>{streamHint || '正在处理…'}</Text>
              {liveTools.length > 1 && (
                <Text className={styles.interruptHint}>
                  已完成：{liveTools.slice(0, -1).join('、')}
                </Text>
              )}
            </View>
          </View>
        )}
      </View>

      <View className={classnames(styles.inputBar, IS_H5 && styles.inputBarH5)} style={keyboardInset ? { bottom: `${keyboardInset}px` } : undefined}>
        <Text className={styles.safetyNotice}>AI 助手 · 内容仅供参考，不构成医疗建议</Text>
        <View className={styles.composerRow}>
          <Textarea
            className={styles.input}
            value={input}
            disabled={inputBlocked || Boolean(conversation.error)}
            placeholder={sending ? '正在处理，请稍候…' : missingCache ? '请新建对话开始' : conversation.error ? '请先重试，或新建对话' : pending && pending.kind !== 'clarify' ? '请先确认或取消上方内容' : pending ? '输入你的回答…' : '说说想吃什么，或记下这一餐…'}
            placeholderClass={styles.placeholder}
            autoHeight fixed maxlength={1000} cursorSpacing={24} confirmType='send'
            onInput={(e) => setInput(e.detail.value)}
            onConfirm={() => send()}
          />
          <Button className={styles.sendBtn}
            disabled={(inputBlocked || !input.trim() || Boolean(conversation.error)) ? true : undefined} onClick={() => send()}>
            {sending ? '处理中' : '发送'}
          </Button>
        </View>
        <Text className={styles.inputHint}>发送的文本可能由模型处理，请勿填写无关敏感信息</Text>
      </View>
    </View>
  )
}

const AuthorizedChatPage: React.FC = () => <AuthGate><ChatPage /></AuthGate>

export default AuthorizedChatPage
