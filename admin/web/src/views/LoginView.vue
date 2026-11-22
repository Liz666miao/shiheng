<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Key } from '@element-plus/icons-vue'
import { API_BASE, adminToken, errorText, saveToken } from '../api/http'
import { fetchStats } from '../api/admin'

const route = useRoute()
const router = useRouter()

const token = ref(adminToken.value)
const loading = ref(false)

async function submit() {
  const value = token.value.trim()
  if (!value) {
    ElMessage.warning('请输入管理令牌')
    return
  }
  saveToken(value)
  loading.value = true
  try {
    await fetchStats()
    ElMessage.success('登录成功')
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
    router.replace(redirect)
  } catch (error) {
    ElMessage.error(errorText(error))
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <el-card class="login-card" shadow="never">
      <div class="brand">食衡</div>
      <div class="sub">饮食推荐系统 · 管理后台</div>
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="管理令牌">
          <el-input
            v-model="token"
            type="password"
            show-password
            size="large"
            placeholder="请输入 X-Admin-Token"
            @keyup.enter="submit"
          >
            <template #prefix>
              <el-icon><Key /></el-icon>
            </template>
          </el-input>
        </el-form-item>
      </el-form>
      <el-button type="primary" size="large" class="submit" :loading="loading" @click="submit">
        连接后端
      </el-button>
      <p class="hint">
        令牌需与后端 settings.admin_token 一致（默认 shiheng-admin）。登录后保存在本地，所有请求自动携带
        X-Admin-Token 请求头。
      </p>
      <p class="hint mono">{{ API_BASE }}</p>
    </el-card>
  </div>
</template>

<style scoped>
.login-page {
  min-height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: linear-gradient(135deg, #eef8f1 0%, #f5f7fa 55%, #eef2f7 100%);
}

.login-card {
  width: 100%;
  max-width: 400px;
  border-radius: 14px;
  padding: 8px 6px;
}

.brand {
  font-size: 28px;
  font-weight: 700;
  color: #16a34a;
  letter-spacing: 2px;
  text-align: center;
}

.sub {
  text-align: center;
  color: #7a8996;
  font-size: 13px;
  margin: 6px 0 24px;
}

.submit {
  width: 100%;
}

.hint {
  margin: 16px 0 0;
  color: #8a97a3;
  font-size: 12px;
  line-height: 1.7;
}

.mono {
  font-family: ui-monospace, Consolas, monospace;
  word-break: break-all;
}
</style>
