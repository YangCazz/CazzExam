<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref } from 'vue'
import UiIcon from './UiIcon.vue'
import BankQuestion from './BankQuestion.vue'
import BankSyllabus from './BankSyllabus.vue'
import BankPaperDraft from './BankPaperDraft.vue'
import BankPaperPractice from './BankPaperPractice.vue'
import {
  bankMaterialHref,
  flagLabel,
  getBank,
  getBankQuestions,
  httpUrl,
  sourceAccessLabel,
  sourceIndependenceLabel,
  verificationLabel,
  verificationTone,
  type BankKind,
  type BankOverview,
  type BankPaper,
  type BankQualification,
  type BankQuestionSummary,
  type BankSession,
} from './bankApi'

const props = defineProps<{
  practiceHref: string
  scope?: string
  qualification?: BankQualification
}>()

type Mode = 'history' | 'original'
type KindFilter = 'all' | BankKind

const isProjectManager = computed(() => props.qualification === 'project-manager')

interface SubjectOption {
  id: string
  label: string
}

interface PlainLink {
  url: string
  label: string
}

interface QuestionListState {
  items: BankQuestionSummary[]
  total: number
  offset: number
  query: string
  kind: KindFilter
  loading: boolean
  error: boolean
  loaded: boolean
}

interface CandidateTarget {
  paperId: string
  session: string
  subject: string
  disputed: boolean
}

interface SlotTarget {
  paperId: string
  heading: string
  materials: NonNullable<BankPaper['materials']>
}

interface SessionGroup {
  id: string
  archive: boolean
  sessions: BankSession[]
}

const mode = ref<Mode>('history')
const bank = ref<BankOverview | null>(null)
const bankLoading = ref(true)
const bankError = ref(false)
const heading = ref<HTMLElement | null>(null)
const historyHeading = ref<HTMLElement | null>(null)
const originalHeading = ref<HTMLElement | null>(null)
const candidateHeading = ref<HTMLElement | null>(null)
const yearFilter = ref('all')
const subjectFilter = ref('all')
const years = ['2023', '2024', '2025', '2026']
const pageSize = 10
let bankRequest: AbortController | undefined
let originalRequest: AbortController | undefined
let candidateRequest: AbortController | undefined

const originalDraft = ref('')
const candidateDraft = ref('')
const originalDetailId = ref('')
const candidateDetailId = ref('')
const candidateTarget = ref<CandidateTarget | null>(null)
const slotTarget = ref<SlotTarget | null>(null)
const slotButtons = new Map<string, HTMLButtonElement>()
let candidatePaperId = ''

function emptyList(): QuestionListState {
  return { items: [], total: 0, offset: 0, query: '', kind: 'all', loading: false, error: false, loaded: false }
}

const original = reactive<QuestionListState>(emptyList())
const candidate = reactive<QuestionListState>(emptyList())

const sessions = computed(() => bank.value?.sessions ?? [])
const localMaterials = computed(() => isProjectManager.value && bank.value?.local_materials === true)
const emptyStateNote = computed(() => {
  if (isProjectManager.value) {
    return localMaterials.value ? '本机可查看资料原件；公开目录与来源保持原样。' : '历年试卷目录与公开来源。'
  }
  return bank.value?.local_review ? '本机审核视图已开启。' : '候选题仅在本机复核模式下显示。'
})

function fallbackSubjectLabel(subject: string) {
  switch (subject) {
    case 'choice': return '选择题'
    case 'case': return '案例分析'
    case 'essay': return '论文题'
    default: return subject || '未分类'
  }
}

const subjectMap = computed(() => {
  const map = new Map<string, string>()
  for (const subject of bank.value?.subjects ?? []) map.set(subject.id, subject.label)
  for (const session of sessions.value) {
    for (const paper of session.papers ?? []) {
      if (!map.has(paper.subject)) map.set(paper.subject, fallbackSubjectLabel(paper.subject))
    }
  }
  return map
})

function subjectLabel(subject: string) {
  return subjectMap.value.get(subject) ?? fallbackSubjectLabel(subject)
}

const subjectOptions = computed<SubjectOption[]>(() =>
  [...subjectMap.value.entries()].map(([id, label]) => ({ id, label })),
)

function sessionYear(session: BankSession): number | null {
  const fromId = /(\d{4})/.exec(session.id || '')
  if (fromId) return Number(fromId[1])
  const fromDate = /(\d{4})/.exec(session.date || '')
  return fromDate ? Number(fromDate[1]) : null
}

function sessionHalf(session: BankSession) {
  const match = /-h([12])(?:$|-)/i.exec(session.id || '')
  return match ? Number(match[1]) : 0
}

function sessionBaseLabel(session: BankSession) {
  const match = /^(\d{4})-h([12])(?:-|$)/i.exec((session.id || '').trim())
  if (match) return match[1] + (match[2] === '1' ? '上半年' : '下半年')
  const year = sessionYear(session)
  return year ? String(year) : session.id || '未命名考试'
}

// Batch metadata may already read "第1批" or "第一批"; bare digits are made explicit.
function batchLabel(value: string) {
  const raw = value.trim()
  if (/^\d+$/.test(raw)) return `第${Number(raw)}批`
  return raw
}

function sessionBatchLabel(session: BankSession) {
  const provided = batchLabel(session.batch ?? '')
  if (provided) return provided
  const match = /-b(\d+)(?:-|$)/i.exec(session.id || '')
  return match ? `第${Number(match[1])}批` : ''
}

function sessionLabel(session: BankSession) {
  const base = sessionBaseLabel(session)
  if (!isProjectManager.value) return base
  const batch = sessionBatchLabel(session)
  return batch ? `${base} · ${batch}` : base
}

function sessionBatchRank(session: BankSession) {
  const provided = /(\d+)/.exec(batchLabel(session.batch ?? ''))
  if (provided) return Number(provided[1])
  const match = /-b(\d+)(?:-|$)/i.exec(session.id || '')
  return match ? Number(match[1]) : 0
}

function formatDate(value: string | null) {
  const raw = (value ?? '').trim()
  if (!raw) return '日期待补'
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(raw)
  return match ? `${match[1]}年${Number(match[2])}月${Number(match[3])}日` : raw
}

function papersFor(session: BankSession) {
  const order: Record<string, number> = { choice: 0, case: 1, essay: 2 }
  return [...(session.papers ?? [])]
    .filter(paper => subjectFilter.value === 'all' || paper.subject === subjectFilter.value)
    .sort((a, b) => (order[a.subject] ?? 9) - (order[b.subject] ?? 9))
}

const historySessions = computed(() => {
  const year = yearFilter.value
  return [...sessions.value]
    .filter(session => year === 'all' || String(sessionYear(session)) === year)
    .sort((a, b) => {
      const yearDelta = (sessionYear(b) ?? 0) - (sessionYear(a) ?? 0)
      if (yearDelta) return yearDelta
      const halfDelta = sessionHalf(b) - sessionHalf(a)
      if (halfDelta) return halfDelta
      return sessionBatchRank(a) - sessionBatchRank(b)
    })
})

const visibleSessions = computed(() =>
  historySessions.value.filter(session => session.status === 'not_held' || papersFor(session).length > 0),
)

const sessionGroups = computed<SessionGroup[]>(() => {
  // Practice-ready batches stay on top; the rest fold into one archive group.
  const playable = visibleSessions.value.filter(session => papersFor(session).some(canPracticePaperSlots))
  if (!playable.length) return [{ id: 'all', archive: false, sessions: visibleSessions.value }]
  const groups: SessionGroup[] = [{ id: 'practice', archive: false, sessions: playable }]
  const playableIds = new Set(playable.map(session => session.id))
  const remaining = visibleSessions.value.filter(session => !playableIds.has(session.id))
  if (remaining.length) groups.push({ id: 'archive', archive: true, sessions: remaining })
  return groups
})

const heldSessionCount = computed(() =>
  visibleSessions.value.filter(session => session.status === 'held').length,
)

const plainSourceLinks = computed<PlainLink[]>(() => {
  const links: PlainLink[] = []
  for (const session of sessions.value) {
    const url = httpUrl(session.schedule_url)
    if (url) links.push({ url, label: sessionLabel(session) + '考试安排' })
  }
  const syllabus = bank.value?.syllabus
  const reference = httpUrl(syllabus?.reference_url)
  if (reference) links.push({ url: reference, label: '考纲参考' })
  const publisher = httpUrl(syllabus?.publisher_url)
  if (publisher) links.push({ url: publisher, label: '发布机构' })
  const seen = new Set<string>()
  return links.filter(link => {
    if (seen.has(link.url)) return false
    seen.add(link.url)
    return true
  })
})

const originalKindOptions = computed<{ id: KindFilter; label: string }[]>(() => [
  { id: 'all', label: '全部' },
  { id: 'choice', label: subjectLabel('choice') },
  { id: 'case', label: subjectLabel('case') },
  { id: 'essay', label: subjectLabel('essay') },
])

const candidateTitle = computed(() => candidateTarget.value
  ? `${candidateTarget.value.session} · ${candidateTarget.value.subject}${candidateTarget.value.disputed ? '归属存档' : '候选题'}`
  : '候选题')

const candidateNote = computed(() => candidateTarget.value?.disputed
  ? '场次归属待核，以下存档用于核对来源。'
  : '以下为历史试卷的候选题记录，内容状态由本地核验生成；不代表官方原题。')

function isDisputedPaper(paper: BankPaper) {
  return paper.attribution_status === 'disputed'
}

function originalCount(kind: KindFilter): number | null {
  const counts = bank.value?.original_counts
  if (!counts) return null
  if (kind === 'all') return (counts.choice ?? 0) + (counts.case ?? 0) + (counts.essay ?? 0)
  return counts[kind] ?? 0
}

function canViewPaper(paper: BankPaper) {
  return Boolean(bank.value?.local_review && paper.record_count > 0)
}

function canPracticePaperSlots(paper: BankPaper) {
  const overview = bank.value
  if (!isProjectManager.value || !localMaterials.value) return false
  if (!overview || !overview.local_review) return false
  const slotPapers = overview.slot_papers
  return Array.isArray(slotPapers) && slotPapers.includes(paper.id)
}

function setSlotButton(paperId: string, el: unknown) {
  if (el instanceof HTMLButtonElement) slotButtons.set(paperId, el)
  else slotButtons.delete(paperId)
}

function paperMaterials(paper: BankPaper) {
  if (!localMaterials.value) return []
  return (paper.materials ?? []).filter(material => Boolean(material?.id))
}

function materialAccessibleName(material: { id: string; label?: string }) {
  const label = String(material.label ?? '').trim()
  return label ? `打开题面：${label}` : '打开题面'
}

function paperOriginalKind(paper: BankPaper): BankKind | null {
  if (!isProjectManager.value) return null
  const subject = paper.subject
  if (subject !== 'choice' && subject !== 'case' && subject !== 'essay') return null
  const count = Number(bank.value?.original_counts?.[subject] ?? 0)
  return count > 0 ? subject : null
}

function clearHistoryFilters() {
  yearFilter.value = 'all'
  subjectFilter.value = 'all'
}

async function focusElement(resolve: () => HTMLElement | null) {
  await nextTick()
  resolve()?.focus()
}

async function loadBank() {
  bankRequest?.abort()
  const request = new AbortController()
  bankRequest = request
  bankLoading.value = true
  bankError.value = false
  try {
    bank.value = await getBank(request.signal, props.qualification)
  } catch {
    if (!request.signal.aborted) {
      bank.value = null
      bankError.value = true
    }
  } finally {
    if (!request.signal.aborted) bankLoading.value = false
  }
}

async function loadQuestions(target: 'original' | 'candidate') {
  if (target === 'candidate' && !candidatePaperId) return
  const state = target === 'original' ? original : candidate
  const request = new AbortController()
  if (target === 'original') {
    originalRequest?.abort()
    originalRequest = request
  } else {
    candidateRequest?.abort()
    candidateRequest = request
  }
  state.loading = true
  state.error = false
  try {
    const query = target === 'original'
      ? {
          kind: state.kind === 'all' ? undefined : state.kind,
          offset: state.offset,
          limit: pageSize,
          q: state.query || undefined,
        }
      : {
          paper: candidatePaperId,
          offset: state.offset,
          limit: pageSize,
          q: state.query || undefined,
        }
    const result = await getBankQuestions(query, request.signal, props.qualification)
    if (request.signal.aborted) return
    state.items = Array.isArray(result.items) ? result.items : []
    state.total = Number.isFinite(result.total) ? Number(result.total) : state.items.length
    state.loaded = true
  } catch {
    if (!request.signal.aborted) state.error = true
  } finally {
    if (!request.signal.aborted) state.loading = false
  }
}

function retryQuestions(target: 'original' | 'candidate') {
  void loadQuestions(target)
}

function setMode(next: Mode, loadOriginal = true) {
  if (mode.value === next) return
  mode.value = next
  originalDetailId.value = ''
  candidateDetailId.value = ''
  if (next === 'original') slotTarget.value = null
  if (next === 'original' && candidateTarget.value) {
    candidateRequest?.abort()
    candidatePaperId = ''
    candidateTarget.value = null
    candidate.loading = false
  }
  if (next === 'original' && loadOriginal && !original.loaded && !original.loading) void loadQuestions('original')
}

function setOriginalKind(kind: KindFilter) {
  if (original.kind === kind) return
  original.kind = kind
  original.offset = 0
  void loadQuestions('original')
}

// Enter original practice for one paper's subject with fresh paging and search.
function practicePaperOriginals(paper: BankPaper) {
  const kind = paperOriginalKind(paper)
  if (!kind) return
  if (mode.value !== 'original') setMode('original', false)
  originalRequest?.abort()
  originalDraft.value = ''
  original.items = []
  original.total = 0
  original.query = ''
  original.offset = 0
  original.kind = kind
  original.loading = false
  original.error = false
  original.loaded = false
  void loadQuestions('original')
  void focusElement(() => originalHeading.value)
}

function openSlotPractice(session: BankSession, paper: BankPaper) {
  if (!canPracticePaperSlots(paper)) return
  slotTarget.value = {
    paperId: paper.id,
    heading: `${sessionLabel(session)} · ${subjectLabel(paper.subject)}`,
    materials: paperMaterials(paper),
  }
}

function closeSlotPractice() {
  const paperId = slotTarget.value?.paperId
  slotTarget.value = null
  void focusElement(() => {
    const button = paperId ? slotButtons.get(paperId) : null
    return button?.isConnected ? button : historyHeading.value
  })
}

function submitSearch(target: 'original' | 'candidate') {
  if (target === 'original') {
    original.query = originalDraft.value.trim()
    originalDraft.value = original.query
  } else {
    candidate.query = candidateDraft.value.trim()
    candidateDraft.value = candidate.query
  }
  const state = target === 'original' ? original : candidate
  state.offset = 0
  void loadQuestions(target)
}

function clearSearch(target: 'original' | 'candidate') {
  if (target === 'original') {
    originalDraft.value = ''
    original.query = ''
    original.offset = 0
  } else {
    candidateDraft.value = ''
    candidate.query = ''
    candidate.offset = 0
  }
  void loadQuestions(target)
}

function pageRange(state: QuestionListState) {
  const from = state.offset + 1
  const to = Math.min(state.offset + pageSize, state.total)
  return `第 ${from}–${to} 项，共 ${state.total} 项`
}

function hasPrevious(state: QuestionListState) {
  return state.offset > 0
}

function hasNext(state: QuestionListState) {
  return state.offset + pageSize < state.total
}

function changePage(target: 'original' | 'candidate', direction: number) {
  const state = target === 'original' ? original : candidate
  const offset = state.offset + direction * pageSize
  if (offset < 0 || offset >= state.total) return
  state.offset = offset
  void loadQuestions(target)
}

function firstPage(target: 'original' | 'candidate') {
  const state = target === 'original' ? original : candidate
  state.offset = 0
  void loadQuestions(target)
}

function openOriginalDetail(id: string) {
  originalDetailId.value = id
}

function closeOriginalDetail() {
  originalDetailId.value = ''
  void focusElement(() => originalHeading.value)
}

function openCandidateList(session: BankSession, paper: BankPaper) {
  if (!canViewPaper(paper)) return
  candidatePaperId = paper.id
  candidateTarget.value = {
    paperId: paper.id,
    session: sessionLabel(session),
    subject: subjectLabel(paper.subject),
    disputed: isDisputedPaper(paper),
  }
  candidateDetailId.value = ''
  candidate.items = []
  candidate.total = 0
  candidate.offset = 0
  candidate.query = ''
  candidate.kind = 'all'
  candidate.loaded = false
  candidate.error = false
  candidateDraft.value = ''
  void loadQuestions('candidate')
  void focusElement(() => candidateHeading.value)
}

function closeCandidateList() {
  candidateRequest?.abort()
  candidatePaperId = ''
  candidateTarget.value = null
  candidateDetailId.value = ''
  candidate.loading = false
  void focusElement(() => historyHeading.value ?? heading.value)
}

function openCandidateDetail(id: string) {
  candidateDetailId.value = id
}

function closeCandidateDetail() {
  candidateDetailId.value = ''
  void focusElement(() => candidateHeading.value)
}

onMounted(() => {
  void loadBank()
})

onUnmounted(() => {
  bankRequest?.abort()
  originalRequest?.abort()
  candidateRequest?.abort()
})
</script>

<template>
  <section class="bank-view" :aria-labelledby="slotTarget ? undefined : 'bank-title'">
    <header v-if="!slotTarget" class="bank-shell-head">
      <div class="bank-heading">
        <h1 id="bank-title" ref="heading" tabindex="-1">题库</h1>
        <a class="bank-back" :href="practiceHref"><UiIcon name="back" :size="15" /> 返回自由练习</a>
      </div>

      <div class="bank-modes" role="group" aria-label="题库模式">
        <button type="button" :aria-pressed="mode === 'history' ? 'true' : 'false'" @click="setMode('history')">历年试卷</button>
        <button type="button" :aria-pressed="mode === 'original' ? 'true' : 'false'" @click="setMode('original')">原创练习</button>
      </div>
    </header>

    <template v-if="mode === 'history'">
      <div v-if="bankLoading" class="bank-state" role="status">
        正在读取题库…
      </div>
      <div v-else-if="bankError" class="bank-state" role="alert">
        <h2>暂时无法读取题库</h2>
        <p>请检查本地服务，或稍后重试。</p>
        <button type="button" class="bank-secondary" @click="loadBank"><UiIcon name="retry" :size="16" /> 重试</button>
      </div>
      <template v-else-if="bank">
        <BankPaperPractice
          v-if="slotTarget"
          :key="slotTarget.paperId"
          :paper-id="slotTarget.paperId"
          :heading="slotTarget.heading"
          :materials="slotTarget.materials"
          :scope="scope"
          @back="closeSlotPractice"
        />
        <template v-else-if="candidateTarget">
          <template v-if="candidateDetailId">
            <BankQuestion
              :key="'candidate:' + candidateDetailId"
              :id="candidateDetailId"
              mode="candidate"
              :scope="scope"
              :qualification="qualification"
              @back="closeCandidateDetail"
            />
          </template>
          <template v-else>
            <button type="button" class="bank-back bank-back-button" @click="closeCandidateList">
              <UiIcon name="back" :size="15" /> 返回历年试卷
            </button>
            <section class="bank-candidate" aria-labelledby="candidate-title">
              <h2 id="candidate-title" ref="candidateHeading" tabindex="-1" class="bank-candidate-title">
                {{ candidateTitle }}
              </h2>
              <p class="bank-candidate-note">
                {{ candidateNote }}
              </p>

              <form class="bank-search" role="search" @submit.prevent="submitSearch('candidate')">
                <label class="bank-search-label" for="bank-candidate-search">搜索候选题</label>
                <div class="bank-search-row">
                  <input id="bank-candidate-search" v-model="candidateDraft" type="search" maxlength="120" placeholder="搜索题干关键词">
                  <button type="submit" class="primary">搜索</button>
                  <button v-if="candidateDraft || candidate.query" type="button" class="bank-secondary" @click="clearSearch('candidate')">清除</button>
                </div>
              </form>

              <div v-if="candidate.loading" class="bank-state" role="status">正在读取候选题…</div>
              <div v-else-if="candidate.error" class="bank-state" role="alert">
                <p>候选题暂时无法读取，请重试。</p>
                <button type="button" class="bank-secondary" @click="retryQuestions('candidate')"><UiIcon name="retry" :size="16" /> 重试</button>
              </div>
              <template v-else-if="candidate.loaded">
                <div v-if="!candidate.items.length" class="bank-state">
                  <p v-if="candidate.offset > 0">当前页没有更多题目。</p>
                  <p v-else-if="candidate.query">没有匹配的候选题。</p>
                  <p v-else>本卷暂无候选题。</p>
                  <button v-if="candidate.offset > 0" type="button" class="bank-secondary" @click="firstPage('candidate')">返回第一页</button>
                  <button v-if="candidate.query" type="button" class="bank-secondary" @click="clearSearch('candidate')">清除搜索</button>
                </div>
                <template v-else>
                  <p class="bank-result-line">
                    <span>{{ pageRange(candidate) }}</span>
                    <span v-if="candidate.query">搜索“{{ candidate.query }}”</span>
                  </p>
                  <ol class="bank-question-list">
                    <li v-for="item in candidate.items" :key="item.id">
                      <button type="button" class="bank-question-row" @click="openCandidateDetail(item.id)">
                        <span class="bank-question-copy">
                          <span class="bank-question-excerpt">{{ item.excerpt }}</span>
                          <span class="bank-question-meta">
                            <span :class="['bank-badge', 'bank-badge-' + verificationTone(item.verification)]">{{ verificationLabel(item.verification) }}</span>
                            <span v-if="item.flags?.length" class="bank-flags">标记：{{ item.flags.map(flagLabel).join('、') }}</span>
                          </span>
                        </span>
                        <UiIcon name="open" :size="16" />
                      </button>
                    </li>
                  </ol>
                  <nav class="bank-pager" aria-label="候选题分页">
                    <button type="button" class="bank-secondary" :disabled="!hasPrevious(candidate) || candidate.loading" @click="changePage('candidate', -1)">上一页</button>
                    <span>{{ pageRange(candidate) }}</span>
                    <button type="button" class="bank-secondary" :disabled="!hasNext(candidate) || candidate.loading" @click="changePage('candidate', 1)">下一页</button>
                    <span v-if="!hasNext(candidate)" class="bank-page-end">已到末页</span>
                  </nav>
                </template>
              </template>
            </section>
          </template>
        </template>

        <template v-else>
          <div class="bank-toolbar">
            <div class="bank-filter-grid" role="group" aria-label="筛选试卷">
              <label class="bank-field">
                <span class="bank-sr-only">年份</span>
                <select v-model="yearFilter">
                  <option value="all">全部年份</option>
                  <option v-for="year in years" :key="year" :value="year">{{ year }}年</option>
                </select>
              </label>
              <label class="bank-field">
                <span class="bank-sr-only">试卷科目</span>
                <select v-model="subjectFilter">
                  <option value="all">全部科目</option>
                  <option v-for="subject in subjectOptions" :key="subject.id" :value="subject.id">{{ subject.label }}</option>
                </select>
              </label>
            </div>
            <BankSyllabus class="bank-toolbar-syllabus" :meta="bank.syllabus" :qualification="qualification" />
          </div>

          <template v-if="visibleSessions.length">
            <h2 ref="historyHeading" tabindex="-1" class="bank-sr-only">历年试卷</h2>
            <component
              v-for="group in sessionGroups"
              :key="group.id"
              :is="group.archive ? 'details' : 'div'"
              :class="group.archive ? 'bank-archive' : undefined"
            >
              <summary v-if="group.archive">其他考试场次</summary>
              <ol class="bank-sessions">
                <li
                  v-for="session in group.sessions"
                  :key="session.id"
                  class="bank-session"
                  :class="{ 'bank-session-not-held': session.status === 'not_held' }"
                >
                  <header class="bank-session-head">
                    <div class="bank-session-copy">
                      <h3>{{ sessionLabel(session) }}</h3>
                      <p v-if="session.status !== 'not_held' || session.date" class="bank-session-meta">
                        <span v-if="session.status !== 'not_held' || session.date">{{ formatDate(session.date) }}</span>
                        <span v-if="!isProjectManager && session.batch">{{ session.batch }}</span>
                      </p>
                    </div>
                    <span v-if="session.status === 'not_held'" class="bank-badge bank-badge-not-held">未开考</span>
                    <details v-if="session.format_note || httpUrl(session.schedule_url)" class="bank-session-info">
                      <summary>考试安排</summary>
                      <p v-if="session.format_note">{{ session.format_note }}</p>
                      <a
                        v-if="httpUrl(session.schedule_url)"
                        :href="httpUrl(session.schedule_url) ?? undefined"
                        target="_blank"
                        rel="noopener noreferrer"
                        class="bank-session-link"
                      >官方考试安排</a>
                      <span v-else class="bank-muted">考试安排链接未提供</span>
                    </details>
                  </header>

                  <div class="bank-session-body">
                    <p v-if="session.status === 'not_held'" class="bank-not-held-note">本次考试未开考，暂无试题记录。</p>
                    <template v-else>
                      <p v-if="!papersFor(session).length" class="bank-session-empty">本次考试暂无可显示的科目记录。</p>
                      <ul v-else class="bank-papers">
                        <li v-for="paper in papersFor(session)" :key="paper.id" class="bank-paper">
                          <div class="bank-paper-copy">
                            <h4>{{ subjectLabel(paper.subject) }}</h4>
                            <p class="bank-paper-counts">
                              <span v-if="paper.expected != null">{{ paper.expected }} 题位</span>
                              <template v-if="!isProjectManager">
                                <span>{{ isDisputedPaper(paper) ? '归属存档' : '回忆候选' }} {{ paper.record_count }} 项</span>
                                <span>重点核验 {{ paper.flagged_count }} 项</span>
                              </template>
                            </p>
                          </div>
                          <div class="bank-paper-action">
                            <button
                              v-if="canPracticePaperSlots(paper)"
                              :ref="el => setSlotButton(paper.id, el)"
                              type="button"
                              class="primary bank-enter"
                              :aria-label="`${sessionLabel(session)} · ${subjectLabel(paper.subject)} 进入作答`"
                              @click="openSlotPractice(session, paper)"
                            >进入作答</button>
                            <button v-else-if="canViewPaper(paper)" type="button" class="bank-secondary" @click="openCandidateList(session, paper)">
                              {{ isDisputedPaper(paper) ? '查看归属存档' : '查看候选题' }}
                            </button>
                            <span v-else-if="paper.record_count > 0" class="bank-muted">内容未开放</span>
                            <button v-else-if="paperOriginalKind(paper)" type="button" class="bank-secondary" @click="practicePaperOriginals(paper)">
                              练习同科原创题
                            </button>
                          </div>
                          <details
                            v-if="paper.finding || paperMaterials(paper).length || (paper.sources ?? []).length || (canPracticePaperSlots(paper) && paperOriginalKind(paper))"
                            class="bank-paper-details"
                          >
                            <summary>试卷资料</summary>
                            <div class="bank-paper-details-body">
                              <p v-if="paper.finding" class="bank-paper-finding">{{ paper.finding }}</p>
                              <div v-if="paperMaterials(paper).length" class="bank-paper-materials">
                                <span class="bank-badge bank-badge-local">本机资料</span>
                                <ul class="bank-material-links" role="list">
                                  <li v-for="material in paperMaterials(paper)" :key="material.id">
                                    <a
                                      :href="bankMaterialHref(material.id, qualification)"
                                      target="_blank"
                                      rel="noopener noreferrer"
                                      :title="materialAccessibleName(material)"
                                      :aria-label="materialAccessibleName(material)"
                                    >
                                      <span v-if="material.label" class="bank-material-label">{{ material.label }}</span>
                                      <span class="bank-material-open">打开题面</span>
                                    </a>
                                  </li>
                                </ul>
                                <BankPaperDraft :paper-id="paper.id" :scope="scope" class="bank-material-draft" />
                              </div>
                              <span v-else-if="isProjectManager" class="bank-muted">{{ (paper.sources ?? []).length ? '仅列公开来源' : '资料来源待补' }}</span>
                              <ul v-if="(paper.sources ?? []).length" class="bank-source-list">
                                <li v-for="(source, index) in paper.sources" :key="index">
                                  <a
                                    v-if="httpUrl(source.url)"
                                    :href="httpUrl(source.url) ?? undefined"
                                    target="_blank"
                                    rel="noopener noreferrer"
                                  >{{ source.label || source.url || '来源' }}</a>
                                  <span v-else>{{ source.label || '来源未提供链接' }}</span>
                                  <span v-if="sourceAccessLabel(source.access)" class="bank-source-meta">获取方式：{{ sourceAccessLabel(source.access) }}</span>
                                  <span v-if="sourceIndependenceLabel(source.independence)" class="bank-source-meta">独立性：{{ sourceIndependenceLabel(source.independence) }}</span>
                                  <p v-if="source.note" class="bank-source-note">{{ source.note }}</p>
                                </li>
                              </ul>
                              <button v-if="canPracticePaperSlots(paper) && paperOriginalKind(paper)" type="button" class="bank-secondary" @click="practicePaperOriginals(paper)">
                                练习同科原创题
                              </button>
                            </div>
                          </details>
                        </li>
                      </ul>
                    </template>
                  </div>
                </li>
              </ol>
            </component>
            <p class="bank-page-end">共 {{ heldSessionCount }} {{ isProjectManager ? '个考试批次' : '场已举行考试' }}</p>
          </template>

          <div v-else class="bank-state">
            <h2>暂无历年记录</h2>
            <p v-if="yearFilter !== 'all' || subjectFilter !== 'all'">当前筛选没有匹配的试卷。</p>
            <p v-else>题库还没有收录历年试卷记录。</p>
            <p class="bank-muted">{{ emptyStateNote }}</p>
            <button
              v-if="yearFilter !== 'all' || subjectFilter !== 'all'"
              type="button"
              class="bank-secondary"
              @click="clearHistoryFilters"
            >清除筛选</button>
            <div v-if="plainSourceLinks.length" class="bank-plain-links">
              <h3>参考来源</h3>
              <ul>
                <li v-for="link in plainSourceLinks" :key="link.url">
                  <a :href="link.url" target="_blank" rel="noopener noreferrer">{{ link.label }}</a>
                </li>
              </ul>
            </div>
          </div>
        </template>
      </template>
    </template>

    <template v-else>
      <BankQuestion
        v-if="originalDetailId"
        :key="'original:' + originalDetailId"
        :id="originalDetailId"
        mode="original"
        :scope="scope"
        :qualification="qualification"
        @back="closeOriginalDetail"
      />
      <section v-else class="bank-original" aria-labelledby="original-title">
        <div class="bank-original-head">
          <div>
            <h2 id="original-title" ref="originalHeading" tabindex="-1">原创练习</h2>
            <p class="bank-muted">按题型浏览原创题目，答案与解析由本地题库提供。</p>
          </div>
          <p v-if="originalCount('all') !== null" class="bank-count">共 {{ originalCount('all') }} 题</p>
        </div>

        <fieldset class="bank-kind-filter">
          <legend>题型</legend>
          <div class="bank-filter-buttons">
            <button
              v-for="option in originalKindOptions"
              :key="option.id"
              type="button"
              :aria-pressed="original.kind === option.id ? 'true' : 'false'"
              @click="setOriginalKind(option.id)"
            >
              {{ option.label }}
              <span v-if="originalCount(option.id) !== null">{{ originalCount(option.id) }}</span>
            </button>
          </div>
        </fieldset>

        <form class="bank-search" role="search" @submit.prevent="submitSearch('original')">
          <label class="bank-search-label" for="bank-original-search">搜索题目</label>
          <div class="bank-search-row">
            <input id="bank-original-search" v-model="originalDraft" type="search" maxlength="120" placeholder="搜索题干关键词">
            <button type="submit" class="primary">搜索</button>
            <button v-if="originalDraft || original.query" type="button" class="bank-secondary" @click="clearSearch('original')">清除</button>
          </div>
        </form>

        <div v-if="original.loading" class="bank-state" role="status">正在读取题目…</div>
        <div v-else-if="original.error" class="bank-state" role="alert">
          <p>原创题目暂时无法读取，请重试。</p>
          <button type="button" class="bank-secondary" @click="retryQuestions('original')"><UiIcon name="retry" :size="16" /> 重试</button>
        </div>
        <template v-else-if="original.loaded">
          <div v-if="!original.items.length" class="bank-state">
            <p v-if="original.offset > 0">当前页没有更多题目。</p>
            <p v-else-if="original.query">没有匹配的题目。</p>
            <p v-else>暂无原创题目。</p>
            <button v-if="original.offset > 0" type="button" class="bank-secondary" @click="firstPage('original')">返回第一页</button>
            <button v-if="original.query" type="button" class="bank-secondary" @click="clearSearch('original')">清除搜索</button>
          </div>
          <template v-else>
            <p class="bank-result-line">
              <span>{{ pageRange(original) }}</span>
              <span v-if="original.query">搜索“{{ original.query }}”</span>
            </p>
            <ol class="bank-question-list">
              <li v-for="item in original.items" :key="item.id">
                <button type="button" class="bank-question-row" @click="openOriginalDetail(item.id)">
                  <span class="bank-question-copy">
                    <span class="bank-question-excerpt">{{ item.excerpt }}</span>
                    <span class="bank-question-meta">
                      <span class="bank-kind">{{ subjectLabel(item.kind) }}</span>
                      <span :class="['bank-badge', 'bank-badge-' + verificationTone(item.verification)]">{{ verificationLabel(item.verification) }}</span>
                      <span v-if="item.flags?.length" class="bank-flags">标记：{{ item.flags.map(flagLabel).join('、') }}</span>
                    </span>
                  </span>
                  <UiIcon name="open" :size="16" />
                </button>
              </li>
            </ol>
            <nav class="bank-pager" aria-label="原创练习分页">
              <button type="button" class="bank-secondary" :disabled="!hasPrevious(original) || original.loading" @click="changePage('original', -1)">上一页</button>
              <span>{{ pageRange(original) }}</span>
              <button type="button" class="bank-secondary" :disabled="!hasNext(original) || original.loading" @click="changePage('original', 1)">下一页</button>
              <span v-if="!hasNext(original)" class="bank-page-end">已到末页</span>
            </nav>
          </template>
        </template>
      </section>
    </template>
  </section>
</template>

<style scoped>
.bank-view {
  min-width: 0;
  max-inline-size: 70rem;
  color: var(--ink);
}

.bank-sr-only {
  position: absolute;
  inline-size: 1px;
  block-size: 1px;
  margin: -1px;
  padding: 0;
  border: 0;
  overflow: hidden;
  clip: rect(0 0 0 0);
  clip-path: inset(50%);
  white-space: nowrap;
}

.bank-view a,
.bank-view p,
.bank-view button,
.bank-view summary,
.bank-view li {
  overflow-wrap: anywhere;
}

.bank-shell-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px 24px;
  min-width: 0;
  margin: 0 0 12px;
}

.bank-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 14px;
  min-width: 0;
}

.bank-heading h1 {
  min-width: 0;
  margin: 0;
  color: var(--ink);
  font-size: 1.875rem;
  font-weight: 700;
  line-height: 1.15;
  letter-spacing: -.015em;
}

.bank-back {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-height: 44px;
  color: var(--muted);
  font-size: .875rem;
  font-weight: 600;
}

.bank-back:hover {
  color: var(--blue);
  text-decoration: underline;
}

.bank-back-button {
  padding: 4px 0;
  border: 0;
  border-radius: var(--control);
  background: transparent;
  color: var(--muted);
}

.bank-back-button:hover {
  background: transparent;
  color: var(--blue);
  text-decoration: underline;
}

.bank-modes {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 2px;
  max-inline-size: 100%;
  padding: 2px;
  border: 1px solid var(--rule);
  border-radius: var(--control);
  background: var(--surface-muted);
}

.bank-modes button {
  min-height: 44px;
  padding: 6px 14px;
  border: 0;
  border-radius: calc(var(--control) - 2px);
  background: transparent;
  color: var(--muted);
  font-size: .875rem;
  font-weight: 600;
  white-space: normal;
}

.bank-modes button:hover {
  color: var(--ink);
}

.bank-modes button[aria-pressed="true"] {
  background: var(--selected);
  color: var(--blue);
}

.bank-state {
  margin-top: 14px;
  padding: 16px;
  border: 1px solid var(--border);
  border-radius: var(--panel-radius);
  background: var(--surface);
}

.bank-state h2 {
  margin-bottom: 5px;
  font-size: 1.15rem;
}

.bank-state p {
  max-width: 42rem;
  margin-bottom: 10px;
  color: var(--muted);
}

.bank-state .bank-secondary + .bank-secondary {
  margin-left: 8px;
}

.bank-muted {
  color: var(--muted);
  font-size: .875rem;
}

.bank-disclosure {
  margin-top: 6px;
}

.bank-disclosure > summary {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-height: 44px;
  color: var(--ink);
  font-size: .875rem;
  font-weight: 650;
  cursor: pointer;
}

.bank-disclosure > summary:hover {
  color: var(--blue);
}

.bank-disclosure[open] > summary :deep(.ui-icon) {
  transform: rotate(180deg);
}

.bank-disclosure p {
  max-width: 46rem;
  margin: 2px 0 6px;
  color: var(--muted);
  font-size: .875rem;
}

.bank-toolbar {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: end;
  gap: 8px 20px;
  min-width: 0;
  margin: 0;
}

.bank-toolbar .bank-filter-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 8.75rem));
  justify-content: start;
  gap: 8px 12px;
  min-width: 0;
  margin: 0;
}

.bank-field {
  display: grid;
  gap: 2px;
  min-width: 0;
  color: var(--muted);
  font-size: .8125rem;
  font-weight: 600;
}

.bank-field select {
  inline-size: 100%;
  min-inline-size: 0;
  min-height: 44px;
  padding: 6px 10px;
  border: 1px solid var(--border);
  border-radius: var(--control);
  background: var(--surface);
  color: var(--ink);
}

.bank-toolbar-syllabus {
  justify-self: end;
  align-self: end;
  min-width: 0;
  max-inline-size: 100%;
}

.bank-toolbar:has(.bank-toolbar-syllabus[open]) {
  grid-template-columns: minmax(0, 1fr);
}

.bank-toolbar-syllabus[open] {
  grid-column: 1 / -1;
  justify-self: stretch;
}

.bank-archive {
  min-width: 0;
  margin: 12px 0 0;
}

.bank-archive > summary {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 44px;
  color: var(--ink);
  font-size: .9375rem;
  font-weight: 650;
  cursor: pointer;
  list-style: none;
}

.bank-archive > summary::-webkit-details-marker {
  display: none;
}

.bank-archive > summary::after {
  content: "";
  inline-size: .42rem;
  block-size: .42rem;
  border-inline-end: 1.5px solid currentColor;
  border-block-end: 1.5px solid currentColor;
  transform: rotate(45deg);
  transition: transform .15s ease;
}

.bank-archive[open] > summary {
  margin-block-end: 6px;
}

.bank-archive[open] > summary::after {
  transform: rotate(225deg);
}

.bank-archive > .bank-sessions {
  margin-block-start: 0;
}

.bank-sessions {
  display: grid;
  gap: 8px;
  margin: 10px 0 0;
  padding: 0;
  list-style: none;
}

.bank-session {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
  border: 1px solid var(--rule);
  border-radius: var(--panel-radius);
  background: var(--surface);
  box-shadow: none;
  overflow: hidden;
}

.bank-session-not-held {
  border-color: var(--rule);
  background: var(--surface-muted);
}

.bank-session-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  align-self: start;
  gap: 2px 10px;
  min-width: 0;
  padding: 10px 12px;
}

.bank-session-head:has(+ .bank-session-body) {
  border-block-end: 1px solid var(--rule);
}

.bank-session-copy {
  flex: 1 1 8rem;
  min-width: 0;
}

.bank-session-head h3 {
  margin: 0;
  color: var(--ink);
  font-size: 1.05rem;
  font-weight: 650;
  line-height: 1.3;
}

.bank-session-not-held .bank-session-head h3 {
  color: var(--muted);
}

.bank-session-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 3px 12px;
  margin-top: 2px;
  color: var(--muted);
  font-size: .84rem;
}

.bank-session-info {
  flex: 0 0 auto;
  min-width: 0;
  margin: 0;
}

.bank-session-info > summary {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-height: 44px;
  color: var(--muted);
  font-size: .8125rem;
  font-weight: 600;
  cursor: pointer;
  list-style: none;
}

.bank-session-info > summary::-webkit-details-marker {
  display: none;
}

.bank-session-info > summary::after {
  content: "";
  inline-size: .38rem;
  block-size: .38rem;
  border-inline-end: 1.5px solid currentColor;
  border-block-end: 1.5px solid currentColor;
  transform: rotate(45deg);
  transition: transform .15s ease;
}

.bank-session-info[open] > summary::after {
  transform: rotate(225deg);
}

.bank-session-info p {
  margin: 0 0 4px;
  color: var(--muted);
  font-size: .8125rem;
}

.bank-session-info a {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  color: var(--blue);
  font-size: .8125rem;
  font-weight: 600;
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

.bank-badge-not-held {
  border-style: dashed;
  border-color: var(--rule);
  background: var(--surface);
  color: var(--ink);
}

.bank-not-held-note {
  padding: 10px 12px;
  color: var(--muted);
  font-size: .875rem;
}

.bank-session-empty {
  padding: 10px 12px;
  color: var(--muted);
  font-size: .875rem;
}

.bank-papers {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  margin: 0;
  padding: 0;
  list-style: none;
}

.bank-paper {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  grid-template-rows: auto auto;
  align-items: start;
  gap: 2px 10px;
  min-width: 0;
  padding: 9px 12px;
}

.bank-paper + .bank-paper {
  border-block-start: 1px solid var(--rule);
}

.bank-paper-copy {
  grid-column: 1;
  grid-row: 1;
  min-width: 0;
}

.bank-paper h4 {
  margin: 0;
  color: var(--ink);
  font-size: 1.05rem;
  font-weight: 700;
  line-height: 1.3;
}

.bank-paper-counts {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 10px;
  margin: 2px 0 0;
  min-block-size: 1.45em;
  color: var(--muted);
  font-size: .8125rem;
  line-height: 1.45;
  font-variant-numeric: tabular-nums;
}

.bank-paper-action {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
  grid-column: 2;
  grid-row: 1 / span 2;
  align-self: center;
  justify-self: end;
  min-width: 0;
  max-inline-size: 100%;
  margin: 0;
}

.bank-paper-action > * {
  min-width: 0;
  max-inline-size: 100%;
}

.bank-paper-action .bank-enter,
.bank-paper-action .primary {
  inline-size: auto;
  min-height: 44px;
  padding: 8px 14px;
  white-space: normal;
}

.bank-paper-action .primary:hover:not(:disabled) {
  filter: brightness(.97);
}

.bank-paper-action .primary:focus-visible {
  outline: 2px solid var(--blue);
  outline-offset: 2px;
}

.bank-enter {
  border-color: transparent;
  background: var(--blue);
  color: var(--surface);
}

.bank-enter:hover:not(:disabled) {
  background: var(--blue);
  filter: brightness(.94);
}

.bank-paper-details {
  grid-column: 1;
  grid-row: 2;
  min-width: 0;
  margin: 0;
}

.bank-paper-details > summary {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-height: 44px;
  color: var(--muted);
  font-size: .8125rem;
  font-weight: 600;
  cursor: pointer;
  list-style: none;
}

.bank-paper-details > summary::-webkit-details-marker {
  display: none;
}

.bank-paper-details > summary::after {
  content: "";
  inline-size: .38rem;
  block-size: .38rem;
  border-inline-end: 1.5px solid currentColor;
  border-block-end: 1.5px solid currentColor;
  transform: rotate(45deg);
  transition: transform .15s ease;
}

.bank-paper-details[open] > summary::after {
  transform: rotate(225deg);
}

.bank-paper:has(> details[open]) .bank-paper-action {
  grid-row: 1;
}

.bank-paper:has(> details[open]) > details[open] {
  grid-column: 1 / -1;
}

.bank-paper-details-body {
  min-width: 0;
  padding-block: 2px 4px;
}

.bank-paper-materials {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 10px;
  min-width: 0;
}

.bank-badge-local {
  border-color: var(--highlight-border);
  background: var(--selected);
  color: var(--blue);
}

.bank-material-links {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 12px;
  min-width: 0;
  max-inline-size: 100%;
  margin: 0;
  padding: 0;
  list-style: none;
}

.bank-material-links li {
  min-width: 0;
  max-inline-size: 100%;
}

.bank-material-links a {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 5px;
  max-inline-size: 100%;
  min-height: 44px;
  padding: 2px 0;
  font-size: .875rem;
  font-weight: 600;
}

.bank-material-label {
  color: var(--muted);
  font-weight: 500;
}

.bank-material-open {
  color: var(--blue);
  text-decoration: underline;
  text-underline-offset: .18em;
  white-space: nowrap;
}

.bank-material-draft {
  flex: 0 0 100%;
  min-width: 0;
}

.bank-source-list {
  margin: 0 0 5px;
  padding: 0;
  list-style: none;
}

.bank-source-list li {
  min-width: 0;
  padding: 4px 0;
  font-size: .875rem;
}

.bank-source-list a {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  min-height: 44px;
  max-inline-size: 100%;
  color: var(--blue);
  font-weight: 600;
  overflow-wrap: anywhere;
}

.bank-source-meta {
  margin-left: 7px;
  color: var(--muted);
  font-size: .8125rem;
  overflow-wrap: anywhere;
}

.bank-source-note {
  margin-top: 2px;
  color: var(--muted);
  font-size: .8125rem;
}

.bank-session-link {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  font-size: .875rem;
  font-weight: 650;
}

.bank-plain-links {
  margin-top: 12px;
}

.bank-plain-links h3 {
  margin-bottom: 4px;
  font-size: .95rem;
}

.bank-plain-links ul {
  margin: 0;
  padding: 0;
  list-style: none;
}

.bank-plain-links li {
  padding: 2px 0;
}

.bank-plain-links a {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  max-inline-size: 100%;
}

.bank-original-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 6px 16px;
}

.bank-original-head h2 {
  font-size: 1.2rem;
}

.bank-original-head p {
  margin-top: 2px;
}

.bank-count {
  color: var(--muted);
  font-size: .875rem;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.bank-kind-filter {
  min-inline-size: 0;
  margin: 14px 0 0;
  padding: 0;
  border: 0;
}

.bank-kind-filter legend {
  padding: 0;
  color: var(--muted);
  font-size: .875rem;
  font-weight: 600;
}

.bank-filter-buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 5px;
}

.bank-filter-buttons button {
  min-height: 44px;
  padding: 6px 12px;
  border: 1px solid var(--border);
  border-radius: var(--control);
  background: var(--surface);
  color: var(--ink);
  font-weight: 600;
}

.bank-filter-buttons button[aria-pressed="true"] {
  border-color: var(--highlight-border);
  background: var(--selected);
  color: var(--blue);
}

.bank-filter-buttons span {
  margin-left: 4px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}

.bank-search {
  margin-top: 12px;
}

.bank-search-label {
  display: block;
  margin-bottom: 4px;
  color: var(--muted);
  font-size: .875rem;
  font-weight: 600;
}

.bank-search-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.bank-search-row input {
  flex: 1 1 15rem;
  min-width: 0;
  min-height: 44px;
  padding: 6px 10px;
  border-radius: var(--control);
  background: var(--surface);
  color: var(--ink);
}

.bank-result-line {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 3px 12px;
  margin-top: 12px;
  color: var(--muted);
  font-size: .875rem;
  font-variant-numeric: tabular-nums;
}

.bank-question-list {
  margin: 6px 0 0;
  padding: 0;
  border: 1px solid var(--border);
  border-radius: var(--panel-radius);
  background: var(--surface);
  list-style: none;
  overflow: hidden;
}

.bank-question-list li + li {
  border-top: 1px solid var(--border);
}

.bank-question-row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-height: 56px;
  padding: 10px 14px;
  border: 0;
  border-radius: 0;
  background: transparent;
  color: var(--ink);
  text-align: left;
}

.bank-question-row:hover {
  background: var(--surface-muted);
}

.bank-question-row:focus-visible {
  outline-offset: -3px;
}

.bank-question-copy {
  display: grid;
  flex: 1;
  gap: 3px;
  min-width: 0;
}

.bank-question-excerpt {
  font-weight: 600;
  line-height: 1.55;
}

.bank-question-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 3px 8px;
  color: var(--muted);
  font-size: .8125rem;
}

.bank-kind {
  color: var(--blue);
  font-size: .8125rem;
  font-weight: 700;
}

.bank-flags {
  color: var(--muted);
}

.bank-pager {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px;
  margin-top: 11px;
}

.bank-pager span {
  color: var(--muted);
  font-size: .875rem;
  font-variant-numeric: tabular-nums;
}

.bank-page-end {
  color: var(--muted);
  font-size: .8125rem;
}

.bank-sessions + .bank-page-end {
  margin-top: 8px;
}

.bank-secondary {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-height: 44px;
  padding: 6px 12px;
  border: 1px solid var(--rule);
  border-radius: var(--control);
  background: var(--surface);
  color: var(--blue);
  font-weight: 600;
}

.bank-secondary:hover:not(:disabled) {
  border-color: var(--blue);
  background: var(--surface-muted);
}

.bank-candidate-title {
  margin-bottom: 5px;
  font-size: 1.25rem;
}

.bank-candidate-note {
  padding: 8px 11px;
  border: 1px solid var(--border);
  border-radius: var(--control);
  background: var(--surface-muted);
  color: var(--muted);
  font-size: .875rem;
}

.bank-archive > summary:focus-visible,
.bank-session-info > summary:focus-visible,
.bank-paper-details > summary:focus-visible {
  outline: 2px solid var(--blue);
  outline-offset: 2px;
}

/* The App sidebar leaves roughly 42rem of content at a 64rem viewport. */
@media (min-width: 64rem) {
  .bank-session {
    grid-template-columns: 12.5rem minmax(0, 1fr);
  }

  .bank-session-head {
    padding: 14px;
  }

  .bank-session-head:has(+ .bank-session-body) {
    border-block-end: 0;
    border-inline-end: 1px solid var(--rule);
  }

  .bank-papers {
    grid-template-columns:repeat(3,minmax(0,1fr));
  }

  .bank-papers:has(> .bank-paper:only-child) {
    grid-template-columns: minmax(0, 1fr);
  }

  .bank-paper {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 6px;
    padding: 14px;
  }

  .bank-paper + .bank-paper {
    border-block-start: 0;
    border-inline-start: 1px solid var(--rule);
  }

  .bank-paper-copy,
  .bank-paper-action,
  .bank-paper-details {
    grid-column: auto;
    grid-row: auto;
  }

  .bank-paper-action {
    align-self: flex-start;
    justify-content: flex-start;
    justify-self: start;
    inline-size: 100%;
    margin-block-start: 2px;
  }

  .bank-paper:has(> details[open]) .bank-paper-action {
    grid-row: auto;
  }

  .bank-paper:has(> details[open]) > details[open] {
    grid-column: auto;
  }

  .bank-paper-details {
    inline-size: 100%;
    margin-block-start: 2px;
  }
}

@media (max-width: 47.5rem) {
  .bank-shell-head {
    flex-direction: column;
    align-items: stretch;
    gap: 8px;
    margin-bottom: 10px;
  }

  .bank-heading {
    flex-wrap: nowrap;
    align-items: center;
  }

  .bank-heading h1 {
    font-size: 1.625rem;
  }

  .bank-modes {
    align-self: flex-start;
  }

  .bank-toolbar {
    grid-template-columns: minmax(0, 1fr);
    gap: 8px;
  }

  .bank-toolbar .bank-filter-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }

  .bank-toolbar-syllabus {
    justify-self: stretch;
  }
}

@media (max-width: 23rem) {
  .bank-heading {
    gap: 2px 8px;
  }

  .bank-heading h1 {
    font-size: 1.5rem;
  }

  .bank-back {
    font-size: .8125rem;
  }

  .bank-modes button {
    flex: 1;
    padding-inline: 8px;
  }

  .bank-search-row input {
    flex-basis: 100%;
  }

  .bank-search-row .primary,
  .bank-search-row .bank-secondary {
    flex: 0 1 auto;
  }

  .bank-pager {
    justify-content: space-between;
  }

  .bank-source-meta {
    display: block;
    margin-left: 0;
  }
}
</style>
