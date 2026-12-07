import { useState } from 'react'
import { useDidShow, useRouter } from '@tarojs/taro'
import { hasLoginSession } from '@/services/auth'
import { goLogin } from '@/utils/nav'

function pageUrl(path: string, params: Partial<Record<string, string>> = {}): string {
  const normalized = path.startsWith('/') ? path : `/${path}`
  const query = Object.entries(params)
    .filter(([, value]) => typeof value === 'string' && value !== '')
    .map(([key, value]) => `${encodeURIComponent(key)}=${encodeURIComponent(value || '')}`)
    .join('&')
  return `${normalized}${query ? `?${query}` : ''}`
}

/** 未授权时不挂载页面主体，避免读取私密缓存或提前发请求。 */
const AuthGate: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const router = useRouter()
  const [allowed, setAllowed] = useState(hasLoginSession)

  useDidShow(() => {
    const next = hasLoginSession()
    setAllowed(next)
    if (!next) goLogin(pageUrl(router.path, router.params))
  })

  return allowed ? <>{children}</> : null
}

export default AuthGate
