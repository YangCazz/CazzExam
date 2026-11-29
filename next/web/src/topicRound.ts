import type { PracticeQuestion, PracticeResult } from './study'

export interface TopicRoundSnapshot {
  questionSet: string
  index: number
  selected: string
  attemptId: string
  results: Record<string, PracticeResult>
}

const storagePrefix = 'cazzexam.topic-practice.v1:'
const attemptIdPattern = /^[A-Za-z0-9_-]{1,64}$/

export function topicRoundSignature(questions: PracticeQuestion[]) {
  return JSON.stringify(questions)
}

/** Topic rounds are scoped by learner and topic only, never by perspective or search. */
export function topicRoundKey(scope: string, topic: string) {
  return storagePrefix + JSON.stringify([scope, topic])
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function readValue(scope: string, topic: string) {
  if (!scope || !topic) return null
  const key = topicRoundKey(scope, topic)
  try {
    const fallback = window.sessionStorage.getItem(key)
    if (fallback !== null) return fallback
  } catch {
    // Session storage can be unavailable; fall through to the shared copy.
  }
  try {
    return window.localStorage.getItem(key)
  } catch {
    return null
  }
}

/**
 * Returns the stored topic round candidate without checking it against a question
 * bank. Callers that need a usable round must parse it with
 * parseTopicRoundSnapshot / readTopicRound.
 */
export function readTopicRoundCandidate(scope: string | undefined, topic: string | undefined): unknown {
  if (!scope || !topic) return null
  const value = readValue(scope, topic)
  if (value === null) return null
  try {
    const parsed: unknown = JSON.parse(value)
    return isRecord(parsed) && typeof parsed.questionSet === 'string' ? parsed : null
  } catch {
    return null
  }
}

export function saveTopicRound(scope: string, topic: string, snapshot: TopicRoundSnapshot) {
  if (!scope || !topic) return
  let value: string
  try {
    value = JSON.stringify(snapshot)
  } catch {
    return
  }
  const key = topicRoundKey(scope, topic)
  try {
    window.localStorage.setItem(key, value)
    try {
      window.sessionStorage.removeItem(key)
    } catch {
      // Best-effort cleanup of the session fallback: the removal is guarded, so a
      // leftover tab copy never shadows the snapshot that just persisted.
    }
    return
  } catch {
    // Quota or a disabled localStorage must not lose the round for this tab.
  }
  try {
    window.sessionStorage.setItem(key, value)
  } catch {
    // The round still works without browser storage.
  }
}

function optionIds(question: PracticeQuestion) {
  return new Set(question.options.map(option => option.id))
}

function validResult(value: unknown, question: PracticeQuestion): value is PracticeResult {
  return isRecord(value) &&
    typeof value.correct === 'boolean' &&
    typeof value.correct_option_id === 'string' &&
    optionIds(question).has(value.correct_option_id) &&
    typeof value.explanation === 'string'
}

/**
 * Validates a stored topic round against the current question bank. A round that
 * no longer matches the bank (or that is internally inconsistent) is discarded so
 * a stale or malformed snapshot never resumes.
 */
export function parseTopicRoundSnapshot(value: unknown, questions: PracticeQuestion[]): TopicRoundSnapshot | null {
  if (!questions.length || !isRecord(value)) return null
  const questionSet = value.questionSet
  const index = value.index
  const selected = value.selected
  const attemptId = value.attemptId
  const results = value.results
  if (typeof questionSet !== 'string' || questionSet !== topicRoundSignature(questions)) return null
  if (typeof index !== 'number' || !Number.isInteger(index) || index < 0 || index > questions.length) return null
  if (typeof selected !== 'string' || typeof attemptId !== 'string') return null
  if (attemptId !== '' && !attemptIdPattern.test(attemptId)) return null
  if (!isRecord(results)) return null

  const bank = new Map(questions.map(question => [question.id, question]))
  const restored: Record<string, PracticeResult> = {}
  for (const [id, result] of Object.entries(results)) {
    const question = bank.get(id)
    if (!question || !validResult(result, question)) return null
    restored[id] = {
      correct: result.correct,
      correct_option_id: result.correct_option_id,
      explanation: result.explanation,
    }
  }

  if (index === questions.length) {
    // A finished round is only reachable after every question was graded.
    if (selected || attemptId || questions.some(question => !restored[question.id])) return null
  } else {
    const current = questions[index]
    if (selected && !optionIds(current).has(selected)) return null
    // Only the questions before the cursor may be graded, and all of them must be.
    if (questions.slice(0, index).some(question => !restored[question.id])) return null
    if (questions.slice(index + 1).some(question => restored[question.id])) return null
    const feedback = restored[current.id]
    if (feedback) {
      if (!selected || !attemptId) return null
      if (feedback.correct !== (selected === feedback.correct_option_id)) return null
    } else if (attemptId && !selected) {
      // A retry identity is only meaningful for a submitted selection.
      return null
    }
  }

  return {
    questionSet,
    index,
    selected,
    attemptId,
    results: restored,
  }
}

export function readTopicRound(scope: string | undefined, topic: string | undefined, questions: PracticeQuestion[]) {
  return parseTopicRoundSnapshot(readTopicRoundCandidate(scope, topic), questions)
}

/** A round is worth resuming only while it is unfinished and carries learner progress. */
export function isResumableTopicRound(snapshot: TopicRoundSnapshot | null, questions: PracticeQuestion[]) {
  if (!snapshot || !questions.length || snapshot.index >= questions.length) return false
  return snapshot.index > 0 ||
    Boolean(snapshot.selected) ||
    Boolean(snapshot.attemptId) ||
    Object.keys(snapshot.results).length > 0
}
