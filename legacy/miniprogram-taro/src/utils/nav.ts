import Taro from '@tarojs/taro'
import { AuthRequiredReason, hasLoginSession } from '@/services/auth'

const HOME = '/pages/index/index'
const LOGIN = '/pages/login/index'
const TAB_PATHS = [HOME, '/pages/chat/index', '/pages/diary/index', '/pages/mine/index']
const PAGE_PATHS = [
  ...TAB_PATHS,
  LOGIN,
  '/pages/recipe/index',
  '/pages/profile/index',
  '/pages/pantry/index',
  '/pages/analyze/index',
  '/pages/favorites/index',
  '/pages/settings/index',
]
let loginNavigating = false

// 二级页面统一返回：有上一页就回退，直接打开时回首页
export function goBack() {
  const pages = Taro.getCurrentPages()
  if (pages.length > 1) {
    Taro.navigateBack({ delta: 1 }).catch(() => {
      Taro.switchTab({ url: HOME })
    })
    return
  }
  Taro.switchTab({ url: HOME })
}

export function safeReturnUrl(value?: string): string {
  if (!value) return ''
  const path = value.split('?')[0]
  if (!PAGE_PATHS.includes(path) || path === LOGIN || !value.startsWith('/')) return ''
  return value
}

function currentPageUrl(): string {
  const pages = Taro.getCurrentPages()
  const current = pages[pages.length - 1] as (typeof pages)[number] & {
    options?: Record<string, string | undefined>
  }
  if (!current?.route) return ''
  const query = Object.entries(current.options || {})
    .filter(([, value]) => Boolean(value))
    .map(([key, value]) => `${encodeURIComponent(key)}=${encodeURIComponent(value || '')}`)
    .join('&')
  return safeReturnUrl(`/${current.route}${query ? `?${query}` : ''}`)
}

export function goLogin(returnTo?: string, reason: AuthRequiredReason = 'required'): void {
  const pages = Taro.getCurrentPages()
  const current = pages[pages.length - 1]
  if (current?.route === 'pages/login/index' || loginNavigating) return
  const target = safeReturnUrl(returnTo) || currentPageUrl()
  const query = [`reason=${reason}`, 'manual=1']
  if (target) query.push(`returnTo=${encodeURIComponent(target)}`)
  loginNavigating = true
  Taro.navigateTo({ url: `${LOGIN}?${query.join('&')}` })
    .catch(() => Taro.redirectTo({ url: `${LOGIN}?${query.join('&')}` }))
    .finally(() => { loginNavigating = false })
}

export function requireAuth(returnTo?: string): boolean {
  if (hasLoginSession()) return true
  goLogin(returnTo)
  return false
}

export async function returnAfterLogin(returnTo?: string): Promise<void> {
  const target = safeReturnUrl(returnTo)
  const pages = Taro.getCurrentPages()
  if (pages.length > 1) {
    const previous = pages[pages.length - 2]
    if (previous?.route !== 'pages/login/index') {
      try {
        await Taro.navigateBack({ delta: 1 })
        return
      } catch { /* 使用下面的明确回跳。 */ }
    }
  }
  const path = target.split('?')[0] || HOME
  if (TAB_PATHS.includes(path)) {
    await Taro.switchTab({ url: path })
    return
  }
  await Taro.redirectTo({ url: target || HOME })
}
