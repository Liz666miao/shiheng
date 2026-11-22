<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  Checked,
  Coin,
  DataLine,
  Dish,
  Key,
  List,
  SwitchButton,
  Trophy,
} from '@element-plus/icons-vue'
import { API_BASE, adminToken, authError, errorText, saveToken } from './api/http'
import { fetchStats } from './api/admin'

const route = useRoute()
const router = useRouter()

const authOk = ref(false)
const authChecking = ref(false)
const tokenDialog = ref(false)
const tokenDraft = ref('')

const isLogin = computed(() => route.path === '/login')
const pageTitle = computed(() => String(route.meta.title || '管理后台'))
const tokenLabel = computed(() => {
  if (!adminToken.value) return '未设置令牌'
  if (authChecking.value) return '校验中…'
  return authOk.value ? '令牌有效' : '令牌未验证'
})
const tokenTagType = computed(() => (authOk.value ? 'success' : adminToken.value ? 'warning' : 'danger'))

async function verifyToken(silent = true) {
  if (!adminToken.value) {
    authOk.value = false
    return
  }
  authChecking.value = true
  try {
    await fetchStats()
    authOk.value = true
    if (!silent) ElMessage.success('令牌验证通过，后端连接正常')
  } catch (error) {
    authOk.value = false
    if (!silent) ElMessage.error(errorText(error))
  } finally {
    authChecking.value = false
  }
}

function openTokenDialog() {
  tokenDraft.value = adminToken.value
  tokenDialog.value = true
}

async function applyToken() {
  const value = tokenDraft.value.trim()
  if (!value) {
    ElMessage.warning('请输入管理令牌')
    return
  }
  saveToken(value)
  adminToken.value = value
  await verifyToken(false)
  if (authOk.value) tokenDialog.value = false
}

function logout() {
  saveToken('')
  authOk.value = false
  router.replace('/login')
}

watch(authError, () => {
  authOk.value = false
  if (route.path !== '/login') {
    ElMessage.warning('管理令牌无效或已过期，请重新输入')
    router.replace({ path: '/login', query: { redirect: route.fullPath } })
  }
})

// 登录页提交后只是路由切换，App 不会重新挂载，这里跟着路由和令牌补校验，
// 否则右上角会一直停在“令牌未验证”。
watch(
  () => [route.path, adminToken.value] as const,
  ([path, token]) => {
    if (path !== '/login' && token && !authOk.value && !authChecking.value) verifyToken(true)
  },
  { immediate: true },
)
</script>

<template>
  <router-view v-if="isLogin" />

  <el-container v-else class="layout">
    <el-aside width="208px" class="aside">
      <div class="brand">食衡<span>管理后台</span></div>
      <el-menu :default-active="route.path" router class="menu">
        <el-menu-item index="/">
          <el-icon><DataLine /></el-icon>
          <span>概览</span>
        </el-menu-item>
        <el-menu-item index="/recipes">
          <el-icon><Dish /></el-icon>
          <span>菜谱管理</span>
        </el-menu-item>
        <el-menu-item index="/review">
          <el-icon><Checked /></el-icon>
          <span>审核队列</span>
        </el-menu-item>
        <el-menu-item index="/knowledge">
          <el-icon><Coin /></el-icon>
          <span>向量知识库</span>
        </el-menu-item>
        <el-menu-item index="/calls">
          <el-icon><List /></el-icon>
          <span>调用日志</span>
        </el-menu-item>
        <el-menu-item index="/eval">
          <el-icon><Trophy /></el-icon>
          <span>评测回归</span>
        </el-menu-item>
      </el-menu>
    </el-aside>

    <el-container>
      <el-header height="60px" class="header">
        <div class="header-title">{{ pageTitle }}</div>
        <div class="header-right">
          <span class="base-url muted" :title="API_BASE">{{ API_BASE }}</span>
          <el-tag :type="tokenTagType" effect="plain" size="small">{{ tokenLabel }}</el-tag>
          <el-button size="small" :icon="Key" @click="openTokenDialog">更换令牌</el-button>
          <el-button size="small" :icon="SwitchButton" @click="logout">退出</el-button>
        </div>
      </el-header>

      <el-main class="main">
        <router-view />
      </el-main>
    </el-container>
  </el-container>

  <el-dialog v-model="tokenDialog" title="管理令牌" width="420px" append-to-body>
    <p class="muted" style="margin-top: 0">
      请求统一携带 X-Admin-Token 请求头。令牌需与后端 settings.admin_token 一致（默认 shiheng-admin）。
    </p>
    <el-input v-model="tokenDraft" type="password" show-password placeholder="X-Admin-Token" @keyup.enter="applyToken" />
    <template #footer>
      <el-button @click="tokenDialog = false">取消</el-button>
      <el-button type="primary" :loading="authChecking" @click="applyToken">验证并保存</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.layout {
  height: 100%;
}

.aside {
  background: #fff;
  border-right: 1px solid #e4e7ed;
  display: flex;
  flex-direction: column;
}

.brand {
  height: 60px;
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 0 20px;
  font-size: 20px;
  font-weight: 700;
  color: #16a34a;
  letter-spacing: 1px;
  border-bottom: 1px solid #e4e7ed;
  flex-shrink: 0;
}

.brand span {
  font-size: 12px;
  font-weight: 400;
  color: #8a97a3;
  letter-spacing: 0;
}

.menu {
  border-right: none;
  padding: 8px;
}

.header {
  background: #fff;
  border-bottom: 1px solid #e4e7ed;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.header-title {
  font-size: 16px;
  font-weight: 600;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 10px;
}

.base-url {
  max-width: 280px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.main {
  padding: 20px 24px;
  overflow: auto;
}
</style>
