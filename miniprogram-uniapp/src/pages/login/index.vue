<template>
  <view class="page">
    <view class="hero">
      <view class="logo">衡</view>
      <text class="brand">食衡</text>
      <text class="title">先说明数据怎么用，再开始选菜</text>
      <text class="subtitle">登录用于隔离你的档案与记录；不授权也能浏览通用菜谱。</text>
    </view>

    <text v-if="reason === 'expired'" class="reason">登录状态已失效，请重新授权登录。</text>
    <text v-if="reason === 'privacy'" class="reason">使用此功能前，需要完成隐私授权。</text>

    <view class="card">
      <text class="cardTitle">微信登录仅用于建立账号身份</text>
      <text class="cardText">小程序取得一次性登录 code，由服务端换取微信身份标识并签发自有令牌。不申请手机号、昵称、头像或位置信息。</text>
    </view>

    <view class="card">
      <text class="cardTitle">最小化采集</text>
      <text class="cardText">仅在你主动使用对应功能时保存饮食档案、日志、收藏反馈和会话。主动发送给 AI 的聊天或食谱文本可能由所配置的模型服务商处理，请勿填写无关敏感信息。</text>
    </view>

    <view class="card">
      <text class="cardTitle">未成年人提示</text>
      <text class="cardText">未成年人应在监护人指导下使用。系统不向未成年人提供个性化热量目标或减重计划，内容不构成医疗建议。</text>
    </view>

    <text v-if="error" class="error">{{ error }}</text>
    <button class="primary" :disabled="busy || checkingPrivacy" @click="onMainAction">{{ primaryText }}</button>
    <button class="secondary" :disabled="busy" @click="onDecline">
      {{ consent === 'agreed' ? '退出账号并通用浏览' : '暂不授权，通用浏览' }}
    </button>
    <text class="guideLink" @click="onOpenGuide">查看完整隐私与数据说明</text>

    <view v-if="showGuide" class="overlay">
      <view class="modal">
        <text class="modalEyebrow">首次使用须知</text>
        <text class="modalTitle">隐私保护指引</text>
        <text class="modalText">请确认你已理解以下事项：</text>
        <view class="modalList">
          <text class="modalItem">· 登录 code 仅用于建立账号和隔离数据，不索取其他微信资料。</text>
          <text class="modalItem">· 档案、饮食记录和反馈仅在主动使用后保存；可在“隐私与数据”中导出或注销删除。</text>
          <text class="modalItem">· AI 请求可能包含你主动发送的文本；拒绝授权不会影响通用菜谱浏览。</text>
          <text class="modalItem">· 未成年人须由监护人指导，不使用个性化减重目标。</text>
        </view>
        <text class="contractLink" @click="onOpenGuide">查看隐私保护指引全文</text>
        <button
          id="privacy-agree"
          class="primary"
          :disabled="busy || checkingPrivacy"
          :open-type="IS_WEAPP && privacyRequired ? 'agreePrivacyAuthorization' : undefined"
          @agreeprivacyauthorization="completeAuthorization"
          @click="onAgreeClick"
        >
          {{ busy ? '正在登录…' : checkingPrivacy ? '正在确认隐私状态…' : '同意并微信登录' }}
        </button>
        <button class="decline" :disabled="busy" @click="onDecline">不同意，仅浏览通用菜谱</button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { clearLocalIdentity, ensureLogin, errorMessage } from '@/services/api'
import {
  getConsent,
  hasLoginSession,
  openWechatPrivacyContract,
  queryWechatPrivacySetting,
  setConsent,
  type ConsentDecision,
} from '@/services/auth'
import { returnAfterLogin, safeReturnUrl } from '@/utils/nav'

const IS_WEAPP = process.env.UNI_PLATFORM === 'mp-weixin'

const manual = ref(false)
const returnTo = ref('')
const reason = ref('')
const consent = ref<ConsentDecision>(getConsent())
const showGuide = ref(getConsent() === 'undecided')
const privacyRequired = ref(false)
const checkingPrivacy = ref(IS_WEAPP)
const busy = ref(false)
const error = ref('')
let busyLock = false

onLoad((options) => {
  manual.value = options?.manual === '1'
  returnTo.value = safeReturnUrl(options?.returnTo)
  reason.value = options?.reason || ''
})

const primaryText = computed(() => {
  if (busy.value) return '正在登录…'
  if (checkingPrivacy.value) return '正在确认隐私状态…'
  if (consent.value === 'agreed' && !privacyRequired.value) {
    return hasLoginSession() ? '继续进入食衡' : '微信授权登录'
  }
  return '阅读指引并授权登录'
})

async function completeAuthorization() {
  if (busyLock) return
  busyLock = true
  busy.value = true
  error.value = ''
  try {
    setConsent('agreed')
    consent.value = 'agreed'
    await ensureLogin()
    await returnAfterLogin(returnTo.value)
  } catch (loginError: unknown) {
    error.value = errorMessage(loginError, '登录未完成，请稍后重试')
  } finally {
    busyLock = false
    busy.value = false
  }
}

function onMainAction() {
  if (consent.value === 'agreed' && !privacyRequired.value) {
    void completeAuthorization()
  } else {
    showGuide.value = true
  }
}

function onAgreeClick() {
  if (!IS_WEAPP || !privacyRequired.value) void completeAuthorization()
}

function onDecline() {
  if (busyLock) return
  setConsent('declined')
  consent.value = 'declined'
  clearLocalIdentity()
  showGuide.value = false
  uni.switchTab({ url: '/pages/index/index' })
}

async function onOpenGuide() {
  try {
    await openWechatPrivacyContract()
  } catch {
    uni.navigateTo({ url: '/pages/settings/index?guide=1' })
  }
}

onMounted(async () => {
  let needAuthorization = false
  if (IS_WEAPP) {
    try {
      const setting = await queryWechatPrivacySetting()
      needAuthorization = setting.needAuthorization
      privacyRequired.value = needAuthorization
    } catch {
      // 自定义告知仍可使用；真正调用隐私能力时会再次检查并失败关闭。
    } finally {
      checkingPrivacy.value = false
    }
  }
  const current = getConsent()
  consent.value = current
  if (needAuthorization || current === 'undecided') showGuide.value = true
  if (manual.value || needAuthorization) return
  if (current === 'agreed' && hasLoginSession()) {
    await returnAfterLogin(returnTo.value)
  } else if (current === 'declined') {
    uni.switchTab({ url: '/pages/index/index' })
  }
})
</script>

<style lang="scss" scoped>
.page {
  min-height: 100vh;
  box-sizing: border-box;
  padding: 64rpx 32rpx calc(48rpx + env(safe-area-inset-bottom));
  background: linear-gradient(170deg, #edf4ea 0%, $color-bg-page 46%);
}

.hero {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 16rpx 16rpx 36rpx;
  text-align: center;
}

.logo {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 96rpx;
  height: 96rpx;
  color: $color-text-white;
  font-size: 44rpx;
  font-weight: $font-weight-bold;
  background: $color-primary;
  border-radius: 30rpx;
  box-shadow: 0 10rpx 28rpx rgba(24, 122, 75, 0.18);
}

.brand {
  margin-top: 20rpx;
  font-size: 40rpx;
  font-weight: $font-weight-bold;
  color: $color-text-primary;
  letter-spacing: 4rpx;
}

.title {
  margin-top: 24rpx;
  font-size: $font-size-xl;
  line-height: 1.45;
  font-weight: $font-weight-semibold;
  color: $color-text-primary;
}

.subtitle {
  margin-top: 12rpx;
  font-size: $font-size-sm;
  line-height: 1.65;
  color: $color-text-secondary;
}

.card {
  margin-bottom: 18rpx;
  padding: 26rpx 28rpx;
  background: rgba(255, 255, 255, 0.9);
  border: 1rpx solid rgba(24, 122, 75, 0.08);
  border-radius: 22rpx;
}

.cardTitle,
.cardText {
  display: block;
}

.cardTitle {
  font-size: $font-size-md;
  font-weight: $font-weight-semibold;
  color: $color-text-primary;
}

.cardText {
  margin-top: 10rpx;
  font-size: $font-size-sm;
  line-height: 1.7;
  color: $color-text-secondary;
}

.primary,
.secondary,
.decline {
  @include button-reset;
  width: 100%;
  min-height: 88rpx;
  margin-top: 24rpx;
  padding: 0 28rpx;
  font-size: $font-size-md;
  font-weight: $font-weight-semibold;
  line-height: 1.4;
  border-radius: $radius-button;
}

.primary {
  color: $color-text-white;
  background: $color-primary;

  &[disabled] {
    opacity: 0.55;
  }
}

.secondary,
.decline {
  margin-top: 16rpx;
  color: $color-text-secondary;
  background: $color-bg-card;
  border: 1rpx solid $color-border;
}

.decline {
  background: transparent;
}

.guideLink,
.contractLink {
  display: block;
  margin-top: 26rpx;
  font-size: $font-size-sm;
  color: $color-primary-dark;
  text-align: center;
}

.error,
.reason {
  display: block;
  margin: 4rpx 0 18rpx;
  padding: 18rpx 22rpx;
  font-size: $font-size-sm;
  line-height: 1.5;
  color: $color-accent;
  background: #fff4ee;
  border-radius: $radius-md;
}

.reason {
  color: $color-text-secondary;
  background: rgba(255, 255, 255, 0.84);
}

.overlay {
  position: fixed;
  z-index: 1000;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  padding: 40rpx 28rpx;
  background: rgba(25, 35, 28, 0.52);
}

.modal {
  width: 100%;
  max-width: 640rpx;
  max-height: 88vh;
  box-sizing: border-box;
  padding: 36rpx 32rpx calc(30rpx + env(safe-area-inset-bottom));
  overflow-y: auto;
  background: $color-bg-card;
  border-radius: 28rpx;
  box-shadow: $shadow-popup;
}

.modalEyebrow,
.modalTitle,
.modalText,
.modalItem {
  display: block;
}

.modalEyebrow {
  font-size: $font-size-xs;
  color: $color-primary;
  font-weight: $font-weight-semibold;
}

.modalTitle {
  margin-top: 8rpx;
  font-size: $font-size-xl;
  color: $color-text-primary;
  font-weight: $font-weight-bold;
}

.modalText {
  margin-top: 20rpx;
  font-size: $font-size-sm;
  color: $color-text-secondary;
}

.modalList {
  margin-top: 16rpx;
  padding: 20rpx 22rpx;
  background: $color-bg-page;
  border-radius: $radius-md;
}

.modalItem {
  font-size: $font-size-sm;
  line-height: 1.65;
  color: $color-text-secondary;

  & + & {
    margin-top: 12rpx;
  }
}
</style>
