import { ApiError, get } from './api'

export type BankKind = 'choice' | 'case' | 'essay'

export type BankQualification = 'architect' | 'project-manager'

export interface BankSyllabus {
  title: string
  version: string
  reference_url: string | null
  publisher_url: string | null
  note: string
  knowledge_count: number
}

export interface BankSyllabusNode {
  code: string
  parent_code: string | null
  name: string
  description: string
}

export interface BankSyllabusDetail extends BankSyllabus {
  knowledge: BankSyllabusNode[]
}

export interface BankSubject {
  id: BankKind
  label: string
}

export interface BankSource {
  url?: string | null
  label?: string | null
  repo?: string | null
  file?: string | null
  access?: string | null
  independence?: string | null
  note?: string | null
}

export interface BankPaper {
  id: string
  subject: string
  expected: number | null
  finding: string
  sources: BankSource[]
  materials?: Array<{ id: string; label: string }>
  record_count: number
  flagged_count: number
  attribution_status?: 'disputed'
}

export interface BankSession {
  id: string
  date: string | null
  status: 'held' | 'not_held'
  batch: string | null
  schedule_url: string
  format_note: string
  papers: BankPaper[]
}

export interface BankOverview {
  syllabus: BankSyllabus
  subjects: BankSubject[]
  sessions: BankSession[]
  original_counts: Record<BankKind, number>
  local_review: boolean
  local_materials?: boolean
  slot_papers?: string[]
}

export type BankSlotChoice = 'A' | 'B' | 'C' | 'D'

export interface BankPaperRef {
  material_id: string
  page: number | null
  end_page?: number | null
}

export interface BankPaperPart {
  number: number | string
  question_refs: BankPaperRef[]
  text?: string
}

export type BankPaperFigure = {
  material_id: string
  page: number
  top: number
  bottom: number
  left?: number
  right?: number
  alt: string
}

export interface BankPaperWritten {
  source: 'local_ocr'
  attribution: string
  title?: string
  stem?: string
  requirements?: string | string[]
  figures?: BankPaperFigure[]
}

export interface BankPaperSlot {
  number: number
  status: 'located' | 'missing' | 'conflict' | 'unreviewed' | 'verified'
  flags: string[]
  question_refs: BankPaperRef[]
  answer_refs: BankPaperRef[]
  parts: BankPaperPart[]
  is_scoreable: boolean
  note?: string
  written?: BankPaperWritten | null
  question?: {
    stem: string
    options: { id: string; text: string }[]
    license: string
    attribution: string
    figures?: BankPaperFigure[]
  } | null
}

export interface BankPaperSlots {
  paper_id: string
  subject: BankKind
  expected: number | null
  slots: BankPaperSlot[]
}

export interface BankPaperSlotCheck {
  correct: boolean
  correct_option_id: BankSlotChoice
}

export interface BankQuestionSummary {
  id: string
  kind: string
  excerpt: string
  verification: string
  flags: string[]
}

export interface BankQuestionList {
  items: BankQuestionSummary[]
  total: number
}

export interface BankOption {
  id: string
  text: string
}

export interface BankQuestionItem {
  seq: number | string
  stem: string
  score?: number | null
}

export type BankSourceValue = string | BankSource | BankSource[] | null

export interface BankQuestionDetail {
  id: string
  kind: string
  stem: string
  options: BankOption[]
  items: BankQuestionItem[]
  verification: string
  flags: string[]
  source: BankSourceValue
  answer_available: boolean
}

export interface BankAnswerItem {
  seq: number | string
  answer: unknown
}

export interface BankAnswer {
  answer: unknown
  analysis: unknown
  items: BankAnswerItem[]
  is_scoreable: boolean
}

export interface BankQuestionQuery {
  paper?: string
  kind?: BankKind
  offset?: number
  limit?: number
  q?: string
}

function qualificationParams(qualification?: BankQualification): URLSearchParams {
  const params = new URLSearchParams()
  if (qualification === 'project-manager') params.set('qualification', 'project-manager')
  return params
}

function withQuery(path: string, params: URLSearchParams): string {
  const query = params.toString()
  return query ? path + '?' + query : path
}

export function getBank(signal?: AbortSignal, qualification?: BankQualification) {
  return get<BankOverview>(withQuery('bank', qualificationParams(qualification)), signal)
}

export function getBankQuestions(query: BankQuestionQuery, signal?: AbortSignal, qualification?: BankQualification) {
  const params = new URLSearchParams()
  if (query.paper) params.set('paper', query.paper)
  else if (query.kind) params.set('kind', query.kind)
  if (query.offset !== undefined) params.set('offset', String(query.offset))
  if (query.limit !== undefined) params.set('limit', String(query.limit))
  if (query.q) params.set('q', query.q)
  for (const [key, value] of qualificationParams(qualification)) params.set(key, value)
  return get<BankQuestionList>(withQuery('bank/questions', params), signal)
}

export function getBankQuestion(id: string, signal?: AbortSignal, qualification?: BankQualification) {
  return get<BankQuestionDetail>(
    withQuery('bank/questions/' + encodeURIComponent(id), qualificationParams(qualification)),
    signal,
  )
}

export function getBankAnswer(id: string, signal?: AbortSignal, qualification?: BankQualification) {
  return get<BankAnswer>(
    withQuery('bank/questions/' + encodeURIComponent(id) + '/answer', qualificationParams(qualification)),
    signal,
  )
}

export async function getBankPaperSlots(paperId: string, signal?: AbortSignal): Promise<BankPaperSlots> {
  const wire = await get<
    Omit<BankPaperSlots, 'slots'> & {
      slots: (Omit<BankPaperSlot, 'parts'> & { parts?: BankPaperPart[] })[]
    }
  >(
    withQuery(
      'bank/papers/' + encodeURIComponent(paperId) + '/slots',
      qualificationParams('project-manager'),
    ),
    signal,
  )
  return {
    ...wire,
    slots: wire.slots.map(slot => ({ ...slot, parts: slot.parts ?? [] })),
  }
}

export async function checkBankPaperSlot(
  paperId: string,
  number: number,
  option: BankSlotChoice,
  signal?: AbortSignal,
): Promise<BankPaperSlotCheck> {
  const path = withQuery(
    'bank/papers/' + encodeURIComponent(paperId) + '/slots/' + encodeURIComponent(String(number)) + '/check',
    qualificationParams('project-manager'),
  )
  const response = await fetch('/api/v1/' + path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ option_id: option }),
    signal,
    cache: 'no-store',
  })
  if (!response.ok) throw new ApiError(response.status)
  const result = await response.json() as BankPaperSlotCheck
  signal?.throwIfAborted()
  return result
}

export function getBankSyllabus(signal?: AbortSignal, qualification?: BankQualification) {
  return get<BankSyllabusDetail>(
    withQuery('bank/syllabus', qualificationParams(qualification)),
    signal,
  )
}

export function bankMaterialHref(id: string, qualification?: BankQualification) {
  return withQuery(
    '/api/v1/bank/materials/' + encodeURIComponent(id),
    qualificationParams(qualification),
  )
}

export function httpUrl(value: unknown): string | null {
  if (typeof value !== 'string') return null
  const url = value.trim()
  return /^https?:\/\//i.test(url) ? url : null
}

export function asPlainText(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (typeof value === 'string') return value
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  try {
    const text = JSON.stringify(value, null, 2)
    return text === undefined ? String(value) : text
  } catch {
    return String(value)
  }
}

export function flagText(value: unknown): string {
  return typeof value === 'string' ? value : asPlainText(value)
}

export function flagLabel(value: unknown): string {
  const raw = flagText(value).trim()
  switch (raw.toLowerCase()) {
    case 'source_number_unverified': return '题号待核'
    case 'answer_unverified': return '答案待核'
    case 'options_incomplete': return '选项缺失'
    case 'answer_missing_or_invalid': return '答案缺失或无效'
    case 'figure_required_unverified': return '图表待核'
    case 'duplicate_content': return '疑似重复'
    case 'answer_conflict': return '答案冲突'
    case 'session_attribution_conflict': return '场次归属冲突'
    default: return raw
  }
}

export function verificationLabel(value: unknown): string {
  const raw = typeof value === 'string' ? value.trim() : ''
  switch (raw.toLowerCase()) {
    case 'original': return '原创'
    case 'candidate': return '候选题'
    case 'recall_candidate': return '回忆候选'
    case 'conflict': return '来源冲突'
    case 'verified': return '已核验'
    case 'missing': return '来源缺失'
    default: return raw || '未标注'
  }
}

function sourceLabel(value: unknown, labels: Record<string, string>): string {
  const raw = typeof value === 'string' ? value.trim() : ''
  if (!raw) return ''
  return labels[raw.toLowerCase()] ?? raw
}

export function sourceAccessLabel(value: unknown): string {
  return sourceLabel(value, {
    index: '目录入口',
    preview: '部分可读',
    public: '公开可读',
  })
}

export function sourceIndependenceLabel(value: unknown): string {
  return sourceLabel(value, {
    derived: '同源整理',
    independent: '独立来源',
    unknown: '独立性待核',
  })
}

export type VerificationTone = 'verified' | 'conflict' | 'candidate' | 'original' | 'neutral'

export function verificationTone(value: unknown): VerificationTone {
  const raw = typeof value === 'string' ? value.trim().toLowerCase() : ''
  switch (raw) {
    case 'verified': return 'verified'
    case 'conflict': return 'conflict'
    case 'candidate': return 'candidate'
    case 'recall_candidate': return 'candidate'
    case 'original': return 'original'
    default: return 'neutral'
  }
}

export function sourceEntries(value: BankSourceValue): BankSource[] {
  if (!value) return []
  const list: unknown[] = Array.isArray(value) ? value : [value]
  return list.flatMap(entry => {
    if (typeof entry === 'string') return [{ url: entry, label: entry }]
    if (entry && typeof entry === 'object') return [entry as BankSource]
    return []
  })
}
