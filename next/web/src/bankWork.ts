const workPrefix = 'cazzexam.bank.work.v1:'
const reservedDraftKeys = new Set(['__proto__', 'constructor', 'prototype'])

export interface BankWork {
  selected: string
  drafts: Record<string, string>
}

function emptyWork(): BankWork {
  return { selected: '', drafts: {} }
}

function workKey(scope: string, id: string) {
  return workPrefix + JSON.stringify([scope, id])
}

function storage(): Storage | null {
  try {
    return window.localStorage
  } catch {
    return null
  }
}

function parseDrafts(value: unknown): Record<string, string> | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null
  const drafts: Record<string, string> = {}
  for (const [key, entry] of Object.entries(value)) {
    if (typeof entry !== 'string') return null
    if (!reservedDraftKeys.has(key)) drafts[key] = entry
  }
  return drafts
}

export function readBankWork(scope: string, id: string): { available: boolean; work: BankWork } {
  const store = storage()
  if (!store) return { available: false, work: emptyWork() }
  let raw: string | null
  try {
    raw = store.getItem(workKey(scope, id))
  } catch {
    return { available: false, work: emptyWork() }
  }
  if (!raw) return { available: true, work: emptyWork() }
  try {
    const value: unknown = JSON.parse(raw)
    if (!value || typeof value !== 'object' || Array.isArray(value)) return { available: true, work: emptyWork() }
    const record = value as { selected?: unknown; drafts?: unknown }
    if (typeof record.selected !== 'string') return { available: true, work: emptyWork() }
    const drafts = parseDrafts(record.drafts)
    if (!drafts) return { available: true, work: emptyWork() }
    return { available: true, work: { selected: record.selected, drafts } }
  } catch {
    return { available: true, work: emptyWork() }
  }
}

export function writeBankWork(scope: string, id: string, work: BankWork): boolean {
  const store = storage()
  if (!store) return false
  const selected = typeof work?.selected === 'string' ? work.selected : ''
  const drafts: Record<string, string> = {}
  const source = work?.drafts
  if (source && typeof source === 'object' && !Array.isArray(source)) {
    for (const [key, entry] of Object.entries(source)) {
      if (typeof entry === 'string' && !reservedDraftKeys.has(key)) drafts[key] = entry
    }
  }
  try {
    const key = workKey(scope, id)
    if (!selected && !Object.keys(drafts).length) store.removeItem(key)
    else store.setItem(key, JSON.stringify({ selected, drafts }))
    return true
  } catch {
    return false
  }
}
