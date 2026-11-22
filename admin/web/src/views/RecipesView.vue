<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox, ElNotification } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { createRecipe, deleteRecipe, fetchRecipes, updateRecipe } from '../api/admin'
import { errorText } from '../api/http'
import type { Recipe, RecipePayload } from '../api/types'

const UNITS = ['g', '个', '只', '片', '勺', '汤匙', '茶匙', '适量', '少许']
const DIFFICULTIES = ['简单', '中等', '困难']

const recipes = ref<Recipe[]>([])
const loading = ref(false)
const saving = ref(false)
const keyword = ref('')
const page = ref(1)
const pageSize = ref(10)

const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
const formRef = ref<FormInstance>()

interface RecipeFormModel {
  name: string
  category: string
  cuisine: string
  difficulty: string
  minutes: number
  servings: number
  tags: string[]
  cookware: string[]
  image_url: string
  description: string
  stepsText: string
  ingredients: Array<{ name: string; amount: number; unit: string }>
}

function emptyForm(): RecipeFormModel {
  return {
    name: '',
    category: '家常菜',
    cuisine: '家常',
    difficulty: '简单',
    minutes: 30,
    servings: 2,
    tags: [],
    cookware: [],
    image_url: '',
    description: '',
    stepsText: '',
    ingredients: [{ name: '', amount: 0, unit: 'g' }],
  }
}

const form = reactive<RecipeFormModel>(emptyForm())

const rules: FormRules = {
  name: [{ required: true, message: '请输入菜名', trigger: 'blur' }],
  minutes: [
    { required: true, message: '请输入时长', trigger: 'change' },
    { type: 'number', min: 1, message: '时长必须大于 0', trigger: 'change' },
  ],
  servings: [
    { required: true, message: '请输入份数', trigger: 'change' },
    { type: 'number', min: 1, message: '份数必须大于 0', trigger: 'change' },
  ],
}

const pagedRows = computed(() => {
  const start = (page.value - 1) * pageSize.value
  return recipes.value.slice(start, start + pageSize.value)
})

function fmt(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  return String(Math.round(value * 10 ** digits) / 10 ** digits)
}

async function load() {
  loading.value = true
  try {
    recipes.value = await fetchRecipes(keyword.value.trim())
    const maxPage = Math.max(1, Math.ceil(recipes.value.length / pageSize.value))
    if (page.value > maxPage) page.value = maxPage
  } catch (error) {
    ElMessage.error(errorText(error))
  } finally {
    loading.value = false
  }
}

function search() {
  page.value = 1
  load()
}

async function openCreate() {
  editingId.value = null
  Object.assign(form, emptyForm())
  dialogVisible.value = true
  await nextTick()
  formRef.value?.clearValidate()
}

async function openEdit(row: Recipe) {
  editingId.value = row.id
  Object.assign(form, {
    name: row.name,
    category: row.category || '家常菜',
    cuisine: row.cuisine || '家常',
    difficulty: row.difficulty || '简单',
    minutes: row.minutes || 30,
    servings: row.servings || 2,
    tags: [...(row.tags || [])],
    cookware: [...(row.cookware || [])],
    image_url: row.image_url || '',
    description: row.description || '',
    stepsText: (row.steps || []).join('\n'),
    ingredients: (row.ingredients || []).map((item) => ({
      name: item.name,
      amount: Number(item.amount) || 0,
      unit: item.unit || 'g',
    })),
  })
  if (!form.ingredients.length) form.ingredients.push({ name: '', amount: 0, unit: 'g' })
  dialogVisible.value = true
  await nextTick()
  formRef.value?.clearValidate()
}

function addIngredient() {
  form.ingredients.push({ name: '', amount: 0, unit: 'g' })
}

function removeIngredient(index: number) {
  form.ingredients.splice(index, 1)
}

async function submit() {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  const ingredients = form.ingredients
    .filter((item) => item.name.trim())
    .map((item) => ({ name: item.name.trim(), amount: Number(item.amount) || 0, unit: item.unit || 'g' }))

  if (!ingredients.length) {
    ElMessage.warning('请至少填写一种食材')
    return
  }
  if (ingredients.some((item) => item.amount <= 0)) {
    ElMessage.warning('食材用量必须大于 0')
    return
  }

  const payload: RecipePayload = {
    name: form.name.trim(),
    category: form.category.trim() || '家常菜',
    cuisine: form.cuisine.trim() || '家常',
    difficulty: form.difficulty,
    minutes: Number(form.minutes),
    servings: Number(form.servings),
    tags: form.tags,
    cookware: form.cookware,
    image_url: form.image_url.trim(),
    description: form.description.trim(),
    steps: form.stepsText
      .split('\n')
      .map((line) => line.trim())
      .filter(Boolean),
    ingredients,
  }

  saving.value = true
  try {
    const result = editingId.value
      ? await updateRecipe(editingId.value, payload)
      : await createRecipe(payload)
    dialogVisible.value = false
    ElMessage.success(`已提交审核 #${result.review_id}，审核通过后生效`)
    if (result.warnings && result.warnings.length) {
      ElNotification({
        title: `提交成功，存在 ${result.warnings.length} 条告警`,
        message: result.warnings.join('；'),
        type: 'warning',
        duration: 8000,
      })
    }
    await load()
  } catch (error) {
    ElMessage.error(errorText(error))
  } finally {
    saving.value = false
  }
}

async function remove(row: Recipe) {
  try {
    await ElMessageBox.confirm(`确定删除菜谱「${row.name}」？此操作不可恢复。`, '删除确认', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    await deleteRecipe(row.id)
    ElMessage.success('已删除')
    await load()
  } catch (error) {
    ElMessage.error(errorText(error))
  }
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">菜谱管理</h2>
        <p class="page-sub">新增与修改会先进入审核队列，审核通过后才写入正式数据</p>
      </div>
      <el-button type="primary" @click="openCreate">新增菜谱</el-button>
    </div>

    <div class="panel">
      <div class="toolbar">
        <el-input
          v-model="keyword"
          placeholder="按菜名搜索"
          clearable
          style="width: 240px"
          @keyup.enter="search"
          @clear="search"
        />
        <el-button @click="search">搜索</el-button>
        <div class="spacer"></div>
        <span class="muted">共 {{ recipes.length }} 道菜谱</span>
      </div>

      <el-table v-loading="loading" :data="pagedRows" row-key="id" stripe>
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column label="菜名" min-width="220">
          <template #default="{ row }">
            <div class="dish-name">{{ row.name }}</div>
            <div class="muted">
              {{ row.cuisine || '未标注菜系' }} · {{ (row.cookware || []).join('、') || '自动推断厨具' }} ·
              {{ (row.steps || []).length }} 个步骤
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="category" label="分类" width="110" />
        <el-table-column label="时长" width="90" align="right">
          <template #default="{ row }">{{ row.minutes }} 分钟</template>
        </el-table-column>
        <el-table-column prop="servings" label="份数" width="70" align="right" />
        <el-table-column label="kcal/份" width="100" align="right">
          <template #default="{ row }">{{ fmt(row.nutrition?.kcal) }}</template>
        </el-table-column>
        <el-table-column label="标签" min-width="160">
          <template #default="{ row }">
            <el-tag v-for="tag in (row.tags || []).slice(0, 5)" :key="tag" size="small" class="tag">
              {{ tag }}
            </el-tag>
            <span v-if="!(row.tags || []).length" class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="150" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
            <el-button link type="danger" size="small" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty description="没有匹配的菜谱" />
        </template>
      </el-table>

      <el-pagination
        v-model:current-page="page"
        v-model:page-size="pageSize"
        class="pager"
        :page-sizes="[10, 20, 50]"
        :total="recipes.length"
        layout="total, sizes, prev, pager, next"
        background
      />
    </div>

    <el-dialog
      v-model="dialogVisible"
      :title="editingId ? `编辑菜谱 #${editingId}（提交后进入审核队列）` : '新增菜谱（提交后进入审核队列）'"
      width="820px"
      :close-on-click-modal="false"
      top="5vh"
    >
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top">
        <el-form-item label="菜名" prop="name">
          <el-input v-model="form.name" placeholder="请输入菜名" />
        </el-form-item>

        <el-row :gutter="12">
          <el-col :span="8">
            <el-form-item label="分类">
              <el-input v-model="form.category" placeholder="家常菜" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="菜系">
              <el-input v-model="form.cuisine" placeholder="家常" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="难度">
              <el-select v-model="form.difficulty">
                <el-option v-for="item in DIFFICULTIES" :key="item" :label="item" :value="item" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>

        <el-row :gutter="12">
          <el-col :span="8">
            <el-form-item label="时长（分钟）" prop="minutes">
              <el-input-number v-model="form.minutes" :min="1" :step="5" controls-position="right" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="份数" prop="servings">
              <el-input-number v-model="form.servings" :min="1" controls-position="right" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="标签">
              <el-select v-model="form.tags" multiple filterable allow-create default-first-option placeholder="回车创建标签">
                <el-option v-for="tag in form.tags" :key="tag" :label="tag" :value="tag" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>

        <el-form-item label="所需厨具">
          <el-select v-model="form.cookware" multiple filterable allow-create default-first-option placeholder="如：炒锅、蒸锅（留空自动推断）">
            <el-option v-for="item in form.cookware" :key="item" :label="item" :value="item" />
          </el-select>
        </el-form-item>

        <el-form-item label="图片地址">
          <el-input v-model="form.image_url" placeholder="图片 URL 或站内路径；清空表示移除图片" />
        </el-form-item>

        <el-form-item label="简介">
          <el-input v-model="form.description" type="textarea" :rows="2" />
        </el-form-item>

        <el-form-item label="步骤（每行一步）">
          <el-input v-model="form.stepsText" type="textarea" :rows="5" placeholder="1. 热锅倒油&#10;2. 下食材翻炒" />
        </el-form-item>

        <el-form-item label="食材与用量（名称须与食材库一致）">
          <div style="width: 100%">
            <div v-for="(item, index) in form.ingredients" :key="index" class="ing-row">
              <el-input v-model="item.name" placeholder="食材名" />
              <el-input-number
                v-model="item.amount"
                :min="0"
                :precision="1"
                :step="10"
                controls-position="right"
                style="width: 100%"
              />
              <el-select v-model="item.unit">
                <el-option v-for="unit in UNITS" :key="unit" :label="unit" :value="unit" />
              </el-select>
              <el-button link type="danger" :disabled="form.ingredients.length === 1" @click="removeIngredient(index)">
                移除
              </el-button>
            </div>
            <el-button size="small" @click="addIngredient">+ 添加食材</el-button>
          </div>
        </el-form-item>
      </el-form>

      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submit">提交审核</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.dish-name {
  font-weight: 600;
}

.tag {
  margin: 0 4px 4px 0;
}

.pager {
  margin-top: 16px;
  justify-content: flex-end;
}
</style>
