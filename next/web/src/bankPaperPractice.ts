import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { checkBankPaperSlot, getBankPaperSlots, type BankKind, type BankPaperSlot, type BankPaperSlots, type BankSlotChoice } from './bankApi'
import { ApiError } from './api'
import { readBankWork, writeBankWork, type BankWork } from './bankWork'

const awaiting = '账户状态待确认，作答暂存在本页。'
const unavailable = '浏览器存储不可用，作答暂存在本页。'
const willSave = '作答时会保存在本机。'
const didSave = '作答已保存在本机。'

function isChoice(value: unknown): value is BankSlotChoice {
  return value === 'A' || value === 'B' || value === 'C' || value === 'D'
}

function hasRef(refs: Array<{ material_id?: unknown }> | undefined): boolean {
  return Array.isArray(refs) && refs.some(ref => !!ref && typeof ref.material_id === 'string' && ref.material_id.trim() !== '')
}

function hasText(value: unknown): boolean {
  return typeof value === 'string' && value.trim() !== ''
}

function hasWrittenRequirements(value: unknown): boolean {
  if (Array.isArray(value)) return value.some(item => hasText(item))
  return hasText(value)
}

export function canAnswerSlot(slot: BankPaperSlot, subject?: BankKind): boolean {
  if (!slot) return false
  const question = slot.question
  const hasStem = !!question && typeof question.license === 'string' && question.license.trim() !== ''
    && typeof question.stem === 'string' && question.stem.trim() !== ''
  const partRef = Array.isArray(slot.parts) && slot.parts.some(part => hasRef(part.question_refs))
  const writtenRelevant = subject !== 'choice'
  const written = slot.written && slot.written.source === 'local_ocr' ? slot.written : null
  const writtenContent = writtenRelevant && !!written && (
    hasText(written.title)
    || hasText(written.stem)
    || hasWrittenRequirements(written.requirements)
    || (Array.isArray(written.figures) && written.figures.some(figure => !!figure && hasText(figure.material_id)))
  )
  const partText = writtenRelevant && Array.isArray(slot.parts) && slot.parts.some(part => !!part && hasText(part.text))
  return hasRef(slot.question_refs) || partRef || hasStem || writtenContent || partText
}

export function usesSlotChoices(data: BankPaperSlots, slot: BankPaperSlot): boolean {
  return data.subject === 'choice' && !(Array.isArray(slot.flags) && slot.flags.includes('options_incomplete'))
}

function draftKeys(source: BankPaperSlots | null, slot: BankPaperSlot): string[] {
  const parts = Array.isArray(slot.parts) ? slot.parts : []
  if (source?.subject === 'case' && parts.length > 0) {
    return Array.from(new Set(parts.map(part => String(part.number))))
  }
  return ['main']
}

function isScoreable(slot: BankPaperSlot): boolean {
  if (slot.status !== 'verified' || slot.is_scoreable !== true) return false
  const flags = Array.isArray(slot.flags) ? slot.flags : []
  return !flags.some(flag => {
    const text = typeof flag === 'string' ? flag.toLowerCase() : ''
    return text.includes('options_incomplete') || text.includes('conflict') || text.includes('missing') || text.includes('unverified')
  })
}

export function useBankPaperPractice(props: Readonly<{ paperId: string; scope?: string }>) {
  const loading = ref(false), error = ref(false), data = ref<BankPaperSlots | null>(null)
  const activeNumber = ref<number | null>(null), selection = ref(''), drafts = ref<Record<string, string>>({})
  const responses = ref<Record<string, BankWork>>({}), storageOk = ref(true), saved = ref(false)
  const checkBusy = ref(false), checkMessage = ref(''), checkBlocked = ref(false), showReference = ref(false)
  const memory = new Map<string, BankWork>(), blocked = new Set<number>()
  let loadController: AbortController | null = null, checkController: AbortController | null = null

  function scope(): string {
    return typeof props.scope === 'string' ? props.scope.trim() : ''
  }
  function slotId(number: number): string {
    return 'project-manager:paper-slot:' + JSON.stringify([props.paperId, number])
  }
  function navId(): string {
    return 'project-manager:paper-nav:' + props.paperId
  }

  const slots = computed(() => [...(data.value?.slots ?? [])].sort((a, b) => a.number - b.number))
  const active = computed(() => slots.value.find(slot => slot.number === activeNumber.value))

  const completed = computed(() => {
    const done = new Set<number>()
    const source = data.value
    if (!source) return done
    for (const slot of source.slots) {
      const work = responses.value[String(slot.number)]
      if (!work) continue
      const hasText = draftKeys(source, slot).some(key => typeof work.drafts[key] === 'string' && work.drafts[key].trim() !== '')
      if (hasText || isChoice(work.selected)) done.add(slot.number)
    }
    return done
  })

  const answered = computed(() => {
    const slot = active.value
    if (!slot) return false
    if (data.value && usesSlotChoices(data.value, slot)) return isChoice(selection.value)
    return Object.values(drafts.value).some(value => typeof value === 'string' && value.trim() !== '')
  })

  const canCheck = computed(() => {
    const slot = active.value, source = data.value
    if (!slot || !source) return false
    if (!usesSlotChoices(source, slot) || !canAnswerSlot(slot, source.subject)) return false
    return isScoreable(slot)
  })

  const saveMessage = computed(() => {
    if (!scope()) return awaiting
    if (!storageOk.value) return unavailable
    return saved.value ? didSave : willSave
  })

  function sanitize(slot: BankPaperSlot, work: BankWork | null | undefined): BankWork {
    const clean: Record<string, string> = {}
    const source = data.value
    const stored = work?.drafts
    if (stored && typeof stored === 'object') {
      for (const key of draftKeys(source, slot)) {
        const value = stored[key]
        if (typeof value === 'string' && value.trim() !== '') clean[key] = value
      }
    }
    const choice = !!source && usesSlotChoices(source, slot)
    return { selected: choice && work && isChoice(work.selected) ? work.selected : '', drafts: clean }
  }

  function readWork(account: string, slot: BankPaperSlot): BankWork {
    const id = slotId(slot.number)
    let raw: BankWork | undefined
    if (account) {
      const stored = readBankWork(account, id)
      storageOk.value = stored.available
      raw = stored.available ? stored.work : memory.get(id)
    } else {
      raw = memory.get(id)
    }
    const work = sanitize(slot, raw)
    if (work.selected || Object.keys(work.drafts).length) memory.set(id, work)
    return work
  }

  function resetVisible() {
    activeNumber.value = null, selection.value = '', drafts.value = {}, responses.value = {}
    checkMessage.value = '', showReference.value = false, checkBusy.value = false, checkBlocked.value = false
    blocked.clear(), saved.value = false
  }

  function abortCheck() {
    if (checkController) checkController.abort()
    checkController = null
    checkBusy.value = false
  }

  function persist(number: number, work: BankWork) {
    responses.value = { ...responses.value, [String(number)]: work }
    memory.set(slotId(number), work)
    const account = scope()
    if (!account) return
    const ok = writeBankWork(account, slotId(number), work)
    storageOk.value = ok
    if (ok && (work.selected || Object.keys(work.drafts).length)) saved.value = true
  }

  function currentWork(): BankWork {
    const slot = active.value
    if (!slot) return { selected: '', drafts: {} }
    return sanitize(slot, { selected: isChoice(selection.value) ? selection.value : '', drafts: { ...drafts.value } })
  }

  function persistNav(number: number) {
    const account = scope()
    if (!account) return
    if (!writeBankWork(account, navId(), { selected: String(number), drafts: {} })) storageOk.value = false
  }

  function open(number: number) {
    const target = slots.value.find(slot => slot.number === number)
    if (!target) return
    if (active.value) persist(active.value.number, currentWork())
    abortCheck()
    activeNumber.value = number
    const work = responses.value[String(number)] ?? readWork(scope(), target)
    selection.value = isChoice(work.selected) ? work.selected : ''
    drafts.value = { ...work.drafts }
    checkMessage.value = '', showReference.value = false, checkBusy.value = false
    checkBlocked.value = blocked.has(number)
    persistNav(number)
  }

  function choose(letter: BankSlotChoice) {
    const slot = active.value, source = data.value
    if (!slot || !source || !isChoice(letter)) return
    if (!usesSlotChoices(source, slot) || !canAnswerSlot(slot, source.subject)) return
    if (selection.value === letter) return
    abortCheck()
    checkMessage.value = ''
    showReference.value = false
    selection.value = letter
    persist(slot.number, currentWork())
  }

  function setDraft(key: string, value: string) {
    const slot = active.value
    if (!slot || !canAnswerSlot(slot, data.value?.subject) || !draftKeys(data.value, slot).includes(key)) return
    drafts.value = { ...drafts.value, [key]: typeof value === 'string' ? value : '' }
    persist(slot.number, currentWork())
  }

  async function check(): Promise<void> {
    const slot = active.value, source = data.value
    if (!slot || !source || !canCheck.value || !isChoice(selection.value) || checkBusy.value || checkBlocked.value) return
    const number = slot.number, letter = selection.value
    if (checkController) checkController.abort()
    const controller = new AbortController()
    checkController = controller
    checkBusy.value = true
    checkMessage.value = ''
    try {
      const result = await checkBankPaperSlot(props.paperId, number, letter, controller.signal)
      if (controller.signal.aborted || checkController !== controller) return
      if (activeNumber.value !== number || selection.value !== letter) return
      if (!usesSlotChoices(source, slot) || !isScoreable(slot)) return
      checkMessage.value = result.correct ? '所选选项与已核答案一致。' : '所选选项与已核答案不同，已核答案为 ' + result.correct_option_id + '。'
    } catch (caught) {
      if (controller.signal.aborted || checkController !== controller) return
      if (caught instanceof ApiError && caught.status === 409) {
        blocked.add(number)
        if (activeNumber.value === number) checkBlocked.value = true
        checkMessage.value = '资料状态已变化，请重新进入试卷，或打开参考页自行核对。'
      } else {
        checkMessage.value = '核验失败，请稍后重试。'
      }
    } finally {
      if (checkController === controller) {
        checkController = null
        checkBusy.value = false
      }
    }
  }

  function hydrate(source: BankPaperSlots) {
    resetVisible()
    memory.clear()
    const account = scope(), restored: Record<string, BankWork> = {}
    let any = false
    for (const slot of source.slots) {
      const work = readWork(account, slot)
      restored[String(slot.number)] = work
      if (work.selected || Object.keys(work.drafts).length) any = true
    }
    responses.value = restored
    if (account && storageOk.value && any) saved.value = true
    let stable: number | null = null
    if (account) {
      const nav = readBankWork(account, navId())
      if (nav.available) storageOk.value = true
      const text = typeof nav.work.selected === 'string' ? nav.work.selected.trim() : ''
      if (/^\d+$/.test(text)) stable = Number(text)
    }
    const first = slots.value[0]?.number
    const target = stable !== null && slots.value.some(slot => slot.number === stable) ? stable : first
    if (target !== undefined) open(target)
  }

  async function reload(): Promise<void> {
    if (loadController) loadController.abort()
    abortCheck()
    const controller = new AbortController()
    loadController = controller
    loading.value = true, error.value = false, data.value = null
    resetVisible()
    memory.clear()
    try {
      const source = await getBankPaperSlots(props.paperId, controller.signal)
      if (controller.signal.aborted || loadController !== controller) return
      data.value = source
      hydrate(source)
    } catch {
      if (controller.signal.aborted || loadController !== controller) return
      error.value = true
    } finally {
      if (loadController === controller) {
        loadController = null
        if (!controller.signal.aborted) loading.value = false
      }
    }
  }

  watch(() => props.paperId, () => { void reload() })
  watch(() => props.scope, () => {
    abortCheck()
    memory.clear()
    resetVisible()
    if (data.value) hydrate(data.value)
    else void reload()
  }, { flush: 'sync' })

  onBeforeUnmount(() => {
    if (loadController) loadController.abort()
    if (checkController) checkController.abort()
    loadController = null, checkController = null
  })

  void reload()

  return {
    loading, error, data, slots, active, completed, selection, drafts, saveMessage,
    checkBusy, checkMessage, checkBlocked, showReference, canCheck, answered,
    reload, open, choose, setDraft, check,
  }
}
