<template>
  <AuthGate>
    <view class="page">
      <view class="header">
        <view class="headerMain">
          <view class="headerAvatar">衡</view>
          <view>
            <text class="headerTitle">食衡 AI</text>
            <text class="headerSub">选菜 · 算营养 · 记餐盘</text>
          </view>
        </view>
        <view class="headerActions">
          <text class="headerLink" @click="openHistory">历史</text>
          <text class="headerLink" @click="resetSession">新对话</text>
        </view>
      </view>

      <view v-if="showHistory" class="historyPanel">
        <text class="interruptHint">仅恢复本机缓存消息，最多保留最近 20 个会话。</text>
        <text v-if="historyLoading" class="historyEmpty">正在加载历史索引…</text>
        <view v-if="historyError" class="errorPanel">
          <text>{{ historyError }}</text>
          <button class="textAction" @click="loadHistory">重新加载</button>
        </view>
        <text v-if="!historyLoading && sessions.length === 0" class="historyEmpty">还没有历史会话</text>
        <template v-else>
          <view
            v-for="item in sessions"
            :key="item.session_id"
            class="historyItem"
            @click="switchSession(item)"
          >
            <text class="historyTitle">{{ item.session_id === sessionId ? '当前 · ' : '' }}{{ item.title || '未命名会话' }}</text>
            <text class="historyMeta">{{ (readConversation(item.session_id) ? '本机缓存 · ' : '仅历史索引 · ') + (item.updated_at ? item.updated_at.slice(5, 16).replace('T', ' ') : '') + (item.summary ? ` · ${item.summary.slice(0, 24)}` : '') }}</text>
          </view>
        </template>
      </view>

      <view class="msgList">
        <text v-if="cacheError" class="interruptHint">本机存储空间不足，本次消息可能无法在下次恢复。</text>
        <button v-if="missingCache" class="ghostAction" @click="resetSession">新建对话</button>
        <view
          v-for="m in messages"
          :key="m.id"
          :class="m.role === 'user' ? 'rowUser' : 'rowAssistant'"
        >
          <view v-if="m.role === 'assistant'" class="avatar">衡</view>
          <view :class="m.role === 'user' ? 'bubbleUser' : 'bubbleAssistant'">
            <text class="text">{{ m.content }}{{ m.streaming && sending ? '▍' : '' }}</text>

            <view v-if="m.role === 'assistant' && m.toolCalls && m.toolCalls.length > 0">
              <view class="toolToggle" @click="toggleTools(m.id)">
                <text class="toolToggleText">执行过程 · {{ uniqueTools(m.toolCalls).length }} 步</text>
                <text class="toolToggleAction">{{ expandedTools[m.id] ? '收起' : '展开' }}</text>
              </view>
              <view v-if="expandedTools[m.id]" class="toolList">
                <text v-for="tool in uniqueTools(m.toolCalls)" :key="tool" class="toolItem">{{ tool }}</text>
              </view>
            </view>

            <view v-if="m.role === 'assistant' && m.cards && m.cards.length > 0" class="cardList">
              <template
                v-for="(card, idx) in (m.cards || [])"
                :key="(card.type || 'recipe') + '-' + (card.recipe_id || idx) + '-' + idx"
              >
                <view v-if="card.type === 'diary_saved'" class="card">
                  <text class="cardTitle">已记入{{ MEAL_LABELS[card.meal_type || ''] || '餐盘' }}</text>
                  <text class="cardMeta">可以到「餐盘」页查看今天的汇总。</text>
                </view>

                <view v-else-if="card.type === 'nutrition'" class="card" @click="goDetail(card.recipe_id)">
                  <view class="cardHead">
                    <text class="cardTitle">{{ card.name || '营养结果' }}</text>
                    <text class="cardBadge">{{ card.basis || '每份' }}</text>
                  </view>
                  <view v-if="!hideKcal" class="kcalRow">
                    <text class="kcalValue">{{ fmt(card.nutrition?.kcal) }}</text>
                    <text class="kcalUnit">kcal</text>
                  </view>
                  <view class="macroRow">
                    <text class="macro">蛋白 {{ fmt(card.nutrition?.protein, 'g') }}</text>
                    <text class="macro">脂肪 {{ fmt(card.nutrition?.fat, 'g') }}</text>
                    <text class="macro">碳水 {{ fmt(card.nutrition?.carbs, 'g') }}</text>
                  </view>
                  <text
                    v-for="(warning, wi) in (card.warnings || card.nutrition?.warnings || [])"
                    :key="'warning-' + wi"
                    class="flag"
                  >· {{ warning }}</text>
                  <text v-for="flag in (card.flags || [])" :key="flag.code" class="flag">· {{ flag.detail }}</text>
                </view>

                <view v-else-if="card.type === 'composed'" class="card">
                  <view class="cardHead">
                    <text class="cardTitle">{{ card.name || '组合菜' }}</text>
                    <text class="cardBadge">AI 组合</text>
                  </view>
                  <text class="cardMeta">
                    {{ [card.category, card.minutes ? `${card.minutes} 分钟` : '', card.servings ? `${card.servings} 人份` : '']
                      .filter(Boolean).join(' · ') }}
                  </text>
                  <view v-if="!hideKcal" class="kcalRow">
                    <text class="kcalValue">{{ fmt(card.nutrition?.kcal) }}</text>
                    <text class="kcalUnit">kcal</text>
                  </view>
                  <view class="macroRow">
                    <text class="macro">蛋白 {{ fmt(card.nutrition?.protein, 'g') }}</text>
                    <text class="macro">脂肪 {{ fmt(card.nutrition?.fat, 'g') }}</text>
                    <text class="macro">碳水 {{ fmt(card.nutrition?.carbs, 'g') }}</text>
                  </view>
                  <text v-if="card.reason" class="cardReason">{{ card.reason }}</text>
                  <view v-if="(card.ingredients || []).length > 0" class="composeBlock">
                    <text class="composeLabel">食材</text>
                    <text class="composeItems">
                      {{ (card.ingredients || []).map((item) => `${item.name} ${Math.round(item.grams)}g`).join('、') }}
                    </text>
                  </view>
                  <view v-if="(card.steps || []).length > 0" class="composeBlock">
                    <text class="composeLabel">做法</text>
                    <text
                      v-for="(step, si) in (card.steps || []).slice(0, 8)"
                      :key="si"
                      class="composeStep"
                    >{{ si + 1 }}. {{ step }}</text>
                  </view>
                  <text
                    v-for="(warning, wi) in (card.nutrition?.warnings || [])"
                    :key="'warning-' + wi"
                    class="flag"
                  >· {{ warning }}</text>
                </view>

                <view v-else class="card" @click="goDetail(card.recipe_id)">
                  <view class="cardTop">
                    <view class="cardThumb">
                      <text class="cardEmoji">{{ dishEmoji(card.name || '') }}</text>
                    </view>
                    <view class="cardMain">
                      <view class="cardHead">
                        <text class="cardTitle">{{ card.name }}</text>
                        <text v-if="!hideKcal && card.nutrition?.kcal != null" class="cardKcal">
                          {{ Math.round(card.nutrition?.kcal ?? 0) }} kcal
                        </text>
                      </view>
                      <text class="cardMeta">{{ (card.minutes ? `${card.minutes} 分钟` : '') + (card.coverage != null ? ` · 主料覆盖 ${Math.round(card.coverage * 100)}%` : '') }}</text>
                    </view>
                  </view>

                  <text v-if="card.reason" class="cardReason">{{ card.reason }}</text>

                  <text v-if="card.have && card.have.length > 0" class="cardHave">已有：{{ card.have?.join('、') }}</text>
                  <text v-if="card.missing && card.missing.length > 0" class="cardMissing">还缺：{{ card.missing?.slice(0, 4).join('、') }}</text>
                  <text
                    v-for="s in (card.substitutes || []).slice(0, 2)"
                    :key="s.missing"
                    class="cardSwap"
                  >{{ s.missing }} 可用 {{ s.options.slice(0, 2).join(' / ') }} 替代</text>
                </view>
              </template>
            </view>

            <text v-if="m.role === 'assistant' && !m.local" class="aiHint">
              {{ m.aiGenerated ? 'AI 辅助生成' : '规则处理' }} · 数值由程序计算
            </text>
          </view>
        </view>

        <view v-if="messages.length === 1 && !sessionId && !pending && !sending" class="starter">
          <text class="starterHint">可以这样说</text>
          <view class="starterGrid">
            <button v-for="p in QUICK_PROMPTS" :key="p" class="starterCard" @click="send(p)">
              <text class="starterText">{{ p }}</text>
            </button>
          </view>
        </view>

        <view v-if="clarify" class="interrupt">
          <text class="interruptTitle">{{ clarify?.question }}</text>
          <view class="optionRow">
            <button
              v-for="opt in clarifyOptions(clarify?.options)"
              :key="opt"
              class="optionChip"
              :disabled="sending"
              @click="answer({ text: opt })"
            >{{ opt }}</button>
          </view>
          <text class="interruptHint">也可以直接在下方输入回答</text>
          <button class="textAction" :disabled="sending" @click="answer({ skip: true })">跳过，先按已有信息继续</button>
        </view>

        <view v-else-if="confirmIngredients" class="interrupt">
          <text class="stepLabel">确认食材</text>
          <text class="interruptTitle">{{ confirmIngredients?.question }}</text>
          <text class="interruptHint">名称与克数可直接修改。删除项不参与计算，原重量仍计入数据覆盖率。</text>
          <view
            v-for="(item, index) in ingredients"
            :key="index"
            :class="['ingredientRow', { ignoredRow: item.ignored }]"
          >
            <view class="ingredientFields">
              <input
                class="nameInput"
                :value="item.name"
                :disabled="sending || item.ignored"
                :maxlength="80"
                placeholder="食材名称"
                @input="onIngredientNameInput(index, $event)"
              />
              <view class="writeInputBox">
                <input
                  class="writeInput"
                  type="digit"
                  :value="item.grams"
                  :disabled="sending || item.ignored"
                  placeholder="克数"
                  @input="onIngredientGramsInput(index, $event)"
                />
                <text class="writeUnit">g</text>
              </view>
            </view>
            <view class="ingredientFoot">
              <text class="interruptHint">{{ item.ignored ? '已忽略，保留原重量' : confirmIngredients?.items?.[index]?.status === 'unresolved' ? '未匹配，请修改名称后确认' : '按实际食用量填写' }}</text>
              <button class="textAction" :disabled="sending" @click="updateIngredient(index, 'ignored', !item.ignored)">{{ item.ignored ? '恢复' : '删除' }}</button>
            </view>
          </view>
          <view class="writeRow">
            <text class="itemName">这些食材共做几份</text>
            <view class="writeInputBox">
              <input class="writeInput" type="digit" :value="servings" :disabled="sending" @input="onServingsInput" />
              <text class="writeUnit">份</text>
            </view>
          </view>
          <view class="actionRow">
            <button class="primaryAction" :disabled="sending" @click="submitIngredients">确认并继续</button>
            <button class="ghostAction" :disabled="sending" @click="answer({ cancel: true })">取消</button>
          </view>
        </view>

        <view v-else-if="confirmWrite" class="interrupt">
          <text class="interruptTitle">{{ confirmWrite?.question }}</text>
          <text class="interruptMeta">{{ confirmWrite?.date }} · 可改餐次和份量</text>

          <view class="writeMealRow">
            <text
              v-for="[key, label] in MEAL_OPTIONS"
              :key="key"
              :class="draftMeal === key ? 'writeMealChipActive' : 'writeMealChip'"
              @click="setDraftMeal(key)"
            >{{ label }}</text>
          </view>

          <view v-for="(entry, idx) in draftEntries" :key="idx" class="writeRow">
            <text class="itemName">{{ entry.name || entry.food_name || '菜谱' }}</text>
            <view v-if="entry.recipe_id" class="writeInputBox">
              <input
                class="writeInput"
                :disabled="sending"
                type="digit"
                :value="String(entry.servings ?? 1)"
                @input="onDraftServingsInput(idx, $event)"
              />
              <text class="writeUnit">份</text>
            </view>
            <view v-else class="writeInputBox">
              <input
                class="writeInput"
                :disabled="sending"
                type="number"
                :value="String(entry.grams ?? 100)"
                @input="onDraftGramsInput(idx, $event)"
              />
              <text class="writeUnit">g</text>
            </view>
          </view>

          <view class="actionRow">
            <button class="primaryAction" :disabled="sending" @click="submitWrite">确认记录</button>
            <button class="ghostAction" :disabled="sending" @click="answer({ cancel: true })">取消</button>
          </view>
        </view>

        <view v-if="conversation.error && !sending" class="errorPanel">
          <text class="interruptTitle">本次未完成</text>
          <text class="interruptHint">{{ conversation.error }}</text>
          <text class="interruptHint">若刚才正在记录餐盘，请先检查记录；网络超时不代表服务端未处理。</text>
          <view class="actionRow">
            <button v-if="conversation.retry" class="primaryAction" @click="onRetry">重试本次请求</button>
            <button v-if="canEditFailed" class="ghostAction" @click="editFailedMessage">修改输入</button>
            <button class="ghostAction" @click="resetSession">新对话</button>
          </view>
        </view>

        <view v-if="sending" class="rowAssistant">
          <view class="avatar">衡</view>
          <view class="bubbleAssistant">
            <text class="typing">{{ streamHint || '正在处理…' }}</text>
            <text v-if="liveTools.length > 1" class="interruptHint">已完成：{{ liveTools.slice(0, -1).join('、') }}</text>
          </view>
        </view>
      </view>

      <view
        :class="['inputBar', { inputBarH5: IS_H5 }]"
        :style="keyboardInset ? { bottom: `${keyboardInset}px` } : undefined"
      >
        <text class="safetyNotice">AI 助手 · 内容仅供参考，不构成医疗建议</text>
        <view class="composerRow">
          <textarea
            class="input"
            :value="input"
            :disabled="inputBlocked || Boolean(conversation.error)"
            :placeholder="placeholderText"
            placeholder-class="placeholder"
            auto-height
            fixed
            :maxlength="1000"
            :cursor-spacing="24"
            confirm-type="send"
            @input="onInputChange"
            @confirm="send()"
          />
          <button
            class="sendBtn"
            :disabled="inputBlocked || !input.trim() || Boolean(conversation.error)"
            @click="send()"
          >
            {{ sending ? '处理中' : '发送' }}
          </button>
        </view>
        <text class="inputHint">发送的文本可能由模型处理，请勿填写无关敏感信息</text>
      </view>
    </view>
  </AuthGate>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import AuthGate from '@/components/AuthGate.vue'
import {
  type AgentChatResponse,
  type AgentSession,
  ApiError,
  IDENTITY_CLEARED,
  type ResumeAnswer,
  chatAgent,
  chatAgentStream,
  errorMessage,
  listSessions,
  resumeChat,
} from '@/services/api'
import { dishEmoji } from '@/utils/dish'
import { eventValue } from '@/utils/events'
import { useHideKcal } from '@/utils/preferences'
import {
  type Conversation,
  type RetryAction,
  activeSession,
  activateSession,
  cachedConversations,
  prepareIngredientAnswer,
  readConversation,
  saveConversation,
} from '@/services/chat-cache'


const IS_H5 = process.env.UNI_PLATFORM === 'h5'
const GREETING = '今天想吃什么？告诉我口味、时间或手头的食材，我们一起选一道合适的菜。也可以估算营养、记录一餐。'
const NO_CACHE = '本机没有这段对话的消息记录，暂时无法恢复原内容和确认卡。为避免混淆，请新建对话；历史索引不代表消息已同步。'
const QUICK_PROMPTS = ['清淡、20 分钟内', '有鸡蛋和番茄能做什么', '土豆炒五花肉', '帮我记一顿午餐']

function createConversation(id = ''): Conversation {
  return {
    sessionId: id, messages: [{ id: Date.now(), role: 'assistant', content: id ? NO_CACHE : GREETING, local: true }],
    pending: null, ingredients: [], servings: '1', meal: 'lunch', entries: [], updatedAt: Date.now(),
  }
}

const MEAL_LABELS: Record<string, string> = {
  breakfast: '早餐',
  lunch: '午餐',
  dinner: '晚餐',
  snack: '加餐',
}

const MEAL_OPTIONS = Object.entries(MEAL_LABELS)

function fmt(value: number | null | undefined, unit = ''): string {
  if (value == null) return '—'
  return `${Math.round(value * 10) / 10}${unit}`
}

function uniqueTools(tools?: string[]): string[] {
  return Array.from(new Set(tools || []))
}

function clarifyOptions(options?: string[]): string[] {
  return (options || []).filter((opt) => !/跳过/.test(opt))
}

const initialId = activeSession()
const conversation = ref<Conversation>(readConversation(initialId) || createConversation(initialId))
const [hideKcal] = useHideKcal()
const input = ref('')
const sending = ref(false)
const sessions = ref<AgentSession[]>([])
const showHistory = ref(false)
const historyLoading = ref(false)
const historyError = ref('')
const cacheError = ref(false)
const keyboardInset = ref(0)
const expandedTools = ref<Record<number, boolean>>({})
const streamHint = ref('')
const liveTools = ref<string[]>([])
let nextSeq = Date.now() + 1
let busy = false
let generation = 0
let scrollTimer: ReturnType<typeof setTimeout> | null = null

const sessionId = computed(() => conversation.value.sessionId)
const messages = computed(() => conversation.value.messages)
const pending = computed(() => conversation.value.pending)
const ingredients = computed(() => conversation.value.ingredients)
const servings = computed(() => conversation.value.servings)
const draftMeal = computed(() => conversation.value.meal)
const draftEntries = computed(() => conversation.value.entries)
const missingCache = computed(() => Boolean(sessionId.value && messages.value.every((m) => m.local)))
const inputBlocked = computed(() => sending.value || missingCache.value || Boolean(pending.value && pending.value.kind !== 'clarify'))
const clarify = computed(() => (pending.value?.kind === 'clarify' ? pending.value : null))
const confirmIngredients = computed(() => (pending.value?.kind === 'confirm_ingredients' ? pending.value : null))
const confirmWrite = computed(() => (pending.value?.kind === 'confirm_write' ? pending.value : null))

const placeholderText = computed(() => {
  if (sending.value) return '正在处理，请稍候…'
  if (missingCache.value) return '请新建对话开始'
  if (conversation.value.error) return '请先重试，或新建对话'
  if (pending.value && pending.value.kind !== 'clarify') return '请先确认或取消上方内容'
  if (pending.value) return '输入你的回答…'
  return '说说想吃什么，或记下这一餐…'
})

const canEditFailed = computed(() => {
  const action = conversation.value.retry
  return Boolean(action && (action.kind === 'send' || (action.kind === 'answer' && action.payload.text)))
})

function scrollToBottom() {
  if (scrollTimer) clearTimeout(scrollTimer)
  scrollTimer = setTimeout(() => {
    uni.pageScrollTo({ scrollTop: 999999, duration: 200, fail: () => {} })
  }, 60)
}

watch(conversation, () => {
  if (missingCache.value) return
  cacheError.value = !saveConversation(conversation.value)
}, { deep: true, immediate: true })

watch([conversation, sending, pending], () => {
  scrollToBottom()
}, { deep: true, immediate: true })

let viewport: VisualViewport | null = null
let syncViewport: (() => void) | null = null

function clearIdentity() {
  generation += 1
  busy = false
  sending.value = false
  conversation.value = createConversation()
  input.value = ''
  sessions.value = []
  showHistory.value = false
  expandedTools.value = {}
}

onMounted(() => {
  // #ifdef H5
  if (typeof window !== 'undefined' && window.visualViewport) {
    const current = window.visualViewport
    const sync = () => {
      // 兼容只缩小 visual viewport 的移动浏览器，键盘打开时输入区不被遮住。
      const inset = Math.max(0, window.innerHeight - current.height - current.offsetTop)
      keyboardInset.value = inset > 100 ? inset : 0
    }
    viewport = current
    syncViewport = sync
    current.addEventListener('resize', sync)
    current.addEventListener('scroll', sync)
  }
  // #endif
  uni.$on(IDENTITY_CLEARED, clearIdentity)
})

onUnmounted(() => {
  // #ifdef H5
  if (viewport && syncViewport) {
    viewport.removeEventListener('resize', syncViewport)
    viewport.removeEventListener('scroll', syncViewport)
  }
  // #endif
  generation += 1
  uni.$off(IDENTITY_CLEARED, clearIdentity)
  if (scrollTimer) clearTimeout(scrollTimer)
})

function toggleTools(id: number) {
  expandedTools.value = { ...expandedTools.value, [id]: !expandedTools.value[id] }
}

function setDraftMeal(meal: string) {
  if (busy) return
  conversation.value.meal = meal
}

function updateDraftEntry(index: number, key: 'grams' | 'servings', value: string) {
  conversation.value.entries = conversation.value.entries.map((entry, idx) => {
    if (idx !== index) return entry
    return key === 'grams' ? { ...entry, grams: value } : { ...entry, servings: value }
  })
}

function updateIngredient(index: number, key: 'name' | 'grams' | 'ignored', value: string | boolean) {
  if (busy) return
  conversation.value.ingredients = conversation.value.ingredients.map((item, idx) => {
    if (idx !== index) return item
    if (key === 'name') return { ...item, name: value as string }
    if (key === 'grams') return { ...item, grams: value as string }
    return { ...item, ignored: value as boolean }
  })
}

function pushAssistant(res: AgentChatResponse) {
  const nextPending = res.interrupt || null
  activateSession(res.session_id)
  conversation.value = {
    ...conversation.value, sessionId: res.session_id, error: '', retry: undefined, updatedAt: Date.now(),
    messages: [...conversation.value.messages, { id: nextSeq++, role: 'assistant', content: res.reply, cards: res.cards, toolCalls: res.tool_calls, aiGenerated: res.ai_generated }],
    pending: nextPending,
    ingredients: (nextPending?.items || []).map((item) => ({
      name: item.name, grams: item.grams == null ? '' : String(item.grams), ignored: item.status === 'ignored',
      originalName: item.name, originalGrams: item.grams ?? null,
    })),
    servings: String(nextPending?.servings || 1), meal: nextPending?.meal_type || 'lunch',
    entries: (nextPending?.entries || []).map((item) => ({ ...item })),
  }
}

async function execute(action: RetryAction, retry = false) {
  if (busy || missingCache.value) return
  busy = true
  sending.value = true
  streamHint.value = ''
  liveTools.value = []
  conversation.value.error = ''
  conversation.value.retry = undefined
  const version = generation
  let streamId: number | null = null
  try {
    let res: AgentChatResponse | null = null
    if (action.kind === 'answer') res = await resumeChat(sessionId.value, action.payload)
    else {
      // 重试不再追加用户消息，也不把同一条消息再次装进 history。
      const source = retry ? messages.value.slice(0, -1) : messages.value
      const history = source.filter((m) => !m.local).slice(-6).map((m) => ({ role: m.role, content: m.content }))
      const id = nextSeq++
      streamId = id
      let received = false
      const appendDelta = (text: string) => {
        if (version !== generation) return
        const list = conversation.value.messages
        const target = list.find((m) => m.id === id)
        if (target) target.content += text
        else list.push({ id, role: 'assistant', content: text, streaming: true })
      }
      try {
        await chatAgentStream(
          { message: action.content, session_id: sessionId.value || undefined, history },
          {
            onStatus: (label) => {
              if (version !== generation) return
              streamHint.value = label
              liveTools.value = []
            },
            onTool: (label) => {
              if (version !== generation) return
              streamHint.value = label
              liveTools.value = liveTools.value.includes(label) ? liveTools.value : [...liveTools.value, label]
            },
            onDelta: (text) => {
              received = true
              appendDelta(text)
            },
            onResult: (result) => { res = result },
          }
        )
      } catch (error) {
        if (version !== generation) return
        conversation.value.messages = conversation.value.messages.filter((m) => m.id !== id)
        streamId = null
        // 未收到任何增量时才回退到旧版非流式接口，避免重复出话。
        if (received) throw error
        res = await chatAgent({ message: action.content, session_id: sessionId.value || undefined, history })
      }
    }
    if (version !== generation) return
    if (streamId != null) {
      const doneId = streamId
      conversation.value.messages = conversation.value.messages.filter((m) => m.id !== doneId)
      streamId = null
    }
    if (res) pushAssistant(res)
  } catch (error: unknown) {
    if (version !== generation) return
    const expired = error instanceof ApiError && error.code === 'SESSION_EXPIRED'
    conversation.value.error = errorMessage(error, '未能完成请求，请重试。')
    conversation.value.retry = expired ? undefined : action
    conversation.value.pending = expired ? null : conversation.value.pending
  } finally {
    if (version === generation) {
      busy = false
      sending.value = false
      streamHint.value = ''
      liveTools.value = []
    }
  }
}

function send(text?: string) {
  const content = (text ?? input.value).trim()
  if (!content || inputBlocked.value || busy || conversation.value.error) return
  conversation.value.messages = [...conversation.value.messages, { id: nextSeq++, role: 'user', content }]
  input.value = ''
  void execute(pending.value ? { kind: 'answer', payload: { text: content } } : { kind: 'send', content })
}

function editFailedMessage() {
  const action = conversation.value.retry
  const text = action?.kind === 'send' ? action.content : action?.payload.text
  if (!text || busy) return
  input.value = text
  conversation.value.error = ''
  conversation.value.retry = undefined
  if (conversation.value.messages[conversation.value.messages.length - 1]?.role === 'user') {
    conversation.value.messages = conversation.value.messages.slice(0, -1)
  }
}

function answer(payload: ResumeAnswer) {
  if (busy || !sessionId.value) return
  void execute({ kind: 'answer', payload })
}

function submitIngredients() {
  const result = prepareIngredientAnswer(ingredients.value, servings.value, (pending.value?.options || []).includes('确认并计算'))
  if (!result.ok) {
    uni.showToast({ title: result.message, icon: 'none' })
    return
  }
  answer(result.answer)
}

function submitWrite() {
  if (!pending.value) return
  if (!draftEntries.value.length || draftEntries.value.some((entry) => {
    const amount = Number(entry.recipe_id ? entry.servings ?? 1 : entry.grams)
    return !Number.isFinite(amount) || amount <= 0 || (!entry.recipe_id && !entry.food_name?.trim())
  })) {
    uni.showToast({ title: '请填写有效名称和正数份量', icon: 'none' })
    return
  }
  const entries = draftEntries.value.map((entry) => entry.recipe_id
    ? { recipe_id: entry.recipe_id, servings: Number(entry.servings ?? 1) }
    : { food_name: entry.food_name?.trim(), grams: Number(entry.grams) })
  answer({ meal_type: draftMeal.value, entries, idem_key: pending.value.idem_key })
}

async function resetSession() {
  if (busy) return
  if (pending.value) {
    const res = await new Promise<{ confirm: boolean }>((resolve) => {
      uni.showModal({
        title: '开始新对话？',
        content: '当前未确认内容不会写入餐盘，本机草稿保留在原会话中。',
        confirmText: '新对话',
        success: (result) => resolve({ confirm: Boolean(result.confirm) }),
        fail: () => resolve({ confirm: false }),
      })
    })
    if (!res.confirm || busy) return
  }
  generation += 1
  activateSession('')
  conversation.value = createConversation()
  input.value = ''
  showHistory.value = false
  expandedTools.value = {}
}

async function loadHistory() {
  if (historyLoading.value) return
  const version = generation
  historyLoading.value = true
  historyError.value = ''
  const local = cachedConversations().map((item) => ({
    session_id: item.sessionId,
    title: item.messages.find((m) => m.role === 'user')?.content.slice(0, 24) || '本机会话',
    summary: '',
    updated_at: new Date(item.updatedAt).toISOString(),
  }))
  sessions.value = local
  try {
    const res = await listSessions()
    if (version === generation) sessions.value = [...res.sessions, ...local.filter((item) => !res.sessions.some((s) => s.session_id === item.session_id))]
  } catch (error: unknown) {
    if (version === generation) historyError.value = errorMessage(error, '历史索引加载失败，可查看本机缓存。')
  } finally {
    historyLoading.value = false
  }
}

function openHistory() {
  if (busy) return
  const next = !showHistory.value
  showHistory.value = next
  if (next) void loadHistory()
}

function switchSession(item: AgentSession) {
  if (busy) return
  generation += 1
  activateSession(item.session_id)
  conversation.value = readConversation(item.session_id) || createConversation(item.session_id)
  input.value = ''
  showHistory.value = false
  expandedTools.value = {}
}

function goDetail(id?: number) {
  if (!id) return
  uni.navigateTo({ url: `/pages/recipe/index?id=${id}` })
}

function onRetry() {
  const action = conversation.value.retry
  if (action) void execute(action, true)
}

function onInputChange(event: Event) {
  input.value = eventValue(event)
}

function onServingsInput(event: Event) {
  conversation.value.servings = eventValue(event)
}

function onIngredientNameInput(index: number, event: Event) {
  updateIngredient(index, 'name', eventValue(event))
}

function onIngredientGramsInput(index: number, event: Event) {
  updateIngredient(index, 'grams', eventValue(event))
}

function onDraftServingsInput(index: number, event: Event) {
  updateDraftEntry(index, 'servings', eventValue(event))
}

function onDraftGramsInput(index: number, event: Event) {
  updateDraftEntry(index, 'grams', eventValue(event))
}
</script>

<style lang="scss" scoped>
.page {
  min-height: 100vh;
  padding-bottom: calc(330rpx + env(safe-area-inset-bottom));
  background-color: $color-bg-page;
}

.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 22rpx 32rpx;
  background-color: $color-bg-card;
  border-bottom: 1rpx solid $color-divider;
}

.headerMain {
  display: flex;
  align-items: center;
  min-width: 0;
}

.headerAvatar {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 64rpx;
  height: 64rpx;
  margin-right: 16rpx;
  font-size: 26rpx;
  font-weight: $font-weight-semibold;
  color: $color-text-white;
  background: linear-gradient(135deg, $color-primary-light 0%, $color-primary-dark 100%);
  border-radius: 50%;
}

.headerTitle {
  display: block;
  font-size: $font-size-lg;
  font-weight: $font-weight-semibold;
  color: $color-text-primary;
  line-height: 1.2;
}

.headerSub {
  display: block;
  margin-top: 2rpx;
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.headerActions {
  display: flex;
  align-items: center;
}

.headerLink {
  margin-left: 20rpx;
  padding: 8rpx 20rpx;
  font-size: $font-size-xs;
  color: $color-text-secondary;
  background-color: $color-bg-hover;
  border-radius: $radius-round;

  &:active {
    color: $color-primary-dark;
    background-color: $color-primary-bg;
  }
}

.historyPanel {
  margin: 16rpx 24rpx 0;
  padding: 6rpx 24rpx;
  background-color: $color-bg-card;
  border-radius: 20rpx;
  box-shadow: $shadow-card;
}

.historyItem {
  padding: 14rpx 0;
  border-bottom: 1rpx dashed $color-border;

  &:last-child {
    border-bottom: none;
  }
}

.historyTitle {
  display: block;
  font-size: $font-size-sm;
  color: $color-text-primary;
  @include text-ellipsis;
}

.historyMeta {
  display: block;
  margin-top: 4rpx;
  font-size: 20rpx;
  color: $color-text-tertiary;
  @include text-ellipsis;
}

.historyEmpty {
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.msgList {
  padding: 28rpx 32rpx 8rpx;
}

.rowAssistant {
  display: flex;
  align-items: flex-start;
  margin-bottom: 24rpx;
}

.rowUser {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 24rpx;
}

.avatar {
  flex-shrink: 0;
  width: 48rpx;
  height: 48rpx;
  margin-right: 16rpx;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 24rpx;
  font-weight: $font-weight-bold;
  color: $color-text-white;
  background-color: $color-primary;
  border-radius: 50%;
}

.bubbleAssistant {
  flex: 1;
  min-width: 0;
  max-width: calc(100% - 64rpx);
  padding: 24rpx;
  background-color: $color-bg-card;
  border: 1rpx solid $color-divider;
  border-radius: 4rpx 24rpx 24rpx 24rpx;
}

.bubbleUser {
  max-width: 520rpx;
  padding: 22rpx 24rpx;
  background-color: $color-primary;
  border-radius: 20rpx 4rpx 20rpx 20rpx;
}

.text {
  font-size: $font-size-md;
  line-height: 1.65;
  color: $color-text-primary;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  word-break: break-word;
}

.bubbleUser .text {
  color: $color-text-white;
}

.typing {
  font-size: $font-size-md;
  color: $color-text-tertiary;
}

.toolToggle {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 14rpx;
  padding: 8rpx 14rpx;
  background-color: rgba(31, 36, 31, 0.03);
  border-radius: $radius-sm;
}

.toolToggleText {
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.toolToggleAction {
  font-size: 20rpx;
  color: $color-primary;
}

.toolList {
  margin-top: 8rpx;
  padding: 10rpx 14rpx;
  background-color: $color-bg-soft;
  border-radius: $radius-sm;
}

.toolItem {
  display: block;
  font-size: 20rpx;
  line-height: 1.7;
  color: $color-text-tertiary;

  &::before {
    content: '·';
    margin-right: 6rpx;
  }
}

.cardTop {
  display: flex;
  align-items: center;
}

.cardThumb {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 76rpx;
  height: 76rpx;
  margin-right: 16rpx;
  font-size: 38rpx;
  background-color: $color-bg-card;
  border-radius: $radius-md;
}

.cardEmoji {
  line-height: 1;
}

.cardMain {
  flex: 1;
  min-width: 0;
}

.aiHint {
  display: block;
  margin-top: 14rpx;
  font-size: 20rpx;
  color: $color-text-disabled;
}

.cardList {
  margin-top: 18rpx;
  padding-top: 16rpx;
  border-top: 1rpx solid $color-divider;
}

.card {
  margin-bottom: 14rpx;
  padding: 20rpx;
  background-color: $color-bg-hover;
  border-radius: $radius-md;

  &:last-child {
    margin-bottom: 0;
  }
}

.cardHead {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}

.cardTitle {
  flex: 1;
  min-width: 0;
  font-size: $font-size-md;
  font-weight: $font-weight-semibold;
  color: $color-text-primary;
  @include text-ellipsis;
}

.cardKcal {
  flex-shrink: 0;
  margin-left: 12rpx;
  font-size: $font-size-sm;
  font-weight: $font-weight-semibold;
  color: $color-primary;
}

.cardBadge {
  flex-shrink: 0;
  padding: 2rpx 12rpx;
  font-size: 20rpx;
  color: $color-primary;
  background-color: $color-primary-bg;
  border-radius: $radius-round;
}

.cardMeta {
  display: block;
  margin-top: 6rpx;
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.cardReason {
  display: block;
  margin-top: 10rpx;
  font-size: $font-size-xs;
  line-height: 1.6;
  color: $color-text-secondary;
}

.cardHave,
.cardMissing,
.cardSwap {
  display: block;
  margin-top: 6rpx;
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.cardSwap {
  color: $color-primary;
}

.kcalRow {
  display: flex;
  align-items: baseline;
  margin-top: 8rpx;
}

.kcalValue {
  font-size: 44rpx;
  font-weight: $font-weight-bold;
  color: $color-primary-dark;
  line-height: 1;
}

.kcalUnit {
  margin-left: 8rpx;
  font-size: $font-size-xs;
  color: $color-text-tertiary;
}

.macroRow {
  display: flex;
  flex-wrap: wrap;
  margin-top: 10rpx;
}

.macro {
  margin-right: 20rpx;
  font-size: 20rpx;
  color: $color-text-secondary;
}

.flag {
  display: block;
  margin-top: 8rpx;
  font-size: 20rpx;
  line-height: 1.5;
  color: $color-warning;
}

.composeBlock {
  margin-top: 12rpx;
}

.composeLabel {
  display: block;
  font-size: 20rpx;
  font-weight: $font-weight-semibold;
  color: $color-text-secondary;
}

.composeItems {
  display: block;
  margin-top: 4rpx;
  font-size: 20rpx;
  line-height: 1.6;
  color: $color-text-tertiary;
}

.composeStep {
  display: block;
  margin-top: 4rpx;
  font-size: 20rpx;
  line-height: 1.6;
  color: $color-text-secondary;
}

.interrupt {
  margin: 16rpx 0 32rpx;
  padding: 28rpx 24rpx;
  background-color: $color-bg-card;
  border: 1rpx solid #c7dccb;
  border-radius: 20rpx;
}

.interruptTitle {
  display: block;
  font-size: $font-size-md;
  font-weight: $font-weight-semibold;
  color: $color-text-primary;
}

.interruptMeta {
  display: block;
  margin-top: 6rpx;
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.interruptHint {
  display: block;
  margin-top: 12rpx;
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.optionRow {
  display: flex;
  flex-wrap: wrap;
  margin-top: 14rpx;
}

.optionChip {
  width: auto;
  margin-right: 14rpx;
  margin-bottom: 12rpx;
  padding: 10rpx 22rpx;
  font-size: $font-size-md;
  color: $color-primary-dark;
  background-color: $color-bg-card;
  border: 1rpx solid $color-primary;
  border-radius: $radius-round;
}

.itemRow {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 12rpx;
  padding-bottom: 10rpx;
  border-bottom: 1rpx dashed $color-border;
}

.itemName {
  flex: 1;
  min-width: 0;
  font-size: $font-size-sm;
  color: $color-text-primary;
  @include text-ellipsis;
}

.itemAmount {
  flex-shrink: 0;
  margin-left: 16rpx;
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.writeMealRow {
  display: flex;
  flex-wrap: wrap;
  margin-top: 12rpx;
}

.writeMealChip,
.writeMealChipActive {
  margin-right: 12rpx;
  margin-bottom: 8rpx;
  padding: 8rpx 20rpx;
  font-size: $font-size-xs;
  color: $color-text-secondary;
  background-color: $color-bg-card;
  border: 1rpx solid $color-border;
  border-radius: $radius-round;
}

.writeMealChipActive {
  color: $color-primary-dark;
  border-color: $color-primary;
  background-color: $color-primary-bg;
}

.writeRow {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 10rpx;
  padding-bottom: 8rpx;
  border-bottom: 1rpx dashed $color-border;
}

.writeInputBox {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  margin-left: 16rpx;
}

.writeInput {
  width: 110rpx;
  height: 52rpx;
  padding: 0 12rpx;
  font-size: $font-size-xs;
  text-align: right;
  color: $color-text-primary;
  background-color: $color-bg-card;
  border: 1rpx solid $color-border;
  border-radius: $radius-sm;
}

.writeUnit {
  margin-left: 6rpx;
  font-size: 20rpx;
  color: $color-text-tertiary;
}

.actionRow {
  display: flex;
  align-items: center;
  margin-top: 18rpx;
}

.primaryAction {
  padding: 12rpx 32rpx;
  font-size: $font-size-sm;
  font-weight: $font-weight-semibold;
  color: $color-text-white;
  background-color: $color-primary;
  border-radius: $radius-round;
}

.ghostAction {
  margin-left: 16rpx;
  padding: 12rpx 28rpx;
  font-size: $font-size-sm;
  color: $color-text-secondary;
  background-color: $color-bg-card;
  border: 1rpx solid $color-border;
  border-radius: $radius-round;
}

.starter {
  margin-top: 8rpx;
}

.starterHint {
  display: block;
  margin-bottom: 14rpx;
  font-size: 22rpx;
  color: $color-text-tertiary;
}

.starterGrid {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
}

.starterCard {
  width: calc(50% - 8rpx);
  margin-top: 0;
  margin-left: 0;
  margin-right: 0;
  text-align: left;
  line-height: 1.5;
  &::after { border: 0; }
  margin-bottom: 16rpx;
  padding: 22rpx 20rpx;
  background-color: $color-bg-card;
  border: 1rpx solid $color-border;
  border-radius: 20rpx;

  &:active {
    background-color: $color-primary-bg;
    border-color: rgba(24, 122, 75, 0.26);
  }
}

.starterEmoji {
  display: block;
  font-size: 34rpx;
}

.starterText {
  display: block;
  margin-top: 10rpx;
  font-size: $font-size-sm;
  line-height: 1.4;
  color: $color-text-secondary;
}

.inputBar {
  position: fixed;
  left: 50%;
  bottom: 0;
  transform: translateX(-50%);
  width: 100%;
  max-width: 480px;
  display: flex;
  flex-direction: column;
  padding: 16rpx 24rpx;
  padding-bottom: calc(16rpx + env(safe-area-inset-bottom));
  box-sizing: border-box;
  background-color: $color-bg-card;
  border-top: 1rpx solid $color-divider;
  z-index: 10;
}

.inputBarH5 {
  bottom: 50px;
}

.input {
  flex: 1;
  min-width: 0;
  width: 100%;
  min-height: 76rpx;
  max-height: 180rpx;
  padding: 18rpx 22rpx;
  line-height: 1.5;
  font-size: $font-size-md;
  color: $color-text-primary;
  background-color: $color-bg-hover;
  border-radius: $radius-round;
}

.placeholder {
  color: $color-text-disabled;
}

.sendBtn,
.sendBtnDisabled {
  flex-shrink: 0;
  width: auto;
  min-width: 112rpx;
  margin: 0 0 0 16rpx;
  padding: 0 24rpx;
  height: 76rpx;
  line-height: 76rpx;
  text-align: center;
  font-size: $font-size-md;
  color: $color-text-white;
  background-color: $color-primary;
  border-radius: $radius-round;
}

.sendBtnDisabled {
  opacity: 0.5;
}

.composerRow {
  display: flex;
  align-items: flex-end;
  width: 100%;
}

.safetyNotice {
  display: block;
  margin-bottom: 12rpx;
  color: $color-text-secondary;
  font-size: 21rpx;
  line-height: 1.5;
  text-align: center;
}

.inputHint {
  display: block;
  margin-top: 10rpx;
  color: $color-text-tertiary;
  font-size: 19rpx;
  line-height: 1.4;
  text-align: center;
}

.ingredientRow {
  padding: 20rpx 0;
  border-bottom: 1rpx solid $color-divider;
}
.ingredientFields, .ingredientFoot {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.ingredientFoot { margin-top: 8rpx; }
.ingredientFoot .interruptHint { margin-top: 0; flex: 1; }
.ignoredRow { background-color: $color-bg-soft; }
.nameInput {
  flex: 1;
  min-width: 0;
  height: 72rpx;
  padding: 0 16rpx;
  font-size: 26rpx;
  border: 1rpx solid $color-border;
  border-radius: 12rpx;
  background: $color-bg-card;
}
.stepLabel {
  display: block;
  margin-bottom: 12rpx;
  color: $color-primary;
  font-size: 22rpx;
  letter-spacing: 2rpx;
}
.errorPanel {
  margin: 16rpx 0 24rpx;
  padding: 24rpx;
  border-radius: 20rpx;
  background: #fbf4e9;
  color: $color-text-secondary;
  font-size: 24rpx;
}
.textAction {
  margin: 0;
  padding: 14rpx 8rpx;
  background: transparent;
  color: $color-primary-dark;
  font-size: 23rpx;
  line-height: 1.5;
  &::after { border: 0; }
}
.optionChip, .primaryAction, .ghostAction, .sendBtn {
  margin-top: 0;
  margin-bottom: 0;
  margin-right: 0;
  min-height: 72rpx;
  line-height: 1.5;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  &::after { border: 0; }
  &[disabled] { opacity: 0.5; }
}
/* 禁用态下白底按钮容易被半透明样式“隐身”，这里显式回填颜色。 */
.optionChip[disabled] {
  color: $color-primary-dark;
  background-color: $color-bg-card;
}
.ghostAction[disabled] {
  color: $color-text-secondary;
  background-color: $color-bg-card;
}
.textAction[disabled] {
  color: $color-primary-dark;
  background: transparent;
  opacity: 0.5;
}
.primaryAction { margin-left: 0; }
.optionChip { margin-left: 0; margin-right: 12rpx; margin-bottom: 12rpx; }
.actionRow { flex-wrap: wrap; gap: 12rpx 0; }
.writeInput { height: 72rpx; }
.headerLink { margin-left: 8rpx; padding: 16rpx 14rpx; white-space: nowrap; }
.headerAvatar { flex-shrink: 0; }
.historyPanel { max-height: 560rpx; overflow-y: auto; padding-top: 16rpx; padding-bottom: 16rpx; }
.historyItem { padding: 22rpx 0; }
.starterText { margin-top: 0; }
.aiHint { color: $color-text-tertiary; }

@media (max-width: 360px) {
  .header { padding-left: 20rpx; padding-right: 20rpx; }
  .headerAvatar { display: none; }
  .msgList { padding-left: 20rpx; padding-right: 20rpx; }
  .avatar { display: none; }
  .bubbleAssistant { max-width: 100%; }
  .cardHead { flex-wrap: wrap; }
  .cardKcal { margin-left: 0; margin-top: 6rpx; }
  .sendBtn { padding: 0 22rpx; }
}
</style>
