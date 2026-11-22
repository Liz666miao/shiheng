import { api } from './http'
import type {
  AdminStats,
  CallDetail,
  CallLog,
  CallStats,
  EvalOverview,
  EvalRun,
  KnowledgeStatus,
  Recipe,
  RecipePayload,
  ReindexResult,
  ReviewDecisionResult,
  ReviewItem,
  SubmitResult,
} from './types'

export const fetchStats = () => api<AdminStats>('/admin/stats')

export const fetchCallStats = (days = 7) => api<CallStats>('/admin/calls/stats', { query: { days } })

export const fetchRecipes = (keyword = '') => api<Recipe[]>('/admin/recipes', { query: { keyword } })

export const createRecipe = (payload: RecipePayload) =>
  api<SubmitResult>('/admin/recipes', { method: 'POST', body: payload })

export const updateRecipe = (id: number, payload: RecipePayload) =>
  api<SubmitResult>(`/admin/recipes/${id}`, { method: 'PUT', body: payload })

export const deleteRecipe = (id: number) => api<{ ok: boolean }>(`/admin/recipes/${id}`, { method: 'DELETE' })

export const fetchReview = (status = 'pending') => api<ReviewItem[]>('/admin/review', { query: { status } })

export const decideReview = (
  id: number,
  body: { status: 'approved' | 'rejected'; note?: string; ack_warnings?: boolean },
) => api<ReviewDecisionResult>(`/admin/review/${id}/decide`, { method: 'POST', body })

export const fetchKnowledge = () => api<KnowledgeStatus>('/admin/knowledge')

export const reindexKnowledge = (limit = 16) =>
  api<ReindexResult>('/admin/knowledge/reindex', { method: 'POST', body: { limit } })

export const fetchCalls = (limit = 100) => api<CallLog[]>('/admin/calls', { query: { limit } })

export const fetchCallDetail = (traceId: string) =>
  api<CallDetail>(`/admin/calls/${encodeURIComponent(traceId)}`)

export const fetchEval = () => api<EvalOverview>('/admin/eval')

export const runEval = (ids: string[] = []) => api<EvalRun>('/admin/eval/run', { method: 'POST', body: { ids } })
