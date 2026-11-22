<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { decideReview, fetchReview } from '../api/admin'
import { errorText } from '../api/http'
import type { ReviewItem } from '../api/types'

const FIELD_LABELS: Record<string, string> = {
  name: '名称',
  category: '分类',
  cuisine: '菜系',
  minutes: '时长（分钟）',
  servings: '份数',
  difficulty: '难度',
  cookware: '厨具',
  tags: '标签',
  image_url: '图片地址',
  description: '简介',
  steps: '步骤',
  ingredients: '食材用量',
  aliases: '别名',
  kcal: '热量 kcal/100g',
  protein: '蛋白质 g/100g',
  fat: '脂肪 g/100g',
  carbs: '碳水 g/100g',
  fiber: '膳食纤维 g/100g',
  sodium: '钠 mg/100g',
  edible_rate: '可食部比例',
  allergen_codes: '过敏原',
  source: '数据来源',
}

const rows = ref<ReviewItem[]>([])
const loading = ref(false)
const submitting = ref(false)
const status = ref('pending')
const detail = ref<ReviewItem | null>(null)
const dialogVisible = ref(false)
const note = ref('')
const ack = ref(false)

function reviewValue(key: string, value: unknown): string {
  if (value === undefined) return '未提供（保留原值）'
  if (value === null) return '未知（null）'
  if (key === 'ingredients' && Array.isArray(value)) {
    return (
      value
        .map((item) => {
          const row = item as Record<string, unknown>
          return `${String(row.name ?? '')} · ${row.amount == null ? '未知用量' : String(row.amount)} ${String(
            row.unit || 'g',
          )}`
        })
        .join('\n') || '（空）'
    )
  }
  if (key === 'steps' && Array.isArray(value)) {
    return value.map((step, index) => `${index + 1}. ${String(step)}`).join('\n') || '（空）'
  }
  if (key === 'cookware' && Array.isArray(value) && value.length === 0) return '自动推断'
  if (Array.isArray(value)) return value.join('、') || '（空）'
  return String(value) === '' ? '（空）' : String(value)
}

const warnings = computed(() => {
  const item = detail.value
  if (!item) return []
  return item.warnings.map((text) => ({ text, blocking: item.blocking.includes(text) }))
})

const diffRows = computed(() => {
  const item = detail.value
  if (!item) return []
  const draft = item.payload || {}
  const current = item.current || {}
  return Object.keys(FIELD_LABELS)
    .filter((key) => {
      if (!Object.prototype.hasOwnProperty.call(draft, key)) return false
      return item.action !== 'update' || reviewValue(key, draft[key]) !== reviewValue(key, current[key])
    })
    .map((key) => ({
      key,
      label: FIELD_LABELS[key],
      current: item.current ? reviewValue(key, current[key]) : '无记录',
      draft: reviewValue(key, draft[key]),
    }))
})

const cannotApprove = computed(() => {
  const item = detail.value
  if (!item) return true
  if (item.target_missing || item.blocking.length > 0) return true
  if (item.warnings.length > 0 && !ack.value) return true
  return false
})

const draftName = computed(() => {
  const name = detail.value?.payload?.name
  return typeof name === 'string' && name ? name : '未命名'
})

const isPending = computed(() => detail.value?.status === 'pending')
const hasBlocking = computed(() => (detail.value?.blocking?.length ?? 0) > 0)

async function load() {
  loading.value = true
  try {
    rows.value = await fetchReview(status.value)
  } catch (error) {
    ElMessage.error(errorText(error))
  } finally {
    loading.value = false
  }
}

function openDetail(row: ReviewItem) {
  detail.value = row
  note.value = ''
  ack.value = false
  dialogVisible.value = true
}

async function decide(next: 'approved' | 'rejected') {
  const item = detail.value
  if (!item) return
  if (next === 'approved' && cannotApprove.value) return
  submitting.value = true
  try {
    const result = await decideReview(item.id, {
      status: next,
      note: note.value.trim(),
      ack_warnings: next === 'approved' && ack.value,
    })
    dialogVisible.value = false
    if (next === 'approved') {
      const remaining = result.knowledge_index?.remaining ?? 0
      if (remaining > 0) {
        ElMessage.warning(`已批准；仍有 ${remaining} 道菜待向量化，请查看向量知识库`)
      } else {
        ElMessage.success('已批准并写入正式数据')
      }
    } else {
      ElMessage.success('已驳回，正式数据未变更')
    }
    await load()
  } catch (error) {
    ElMessage.error(errorText(error))
    await load()
  } finally {
    submitting.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">审核队列</h2>
        <p class="page-sub">先核对变更与告警，再批准生效；阻断问题须驳回后修正重提</p>
      </div>
      <el-button @click="load">刷新校验与对比</el-button>
    </div>

    <div class="panel">
      <div class="toolbar">
        <el-select v-model="status" style="width: 160px" @change="load">
          <el-option label="待审核" value="pending" />
          <el-option label="已通过" value="approved" />
          <el-option label="已驳回" value="rejected" />
        </el-select>
        <span class="muted">共 {{ rows.length }} 条</span>
      </div>

      <el-table v-loading="loading" :data="rows" row-key="id" stripe>
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column label="名称" min-width="200">
          <template #default="{ row }">
            <strong>{{ row.payload?.name || '未命名' }}</strong>
            <div class="muted">目标 ID：{{ row.target_id ?? '—' }}</div>
          </template>
        </el-table-column>
        <el-table-column label="类型" width="140">
          <template #default="{ row }">
            <el-tag size="small" type="info">{{ row.kind === 'recipe' ? '菜谱' : '食材' }}</el-tag>
            <el-tag size="small" :type="row.action === 'update' ? 'warning' : 'success'">
              {{ row.action === 'update' ? '修改' : '新增' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="告警" min-width="220">
          <template #default="{ row }">
            <el-tag v-if="row.blocking?.length" size="small" type="danger">
              阻断 {{ row.blocking.length }} 条
            </el-tag>
            <el-tag v-else-if="row.warnings?.length" size="small" type="warning">
              需确认 {{ row.warnings.length }} 条
            </el-tag>
            <span v-else class="muted">无告警</span>
            <el-tag v-if="row.target_missing" size="small" type="danger" style="margin-left: 6px">目标已删除</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" width="170">
          <template #default="{ row }">{{ (row.created_at || '').replace('T', ' ').slice(0, 19) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="110" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openDetail(row)">
              {{ row.status === 'pending' ? '审核' : '查看' }}
            </el-button>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty description="没有审核记录" />
        </template>
      </el-table>
    </div>

    <el-dialog v-model="dialogVisible" :title="`审核 #${detail?.id ?? ''} · ${draftName}`" width="900px" top="4vh">
      <template v-if="detail">
        <div class="toolbar">
          <el-tag type="info">{{ detail.kind === 'recipe' ? '菜谱' : '食材' }}</el-tag>
          <el-tag :type="detail.action === 'update' ? 'warning' : 'success'">
            {{ detail.action === 'update' ? '修改' : '新增' }}
          </el-tag>
          <el-tag>{{ detail.status }}</el-tag>
          <span class="muted">{{ (detail.created_at || '').replace('T', ' ').slice(0, 19) }}</span>
        </div>

        <el-alert
          v-if="detail.target_missing"
          type="error"
          :closable="false"
          title="更新目标已被删除"
          description="请驳回草稿，系统不会自动重建记录。"
          style="margin-bottom: 12px"
        />

        <el-alert
          v-if="detail.blocking?.length"
          type="error"
          :closable="false"
          title="存在阻断问题，不能批准"
          style="margin-bottom: 12px"
        />
        <el-alert
          v-else-if="detail.warnings?.length"
          type="warning"
          :closable="false"
          :title="`${detail.warnings.length} 条告警，批准前须人工确认`"
          style="margin-bottom: 12px"
        />

        <ul v-if="warnings.length" class="warning-list">
          <li v-for="item in warnings" :key="item.text" :class="{ blocking: item.blocking }">
            <strong>{{ item.blocking ? '【阻断】' : '【需确认】' }}</strong>{{ item.text }}
          </li>
        </ul>

        <h4 class="section-title">
          {{ detail.action === 'update' ? `变更字段（${diffRows.length} 项）` : '待生效内容' }}
        </h4>
        <el-table v-if="diffRows.length" :data="diffRows" size="small" border max-height="320">
          <el-table-column prop="label" label="字段" width="150" />
          <el-table-column prop="current" label="当前正式数据" min-width="220">
            <template #default="{ row }"><span class="pre-cell">{{ row.current }}</span></template>
          </el-table-column>
          <el-table-column prop="draft" label="待生效草稿" min-width="220">
            <template #default="{ row }"><span class="pre-cell draft">{{ row.draft }}</span></template>
          </el-table-column>
        </el-table>
        <div v-else class="muted" style="margin-bottom: 12px">草稿字段与当前正式数据一致。</div>

        <el-collapse>
          <el-collapse-item title="查看完整草稿 JSON" name="json">
            <pre class="pre">{{ JSON.stringify(detail.payload, null, 2) }}</pre>
          </el-collapse-item>
        </el-collapse>

        <el-form v-if="detail.status === 'pending'" label-position="top" style="margin-top: 12px">
          <el-form-item label="审核备注（可选）">
            <el-input v-model="note" placeholder="填写审核备注" />
          </el-form-item>
          <el-checkbox
            v-if="detail.warnings.length && !detail.blocking.length"
            v-model="ack"
            style="margin-bottom: 8px"
          >
            我已逐条核对上述告警，确认数据来源与营养差异可接受，并知悉未知值将保留为空。
          </el-checkbox>
        </el-form>
      </template>

      <template #footer>
        <template v-if="isPending">
          <el-button :loading="submitting" @click="decide('rejected')">驳回草稿</el-button>
          <el-tooltip
            :disabled="!cannotApprove"
            content="存在阻断问题或尚未勾选确认告警"
            placement="top"
          >
            <span>
              <el-button type="primary" :disabled="cannotApprove" :loading="submitting" @click="decide('approved')">
                {{ hasBlocking ? '请先解决阻断问题' : '批准并生效' }}
              </el-button>
            </span>
          </el-tooltip>
        </template>
        <el-button v-else @click="dialogVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.warning-list {
  margin: 0 0 14px;
  padding: 12px 12px 12px 30px;
  background: #fff7e8;
  color: #b25e09;
  border-radius: 8px;
  font-size: 13px;
  line-height: 1.7;
}

.warning-list li.blocking {
  color: #a51d1d;
}

.section-title {
  margin: 16px 0 8px;
  font-size: 14px;
}

.pre-cell {
  white-space: pre-wrap;
  word-break: break-all;
  font-size: 12px;
  line-height: 1.6;
}

.pre-cell.draft {
  color: #15803d;
}
</style>
