<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { fetchKnowledge, reindexKnowledge } from '../api/admin'
import { errorText } from '../api/http'
import type { KnowledgeStatus, ReindexResult } from '../api/types'

const status = ref<KnowledgeStatus | null>(null)
const loading = ref(false)
const running = ref(false)
const lastResult = ref<ReindexResult | null>(null)

const supported = computed(() => ['postgresql', 'sqlite'].includes(status.value?.backend ?? ''))
const canReindex = computed(() => {
  const value = status.value
  return !!value && supported.value && value.configured && value.pending > 0 && !running.value
})

const message = computed(() => {
  const value = status.value
  if (!value) return ''
  if (!supported.value) return '当前数据库暂不支持向量知识库。'
  if (!value.configured) return '尚未配置嵌入服务（SiliconFlow 密钥或本地 fastembed 模型）；不会生成伪向量，也不会冒充语义检索。'
  if (value.pending > 0) return '仅当前内容版本和模型版本一致的向量参与检索；待索引条目仍可走规则推荐。'
  return '当前已审核菜谱的向量索引均已就绪。'
})

async function load() {
  loading.value = true
  try {
    status.value = await fetchKnowledge()
  } catch (error) {
    ElMessage.error(errorText(error))
  } finally {
    loading.value = false
  }
}

async function reindex() {
  try {
    await ElMessageBox.confirm('将向嵌入服务发送最多 16 道已审核菜谱，可能产生调用费用。是否继续？', '补建向量', {
      type: 'warning',
      confirmButtonText: '继续',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  running.value = true
  lastResult.value = null
  try {
    const result = await reindexKnowledge(16)
    lastResult.value = result
    ElMessage.success(
      `本批完成 ${result.indexed} 道；失败 ${result.failed} 道；版本已变化 ${result.stale} 道；仍待处理 ${result.remaining} 道`,
    )
  } catch (error) {
    ElMessage.error(errorText(error))
  } finally {
    running.value = false
    await load()
  }
}

onMounted(load)
</script>

<template>
  <div v-loading="loading" class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">向量知识库</h2>
        <p class="page-sub">菜谱库 → bge-m3 → PostgreSQL / pgvector → 硬约束过滤后的语义召回</p>
      </div>
      <div>
        <el-button :disabled="loading" @click="load">刷新状态</el-button>
        <el-button type="primary" :disabled="!canReindex" :loading="running" @click="reindex">
          {{ running ? '正在向量化…' : '补建下一批向量' }}
        </el-button>
      </div>
    </div>

    <div class="metric-grid">
      <div class="metric-card">
        <div class="metric-value">{{ status?.total ?? '—' }}</div>
        <div class="metric-label">已审核菜谱</div>
      </div>
      <div class="metric-card">
        <div class="metric-value">{{ status?.ready ?? '—' }}</div>
        <div class="metric-label">有效向量</div>
      </div>
      <div class="metric-card">
        <div class="metric-value">{{ status?.pending ?? '—' }}</div>
        <div class="metric-label">待索引</div>
      </div>
    </div>

    <div class="panel">
      <el-alert :title="message" :type="supported ? 'info' : 'warning'" :closable="false" show-icon />
      <el-descriptions :column="2" border style="margin-top: 16px">
        <el-descriptions-item label="数据库">{{ status?.backend ?? '—' }}</el-descriptions-item>
        <el-descriptions-item label="嵌入模型">{{ status?.model ?? '—' }}</el-descriptions-item>
        <el-descriptions-item label="向量维度">{{ status?.dimensions ?? '—' }}</el-descriptions-item>
        <el-descriptions-item label="服务配置">
          <el-tag :type="status?.configured ? 'success' : 'danger'" size="small">
            {{ status?.configured ? '已配置' : '未配置' }}
          </el-tag>
        </el-descriptions-item>
      </el-descriptions>

      <el-alert
        v-if="lastResult"
        style="margin-top: 16px"
        type="success"
        :closable="false"
        :title="`本批完成 ${lastResult.indexed} 道；失败 ${lastResult.failed} 道；版本变化 ${lastResult.stale} 道；剩余 ${lastResult.remaining} 道`"
      />

      <div class="muted hints">
        <p>草稿和驳回内容不会向量化。审核修改后旧向量立即失效；嵌入失败可重试，删除菜谱同时删除向量。</p>
        <p>营养仍由程序计算，不由模型估算。每次最多补建 16 道菜，只处理缺失或过期向量。</p>
      </div>
    </div>
  </div>
</template>

<style scoped>
.hints {
  margin-top: 16px;
  line-height: 1.8;
}

.hints p {
  margin: 4px 0;
}
</style>
