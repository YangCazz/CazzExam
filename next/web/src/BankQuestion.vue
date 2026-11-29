<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import UiIcon from './UiIcon.vue'
import {
  asPlainText,
  flagLabel,
  getBankAnswer,
  getBankQuestion,
  httpUrl,
  sourceAccessLabel,
  sourceIndependenceLabel,
  sourceEntries,
  verificationLabel,
  verificationTone,
  type BankAnswer,
  type BankOption,
  type BankQualification,
  type BankQuestionDetail,
  type BankSource,
} from './bankApi'
import { readBankWork, writeBankWork, type BankWork } from './bankWork'

const props = defineProps<{
  id: string
  mode: 'original' | 'candidate'
  scope?: string
  qualification?: BankQualification
}>()

const emit = defineEmits<{ back: [] }>()

const detail = ref<BankQuestionDetail | null>(null)
const loading = ref(true)
const error = ref(false)
const answer = ref<BankAnswer | null>(null)
const answerLoading = ref(false)
const answerError = ref(false)
const selected = ref('')
const drafts = ref<Record<string, string>>({})
const saveState = ref<'idle' | 'restored' | 'saved' | 'local' | 'unavailable'>('idle')
const heading = ref<HTMLElement | null>(null)
let detailRequest: AbortController | undefined
let answerRequest: AbortController | undefined

const isOriginal = computed(() => props.mode === 'original')
const isCandidate = computed(() => props.mode === 'candidate')
const isChoice = computed(() => detail.value?.kind === 'choice')
const canGrade = computed(() => isOriginal.value && isChoice.value && answer.value?.is_scoreable === true)
const activeScope = computed(() => (typeof props.scope === 'string' ? props.scope.trim() : ''))
const workKey = computed(() => (props.qualification === 'project-manager' ? 'project-manager:' + props.id : props.id))
const sources = computed(() =>
  sourceEntries(detail.value?.source ?? null).filter(source =>
    Boolean(source.url || source.label || source.repo || source.file || source.note || source.access || source.independence),
  ),
)
const flags = computed(() => (detail.value?.flags ?? []).filter(Boolean))
const candidateBlocked = computed(() => {
  const blocked = new Set([
    'options_incomplete',
    'figure_required_unverified',
    'answer_conflict',
    'answer_missing_or_invalid',
    'session_attribution_conflict',
    'duplicate_content',
  ])
  return flags.value.some(flag => blocked.has(String(flag).trim().toLowerCase()))
})
const candidateStemTokens = ['试题题干', '参考答案', '题干', '题目', '选项', '答案', '常见', '缺失', '暂无']
const candidateStemReady = computed(() => {
  const stem = detail.value?.stem
  if (typeof stem !== 'string') return false
  const core = stem.normalize('NFKC').replace(/[\s\p{P}\p{S}\p{C}]+/gu, '')
  if (!core) return false
  const rest = candidateStemTokens.reduce((value, token) => value.split(token).join(''), core)
  return rest.length > 0
})
const parsedCandidateOptions = computed(() => {
  if (!isCandidate.value || !isChoice.value) return []
  const options = detail.value?.options ?? []
  if (options.length !== 4) return []
  const seen = new Set<string>()
  const parsed: Array<{ option: BankOption; letter: string }> = []
  for (const option of options) {
    const text = typeof option.text === 'string' ? option.text : ''
    if (!text.trim()) return []
    const letter = parseOptionLetter(text)
    if (!letter || seen.has(letter)) return []
    seen.add(letter)
    parsed.push({ option, letter })
  }
  for (const letter of ['A', 'B', 'C', 'D']) {
    if (!seen.has(letter)) return []
  }
  return parsed
})
const candidateForm = computed(() =>
  isCandidate.value &&
  isChoice.value &&
  (detail.value?.verification ?? '').trim().toLowerCase() === 'recall_candidate' &&
  detail.value?.answer_available === true &&
  !candidateBlocked.value &&
  candidateStemReady.value &&
  parsedCandidateOptions.value.length === 4,
)
const choiceFormVisible = computed(() =>
  isChoice.value && detail.value?.answer_available === true && (isOriginal.value || candidateForm.value),
)
const candidateLetterById = computed(() => {
  const map = new Map<string, string>()
  for (const pair of parsedCandidateOptions.value) map.set(pair.option.id, pair.letter)
  return map
})
const answerReady = computed(() => Boolean(answer.value))
const answerItemList = computed(() => {
  if (!answer.value || !Array.isArray(answer.value.items)) return []
  return answer.value.items
})
const displayVerification = computed(() => {
  const value = detail.value?.verification ?? ''
  const normalized = value.trim().toLowerCase()
  if (!sources.value.length && (normalized === 'verified' || normalized === 'missing')) return 'missing'
  return value
})
const answerItems = computed(() => {
  const map = new Map<string, unknown>()
  for (const item of answerItemList.value) map.set(String(item.seq), item.answer)
  return map
})
const referenceOptionId = computed(() => {
  if (!answer.value || !detail.value) return ''
  return matchAnswerOption(answer.value.answer, detail.value.options)
})
const referenceOption = computed(() => detail.value?.options.find(option => option.id === referenceOptionId.value) ?? null)
const choiceCorrect = computed(() => {
  if (!canGrade.value || !selected.value || !referenceOptionId.value) return null
  return referenceOptionId.value.toLowerCase() === selected.value.toLowerCase()
})
const allowedSelections = computed(() => {
  if (!detail.value || !choiceFormVisible.value) return []
  if (candidateForm.value) return parsedCandidateOptions.value.map(pair => pair.letter)
  return detail.value.options.map(option => option.id)
})
const draftKeys = computed(() => {
  if (!detail.value || isChoice.value) return []
  const items = detail.value.items
  return items.length ? items.map(item => String(item.seq)) : ['main']
})
const persistenceNote = computed(() => {
  const draftInput = !isChoice.value
  switch (saveState.value) {
    case 'saved': return draftInput ? '草稿已保存在本机。' : '所选答案已保存在本机。'
    case 'restored': return draftInput ? '已恢复本机保存的草稿。' : '已恢复本机保存的选择。'
    case 'unavailable': return draftInput ? '浏览器存储不可用，草稿仅保留在本页。' : '浏览器存储不可用，所选答案仅保留在本页。'
    case 'local': return draftInput ? '账户状态待确认，草稿仅保留在本页。' : '账户状态待确认，所选答案仅保留在本页。'
    default: return draftInput ? '草稿会在输入时保存在本机。' : '所选答案会在选择时保存在本机。'
  }
})

function kindLabel(kind: string) {
  switch (kind) {
    case 'choice': return '选择题'
    case 'case': return '案例分析'
    case 'essay': return '论文题'
    default: return kind || '题目'
  }
}

function normalizeOptionLetter(value: string) {
  const code = value.codePointAt(0)
  if (code === undefined) return ''
  if (code >= 0xff21 && code <= 0xff3a) return String.fromCharCode(code - 0xfee0)
  if (code >= 0xff41 && code <= 0xff5a) return String.fromCharCode(code - 0xfee0)
  return value.toUpperCase()
}

function parseOptionLetter(text: string) {
  const match = text.match(/^\s*([A-Da-dＡ-Ｄａ-ｄ])\s*[.．、:：)）(（]\s*(\S)/u)
  if (!match) return ''
  const letter = normalizeOptionLetter(match[1])
  return /^[A-D]$/.test(letter) ? letter : ''
}

function optionValue(option: BankOption) {
  if (candidateForm.value) return candidateLetterById.value.get(option.id) ?? ''
  return option.id
}

function optionText(option: BankOption) {
  return isOriginal.value ? `${option.id}. ${option.text}` : option.text
}

function optionClass(option: BankOption) {
  const value = optionValue(option)
  return {
    selected: selected.value === value,
    correct: canGrade.value && referenceOptionId.value === option.id,
    incorrect: canGrade.value && choiceCorrect.value === false && selected.value === value,
  }
}

function optionStatus(option: BankOption) {
  if (!canGrade.value) return ''
  if (referenceOptionId.value === option.id) return '参考答案'
  if (selected.value === optionValue(option)) return '你的选择'
  return ''
}

function answerValueId(value: unknown): string {
  if (typeof value === 'string') return value.trim()
  if (typeof value === 'number') return String(value)
  if (Array.isArray(value) && value.length === 1) return answerValueId(value[0])
  if (value && typeof value === 'object') {
    const record = value as Record<string, unknown>
    for (const key of ['id', 'option_id', 'answer', 'value']) {
      if (typeof record[key] === 'string') return record[key].trim()
    }
  }
  return ''
}

function matchAnswerOption(value: unknown, options: BankOption[]): string {
  const raw = answerValueId(value)
  if (!raw) return ''
  const exact = options.find(option => option.id.toLowerCase() === raw.toLowerCase())
  if (exact) return exact.id
  const letter = raw.match(/^([A-Za-z])(?:[.、:：)\s]|$)/)?.[1]
  if (letter) {
    const option = options.find(item => item.id.toLowerCase() === letter.toLowerCase())
    if (option) return option.id
    const index = letter.toUpperCase().charCodeAt(0) - 65
    if (index >= 0 && index < options.length) return options[index].id
  }
  return ''
}

function sourceHref(source: BankSource) {
  return httpUrl(source.url) ?? undefined
}

function sourceFile(source: BankSource): string {
  const raw = typeof source.file === 'string' ? source.file.trim() : ''
  if (!raw) return ''
  if (/^(?:[a-z]:|\\\\|\/|~[\\/]|file:)/i.test(raw)) return ''
  if (raw.split(/[\\/]/).includes('..')) return ''
  return raw
}

function sourceLabel(source: BankSource): string {
  if (isOriginal.value) return 'CazzExam 原创练习'
  return source.label?.trim() || source.repo?.trim() || sourceFile(source) || '来源'
}

function itemAnswerText(seq: number | string) {
  return asPlainText(answerItems.value.get(String(seq)))
}

function currentWork(): BankWork {
  return { selected: selected.value, drafts: { ...drafts.value } }
}

function persistWork() {
  if (!activeScope.value) {
    saveState.value = 'local'
    return
  }
  if (!detail.value) return
  try {
    saveState.value = writeBankWork(activeScope.value, workKey.value, currentWork()) ? 'saved' : 'unavailable'
  } catch {
    saveState.value = 'unavailable'
  }
}

function onSelect(value: string) {
  if (!value) return
  selected.value = value
  persistWork()
}

function onDraftInput(key: string, event: Event) {
  const value = (event.target as HTMLTextAreaElement | null)?.value ?? ''
  drafts.value[key] = value
  persistWork()
}

function restoreWork() {
  selected.value = ''
  drafts.value = {}
  if (!activeScope.value) {
    saveState.value = 'local'
    return
  }
  let stored: { available: boolean; work: BankWork } | undefined
  try {
    stored = readBankWork(activeScope.value, workKey.value)
  } catch {
    saveState.value = 'unavailable'
    return
  }
  if (!stored || !stored.available || !stored.work) {
    saveState.value = 'unavailable'
    return
  }
  let restored = false
  const allowed = allowedSelections.value
  if (typeof stored.work.selected === 'string' && allowed.includes(stored.work.selected)) {
    selected.value = stored.work.selected
    restored = true
  }
  if (stored.work.drafts && typeof stored.work.drafts === 'object') {
    const next: Record<string, string> = {}
    for (const key of draftKeys.value) {
      const value = stored.work.drafts[key]
      if (typeof value === 'string' && value) {
        next[key] = value
        restored = true
      }
    }
    drafts.value = next
  }
  saveState.value = restored ? 'restored' : 'idle'
}

async function loadDetail() {
  detailRequest?.abort()
  answerRequest?.abort()
  const request = new AbortController()
  detailRequest = request
  const requestId = props.id
  const requestQualification = props.qualification
  const requestScope = activeScope.value
  loading.value = true
  error.value = false
  detail.value = null
  answer.value = null
  answerError.value = false
  answerLoading.value = false
  selected.value = ''
  drafts.value = {}
  saveState.value = 'idle'
  try {
    const result = await getBankQuestion(requestId, request.signal, requestQualification)
    if (
      request.signal.aborted ||
      props.id !== requestId ||
      props.qualification !== requestQualification ||
      activeScope.value !== requestScope
    ) return
    detail.value = result
    restoreWork()
  } catch {
    if (
      !request.signal.aborted &&
      props.id === requestId &&
      props.qualification === requestQualification &&
      activeScope.value === requestScope
    ) error.value = true
  } finally {
    if (
      !request.signal.aborted &&
      props.id === requestId &&
      props.qualification === requestQualification &&
      activeScope.value === requestScope
    ) loading.value = false
  }
}

async function requestAnswer() {
  if (!detail.value?.answer_available || answerLoading.value || answer.value) return
  answerRequest?.abort()
  const request = new AbortController()
  answerRequest = request
  const requestId = props.id
  const requestQualification = props.qualification
  const requestScope = activeScope.value
  answerLoading.value = true
  answerError.value = false
  try {
    const result = await getBankAnswer(requestId, request.signal, requestQualification)
    if (
      request.signal.aborted ||
      props.id !== requestId ||
      props.qualification !== requestQualification ||
      activeScope.value !== requestScope
    ) return
    answer.value = result
  } catch {
    if (
      !request.signal.aborted &&
      props.id === requestId &&
      props.qualification === requestQualification &&
      activeScope.value === requestScope
    ) answerError.value = true
  } finally {
    if (
      !request.signal.aborted &&
      props.id === requestId &&
      props.qualification === requestQualification &&
      activeScope.value === requestScope
    ) answerLoading.value = false
  }
}

function submitChoice() {
  if (!selected.value || answer.value) return
  if (!isOriginal.value && !candidateForm.value) return
  void requestAnswer()
}

watch([() => props.id, () => props.qualification, () => activeScope.value], loadDetail, { immediate: true })
onMounted(async () => {
  await nextTick()
  heading.value?.focus()
})
onUnmounted(() => {
  detailRequest?.abort()
  answerRequest?.abort()
})
</script>

<template>
  <section class="bank-question" aria-labelledby="bank-question-title">
    <button type="button" class="bank-question-back" @click="emit('back')">
      <UiIcon name="back" :size="15" /> 返回题目列表
    </button>
    <h2 id="bank-question-title" ref="heading" tabindex="-1" class="bank-question-title">
      {{ mode === 'candidate' ? '候选题详情' : '原创练习' }}
    </h2>

    <div v-if="loading" class="bank-question-state" role="status">
      正在读取题目…
    </div>
    <div v-else-if="error" class="bank-question-state" role="alert">
      <p>题目暂不可用，请重试。</p>
      <button type="button" class="bank-secondary" @click="loadDetail"><UiIcon name="retry" :size="16" /> 重试</button>
    </div>
    <article v-else-if="detail" class="bank-detail">
      <div class="bank-detail-meta">
        <span class="bank-kind">{{ kindLabel(detail.kind) }}</span>
        <span :class="['bank-badge', 'bank-badge-' + verificationTone(displayVerification)]">{{ verificationLabel(displayVerification) }}</span>
        <span v-for="(flag, index) in flags" :key="index" class="bank-flag">{{ flagLabel(flag) }}</span>
      </div>
      <p v-if="mode === 'candidate'" class="bank-candidate-note">
        本题来自历史科目试卷的候选题记录，按本地核验状态展示；不代表官方原题或官方答案。
      </p>
      <p class="bank-stem">{{ detail.stem }}</p>

      <template v-if="isChoice">
        <form v-if="choiceFormVisible" class="bank-choice-form" @submit.prevent="submitChoice">
          <fieldset class="bank-options" :disabled="answerLoading || answerReady">
            <legend class="bank-sr-only">选择一个答案</legend>
            <label
              v-for="option in detail.options"
              :key="option.id"
              class="bank-option"
              :class="optionClass(option)"
            >
              <input
                :checked="selected === optionValue(option)"
                type="radio"
                name="bank-choice"
                :value="optionValue(option)"
                @change="onSelect(optionValue(option))"
              >
              <span class="bank-option-text">{{ optionText(option) }}</span>
              <span v-if="optionStatus(option)" class="bank-option-status">{{ optionStatus(option) }}</span>
            </label>
          </fieldset>
          <p v-if="answerError" class="bank-error-text" role="alert">参考答案暂不可用，请重试。</p>
          <button
            v-if="!answerReady"
            type="submit"
            class="primary bank-answer-trigger"
            :disabled="!selected || answerLoading"
          >
            {{ answerLoading ? '正在获取参考答案…' : answerError ? '重试核对' : isOriginal ? '核对答案' : '核对参考' }}
          </button>
          <p class="bank-draft-note">{{ persistenceNote }}</p>
        </form>
        <ul v-else class="bank-options-static" role="list">
          <li v-for="option in detail.options" :key="option.id" class="bank-option-static">
            <strong v-if="isOriginal">{{ option.id }}</strong>
            <span>{{ option.text }}</span>
          </li>
        </ul>
        <p v-if="!detail.answer_available && isOriginal" class="bank-missing">
          参考答案暂缺，本题暂不可自动核对。
        </p>
      </template>

      <template v-if="!isChoice">
        <ol v-if="detail.items.length" class="bank-subquestions">
          <li v-for="item in detail.items" :key="String(item.seq)" class="bank-subquestion">
            <h3>
              第 {{ item.seq }} 题
              <span v-if="typeof item.score === 'number'" class="bank-score">（{{ item.score }} 分）</span>
            </h3>
            <p class="bank-substem">{{ item.stem }}</p>
            <label class="bank-draft">
              <span>第 {{ item.seq }} 题草稿</span>
              <textarea
                :value="drafts[String(item.seq)] ?? ''"
                rows="3"
                placeholder="可在此写下你的作答思路"
                @input="onDraftInput(String(item.seq), $event)"
              ></textarea>
            </label>
          </li>
        </ol>
        <label v-else class="bank-draft bank-draft-main">
          <span>本题草稿</span>
          <textarea
            :value="drafts.main ?? ''"
            rows="5"
            placeholder="可在此写下你的作答思路"
            @input="onDraftInput('main', $event)"
          ></textarea>
        </label>
        <p class="bank-draft-note">{{ persistenceNote }}</p>
      </template>

      <div v-if="!isChoice || (!isOriginal && !candidateForm)" class="bank-answer-action">
        <p v-if="answerError" class="bank-error-text" role="alert">参考答案暂不可用，请重试。</p>
        <button
          v-if="!answerReady && detail.answer_available"
          type="button"
          class="primary"
          :disabled="answerLoading"
          @click="requestAnswer"
        >
          {{ answerLoading ? '正在读取参考答案…' : answerError ? '重试获取参考答案' : '查看参考答案' }}
        </button>
        <p v-else-if="!detail.answer_available" class="bank-missing">
          参考答案暂缺，本题暂不可核对或评分。
        </p>
      </div>

      <section v-if="answerReady" class="bank-answer" aria-labelledby="bank-answer-title">
        <h3 id="bank-answer-title">{{ candidateForm ? '来源参考答案' : '参考答案' }}</h3>
        <p
          v-if="canGrade && selected"
          class="bank-choice-feedback"
          :class="{ correct: choiceCorrect === true, incorrect: choiceCorrect === false }"
        >
          <UiIcon v-if="choiceCorrect === true" name="correct" :size="18" />
          <UiIcon v-else-if="choiceCorrect === false" name="incorrect" :size="18" />
          <UiIcon v-else name="select" :size="18" />
          {{ choiceCorrect === true ? '回答正确' : choiceCorrect === false ? '回答有误' : '已获取参考答案，未能自动比对所选选项。' }}
        </p>
        <p v-if="isOriginal && isChoice && selected" class="bank-answer-note">你的选择：{{ selected }}</p>
        <p v-if="candidateForm && selected" class="bank-answer-note">你的选择：{{ selected }}</p>
        <p class="bank-answer-label">{{ candidateForm ? '来源答案' : '答案' }}</p>
        <p class="bank-answer-text">{{ asPlainText(answer?.answer) || '未提供答案文本。' }}</p>
        <p v-if="isOriginal && referenceOption" class="bank-answer-note">
          对应选项：{{ referenceOption.id }}. {{ referenceOption.text }}
        </p>
        <template v-if="answerItemList.length">
          <div v-for="item in answerItemList" :key="String(item.seq)">
            <p class="bank-answer-label">第 {{ item.seq }} 题</p>
            <p class="bank-answer-text">{{ itemAnswerText(item.seq) || '未提供。' }}</p>
          </div>
        </template>
        <template v-if="asPlainText(answer?.analysis)">
          <p class="bank-answer-label">{{ isOriginal ? (isChoice ? '解析' : '评分参考') : '来源说明' }}</p>
          <p class="bank-answer-text">{{ asPlainText(answer?.analysis) }}</p>
        </template>
        <p v-if="mode === 'candidate'" class="bank-self-review">候选题仅提供答案参考，不作判分。</p>
        <p v-else-if="!isChoice" class="bank-self-review">
          自评：对照参考答案检查要点，本页不计算得分。<span v-if="answer && !answer.is_scoreable">本题暂不提供自动评分。</span>
        </p>
      </section>

      <section class="bank-source" aria-labelledby="bank-source-title">
        <h3 id="bank-source-title">来源</h3>
        <ul v-if="sources.length" class="bank-source-list">
          <li v-for="(source, index) in sources" :key="index">
            <a
              v-if="sourceHref(source)"
              :href="sourceHref(source)"
              target="_blank"
              rel="noopener noreferrer"
            >{{ sourceLabel(source) }}</a>
            <span v-else>{{ sourceLabel(source) }}</span>
            <span v-if="sourceFile(source)" class="bank-source-meta">{{ sourceFile(source) }}</span>
            <span v-if="sourceAccessLabel(source.access)" class="bank-source-meta">获取方式：{{ sourceAccessLabel(source.access) }}</span>
            <span v-if="sourceIndependenceLabel(source.independence)" class="bank-source-meta">独立性：{{ sourceIndependenceLabel(source.independence) }}</span>
            <p v-if="source.note" class="bank-source-note">{{ source.note }}</p>
          </li>
        </ul>
        <p v-else class="bank-missing">来源未提供。</p>
      </section>
    </article>
  </section>
</template>

<style scoped>
.bank-question {
  min-width: 0;
  color: var(--ink);
  overflow-wrap: anywhere;
}

.bank-question-back {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-height: 44px;
  margin-bottom: 6px;
  padding: 4px 0;
  border: 0;
  border-radius: var(--control);
  background: transparent;
  color: var(--blue);
  font-size: .9rem;
  font-weight: 650;
}

.bank-question-back:hover {
  background: transparent;
  text-decoration: underline;
}

.bank-question-title {
  margin-bottom: 12px;
  font-size: 1.45rem;
}

.bank-question-state {
  padding: 16px;
  border: 1px solid var(--border);
  border-radius: var(--panel-radius);
  background: var(--surface);
}

.bank-question-state p {
  margin-bottom: 10px;
  color: var(--muted);
}

.bank-detail {
  min-width: 0;
  padding: 16px;
  border: 1px solid var(--border);
  border-radius: var(--panel-radius);
  background: var(--surface);
}

.bank-detail-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 8px;
}

.bank-kind {
  color: var(--blue);
  font-size: .875rem;
  font-weight: 700;
}

.bank-badge {
  display: inline-flex;
  align-items: center;
  min-height: 24px;
  padding: 1px 8px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--surface-muted);
  color: var(--muted);
  font-size: .75rem;
  font-weight: 650;
}

.bank-badge-verified {
  border-color: var(--success-border);
  background: var(--success-surface);
  color: var(--success-ink);
}

.bank-badge-conflict {
  border-color: var(--error-border);
  background: var(--error-surface);
  color: var(--error-ink);
}

.bank-badge-candidate,
.bank-badge-original {
  border-color: var(--highlight-border);
  background: var(--selected);
  color: var(--blue);
}

.bank-flag {
  padding: 1px 7px;
  border: 1px solid var(--border);
  border-radius: var(--control);
  color: var(--muted);
  font-size: .75rem;
}

.bank-candidate-note {
  margin-top: 10px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: var(--control);
  background: var(--surface-muted);
  color: var(--muted);
  font-size: .875rem;
}

.bank-stem {
  margin-top: 14px;
  color: var(--ink);
  font-size: 1.06rem;
  line-height: 1.72;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.bank-options {
  display: grid;
  gap: 8px;
  min-inline-size: 0;
  margin: 16px 0 0;
  padding: 0;
  border: 0;
}

.bank-option {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 10px;
  min-height: 48px;
  padding: 9px 12px;
  border: 1px solid var(--border);
  border-radius: var(--control);
  background: var(--surface);
  line-height: 1.5;
  overflow-wrap: anywhere;
  cursor: pointer;
}

.bank-option input {
  inline-size: 17px;
  block-size: 17px;
  margin: 0;
  accent-color: var(--blue);
}

.bank-option:has(input:focus-visible) {
  outline: 2px solid var(--blue);
  outline-offset: 2px;
}

.bank-options:not(:disabled) .bank-option:hover {
  background: var(--surface-muted);
}

.bank-option.selected {
  border-color: var(--highlight-border);
  background: var(--selected);
}

.bank-option.correct {
  border-color: var(--success-border);
  background: var(--success-surface);
}

.bank-option.incorrect {
  border-color: var(--error-border);
  background: var(--error-surface);
}

.bank-option-status {
  color: var(--success-ink);
  font-size: .8125rem;
  font-weight: 700;
}

.bank-option.incorrect .bank-option-status {
  color: var(--error-ink);
}

.bank-options-static {
  display: grid;
  gap: 1px;
  margin: 16px 0 0;
  padding: 0;
  border: 1px solid var(--border);
  border-radius: var(--control);
  background: var(--border);
  list-style: none;
  overflow: hidden;
}

.bank-option-static {
  display: flex;
  gap: 9px;
  padding: 9px 12px;
  background: var(--surface);
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.bank-option-static strong {
  flex: 0 0 auto;
}

.bank-answer-trigger {
  margin-top: 14px;
}

.bank-subquestions {
  display: grid;
  gap: 10px;
  margin: 16px 0 0;
  padding: 0;
  list-style: none;
}

.bank-subquestion {
  min-width: 0;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: var(--control);
  background: var(--surface-muted);
}

.bank-subquestion h3 {
  font-size: 1rem;
}

.bank-score {
  color: var(--muted);
  font-size: .875rem;
  font-weight: 600;
}

.bank-substem {
  margin-top: 5px;
  line-height: 1.65;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.bank-draft {
  display: grid;
  gap: 4px;
  margin-top: 9px;
  color: var(--muted);
  font-size: .875rem;
  font-weight: 600;
}

.bank-draft textarea {
  width: 100%;
  min-height: 6.5rem;
  padding: 8px 10px;
  border-radius: var(--control);
  background: var(--surface);
  color: var(--ink);
  resize: vertical;
}

.bank-draft-note {
  margin-top: 7px;
  color: var(--muted);
  font-size: .8125rem;
}

.bank-answer-action {
  margin-top: 16px;
}

.bank-error-text {
  margin-bottom: 8px;
  color: var(--error-ink);
  font-size: .875rem;
}

.bank-missing {
  margin-top: 10px;
  color: var(--muted);
  font-size: .875rem;
}

.bank-answer {
  margin-top: 18px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
}

.bank-answer h3 {
  font-size: 1.05rem;
}

.bank-answer-label {
  margin-top: 10px;
  color: var(--muted);
  font-size: .875rem;
  font-weight: 700;
}

.bank-answer-text {
  margin-top: 2px;
  color: var(--ink);
  font-size: .95rem;
  line-height: 1.7;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.bank-answer-note {
  margin-top: 5px;
  color: var(--muted);
  font-size: .875rem;
}

.bank-choice-feedback {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 10px;
  color: var(--muted);
  font-weight: 700;
}

.bank-choice-feedback.correct {
  color: var(--success-ink);
}

.bank-choice-feedback.incorrect {
  color: var(--error-ink);
}

.bank-self-review {
  margin-top: 10px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: var(--control);
  background: var(--surface-muted);
  color: var(--muted);
  font-size: .875rem;
}

.bank-source {
  margin-top: 18px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
}

.bank-source h3 {
  font-size: 1rem;
}

.bank-source-list {
  margin: 7px 0 0;
  padding: 0;
  list-style: none;
}

.bank-source-list li {
  padding: 5px 0;
  overflow-wrap: anywhere;
}

.bank-source-list a {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  max-inline-size: 100%;
  font-weight: 600;
}

.bank-source-meta {
  margin-left: 7px;
  color: var(--muted);
  font-size: .8125rem;
}

.bank-source-note {
  margin-top: 2px;
  color: var(--muted);
  font-size: .8125rem;
}

.bank-secondary {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-height: 44px;
  padding: 7px 14px;
  border: 1px solid var(--rule);
  border-radius: var(--control);
  background: var(--surface);
  color: var(--blue);
  font-weight: 600;
}

.bank-secondary:hover {
  border-color: var(--blue);
  background: var(--tint);
}

.bank-sr-only {
  position: absolute;
  overflow: hidden;
  width: 1px;
  height: 1px;
  clip-path: inset(50%);
  white-space: nowrap;
}

@media (max-width: 47.5rem) {
  .bank-detail {
    padding: 13px;
  }

  .bank-question-title {
    font-size: 1.3rem;
  }

  .bank-option {
    grid-template-columns: auto minmax(0, 1fr);
    column-gap: 8px;
    row-gap: 2px;
    min-height: 46px;
    padding: 8px 9px;
  }

  .bank-option-status {
    grid-column: 2;
  }
}

@media (max-width: 23rem) {
  .bank-detail {
    padding: 11px;
  }

  .bank-source-meta {
    display: block;
    margin-left: 0;
  }
}
</style>
