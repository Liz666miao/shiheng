import { useEffect, useRef, useState } from 'react'
import { Button, Text, View } from '@tarojs/components'
import Taro, { useRouter } from '@tarojs/taro'
import styles from './index.module.scss'
import { clearLocalIdentity, ensureLogin, errorMessage } from '@/services/api'
import {
  getConsent,
  hasLoginSession,
  openWechatPrivacyContract,
  queryWechatPrivacySetting,
  setConsent,
  ConsentDecision,
} from '@/services/auth'
import { returnAfterLogin, safeReturnUrl } from '@/utils/nav'

const IS_WEAPP = process.env.TARO_ENV === 'weapp'

const LoginPage: React.FC = () => {
  const router = useRouter()
  const manual = router.params?.manual === '1'
  const returnTo = safeReturnUrl(router.params?.returnTo)
  const reason = router.params?.reason || ''
  const [consent, setConsentState] = useState<ConsentDecision>(getConsent)
  const [showGuide, setShowGuide] = useState(() => getConsent() === 'undecided')
  const [privacyRequired, setPrivacyRequired] = useState(false)
  const [checkingPrivacy, setCheckingPrivacy] = useState(IS_WEAPP)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const busyRef = useRef(false)

  useEffect(() => {
    let active = true
    const bootstrap = async () => {
      let needAuthorization = false
      if (IS_WEAPP) {
        try {
          const setting = await queryWechatPrivacySetting()
          needAuthorization = setting.needAuthorization
          if (active) setPrivacyRequired(needAuthorization)
        } catch {
          // 自定义告知仍可使用；真正调用隐私能力时会再次检查并失败关闭。
        } finally {
          if (active) setCheckingPrivacy(false)
        }
      }
      if (!active) return
      const current = getConsent()
      setConsentState(current)
      if (needAuthorization || current === 'undecided') setShowGuide(true)
      if (manual || needAuthorization) return
      if (current === 'agreed' && hasLoginSession()) {
        await returnAfterLogin(returnTo)
      } else if (current === 'declined') {
        await Taro.switchTab({ url: '/pages/index/index' })
      }
    }
    void bootstrap()
    return () => { active = false }
  }, [manual, returnTo])

  const completeAuthorization = async () => {
    if (busyRef.current) return
    busyRef.current = true
    setBusy(true)
    setError('')
    try {
      setConsent('agreed')
      setConsentState('agreed')
      await ensureLogin()
      await returnAfterLogin(returnTo)
    } catch (loginError: unknown) {
      setError(errorMessage(loginError, '登录未完成，请稍后重试'))
    } finally {
      busyRef.current = false
      setBusy(false)
    }
  }

  const onMainAction = () => {
    if (consent === 'agreed' && !privacyRequired) {
      void completeAuthorization()
    } else {
      setShowGuide(true)
    }
  }

  const onDecline = async () => {
    if (busyRef.current) return
    setConsent('declined')
    setConsentState('declined')
    clearLocalIdentity()
    setShowGuide(false)
    await Taro.switchTab({ url: '/pages/index/index' })
  }

  const onOpenGuide = async () => {
    try {
      await openWechatPrivacyContract()
    } catch {
      await Taro.navigateTo({ url: '/pages/settings/index?guide=1' }).catch(() => {})
    }
  }

  const primaryText = busy
    ? '正在登录…'
    : checkingPrivacy
      ? '正在确认隐私状态…'
      : consent === 'agreed' && !privacyRequired
        ? (hasLoginSession() ? '继续进入食衡' : '微信授权登录')
        : '阅读指引并授权登录'

  return (
    <View className={styles.page}>
      <View className={styles.hero}>
        <View className={styles.logo}>衡</View>
        <Text className={styles.brand}>食衡</Text>
        <Text className={styles.title}>先说明数据怎么用，再开始选菜</Text>
        <Text className={styles.subtitle}>登录用于隔离你的档案与记录；不授权也能浏览通用菜谱。</Text>
      </View>

      {reason === 'expired' ? <Text className={styles.reason}>登录状态已失效，请重新授权登录。</Text> : null}
      {reason === 'privacy' ? <Text className={styles.reason}>使用此功能前，需要完成隐私授权。</Text> : null}

      <View className={styles.card}>
        <Text className={styles.cardTitle}>微信登录仅用于建立账号身份</Text>
        <Text className={styles.cardText}>小程序取得一次性登录 code，由服务端换取微信身份标识并签发自有令牌。不申请手机号、昵称、头像或位置信息。</Text>
      </View>

      <View className={styles.card}>
        <Text className={styles.cardTitle}>最小化采集</Text>
        <Text className={styles.cardText}>仅在你主动使用对应功能时保存饮食档案、日志、收藏反馈和会话。主动发送给 AI 的聊天或食谱文本可能由所配置的模型服务商处理，请勿填写无关敏感信息。</Text>
      </View>

      <View className={styles.card}>
        <Text className={styles.cardTitle}>未成年人提示</Text>
        <Text className={styles.cardText}>未成年人应在监护人指导下使用。系统不向未成年人提供个性化热量目标或减重计划，内容不构成医疗建议。</Text>
      </View>

      {error ? <Text className={styles.error}>{error}</Text> : null}
      <Button className={styles.primary} disabled={(busy || checkingPrivacy) ? true : undefined} onClick={onMainAction}>
        {primaryText}
      </Button>
      <Button className={styles.secondary} disabled={busy ? true : undefined} onClick={() => { void onDecline() }}>
        {consent === 'agreed' ? '退出账号并通用浏览' : '暂不授权，通用浏览'}
      </Button>
      <Text className={styles.guideLink} onClick={() => { void onOpenGuide() }}>查看完整隐私与数据说明</Text>

      {showGuide && (
        <View className={styles.overlay}>
          <View className={styles.modal}>
            <Text className={styles.modalEyebrow}>首次使用须知</Text>
            <Text className={styles.modalTitle}>隐私保护指引</Text>
            <Text className={styles.modalText}>请确认你已理解以下事项：</Text>
            <View className={styles.modalList}>
              <Text className={styles.modalItem}>· 登录 code 仅用于建立账号和隔离数据，不索取其他微信资料。</Text>
              <Text className={styles.modalItem}>· 档案、饮食记录和反馈仅在主动使用后保存；可在“隐私与数据”中导出或注销删除。</Text>
              <Text className={styles.modalItem}>· AI 请求可能包含你主动发送的文本；拒绝授权不会影响通用菜谱浏览。</Text>
              <Text className={styles.modalItem}>· 未成年人须由监护人指导，不使用个性化减重目标。</Text>
            </View>
            <Text className={styles.contractLink} onClick={() => { void onOpenGuide() }}>查看隐私保护指引全文</Text>
            <Button
              id='privacy-agree'
              className={styles.primary}
              disabled={(busy || checkingPrivacy) ? true : undefined}
              openType={IS_WEAPP && privacyRequired ? 'agreePrivacyAuthorization' : undefined}
              onAgreePrivacyAuthorization={() => { void completeAuthorization() }}
              onClick={() => {
                if (!IS_WEAPP || !privacyRequired) void completeAuthorization()
              }}
            >
              {busy ? '正在登录…' : checkingPrivacy ? '正在确认隐私状态…' : '同意并微信登录'}
            </Button>
            <Button className={styles.decline} disabled={busy ? true : undefined} onClick={() => { void onDecline() }}>
              不同意，仅浏览通用菜谱
            </Button>
          </View>
        </View>
      )}
    </View>
  )
}

export default LoginPage
