const TOKEN_KEY = 'shiheng:token'
const CONSENT_KEY = 'shiheng:privacy-consent:v1'

export const AUTH_REQUIRED = 'shiheng:auth-required'

const IS_WEAPP = process.env.UNI_PLATFORM === 'mp-weixin'

export type ConsentDecision = 'undecided' | 'agreed' | 'declined'
export type AuthRequiredReason = 'required' | 'expired' | 'privacy'
export interface AuthRequiredPayload {
  reason?: AuthRequiredReason
  returnTo?: string
}

export function getConsent(): ConsentDecision {
  try {
    const value: unknown = uni.getStorageSync(CONSENT_KEY)
    return value === 'agreed' || value === 'declined' ? value : 'undecided'
  } catch {
    return 'undecided'
  }
}

export function setConsent(value: ConsentDecision): void {
  uni.setStorageSync(CONSENT_KEY, value)
}

export function readToken(): string {
  try {
    const token: unknown = uni.getStorageSync(TOKEN_KEY)
    return typeof token === 'string' ? token : ''
  } catch {
    return ''
  }
}

export function saveToken(token: string): void {
  uni.setStorageSync(TOKEN_KEY, token)
}

export function clearToken(): void {
  uni.removeStorageSync(TOKEN_KEY)
}

export function hasLoginSession(): boolean {
  return getConsent() === 'agreed' && Boolean(readToken())
}

export function emitAuthRequired(reason: AuthRequiredReason = 'required', returnTo?: string): void {
  const payload: AuthRequiredPayload = { reason, returnTo }
  uni.$emit(AUTH_REQUIRED, payload)
}

export interface WechatPrivacySetting {
  needAuthorization: boolean
  privacyContractName: string
}

export function queryWechatPrivacySetting(): Promise<WechatPrivacySetting> {
  if (!IS_WEAPP) {
    return Promise.resolve({ needAuthorization: false, privacyContractName: '' })
  }
  return new Promise((resolve, reject) => {
    ;(uni as any).getPrivacySetting({
      success: (result: { needAuthorization?: boolean; privacyContractName?: string }) =>
        resolve({
          needAuthorization: Boolean(result.needAuthorization),
          privacyContractName: result.privacyContractName || '',
        }),
      fail: () => reject(new Error('暂时无法确认微信隐私授权状态，请稍后重试')),
    })
  })
}

export function openWechatPrivacyContract(): Promise<void> {
  if (!IS_WEAPP) return Promise.reject(new Error('当前环境使用应用内隐私说明'))
  return new Promise((resolve, reject) => {
    ;(uni as any).openPrivacyContract({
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
  if (!IS_WEAPP) return
  const setting = await queryWechatPrivacySetting()
  if (setting.needAuthorization) {
    setConsent('undecided')
    emitAuthRequired('privacy')
    throw new Error('隐私保护指引已更新，请重新授权')
  }
}
