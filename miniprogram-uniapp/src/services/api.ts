import { clearToken, emitAuthRequired, getConsent, hasLoginSession, readToken, saveToken } from '@/services/auth'

// 编译时通过 VITE_API_BASE_URL 覆盖；默认仅连接本机开发服务。
const BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '')
export const IDENTITY_CLEARED = 'shiheng:identity-cleared'
let identityVersion = 0
let loginPromise: Promise<void> | null = null

export type ApiErrorCode = 'NETWORK' | 'AUTH' | 'AUTH_REQUIRED' | 'VALIDATION' | 'SESSION_EXPIRED' | 'SERVER' | 'HTTP' | 'CANCELLED'
export class ApiError extends Error {
  constructor(message: string, public readonly code: ApiErrorCode, public readonly status = 0) {
    super(message)
    this.name = 'ApiError'
  }
}

export function errorMessage(error: unknown, fallback = '操作失败，请稍后重试'): string {
  // 只展示本层生成的安全文案，不将服务端堆栈或底层网络错误直接呈现。
  return error instanceof ApiError ? error.message : fallback
}

/** 清除身份和本机对话，不删除服务端数据、显示偏好或隐私授权决定。 */
export function clearLocalIdentity(): void {
  identityVersion += 1
  loginPromise = null
  clearToken()
  const keys = ['shiheng:agent_session', 'shiheng:chat-cache:v1']
  keys.forEach((key) => uni.removeStorageSync(key))
  uni.$emit(IDENTITY_CLEARED)
}

export interface NutritionInfo {
  kcal: number | null
  protein: number | null
  fat: number | null
  carbs: number | null
  fiber: number | null
  sodium: number | null
  vitamin_a?: number | null
  vitamin_b1?: number | null
  vitamin_b2?: number | null
  vitamin_c?: number | null
  vitamin_e?: number | null
  calcium?: number | null
  iron?: number | null
  zinc?: number | null
  selenium?: number | null
  potassium?: number | null
  coverage: number
  warnings: string[]
}

export interface RecipeBrief {
  id: number
  name: string
  category: string
  cuisine: string
  tags: string[]
  minutes: number
  difficulty: string
  servings: number
  image_url: string
  description: string
  ai_generated?: boolean
  reason_source?: string
  nutrition: NutritionInfo | null
}

export interface IngredientItem {
  name: string
  amount: number
  unit: string
}

export interface RecipeDetail extends RecipeBrief {
  steps: string[]
  ingredients: IngredientItem[]
}

export interface RecommendRequest {
  taste?: string
  cuisine?: string
  category?: string
  max_minutes?: number
  ingredients_have?: string[]
  exclude?: string[]
  exclude_ids?: number[]
  top_k?: number
  use_llm?: boolean
}

export interface EnergyRequest {
  gender: 'male' | 'female'
  age: number
  height_cm: number
  weight_kg: number
  activity: ActivityLevel
  goal: Goal
}

export type ActivityLevel = 'sedentary' | 'light' | 'moderate' | 'active' | 'very_active'
export type Goal = 'lose' | 'maintain' | 'gain' | 'control_sugar'

export interface EnergyTargets {
  bmi: number | null
  bmr: number | null
  tdee: number | null
  activity_factor: number | null
  kcal: number | null
  kcal_raw?: number | null
  protein_g: number | null
  fat_g: number | null
  carbs_g: number | null
  fiber_g: number | null
  restricted: boolean
  reason: string
  browse_only?: boolean
  floor_conflict?: boolean
  floor_reason?: string
  options?: Array<{ key: 'adjust' | 'browse'; label: string; desc: string }>
}

export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
}

export interface ChatResponse {
  reply: string
  conditions: Record<string, unknown>
  recipes: RecipeBrief[]
  need_clarify: boolean
  llm_ready: boolean
}

export interface ExtractedItem {
  name: string
  grams: number | null
  status?: string
  raw?: string
}

export interface WriteEntry {
  recipe_id?: number | null
  name?: string
  food_name?: string
  grams?: number | string | null
  servings?: number | string
}

export interface ResumeAnswer {
  text?: string
  skip?: boolean
  cancel?: boolean
  items?: ExtractedItem[]
  servings?: number
  entries?: WriteEntry[]
  meal_type?: string
  idem_key?: string
}

export interface Interpretation {
  ai_generated: boolean
  name?: string
  nutrition: NutritionInfo
  compare: Record<string, unknown>
  flags: Array<{ code: string; label: string; detail: string }>
  blocks: Array<{ text: string; used_fields: string[] }>
  notice: string
}

export interface AnalyzeResult {
  name: string
  servings: number
  items: ExtractedItem[]
  unresolved: ExtractedItem[]
  assumed: ExtractedItem[]
  confirmed: boolean
  notice: string
}

export interface DiaryStats {
  logged_days: number
  avg_kcal: number | null
  series: Array<{ date: string; totals: NutritionInfo }>
}

export interface FeedbackState {
  recipe_id: number
  favorite: boolean
  disliked: boolean
  cooked: boolean
  rating: number | null
}

export interface InterruptPayload {
  kind: 'clarify' | 'confirm_ingredients' | 'confirm_write'
  question: string
  options?: string[]
  items?: Array<{ name: string; grams?: number | null; status?: string; raw?: string }>
  entries?: WriteEntry[]
  meal_type?: string
  date?: string
  idem_key?: string
  servings?: number
  round?: number
}

export interface AgentCard {
  type?: string
  recipe_id?: number
  name?: string
  minutes?: number
  category?: string
  servings?: number
  description?: string
  ingredients?: Array<{ name: string; grams: number }>
  steps?: string[]
  reason_source?: string
  ai_generated?: boolean
  reason?: string
  basis?: string
  warnings?: string[]
  used_fields?: string[]
  nutrition?: NutritionInfo
  flags?: Array<{ code: string; label: string; detail: string }>
  have?: string[]
  missing?: string[]
  coverage?: number
  substitutes?: Array<{ missing: string; options: string[] }>
  meal_type?: string
  entries?: WriteEntry[]
}

export interface AgentSession {
  session_id: string
  title: string
  summary: string
  updated_at: string
}

export interface AgentChatResponse {
  session_id: string
  reply: string
  intent: string
  cards: AgentCard[]
  conditions: Record<string, unknown>
  need_clarify: boolean
  llm_ready: boolean
  ai_generated: boolean
  tool_calls: string[]
  trace_id: string
  verify: { pass?: boolean; issues?: string[] }
  interrupt: InterruptPayload | null
  finished: boolean
}

export interface ProfileData {
  gender: 'male' | 'female'
  age: number
  height_cm: number
  weight_kg: number
  activity: ActivityLevel
  goal: Goal
  allergy_codes: string[]
  dislikes: string[]
  diet_type: 'normal' | 'vegetarian' | 'vegan'
  spice_level: number
  max_minutes: number
  cookware: string[]
  cuisine?: string
  special_flags: string[]
  bmi?: number | null
  targets?: EnergyTargets
  tags?: Record<string, unknown>
  allergy_options?: Array<{ code: string; label: string }>
  target_mode?: 'auto' | 'browse'
}

export interface DiaryEntry {
  id: number
  date: string
  meal_type: string
  recipe_id: number | null
  food_name: string
  grams: number | null
  servings: number
  nutrition: NutritionInfo
}

export interface DaySummary {
  date: string
  entries: DiaryEntry[]
  by_meal: Record<string, DiaryEntry[]>
  totals: NutritionInfo
  targets: EnergyTargets
  compare: { kcal_ratio?: number | null; balance?: string }
  restricted: boolean
}

export interface ParsedFood {
  raw: string
  food_name: string
  grams: number
  estimated: boolean
  matched: boolean
  nutrition: NutritionInfo | null
}

export interface MatchItem {
  recipe_id: number
  name: string
  category: string
  minutes: number
  difficulty: string
  have: string[]
  missing: string[]
  core_missing: string[]
  seasoning_missing: string[]
  coverage: number
  substitutes: Array<{ missing: string; options: string[] }>
}

type RequestOptions = { method?: 'GET' | 'POST' | 'PUT' | 'DELETE'; data?: object }

async function transport<T>(path: string, options: RequestOptions = {}, token = ''): Promise<T> {
  let res: { statusCode: number; data: unknown }
  try {
    res = await new Promise<{ statusCode: number; data: unknown }>((resolve, reject) => {
      uni.request({
        url: `${BASE_URL}${path}`,
        method: (options.method || 'GET') as any,
        data: options.data,
        timeout: 90000,
        header: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
        success: (result) => resolve({ statusCode: result.statusCode, data: result.data }),
        fail: reject,
      })
    })
  } catch {
    throw new ApiError('连接中断或等待超时，请检查网络后重试。', 'NETWORK')
  }
  if (res.statusCode >= 200 && res.statusCode < 300) return res.data as T
  const status = res.statusCode
  if (status === 401) throw new ApiError('登录已失效，请重试登录。', 'AUTH', status)
  if (path === '/api/v1/chat/resume' && (status === 404 || status === 409)) {
    throw new ApiError('会话状态已失效，请新建对话重新提交。', 'SESSION_EXPIRED', status)
  }
  if (status === 400 || status === 422) throw new ApiError('内容未能处理，请检查名称、用量和份数后重试。', 'VALIDATION', status)
  if (status === 403) throw new ApiError('当前操作不可用，请检查登录状态。', 'AUTH', status)
  if (status === 429) throw new ApiError('请求较多，请稍后再试。', 'HTTP', status)
  if (status >= 500) throw new ApiError('服务暂时不可用，请稍后重试。', 'SERVER', status)
  throw new ApiError(status === 404 ? '内容不存在或已被移除。' : '请求未完成，请稍后重试。', 'HTTP', status)
}

/** 登录直连 transport，避免 request → ensureLogin 的递归；并发共用一次登录。 */
export function ensureLogin(): Promise<void> {
  if (getConsent() !== 'agreed') {
    return Promise.reject(new ApiError('请先阅读并同意隐私保护指引。', 'AUTH_REQUIRED'))
  }
  if (readToken()) return Promise.resolve()
  if (loginPromise) return loginPromise
  const version = identityVersion
  const task = (async () => {
    let code = ''
    if (process.env.UNI_PLATFORM === 'mp-weixin') {
      try {
        code = await new Promise<string>((resolve, reject) => {
          uni.login({
            provider: 'weixin',
            success: (result) => resolve(result.code || ''),
            fail: reject,
          })
        })
      } catch {
        throw new ApiError('微信登录暂时不可用，请重试。', 'AUTH')
      }
    }
    // H5 空 code 仅在服务端未配置微信时合法，不使用伪造 local token。
    const data = await transport<{ token: string }>('/api/v1/auth/wx-login', { method: 'POST', data: { code } })
    if (version !== identityVersion) throw new ApiError('本机身份已清除，请重新操作。', 'CANCELLED')
    if (!data.token || typeof data.token !== 'string') throw new ApiError('登录未完成，请重试。', 'AUTH')
    saveToken(data.token)
  })()
  loginPromise = task
  void task.finally(() => { if (loginPromise === task) loginPromise = null }).catch(() => {})
  return task
}

function publicRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  return transport<T>(path, options)
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const version = identityVersion
  if (!hasLoginSession()) {
    emitAuthRequired('required')
    throw new ApiError('请先完成登录授权。', 'AUTH_REQUIRED')
  }
  const token = readToken()
  try {
    const result = await transport<T>(path, options, token)
    if (version !== identityVersion) throw new ApiError('本机身份已清除，请重新操作。', 'CANCELLED')
    return result
  } catch (error: unknown) {
    if (!(error instanceof ApiError) || error.status !== 401 || version !== identityVersion) throw error
    // 另一个并发请求可能已换好令牌，不再删除它。
    if (readToken() === token) clearToken()
    try {
      await ensureLogin()
    } catch (loginError: unknown) {
      if (version === identityVersion) emitAuthRequired('expired')
      throw loginError
    }
    try {
      const result = await transport<T>(path, options, readToken()) // 最多重放一次，不递归
      if (version !== identityVersion) throw new ApiError('本机身份已清除，请重新操作。', 'CANCELLED')
      return result
    } catch (retryError: unknown) {
      if (retryError instanceof ApiError && retryError.status === 401 && version === identityVersion) {
        clearToken()
        emitAuthRequired('expired')
      }
      throw retryError
    }
  }
}

export function listRecipes(params?: {
  category?: string
  cuisine?: string
  page_size?: number
  page?: number
}): Promise<RecipeBrief[]> {
  const query = Object.entries(params || {})
    .filter(([, v]) => v !== undefined && v !== '')
    .map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`)
    .join('&')
  return publicRequest<RecipeBrief[]>(`/api/v1/recipes${query ? `?${query}` : ''}`)
}

export function getRecipe(id: number): Promise<RecipeDetail> {
  return publicRequest<RecipeDetail>(`/api/v1/recipes/${id}`)
}

export function getRecipeNutrition(id: number): Promise<NutritionInfo> {
  return publicRequest<NutritionInfo>(`/api/v1/recipes/${id}/nutrition`)
}

export function recommendRecipes(req: RecommendRequest): Promise<RecipeBrief[]> {
  return request<RecipeBrief[]>('/api/v1/recommend', { method: 'POST', data: req })
}

export interface RecommendStreamHandlers {
  onRecipes?: (list: RecipeBrief[]) => void
  onReason?: (update: {
    recipe_id: number
    description: string
    reason_source: string
    ai_generated: boolean
  }) => void
}

/** 小程序端不支持 TextDecoder 的旧基础库，这里做 UTF-8 解码兜底。 */
function utf8Decode(bytes: Uint8Array): string {
  let out = ''
  for (let i = 0; i < bytes.length;) {
    const b = bytes[i]
    if (b < 0x80) {
      out += String.fromCharCode(b)
      i += 1
    } else if (b >= 0xc0 && b < 0xe0) {
      out += String.fromCharCode(((b & 0x1f) << 6) | (bytes[i + 1] & 0x3f))
      i += 2
    } else if (b >= 0xe0 && b < 0xf0) {
      out += String.fromCharCode(
        ((b & 0x0f) << 12) | ((bytes[i + 1] & 0x3f) << 6) | (bytes[i + 2] & 0x3f)
      )
      i += 3
    } else {
      const cp =
        ((b & 0x07) << 18) |
        ((bytes[i + 1] & 0x3f) << 12) |
        ((bytes[i + 2] & 0x3f) << 6) |
        (bytes[i + 3] & 0x3f)
      const v = cp - 0x10000
      out += String.fromCharCode(0xd800 + (v >> 10), 0xdc00 + (v & 0x3ff))
      i += 4
    }
  }
  return out
}

function lineDecoder(dispatch: (line: string) => void) {
  let pending = new Uint8Array(0)
  return (chunk: Uint8Array) => {
    const merged = new Uint8Array(pending.length + chunk.length)
    merged.set(pending)
    merged.set(chunk, pending.length)
    let start = 0
    for (let i = 0; i < merged.length; i += 1) {
      if (merged[i] === 0x0a) {
        const line = utf8Decode(merged.subarray(start, i)).trim()
        if (line) dispatch(line)
        start = i + 1
      }
    }
    pending = merged.subarray(start)
  }
}

function ndjsonDecoder(handlers: RecommendStreamHandlers) {
  return lineDecoder((line) => {
    let event: Record<string, unknown>
    try {
      event = JSON.parse(line) as Record<string, unknown>
    } catch {
      return
    }
    if (event.event === 'recipes' && Array.isArray(event.data)) {
      handlers.onRecipes?.(event.data as unknown as RecipeBrief[])
    } else if (event.event === 'reason' && typeof event.recipe_id === 'number') {
      handlers.onReason?.({
        recipe_id: event.recipe_id,
        description: String(event.description || ''),
        reason_source: String(event.reason_source || 'template'),
        ai_generated: Boolean(event.ai_generated),
      })
    }
  })
}

export interface AgentStreamHandlers {
  onStatus?: (label: string) => void
  onTool?: (label: string) => void
  onDelta?: (text: string) => void
  onResult?: (res: AgentChatResponse) => void
}

function agentNdjsonDecoder(handlers: AgentStreamHandlers) {
  let error: ApiError | null = null
  const feed = lineDecoder((line) => {
    let event: { event?: string; data?: Record<string, unknown> }
    try {
      event = JSON.parse(line) as { event?: string; data?: Record<string, unknown> }
    } catch {
      return
    }
    const data = event.data || {}
    if (event.event === 'status' && typeof data.label === 'string') {
      handlers.onStatus?.(data.label)
    } else if (event.event === 'tool' && typeof data.label === 'string') {
      handlers.onTool?.(data.label)
    } else if (event.event === 'delta' && typeof data.text === 'string') {
      handlers.onDelta?.(data.text)
    } else if (event.event === 'result' && data) {
      handlers.onResult?.(data as unknown as AgentChatResponse)
    } else if (event.event === 'error') {
      const status = Number(data.code) || 0
      error = new ApiError(
        String(data.detail || '对话失败，请稍后重试。'),
        status === 401 ? 'AUTH' : status === 403 ? 'SESSION_EXPIRED' : 'HTTP',
        status || undefined
      )
    }
  })
  return { feed, error: () => error }
}

/** 统一处理微信分块回调与 H5 ReadableStream 的 NDJSON 接收。 */
async function streamNdjson(
  url: string,
  body: unknown,
  feed: (chunk: Uint8Array) => void,
  failure: string,
  errorOf?: () => ApiError | null
): Promise<void> {
  if (!hasLoginSession()) throw new ApiError('请先完成登录授权。', 'AUTH_REQUIRED')
  const token = readToken()
  const header = { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` }

  // #ifndef H5
  await new Promise<void>((resolve, reject) => {
    let failed = false
    const fail = (error: ApiError) => {
      if (failed) return
      failed = true
      reject(error)
    }
    const task = uni.request({
      url,
      method: 'POST',
      data: body,
      timeout: 90000,
      header,
      enableChunked: true,
      responseType: 'arraybuffer',
      success: (res: { statusCode: number }) => {
        if (res.statusCode >= 200 && res.statusCode < 300) return
        fail(
          new ApiError(
            res.statusCode === 401 ? '登录已失效，请重试登录。' : failure,
            res.statusCode === 401 ? 'AUTH' : 'HTTP',
            res.statusCode
          )
        )
      },
      fail: () => fail(new ApiError('连接中断或等待超时，请检查网络后重试。', 'NETWORK')),
      complete: () => {
        if (!failed) resolve()
      },
    } as any) as any
    if (typeof task?.onChunkReceived !== 'function') {
      fail(new ApiError('当前微信版本不支持流式输出，请升级后重试。', 'HTTP'))
      return
    }
    task.onChunkReceived((res: { data: ArrayBuffer }) => feed(new Uint8Array(res.data)))
  })
  // #endif

  // #ifdef H5
  const response = await fetch(url, {
    method: 'POST',
    headers: header,
    body: JSON.stringify(body),
  })
  if (!response.ok) {
    throw new ApiError(
      response.status === 401 ? '登录已失效，请重试登录。' : failure,
      response.status === 401 ? 'AUTH' : 'HTTP',
      response.status
    )
  }
  const reader = response.body?.getReader()
  if (!reader) throw new ApiError('当前浏览器不支持流式输出。', 'HTTP')
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    if (value) feed(value)
  }
  // #endif

  const streamError = errorOf?.()
  if (streamError) throw streamError
}

/**
 * 流式推荐：先拿菜谱结果，再逐条补推荐理由。
 * 微信小程序用 enableChunked + onChunkReceived，H5 用 fetch ReadableStream。
 */
export async function recommendRecipesStream(
  req: RecommendRequest,
  handlers: RecommendStreamHandlers
): Promise<void> {
  await streamNdjson(
    `${BASE_URL}/api/v1/recommend/stream`,
    req,
    ndjsonDecoder(handlers),
    '推荐加载失败，请稍后重试。'
  )
}

export function calcEnergyTargets(req: EnergyRequest): Promise<EnergyTargets> {
  return request<EnergyTargets>('/api/v1/energy/targets', { method: 'POST', data: req })
}

// ---------------------------------------------------------------- 智能体

export function chatRecommend(req: {
  message: string
  history?: ChatMessage[]
  conditions?: Record<string, unknown>
}): Promise<ChatResponse> {
  return request<ChatResponse>('/api/v1/recommend/chat', { method: 'POST', data: req })
}

export function chatAgent(req: {
  message: string
  session_id?: string
  history?: ChatMessage[]
  conditions?: Record<string, unknown>
}): Promise<AgentChatResponse> {
  return request<AgentChatResponse>('/api/v1/chat', { method: 'POST', data: req })
}

export function resumeChat(sessionId: string, answer: ResumeAnswer): Promise<AgentChatResponse> {
  return request<AgentChatResponse>('/api/v1/chat/resume', {
    method: 'POST',
    data: { session_id: sessionId, answer }
  })
}

/** 流式对话：进度/工具提示、回复分段，最后以 result 事件收尾。 */
export async function chatAgentStream(
  req: {
    message: string
    session_id?: string
    history?: ChatMessage[]
    conditions?: Record<string, unknown>
  },
  handlers: AgentStreamHandlers
): Promise<void> {
  const decoder = agentNdjsonDecoder(handlers)
  await streamNdjson(
    `${BASE_URL}/api/v1/chat/stream`,
    req,
    decoder.feed,
    '对话加载失败，请稍后重试。',
    decoder.error
  )
}

export function listSessions(): Promise<{ sessions: AgentSession[] }> {
  return request<{ sessions: AgentSession[] }>('/api/v1/sessions')
}

// ---------------------------------------------------------------- 档案

export function getProfile(): Promise<ProfileData> {
  return request<ProfileData>('/api/v1/me/profile')
}

export function updateProfile(data: Partial<ProfileData>): Promise<ProfileData> {
  return request<ProfileData>('/api/v1/me/profile', { method: 'PUT', data })
}

export function decideTarget(action: 'adjust' | 'browse'): Promise<ProfileData> {
  return request<ProfileData>('/api/v1/me/target-decision', { method: 'POST', data: { action } })
}

export function exportData(): Promise<unknown> {
  return request('/api/v1/me/export')
}

export async function deleteAccount(): Promise<void> {
  await request('/api/v1/me', { method: 'DELETE' })
  clearLocalIdentity()
}

// ---------------------------------------------------------------- 饮食日志

export function addDiary(data: {
  date: string
  meal_type: string
  recipe_id?: number
  food_name?: string
  grams?: number
  servings?: number
  idem_key?: string
}): Promise<DiaryEntry> {
  return request<DiaryEntry>('/api/v1/diary', { method: 'POST', data })
}

// 智能解析：把一句话拆成食材并算出热量预览（不写库）
export function parseDiary(text: string): Promise<{ items: ParsedFood[]; count: number }> {
  return request('/api/v1/diary/parse', { method: 'POST', data: { text } })
}

// 批量写入解析后的食材（服务端重算营养）
export function addDiaryBatch(data: {
  date: string
  meal_type: string
  items: { food_name: string; grams?: number | null }[]
  idem_key?: string
}): Promise<{
  ok: boolean
  created: { food_name: string; grams: number | null; matched: boolean }[]
  count: number
}> {
  return request('/api/v1/diary/batch', { method: 'POST', data })
}

export function getDiaryDay(date: string): Promise<DaySummary> {
  return request<DaySummary>(`/api/v1/diary/day?log_date=${date}`)
}

export function deleteDiary(id: number): Promise<unknown> {
  return request(`/api/v1/diary/${id}`, { method: 'DELETE' })
}

export function getDiaryStats(days = 7): Promise<DiaryStats> {
  return request(`/api/v1/diary/stats?days=${days}`)
}

export function getDiaryTrend(
  range: '7' | '30' | 'month',
  month?: string
): Promise<DiaryStats> {
  const query = [`range=${range}`]
  if (month) query.push(`month=${month}`)
  return request(`/api/v1/diary/stats?${query.join('&')}`)
}

// ---------------------------------------------------------------- 一日计划 / 采购清单

export interface PlanMeal {
  slot: string
  label: string
  share: number | null
  recipe: RecipeBrief
  nutrition: NutritionInfo
  fit: number | null
  reason: string
}

export interface DayPlan {
  date: string
  meal_count: number
  meals: PlanMeal[]
  totals: NutritionInfo
  compare: {
    restricted: boolean
    ratios: Record<string, number | null>
    kcal_target: number | null
    note: string
  }
  targets: {
    kcal: number | null
    protein_g: number | null
    fat_g: number | null
    carbs_g: number | null
    fiber_g: number | null
    restricted: boolean
  }
  basis: string[]
  notes: string[]
  ai_generated: boolean
}

export interface ShoppingItem {
  name: string
  amount: number | null
  unit: string
  display: string
  details: Array<{ amount: number | null; unit: string }>
  category: string
  recipes: string[]
  assumed: boolean
  staple: boolean
}

export interface ShoppingList {
  items: ShoppingItem[]
  staples: string[]
  total: number
  recipe_ids: number[]
  missing_recipe_ids: number[]
  include_staples: boolean
  note: string
  ai_generated: boolean
}

export function getDayPlan(payload: {
  date?: string
  meal_count?: number
  exclude_ids?: number[]
} = {}): Promise<DayPlan> {
  return request<DayPlan>('/api/v1/plan/day', { method: 'POST', data: payload })
}

export function getShoppingList(
  recipeIds: number[],
  includeStaples = false
): Promise<ShoppingList> {
  return request<ShoppingList>('/api/v1/plan/shopping-list', {
    method: 'POST',
    data: { recipe_ids: recipeIds, include_staples: includeStaples },
  })
}

// ---------------------------------------------------------------- 食材找菜 / 文本分析

export function matchByIngredients(req: {
  items: Array<{ name: string; amount?: number; unit?: string }>
  assume_staples?: boolean
  max_minutes?: number
  top_k?: number
}): Promise<{ items: ExtractedItem[]; unresolved: ExtractedItem[]; assumed: ExtractedItem[]; matches: MatchItem[]; total: number }> {
  return request('/api/v1/match/by-ingredients', { method: 'POST', data: req })
}

export function analyzeText(text: string): Promise<AnalyzeResult> {
  return request('/api/v1/analyze/text', { method: 'POST', data: { text } })
}

export function confirmText(payload: {
  name: string
  servings: number
  items: ExtractedItem[]
}): Promise<Interpretation> {
  return request('/api/v1/analyze/text/confirm', { method: 'POST', data: payload })
}

export function interpretRecipe(id: number): Promise<Interpretation> {
  return request(`/api/v1/recipes/${id}/interpret`, { method: 'POST' })
}

// ---------------------------------------------------------------- 收藏反馈

export interface FeedbackRecipe extends RecipeBrief {
  favorite?: boolean
  disliked?: boolean
  cooked?: boolean
  rating?: number | null
}

export function getFavorites(): Promise<{
  favorites: FeedbackRecipe[]
  disliked: FeedbackRecipe[]
  cooked: FeedbackRecipe[]
}> {
  return request('/api/v1/favorites')
}

export function sendFeedback(data: {
  recipe_id: number
  favorite?: boolean
  disliked?: boolean
  cooked?: boolean
  rating?: number
}): Promise<FeedbackState> {
  return request('/api/v1/favorites', { method: 'POST', data })
}

export function getFeedback(recipeId: number): Promise<FeedbackState> {
  return request(`/api/v1/recipes/${recipeId}/feedback`)
}
