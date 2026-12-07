import Taro from '@tarojs/taro'

const TOKEN_KEY = 'shiheng:token'
const CONSENT_KEY = 'shiheng:privacy-consent:v1'

export const AUTH_REQUIRED = 'shiheng:auth-required'

export type ConsentDecision = 'undecided' | 'agreed' | 'declined'
export type AuthRequiredReason = 'required' | 'expired' | 'privacy'
export interface AuthRequiredPayload {
  reason?: AuthRequiredReason
  returnTo?: string
}

export function getConsent(): ConsentDecision {
  try {
    const value: unknown = Taro.getStorageSync(CONSENT_KEY)
    return value === 'agreed' || value === 'declined' ? value : 'undecided'
  } catch {
    return 'undecided'
  }
}

export function setConsent(value: ConsentDecision): void {
  Taro.setStorageSync(CONSENT_KEY, value)
}

export function readToken(): string {
  try {
    const token: unknown = Taro.getStorageSync(TOKEN_KEY)
    return typeof token === 'string' ? token : ''
  } catch {
    return ''
  }
}

export function saveToken(token: string): void {
  Taro.setStorageSync(TOKEN_KEY, token)
}

export function clearToken(): void {
  Taro.removeStorageSync(TOKEN_KEY)
}

export function hasLoginSession(): boolean {
  return getConsent() === 'agreed' && Boolean(readToken())
}

export function emitAuthRequired(reason: AuthRequiredReason = 'required', returnTo?: string): void {
  const payload: AuthRequiredPayload = { reason, returnTo }
  Taro.eventCenter.trigger(AUTH_REQUIRED, payload)
}

export interface WechatPrivacySetting {
  needAuthorization: boolean
  privacyContractName: string
}

export function queryWechatPrivacySetting(): Promise<WechatPrivacySetting> {
  if (process.env.TARO_ENV !== 'weapp') {
    return Promise.resolve({ needAuthorization: false, privacyContractName: '' })
  }
  return new Promise((resolve, reject) => {
    Taro.getPrivacySetting({
      success: (result) => resolve({
        needAuthorization: Boolean(result.needAuthorization),
        privacyContractName: result.privacyContractName || '',
      }),
      fail: () => reject(new Error('暂时无法确认微信隐私授权状态，请稍后重试')),
    })
  })
}

export function openWechatPrivacyContract(): Promise<void> {
  if (process.env.TARO_ENV !== 'weapp') return Promise.reject(new Error('当前环境使用应用内隐私说明'))
  return new Promise((resolve, reject) => {
    Taro.openPrivacyContract({
      success: () => resolve(),
      fail: () => reject(new Error('微信隐私指引暂时无法打开')),
    })
  })
}

/** 调用剪贴板等隐私能力前的最后门禁。 */
export async function assertPrivacyCapability(): Promise<void> {
  if (getConsent() !== 'agreed') {
    emitAuthRequired('privacy')
    throw new Error('请先阅读并同意隐私保护指引')
  }
  if (process.env.TARO_ENV !== 'weapp') return
  const setting = await queryWechatPrivacySetting()
  if (setting.needAuthorization) {
    setConsent('undecided')
    emitAuthRequired('privacy')
    throw new Error('隐私保护指引已更新，请重新授权')
  }
}
