import { hasLoginSession, type AuthRequiredReason } from '@/services/auth'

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

function navigateBack(delta = 1): Promise<void> {
  return new Promise((resolve, reject) => {
    uni.navigateBack({ delta, success: () => resolve(), fail: reject })
  })
}

function switchTab(url: string): Promise<void> {
  return new Promise((resolve, reject) => {
    uni.switchTab({ url, success: () => resolve(), fail: reject })
  })
}

function navigateTo(url: string): Promise<void> {
  return new Promise((resolve, reject) => {
    uni.navigateTo({ url, success: () => resolve(), fail: reject })
  })
}

function redirectTo(url: string): Promise<void> {
  return new Promise((resolve, reject) => {
    uni.redirectTo({ url, success: () => resolve(), fail: reject })
  })
}

// 二级页面统一返回：有上一页就回退，直接打开时回首页
export function goBack() {
  const pages = getCurrentPages()
  if (pages.length > 1) {
    navigateBack(1).catch(() => {
      void switchTab(HOME)
    })
    return
  }
  void switchTab(HOME)
}

export function safeReturnUrl(value?: string): string {
  if (!value) return ''
  const path = value.split('?')[0]
  if (!PAGE_PATHS.includes(path) || path === LOGIN || !value.startsWith('/')) return ''
  return value
}

function currentPageUrl(): string {
  const pages = getCurrentPages()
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
  const pages = getCurrentPages()
  const current = pages[pages.length - 1]
  if (current?.route === 'pages/login/index' || loginNavigating) return
  const target = safeReturnUrl(returnTo) || currentPageUrl()
  const query = [`reason=${reason}`, 'manual=1']
  if (target) query.push(`returnTo=${encodeURIComponent(target)}`)
  loginNavigating = true
  navigateTo(`${LOGIN}?${query.join('&')}`)
    .catch(() => redirectTo(`${LOGIN}?${query.join('&')}`))
    .finally(() => {
      loginNavigating = false
    })
}

export function requireAuth(returnTo?: string): boolean {
  if (hasLoginSession()) return true
  goLogin(returnTo)
  return false
}

export async function returnAfterLogin(returnTo?: string): Promise<void> {
  const target = safeReturnUrl(returnTo)
  const pages = getCurrentPages()
  if (pages.length > 1) {
    const previous = pages[pages.length - 2]
    if (previous?.route !== 'pages/login/index') {
      try {
        await navigateBack(1)
        return
      } catch {
        /* 使用下面的明确回跳。 */
      }
    }
  }
  const path = target.split('?')[0] || HOME
  if (TAB_PATHS.includes(path)) {
    await switchTab(path)
    return
  }
  await redirectTo(target || HOME)
}
