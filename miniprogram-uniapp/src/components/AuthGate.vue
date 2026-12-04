<template>
  <slot v-if="allowed" />
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { hasLoginSession } from '@/services/auth'
import { goLogin } from '@/utils/nav'

// 未授权时不挂载页面主体，避免读取私密缓存或提前发请求。
const allowed = ref(hasLoginSession())

onShow(() => {
  const next = hasLoginSession()
  allowed.value = next
  if (!next) goLogin()
})
</script>
