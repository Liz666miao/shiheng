<script setup lang="ts">
import { onLaunch } from '@dcloudio/uni-app'
import { AUTH_REQUIRED, type AuthRequiredPayload } from '@/services/auth'
import { goLogin } from '@/utils/nav'

onLaunch(() => {
  // 全局登录拦截：接口层触发，统一跳转登录页。
  uni.$on(AUTH_REQUIRED, (payload?: AuthRequiredPayload) => {
    goLogin(payload?.returnTo, payload?.reason)
  })
})
</script>

<style lang="scss">
@use '@/styles/compat.scss';

page {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'PingFang SC', 'Hiragino Sans GB',
    sans-serif;
  font-size: $font-size-md;
  line-height: $line-height-normal;
  color: $color-text-primary;
  background-color: $color-bg-page;
}

// 二级页面统一的页内返回按钮
.app-back {
  display: inline-flex;
  align-items: center;
  align-self: flex-start;
  margin-bottom: 18rpx;
  padding: 6rpx 22rpx 6rpx 12rpx;
  font-size: 24rpx;
  line-height: 1.3;
  color: $color-text-secondary;
  background-color: rgba(255, 255, 255, 0.72);
  border: 1rpx solid rgba(31, 36, 31, 0.06);
  border-radius: $radius-round;

  &:active {
    color: $color-primary-dark;
    background-color: $color-primary-bg;
  }
}

/* #ifdef H5 */
body {
  background-color: #e9e8e2;
}

uni-app {
  max-width: 480px;
  margin: 0 auto;
  min-height: 100vh;
  background-color: $color-bg-page;
  box-shadow: 0 0 32px rgba(0, 0, 0, 0.08);
}
/* #endif */
</style>
