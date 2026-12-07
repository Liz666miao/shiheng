import Taro from '@tarojs/taro'
import type { AgentCard, InterruptPayload, ResumeAnswer, WriteEntry } from './api'

const CACHE_KEY = 'shiheng:chat-cache:v1'
const SESSION_KEY = 'shiheng:agent_session'

export interface Bubble {
  id: number
  role: 'user' | 'assistant'
  content: string
  cards?: AgentCard[]
  toolCalls?: string[]
  aiGenerated?: boolean
  /** 流式回复进行中，仅用于渲染光标，不参与持久语义 */
  streaming?: boolean
  local?: boolean
}

export interface IngredientDraft {
  name: string
  grams: string
  ignored: boolean
  originalName: string
  originalGrams: number | null
}

export type RetryAction = { kind: 'send'; content: string } | { kind: 'answer'; payload: ResumeAnswer }

export interface Conversation {
  sessionId: string
  messages: Bubble[]
  pending: InterruptPayload | null
  ingredients: IngredientDraft[]
  servings: string
  meal: string
  entries: WriteEntry[]
  retry?: RetryAction
  error?: string
  updatedAt: number
}

export function prepareIngredientAnswer(ingredients: IngredientDraft[], servings: string, requireGrams = true):
  { ok: true; answer: ResumeAnswer } | { ok: false; message: string } {
  const count = Number(servings)
  if (!Number.isInteger(count) || count < 1 || count > 20) return { ok: false, message: '份数应为 1 到 20 的整数' }
  if (!ingredients.length) return { ok: false, message: '食材清单为空，请取消后重新输入' }
  // 删除保留原始名称、重量；即使全部忽略也不能发空数组导致服务端回退旧清单。
  const items = ingredients.map((item) => item.ignored
    ? { name: item.originalName, grams: item.originalGrams, status: 'ignored' }
    : { name: item.name.trim(), grams: item.grams.trim() === '' ? null : Number(item.grams) })
  const invalid = items.some((item) => item.status !== 'ignored' && (
    !item.name || item.name.length > 100 || (item.grams === null ? requireGrams : !Number.isFinite(item.grams) || item.grams < 0.1 || item.grams > 10000)
  ))
  if (invalid) return { ok: false, message: '请填写有效名称与克数（0.1—10000g）' }
  return { ok: true, answer: { items, servings: count } }
}

export function activeSession(): string {
  try {
    const value: unknown = Taro.getStorageSync(SESSION_KEY)
    return typeof value === 'string' ? value : ''
  } catch { return '' }
}

export function activateSession(id: string): void {
  try {
    if (id) Taro.setStorageSync(SESSION_KEY, id)
    else Taro.removeStorageSync(SESSION_KEY)
  } catch { /* 页面会显示缓存保存失败提示 */ }
}

function readCache(): Conversation[] {
  try {
    const value: unknown = Taro.getStorageSync(CACHE_KEY)
    if (!Array.isArray(value)) return []
    return value.filter((entry): entry is Conversation => {
      if (!entry || typeof entry !== 'object') return false
      const item = entry as Partial<Conversation>
      return typeof item.sessionId === 'string' && Array.isArray(item.messages)
        && item.messages.every((m) => typeof m.content === 'string' && typeof m.id === 'number' && (m.role === 'user' || m.role === 'assistant'))
        && Array.isArray(item.ingredients) && Array.isArray(item.entries)
        && typeof item.servings === 'string' && typeof item.meal === 'string'
    })
  } catch { return [] }
}

export function readConversation(id: string): Conversation | undefined {
  return readCache().find((item) => item.sessionId === id)
}

export function cachedConversations(): Conversation[] { return readCache() }

/** 只缓存本机见过的内容；限最近 20 个会话，避免小程序存储无限增长。 */
export function saveConversation(value: Conversation): boolean {
  if (!value.sessionId) return true
  try {
    const items = readCache().filter((item) => item.sessionId !== value.sessionId)
    Taro.setStorageSync(CACHE_KEY, [{ ...value, messages: value.messages.slice(-100) }, ...items].slice(0, 20))
    return true
  } catch { return false }
}
