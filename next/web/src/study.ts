import { ApiError, get } from './api'

export const studyScopeChanged = 'cazzexam-study-scope-changed'

function scopeHeaders(scope: string) {
  return { 'X-CazzExam-Study-Scope': scope }
}

async function getScoped<T>(path: string, scope: string, signal?: AbortSignal) {
  try {
    return await get<T>(path, signal, scopeHeaders(scope))
  } catch (error) {
    if (error instanceof ApiError && error.status === 409) window.dispatchEvent(new Event(studyScopeChanged))
    throw error
  }
}

export interface StudyEntry {
  slug: string
  saved: boolean
  note: string
  last_read_at: string | null
  title: string
  summary: string
}

export interface StudySummary {
  entries: StudyEntry[]
  practice: { answered: number; correct: number }
  review: PracticeReviewItem[]
}

export interface PracticeReviewItem {
  id: string
  slug: string
  concept_title: string
  prompt: string
  last_answered_at: string
}

export interface StudyPatch {
  saved?: boolean
  note?: string
  mark_read?: boolean
}

export interface StudyExport extends StudySummary {
  exported_at: string
  attempts: {
    question_id: string
    option_id: string
    correct: boolean
    answered_at: string
  }[]
}

export interface PracticeQuestion {
  id: string
  slug: string
  concept_title: string
  prompt: string
  options: { id: string; text: string }[]
}

export interface PracticeResult {
  correct: boolean
  correct_option_id: string
  explanation: string
}

export function getStudy(scope: string, signal?: AbortSignal) {
  return getScoped<StudySummary>('study', scope, signal)
}

export function getStudyExport(scope: string) {
  return getScoped<StudyExport>('study/export', scope)
}

export function getPractice(slug?: string, question?: string, qualification?: string, signal?: AbortSignal, topic?: string) {
  const query = new URLSearchParams()
  if (question) query.set('question', question)
  else if (slug) query.set('slug', slug)
  else if (topic) query.set('topic', topic)
  else if (qualification) query.set('qualification', qualification)
  return get<{ questions: PracticeQuestion[] }>('practice' + (query.size ? '?' + query : ''), signal)
}

async function write<T>(method: 'PATCH' | 'POST', path: string, body: object, scope: string): Promise<T> {
  const response = await fetch('/api/v1/' + path, {
    method,
    headers: { 'Content-Type': 'application/json', ...scopeHeaders(scope) },
    body: JSON.stringify(body),
  })
  if (response.status === 409) window.dispatchEvent(new Event(studyScopeChanged))
  if (!response.ok) throw new Error('保存失败，请稍后重试。')
  return response.json()
}

export function patchStudy(slug: string, patch: StudyPatch, scope: string) {
  return write<StudyEntry>('PATCH', 'study/' + encodeURIComponent(slug), patch, scope)
}

export function answerPractice(id: string, optionId: string, attemptId: string, scope: string) {
  return write<PracticeResult>('POST', 'practice/' + encodeURIComponent(id) + '/answer', {
    option_id: optionId,
    attempt_id: attemptId,
  }, scope)
}
