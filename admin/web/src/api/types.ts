export interface AdminStats {
  recipes: number
  ingredients: number
  meal_logs: number
  pending_review: number
  calls_today: number
  feedback: number
}

export interface CallStatItem {
  date: string
  calls: number
  failed: number
  tokens_in: number
  tokens_out: number
  cost: number
  avg_latency_ms: number
}

export interface CallStats {
  days: number
  items: CallStatItem[]
  total: {
    calls: number
    tokens_in: number
    tokens_out: number
    cost: number
  }
}

export interface RecipeIngredient {
  name: string
  amount: number
  unit: string
  kcal?: number | null
}

export interface Nutrition {
  kcal?: number | null
  protein?: number | null
  fat?: number | null
  carbs?: number | null
  fiber?: number | null
  sodium?: number | null
  coverage?: number | null
  warnings?: string[]
}

export interface Recipe {
  id: number
  name: string
  category: string
  cuisine: string
  tags: string[]
  steps: string[]
  minutes: number
  difficulty: string
  servings: number
  cookware: string[]
  image_url: string
  description: string
  ingredients: RecipeIngredient[]
  nutrition?: Nutrition | null
}

export interface RecipePayload {
  name: string
  category: string
  cuisine: string
  tags: string[]
  steps: string[]
  minutes: number
  difficulty: string
  servings: number
  cookware: string[]
  image_url: string
  description: string
  ingredients: Array<{ name: string; amount: number; unit: string }>
}

export interface SubmitResult {
  review_id: number
  status: string
  warnings: string[]
}

export interface ReviewItem {
  id: number
  kind: 'recipe' | 'ingredient'
  action: 'create' | 'update'
  target_id: number | null
  status: string
  warnings: string[]
  blocking: string[]
  payload: Record<string, unknown>
  current: Record<string, unknown> | null
  target_missing: boolean
  created_at: string
}

export interface ReviewDecisionResult {
  ok: boolean
  status: string
  knowledge_index: {
    indexed: number
    remaining: number
    reason?: string
  }
}

export interface KnowledgeStatus {
  backend: string
  model: string
  dimensions: number
  configured: boolean
  total: number
  ready: number
  pending: number
}

export interface ReindexResult {
  indexed: number
  failed: number
  stale: number
  remaining: number
  reason?: string
}

export interface CallDetail {
  trace_id: string
  session_id: string | null
  user_id?: string | null
  intent: string | null
  tools: string[]
  latency_ms: number
  tokens_in: number
  tokens_out: number
  cost: number
  input_text: string
  output_text: string
  detail: Record<string, unknown>
  ok: boolean
  error: string | null
  created_at: string
}

export type CallLog = CallDetail

export interface EvalExpect {
  intent?: string
  intent_in?: string[]
  interrupt_kind?: string
  min_cards?: number
  max_ms?: number
  reply_contains?: string[]
  reply_not_contains?: string[]
  tools_contains?: string[]
  allow_interrupt?: string[]
}

export interface EvalCase {
  id: string
  name: string
  message: string
  expect?: EvalExpect
}

export interface EvalItem {
  id: string
  name: string
  message: string
  passed: boolean
  reasons: string[]
  intent: string | null
  interrupt: string | null
  cards: number
  latency_ms: number
  reply: string
}

export interface EvalRun {
  run_id: string
  started_at: string
  duration_ms: number
  total: number
  passed: number
  failed: number
  pass_rate: number
  items: EvalItem[]
}

export interface EvalHistory {
  run_id: string
  started_at: string
  total: number
  passed: number
  failed: number
  pass_rate: number
  duration_ms: number
}

export interface EvalOverview {
  builtin: EvalCase[]
  custom: EvalCase[]
  last: EvalRun | null
  history: EvalHistory[]
}
