<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import UiIcon from './UiIcon.vue'
import { ApiError } from './api'
import { answerPractice, getPractice, type PracticeQuestion, type PracticeResult } from './study'
import { parseTopicRoundSnapshot, readTopicRoundCandidate, saveTopicRound, topicRoundSignature } from './topicRound'

const props = defineProps<{
  scope: string
  qualification?: string
  slug?: string
  questionId?: string
  reviewVersion?: string
  topic?: string
  topicTitle?: string
  topicHref?: string
  conceptHref: (slug: string) => string
  libraryHref: string
  exploreHref: string
  bankHref?: string
}>()

const questions = ref<PracticeQuestion[]>([])
const results = ref<Record<string, PracticeResult>>({})
const index = ref(0)
const selected = ref('')
const attemptId = ref('')
const loading = ref(true)
const loadError = ref(false)
const submitting = ref(false)
const submitError = ref(false)
const questionHeading = ref<HTMLElement>()
const resultHeading = ref<HTMLElement>()
const feedbackHeading = ref<HTMLElement>()
const feedbackPanel = ref<HTMLElement>()
let controller: AbortController | undefined

const question = computed(() => questions.value[index.value])
const feedback = computed(() => question.value && results.value[question.value.id])
const answered = computed(() => Object.keys(results.value).length)
const correct = computed(() => Object.values(results.value).filter(result => result.correct).length)
const incorrect = computed(() => questions.value.filter(item => results.value[item.id] && !results.value[item.id].correct))
const complete = computed(() => questions.value.length > 0 && index.value >= questions.value.length)
const roundKey = computed(() => {
  const key = [props.slug ?? '', props.questionId ?? '', props.reviewVersion ?? '']
  if (props.scope !== 'guest' || props.qualification) key.push(props.scope, props.qualification ?? '')
  return 'cazzexam.practice.v1:' + JSON.stringify(key)
})
const questionSet = computed(() => JSON.stringify(questions.value))

interface RoundSnapshot {
  questionSet: string
  index: number
  selected: string
  attemptId: string
  results: Record<string, PracticeResult>
}

function saveRound() {
  if (loading.value || loadError.value || !questions.value.length) return
  if (props.topic) {
    saveTopicRound(props.scope, props.topic, {
      questionSet: topicRoundSignature(questions.value),
      index: index.value,
      selected: selected.value,
      attemptId: attemptId.value,
      results: results.value,
    })
    return
  }
  try {
    sessionStorage.setItem(roundKey.value, JSON.stringify({
      questionSet: questionSet.value,
      index: index.value,
      selected: selected.value,
      attemptId: attemptId.value,
      results: results.value,
    } satisfies RoundSnapshot))
  } catch {
    // The round still works if the browser has disabled session storage.
  }
}

function applyRound(snapshot: RoundSnapshot) {
  index.value = snapshot.index
  selected.value = snapshot.selected
  attemptId.value = snapshot.attemptId
  results.value = snapshot.results
  submitError.value = Boolean(attemptId.value && !feedback.value)
}

function restoreRound() {
  if (props.topic) {
    const snapshot = parseTopicRoundSnapshot(readTopicRoundCandidate(props.scope, props.topic), questions.value)
    if (snapshot) applyRound(snapshot)
    return
  }
  try {
    const value = sessionStorage.getItem(roundKey.value)
    if (!value) return
    const snapshot = JSON.parse(value) as RoundSnapshot
    if (snapshot.questionSet !== questionSet.value ||
        !Number.isInteger(snapshot.index) || snapshot.index < 0 || snapshot.index > questions.value.length ||
        typeof snapshot.selected !== 'string' || typeof snapshot.attemptId !== 'string' ||
        !snapshot.results || typeof snapshot.results !== 'object') return
    applyRound(snapshot)
  } catch {
    // A new round is available when browser storage cannot be read.
  }
}

function resetQuestion() {
  selected.value = ''
  attemptId.value = ''
  submitError.value = false
  submitting.value = false
}

async function load() {
  controller?.abort()
  const request = new AbortController()
  controller = request
  loading.value = true
  loadError.value = false
  resetQuestion()
  index.value = 0
  results.value = {}
  try {
    questions.value = (await getPractice(props.slug, props.questionId, props.qualification, request.signal, props.topic)).questions
    restoreRound()
  } catch (error) {
    if (request.signal.aborted) return
    if (error instanceof ApiError && error.status === 404) questions.value = []
    else loadError.value = true
  } finally {
    if (!request.signal.aborted) loading.value = false
  }
}

async function submit() {
  if (!question.value || !selected.value || submitting.value || feedback.value) return
  const id = question.value.id
  const request = controller
  submitting.value = true
  submitError.value = false
  try {
    // A lost response must not add a second record when the learner retries.
    attemptId.value ||= crypto.randomUUID()
    saveRound()
    const result = await answerPractice(id, selected.value, attemptId.value, props.scope)
    if (!request?.signal.aborted) {
      results.value[id] = result
      saveRound()
      await nextTick()
      if (!request?.signal.aborted) {
        feedbackHeading.value?.focus({ preventScroll: true })
        feedbackPanel.value?.scrollIntoView({ block: 'nearest' })
      }
    }
  } catch {
    if (!request?.signal.aborted) submitError.value = true
  } finally {
    if (!request?.signal.aborted) submitting.value = false
  }
}

async function advance() {
  index.value += 1
  resetQuestion()
  saveRound()
  await nextTick()
  const heading = complete.value ? resultHeading.value : questionHeading.value
  heading?.focus()
}

async function restart() {
  index.value = 0
  results.value = {}
  resetQuestion()
  saveRound()
  await nextTick()
  questionHeading.value?.focus()
}

watch(() => [props.slug, props.questionId, props.reviewVersion, props.qualification, props.topic], load, { immediate: true })
watch(selected, saveRound)
onUnmounted(() => controller?.abort())
</script>

<template>
  <section aria-labelledby="practice-title" class="practice-view">
    <header class="practice-heading">
      <template v-if="topic">
        <div class="practice-heading-copy">
          <p class="practice-kicker">专题练习</p>
          <h1 id="practice-title" tabindex="-1">{{ topicTitle || '专题练习' }}</h1>
          <p v-if="!complete">按顺序完成本轮专题练习，提交后查看解析。</p>
        </div>
        <a v-if="topicHref" :href="topicHref" class="practice-secondary topic-return">
          <UiIcon name="back" :size="15" /> 返回专题
        </a>
      </template>
      <template v-else>
        <div class="practice-heading-copy">
          <h1 id="practice-title" tabindex="-1">{{ questionId ? '错题回练' : '自由练习' }}</h1>
          <p v-if="!complete">{{ questionId ? '答对后会从错题列表移除。' : '原创单选 · 提交后查看解析' }}</p>
        </div>
        <a v-if="!slug && !questionId && bankHref" :href="bankHref" class="practice-secondary bank-return">
          <UiIcon name="bookmark" :size="17" /> 题库
        </a>
      </template>
    </header>

    <div v-if="loading" class="practice-state" role="status">
      <p>正在准备练习…</p>
      <div class="practice-skeleton" aria-hidden="true"><span></span><span></span></div>
    </div>
    <div v-else-if="loadError" class="practice-state" role="alert">
      <h2>暂时无法读取练习</h2>
      <p>请检查本地服务，或稍后重试。</p>
      <button type="button" class="practice-secondary state-action" @click="load">
        <UiIcon name="retry" :size="18" /> 重试
      </button>
    </div>
    <div v-else-if="questions.length === 0" class="practice-state">
      <h2>{{ questionId ? '这道练习暂不可用' : topic ? '这个专题暂无练习' : qualification ? '这个科目暂无练习' : '这个主题暂无练习' }}</h2>
      <p>{{ questionId ? '回到学习记录查看其他错题。' : '你可以回到探索，选择另一个主题继续学习。' }}</p>
      <a :href="questionId ? libraryHref : topic && topicHref ? topicHref : exploreHref" class="primary state-action">
        {{ questionId ? '返回学习记录' : topic && topicHref ? '返回专题' : '探索知识' }}
      </a>
    </div>

    <section v-else-if="complete" class="round-summary" aria-labelledby="round-title">
      <div class="round-summary-header">
        <div>
          <h2 id="round-title" ref="resultHeading" tabindex="-1">本轮练习完成</h2>
          <p>共作答 {{ answered }} 题，答对 {{ correct }} 题。</p>
        </div>
        <div class="round-actions">
          <button type="button" class="primary" @click="restart"><UiIcon name="retry" :size="17" /> 再练一轮</button>
          <a :href="libraryHref" class="practice-secondary">查看学习记录</a>
        </div>
      </div>
      <template v-if="incorrect.length">
        <h3 class="review-title">回看答错的题</h3>
        <ul class="review-list" role="list">
          <li v-for="item in incorrect" :key="item.id">
            <strong>{{ item.prompt }}</strong>
            <p>{{ results[item.id].explanation }}</p>
            <a :href="conceptHref(item.slug)" class="practice-link">阅读「{{ item.concept_title }}」</a>
          </li>
        </ul>
      </template>
    </section>

    <div v-else-if="question" class="practice-workspace">
      <form
        :key="question.id"
        class="question-panel"
        aria-labelledby="question-title"
        @submit.prevent="submit"
      >
        <div class="round-progress">
          <span class="round-position">第 {{ index + 1 }} 题，共 {{ questions.length }} 题</span>
          <progress
            class="round-sr-only"
            aria-label="本轮进度"
            :aria-valuetext="`已作答 ${answered} 题，共 ${questions.length} 题`"
            :value="answered"
            :max="questions.length"
          ></progress>
          <div class="round-track" aria-hidden="true">
            <span
              v-for="item in questions"
              :key="item.id"
              :class="{ visited: results[item.id], current: item.id === question.id }"
            ></span>
          </div>
        </div>
        <div class="question-content">
          <a :href="conceptHref(question.slug)" class="round-topic">{{ question.concept_title }}</a>
          <h2 id="question-title" ref="questionHeading" tabindex="-1">{{ question.prompt }}</h2>
          <fieldset
            class="choices"
            aria-label="选择一个答案"
            :disabled="Boolean(attemptId) || submitting || Boolean(feedback)"
          >
            <label
              v-for="option in question.options"
              :key="option.id"
              class="choice"
              :class="{
                selected: selected === option.id,
                correct: feedback?.correct_option_id === option.id,
                incorrect: feedback && !feedback.correct && selected === option.id,
              }"
            >
              <input v-model="selected" type="radio" name="practice-option" :value="option.id">
              <span class="choice-label">{{ option.text }}</span>
              <span v-if="feedback?.correct_option_id === option.id" class="choice-status">正确答案</span>
              <span v-else-if="feedback && selected === option.id" class="choice-status">你的答案</span>
            </label>
          </fieldset>
          <div v-if="!feedback" class="question-actions">
            <p v-if="submitError" class="submit-error" role="alert">未收到作答结果，请重试提交。</p>
            <button type="submit" class="primary" :disabled="!selected || submitting">
              <UiIcon v-if="submitError" name="retry" :size="17" />
              {{ submitting ? '正在提交…' : submitError ? '重试提交' : '提交答案' }}
            </button>
          </div>
        </div>
      </form>

      <section v-if="feedback" ref="feedbackPanel" :class="['feedback', { positive: feedback.correct }]" aria-labelledby="feedback-title">
        <h2 id="feedback-title" ref="feedbackHeading" tabindex="-1">
          <UiIcon :name="feedback.correct ? 'correct' : 'incorrect'" :size="24" />
          {{ feedback.correct ? '正确' : '回答有误' }}
        </h2>
        <p>{{ feedback.explanation }}</p>
        <button type="button" class="primary" @click="advance">
          {{ index === questions.length - 1 ? '查看本轮结果' : '下一题' }}
        </button>
      </section>

      <aside v-else class="round-context" aria-labelledby="round-context-title">
        <h2 id="round-context-title">本轮进度</h2>
        <dl>
          <div><dt>已作答</dt><dd>{{ answered }} / {{ questions.length }}</dd></div>
          <div><dt>答对</dt><dd>{{ correct }} 题</dd></div>
        </dl>
        <a :href="libraryHref" class="practice-link">查看学习记录 <UiIcon name="open" :size="16" /></a>
      </aside>
    </div>
  </section>
</template>

<style scoped>
.practice-view {
  --answer-correct: #176143;
  --answer-incorrect: #973622;
  --session-padding: clamp(16px, 2.6vw, 32px);
  max-inline-size: 70rem;
  color: var(--ink);
}

.practice-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 4px 20px;
  margin-bottom: 18px;
}

.practice-heading p,
.round-summary-header p,
.practice-state > p {
  color: var(--muted);
}

.practice-heading p {
  font-size: 0.9375rem;
}

.practice-heading-copy {
  display: grid;
  gap: 3px;
}

.practice-heading .practice-kicker {
  color: var(--blue);
  font-size: 0.8125rem;
  font-weight: 700;
  letter-spacing: 0.04em;
}

.practice-heading .topic-return {
  align-self: center;
  justify-self: start;
}

.practice-heading .bank-return {
  align-self: center;
  justify-self: start;
}

.practice-workspace {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(14rem, 1fr);
  gap: 16px;
  align-items: start;
}

.question-panel,
.practice-state,
.round-summary,
.feedback,
.round-context {
  min-width: 0;
  border: 1px solid var(--border);
  border-radius: var(--panel-radius, 16px);
  background: var(--surface);
}

.question-panel,
.round-summary {
  overflow: hidden;
}

.practice-state,
.question-content,
.round-summary-header {
  padding: var(--session-padding);
}

.round-summary-header p,
.practice-state > p {
  margin-top: 5px;
}

.state-action {
  margin-top: 15px;
}

.practice-skeleton {
  display: grid;
  gap: 8px;
  max-width: 28rem;
  margin-top: 14px;
}

.practice-skeleton span {
  height: 8px;
  border-radius: 4px;
  background: var(--tint);
}

.practice-skeleton span:last-child {
  width: 73%;
}

.round-progress {
  display: grid;
  gap: 8px;
  padding: 15px var(--session-padding) 13px;
  border-bottom: 1px solid var(--border);
  color: var(--ink);
  background: linear-gradient(100deg, #f2f4ff, #f6f2ff);
}

.round-position {
  font-size: 0.9375rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.round-track {
  display: flex;
  gap: clamp(3px, .5vw, 6px);
}

.round-track span {
  flex: 1;
  min-inline-size: 0;
  height: 6px;
  border-radius: 5px;
  background: #dae1f6;
}

.round-track .current {
  background: var(--action, linear-gradient(115deg, #2457f2, #6547e9));
}

.round-track .visited {
  background: var(--blue);
}

.round-sr-only {
  position: absolute;
  overflow: hidden;
  width: 1px;
  height: 1px;
  clip-path: inset(50%);
  white-space: nowrap;
}

.round-topic {
  display: inline-block;
  margin-bottom: 7px;
  color: var(--blue);
  font-size: 0.9375rem;
  font-weight: 700;
  text-decoration: underline;
  text-underline-offset: 0.22em;
  overflow-wrap: anywhere;
}

.round-topic:hover {
  text-decoration-thickness: 2px;
}

.question-content > h2 {
  max-inline-size: 39rem;
  font-size: clamp(1.25rem, 2.2vw, 1.72rem);
  line-height: 1.42;
  text-wrap: balance;
}

.practice-link {
  color: var(--blue);
  text-decoration: underline;
  text-underline-offset: 0.19em;
}

.practice-link:hover {
  text-decoration-thickness: 2px;
}

.practice-secondary {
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

.practice-secondary:hover {
  border-color: var(--blue);
  background: var(--tint);
}

.practice-view .primary {
  gap: 6px;
}

.practice-view .primary :deep(img) {
  filter: brightness(0) invert(1);
}

.choices {
  display: grid;
  gap: 8px;
  min-inline-size: 0;
  margin: 17px 0 0;
  padding: 0;
  border: 0;
}

.choice {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 11px;
  min-height: 51px;
  padding: 9px 13px;
  border: 1px solid var(--border);
  border-radius: var(--control);
  background: var(--surface);
  line-height: 1.5;
  cursor: pointer;
  overflow-wrap: anywhere;
}

.choices:disabled .choice {
  cursor: default;
}

.choice input {
  inline-size: 17px;
  block-size: 17px;
  margin: 0;
  accent-color: var(--blue);
}

.choice:has(input:focus-visible) {
  outline: 2px solid var(--blue);
  outline-offset: 2px;
}

.choices:not(:disabled) .choice:hover:not(.selected) {
  border-color: var(--rule);
  background: var(--tint);
}

.choice.selected {
  border-color: #684cee;
  background: #efebff;
}

.choice.selected .choice-label {
  font-weight: 650;
}

.choice.correct {
  border-color: #b7dfcc;
  background: #edf8f1;
}

.choice.incorrect {
  border-color: #e9c8c3;
  background: #fbf1ef;
}

.choice-status {
  color: var(--answer-correct);
  font-size: 0.875rem;
  font-weight: 700;
}

.incorrect .choice-status {
  color: var(--answer-incorrect);
}

.question-actions {
  margin-top: 17px;
}

.question-actions .submit-error {
  margin-bottom: 8px;
  color: var(--answer-incorrect);
}

.feedback {
  padding: 20px;
  border-color: #efc2b6;
  background: #fff2ee;
}

.feedback.positive {
  border-color: #b5e0cc;
  background: #edf9f3;
}

.feedback h2 {
  display: flex;
  gap: 7px;
  align-items: center;
  color: var(--answer-incorrect);
  font-size: 1.375rem;
}

.feedback.positive h2 {
  color: var(--answer-correct);
}

.feedback p {
  margin: 9px 0 16px;
  color: #652d21;
}

.feedback.positive p {
  color: #235742;
}

.round-context {
  padding: 19px 20px;
  background: #f7f8ff;
}

.round-context dl {
  display: grid;
  gap: 8px;
  margin-block: 12px;
}

.round-context dl div {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  padding-bottom: 7px;
  border-bottom: 1px solid var(--border);
}

.round-context dt {
  color: var(--muted);
}

.round-context dd {
  margin: 0;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}

.round-context .practice-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-height: 44px;
}

.review-list p {
  color: var(--muted);
}

.round-summary-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px 20px;
  background: #ebf1ff;
}

.round-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.review-title {
  margin: 20px var(--session-padding) 0;
}

.review-list {
  padding: 0 var(--session-padding) 11px;
  margin: 8px 0 0;
  list-style: none;
}

.review-list li {
  padding: 11px 0;
  border-top: 1px solid var(--border);
}

.review-list p {
  margin-block: 4px;
}

:root[data-theme="dark"] .practice-view {
  --answer-correct: var(--success-ink);
  --answer-incorrect: var(--error-ink);
}

:root[data-theme="dark"] .round-progress {
  background: linear-gradient(100deg, var(--surface-muted), #2a294b);
}

:root[data-theme="dark"] .round-track span {
  background: #434b72;
}

:root[data-theme="dark"] .round-track .current {
  background: linear-gradient(115deg, #a2beff, #b8a2ff);
}

:root[data-theme="dark"] .round-track .visited {
  background: #8079ce;
}

:root[data-theme="dark"] .choice.selected {
  border-color: #a797f8;
  background: #2c2950;
}

:root[data-theme="dark"] .choice.correct,
:root[data-theme="dark"] .feedback.positive {
  border-color: var(--success-border);
  background: var(--success-surface);
}

:root[data-theme="dark"] .choice.incorrect,
:root[data-theme="dark"] .feedback:not(.positive) {
  border-color: var(--error-border);
  background: var(--error-surface);
}

:root[data-theme="dark"] .feedback p {
  color: var(--ink);
}

:root[data-theme="dark"] .round-context,
:root[data-theme="dark"] .round-summary-header {
  background: var(--surface-muted);
}

@media (max-width: 1050px) {
  .practice-workspace {
    grid-template-columns: 1fr;
  }

  .round-context dl {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    column-gap: 16px;
  }
}

@media (max-width: 600px) {
  .practice-heading {
    display: grid;
    margin-bottom: 13px;
  }

  .round-progress {
    padding-block: 10px 12px;
  }

  .feedback,
  .round-context {
    padding: 14px 16px;
  }

  .feedback {
    scroll-margin-block-end: calc(76px + env(safe-area-inset-bottom));
  }

  .question-content > h2 {
    text-wrap: normal;
  }

  .choices {
    gap: 6px;
    margin-top: 14px;
  }

  .choice {
    grid-template-columns: auto minmax(0, 1fr);
    column-gap: 8px;
    row-gap: 2px;
    min-height: 46px;
    padding: 7px 9px;
  }

  .choice-status {
    grid-column: 2;
  }

  .question-actions {
    margin-top: 13px;
  }
}
</style>
