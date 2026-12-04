<template>
  <view class="page">
    <view class="header">
      <view class="app-back" @click="goBack">‹ 返回</view>
      <text class="title">隐私与数据</text>
      <text class="subtitle">了解你的数据如何被使用</text>
    </view>

    <view v-for="item in NOTICES" :key="item.title" class="card">
      <text class="cardTitle">{{ item.title }}</text>
      <text class="cardText">{{ item.body }}</text>
    </view>

    <view class="card">
      <text class="cardTitle">导出我的数据</text>
      <text class="cardText">
        导出为 JSON，包含档案、饮食记录和收藏反馈。
      </text>
      <view class="actionRow">
        <wd-button type="primary" plain block size="small" @click="onExport">
          {{ loading ? '导出中…' : '导出数据' }}
        </wd-button>
      </view>

      <view v-if="exported !== ''" class="exportBox">
        <view class="exportHead">
          <text class="exportLabel">导出结果</text>
          <text class="copyLink" @click="onCopy">复制</text>
        </view>
        <view class="exportContent">{{ exported }}</view>
      </view>
    </view>

    <view class="card">
      <text class="cardTitle">清除本机聊天与身份</text>
      <text class="cardText">退出本机身份并移除缓存消息、确认草稿；服务端记录不受影响。</text>
      <view class="actionRow">
        <wd-button type="primary" plain block size="small" @click="onClearLocal">
          清除本机缓存
        </wd-button>
      </view>
    </view>

    <view class="card">
      <text class="dangerTitle">删除我的数据</text>
      <text class="cardText">
        删除后档案、记录、收藏都会清空，无法恢复。
      </text>
      <view class="dangerRow">
        <wd-button type="error" plain block size="small" @click="onDelete">
          {{ deleting ? '正在删除…' : '注销并删除' }}
        </wd-button>
      </view>
    </view>

    <text class="footer">食衡 · 毕业设计演示项目</text>
  </view>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { clearLocalIdentity, deleteAccount, errorMessage, exportData } from '@/services/api'
import { assertPrivacyCapability } from '@/services/auth'
import { goBack, requireAuth } from '@/utils/nav'

const NOTICES = [
  {
    title: '保存了什么',
    body: '服务端保存你填写的档案、过敏原与忌口、饮食记录、收藏反馈及会话记录。本机还会保存登录令牌、显示偏好，以及最近的聊天消息和未确认草稿。',
  },
  {
    title: '数据存在哪里',
    body: '数据保存在当前连接的服务端，位置取决于部署配置。启用 AI 时，你主动发送的聊天、食谱文本及完成请求所需的上下文可能交由所配置的模型服务商处理。请勿发送身份证、联系方式等无关敏感信息。',
  },
  {
    title: 'AI 与营养数值',
    body: '推荐理由和营养解读可能由大模型生成；模型不可用或校验失败时使用规则模板，并标明来源。热量、蛋白质等数值由程序按食材库计算，未知数据不当作零。内容仅供参考，不构成医疗建议。',
  },
  {
    title: '关于过敏与安全',
    body: '档案中的过敏原与忌口用于服务端筛选，但食材库可能不完整。食用前请自行核对原料、包装与交叉接触风险。主动在聊天中填写的健康信息也属于发送给模型的文本。',
  },
]

const exported = ref('')
const loading = ref(false)
const deleting = ref(false)
let busy = false

function confirmModal(options: {
  title: string
  content: string
  confirmText?: string
  confirmColor?: string
}): Promise<boolean> {
  return new Promise<boolean>((resolve) => {
    uni.showModal({
      ...options,
      success: (result) => resolve(Boolean(result.confirm)),
      fail: () => resolve(false),
    })
  })
}

async function onExport() {
  if (!requireAuth('/pages/settings/index') || busy) return
  busy = true
  loading.value = true
  try {
    const data = await exportData()
    exported.value = JSON.stringify(data, null, 2)
  } catch (error: unknown) {
    uni.showToast({ title: errorMessage(error, '导出失败'), icon: 'none' })
  } finally {
    busy = false
    loading.value = false
  }
}

async function onCopy() {
  if (!exported.value) return
  try {
    await assertPrivacyCapability()
    await new Promise<void>((resolve, reject) => {
      uni.setClipboardData({
        data: exported.value,
        success: () => resolve(),
        fail: reject,
      })
    })
    uni.showToast({ title: '已复制', icon: 'success' })
  } catch (error: unknown) {
    const message = error instanceof Error ? error.message : '复制失败'
    uni.showToast({ title: message, icon: 'none' })
  }
}

async function onDelete() {
  if (!requireAuth('/pages/settings/index') || busy) return
  busy = true
  try {
    const confirmed = await confirmModal({
      title: '注销并删除数据',
      content: '会删除档案、饮食记录、收藏反馈和会话记录，且无法恢复。确定继续吗？',
      confirmText: '删除',
      confirmColor: '#b64b35',
    })
    if (!confirmed) return
    deleting.value = true
    await deleteAccount()
    exported.value = ''
    uni.showToast({ title: '已删除并清除本机身份', icon: 'none' })
  } catch (error: unknown) {
    uni.showToast({ title: errorMessage(error, '删除失败'), icon: 'none' })
  } finally {
    busy = false
    deleting.value = false
  }
}

async function onClearLocal() {
  if (busy) return
  busy = true
  try {
    const confirmed = await confirmModal({
      title: '清除本机聊天与身份？',
      content: '清除缓存消息、草稿和登录令牌，不删除服务端数据。未配置微信的演示环境再次登录仍可能使用同一开发账号。',
      confirmText: '清除',
    })
    if (!confirmed) return
    clearLocalIdentity()
    exported.value = ''
    uni.showToast({ title: '已清除本机缓存与身份', icon: 'none' })
  } catch {
    uni.showToast({ title: '本机存储清理失败，请重试', icon: 'none' })
  } finally {
    busy = false
  }
}
</script>

<style lang="scss" scoped>
.page {
  min-height: 100vh;
  padding-bottom: 64rpx;
  background-color: $color-bg-page;
}

.header {
  padding: 32rpx;
  background: linear-gradient(170deg, #e6f3ea 0%, $color-bg-page 100%);
}

.title {
  display: block;
  font-size: $font-size-xl;
  font-weight: $font-weight-bold;
  color: $color-text-primary;
}

.subtitle {
  display: block;
  margin-top: 6rpx;
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.card {
  margin: 24rpx 32rpx 0;
  padding: 28rpx;
  background-color: $color-bg-card;
  border-radius: $radius-lg;
  box-shadow: $shadow-card;
}

.cardTitle {
  display: block;
  font-size: $font-size-md;
  font-weight: $font-weight-semibold;
  color: $color-text-primary;
}

.cardText {
  display: block;
  margin-top: 10rpx;
  font-size: $font-size-xs;
  line-height: 1.7;
  color: $color-text-secondary;
}

.actionRow,
.dangerRow {
  margin-top: 20rpx;
  --wot-button-small-height: 64rpx;
  --wot-button-small-fs: #{$font-size-sm};

  :deep(.wd-button) {
    width: 100%;
  }
}

.actionRow {
  --wot-button-primary-bg-color: #{$color-primary};
}

.exportBox {
  margin-top: 20rpx;
  padding: 18rpx;
  background-color: $color-bg-hover;
  border-radius: $radius-md;
}

.exportHead {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.exportLabel {
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.copyLink {
  font-size: $font-size-xs;
  color: $color-primary;
}

.exportContent {
  margin-top: 12rpx;
  max-height: 480rpx;
  overflow-y: auto;
  font-size: 20rpx;
  line-height: 1.5;
  color: $color-text-secondary;
  white-space: pre-wrap;
  word-break: break-all;
}

.dangerTitle {
  display: block;
  font-size: $font-size-md;
  font-weight: $font-weight-semibold;
  color: $color-error;
}

.dangerRow {
  --wot-button-error-bg-color: #{$color-error};
}

.footer {
  display: block;
  padding: 40rpx 0 0;
  font-size: 20rpx;
  color: $color-text-disabled;
  text-align: center;
}
</style>
