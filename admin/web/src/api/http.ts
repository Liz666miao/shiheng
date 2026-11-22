import { ref } from 'vue'

export const API_BASE = (import.meta.env.VITE_API_BASE || 'http://127.0.0.1:8000/api/v1').replace(/\/+$/, '')
export const TOKEN_KEY = 'shiheng:admin_token'

export const adminToken = ref(localStorage.getItem(TOKEN_KEY) || '')
export const authError = ref(0)

export function saveToken(value: string): void {
  adminToken.value = value.trim()
  if (adminToken.value) localStorage.setItem(TOKEN_KEY, adminToken.value)
  else localStorage.removeItem(TOKEN_KEY)
}

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

type QueryValue = string | number | boolean | undefined | null
type Query = Record<string, QueryValue>

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE'
  body?: unknown
  query?: Query
}

function detailOf(data: unknown): string {
  if (data && typeof data === 'object' && 'detail' in data) {
    const detail = (data as { detail: unknown }).detail
    return typeof detail === 'string' ? detail : JSON.stringify(detail)
  }
  return ''
}

function buildUrl(path: string, query?: Query): string {
  const params = new URLSearchParams()
  Object.entries(query || {}).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') params.set(key, String(value))
  })
  const search = params.toString()
  return API_BASE + path + (search ? `?${search}` : '')
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  if (adminToken.value) headers['X-Admin-Token'] = adminToken.value

  let response: Response
  try {
    response = await fetch(buildUrl(path, options.query), {
      method: options.method || 'GET',
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    })
  } catch {
    throw new ApiError(0, `无法连接后端服务，请确认服务已启动：${API_BASE}`)
  }

  let data: unknown = null
  try {
    data = await response.json()
  } catch {
    data = null
  }

  if (response.status === 401) {
    saveToken('')
    authError.value += 1
    throw new ApiError(401, detailOf(data) || '管理令牌无效，请重新输入')
  }
  if (!response.ok) {
    throw new ApiError(response.status, detailOf(data) || `请求失败（HTTP ${response.status}）`)
  }
  return data as T
}

export function errorText(error: unknown): string {
  if (error instanceof ApiError) return error.message
  if (error instanceof Error) return error.message
  return String(error)
}
