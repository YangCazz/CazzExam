<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import BankAnswerCard from './BankAnswerCard.vue'
import BankPaperPreview from './BankPaperPreview.vue'
import UiIcon from './UiIcon.vue'
import type { BankPaperFigure, BankPaperPart, BankPaperRef, BankPaperSlot, BankSlotChoice } from './bankApi'
import { canAnswerSlot, useBankPaperPractice, usesSlotChoices } from './bankPaperPractice'
const props = defineProps<{
  paperId: string
  heading: string
  scope?: string
  materials?: Array<{ id: string; label: string }>
}>()
const emit = defineEmits<{ back: [] }>()
const {
  loading, error, data, slots, active, completed, selection, drafts, saveMessage,
  checkBusy, checkMessage, checkBlocked, showReference, canCheck, answered,
  reload, open, choose, setDraft, check,
} = useBankPaperPractice(props)
const statusLabels: Record<BankPaperSlot['status'], string> = {
  located: '已定位', missing: '缺位', conflict: '来源有冲突', unreviewed: '待核', verified: '已核对',
}
const flagLabels: Record<string, string> = {
  case_context_missing: '案例背景缺失', parts_incomplete: '小问不全', figure_missing: '图表缺失',
  reference_only_prompt: '题面见含答案版', answer_unverified: '参考答案待核', answer_conflict: '参考答案有冲突',
  answer_missing: '参考答案缺失或不全', version_conflict: '资料版本有冲突', options_incomplete: '选项缺失',
  no_text_permission: '题面见原件',
}
const statusText = (slot: BankPaperSlot) => statusLabels[slot.status] ?? '待核'
const flagText = (flag: string) => flagLabels[flag] ?? '资料标记'
const index = computed(() => slots.value.findIndex(slot => slot.number === active.value?.number))
const canAnswer = computed(() => Boolean(active.value && canAnswerSlot(active.value, data.value?.subject)))
const choiceReady = computed(() => Boolean(data.value && active.value && usesSlotChoices(data.value, active.value)))
const choiceOptions = computed(() => active.value?.question?.options ?? (['A', 'B', 'C', 'D'] as BankSlotChoice[]).map(id => ({ id, text: '' })))
const letterOnlyChoices = computed(() => choiceReady.value && choiceOptions.value.every(option => !(option.text ?? '').trim()))
const attributionText = computed(() => {
  const question = active.value?.question
  if (!question) return ''
  const attribution = (question.attribution ?? '').trim()
  if (!attribution) return ''
  const license = (question.license ?? '').trim()
  return license ? `${attribution} · ${license}` : attribution
})
const isChoice = computed(() => data.value?.subject === 'choice')
const isCase = computed(() => data.value?.subject === 'case')
const isEssay = computed(() => data.value?.subject === 'essay')
const incompleteChoice = computed(() => isChoice.value && canAnswer.value && !choiceReady.value)
const positionText = computed(() => index.value >= 0 ? `${index.value + 1} / ${slots.value.length}` : `– / ${slots.value.length}`)
const positionLabel = computed(() => index.value >= 0
  ? `第 ${index.value + 1} 个题位，共 ${slots.value.length} 个题位`
  : `未选择资料题号，共 ${slots.value.length} 个题位`)
const answerEntries = computed(() => slots.value.map(slot => ({
  number: slot.number,
  available: canAnswerSlot(slot, data.value?.subject),
  answered: completed.value.has(slot.number),
})))
const visibleWarnings = computed(() => {
  const slot = active.value
  if (!slot) return ''
  const flags = slot.flags ?? []
  const answerConflict = flags.includes('answer_conflict')
  const warnings: string[] = []
  if (flags.includes('figure_missing')) warnings.push('题面图表缺失')
  if (flags.includes('parts_incomplete')) warnings.push('小问不全')
  if (flags.includes('options_incomplete') && !choiceReady.value) warnings.push('选项缺失，暂不能按选项作答')
  if (flags.includes('version_conflict')) warnings.push('资料版本存在冲突')
  else if (slot.status === 'conflict' && !answerConflict) warnings.push('题源存在冲突')
  if (flags.includes('case_context_missing')) warnings.push('案例背景缺失')
  if (answerConflict) warnings.push('参考答案存在分歧')
  return warnings.length ? warnings.join('。') + '。' : ''
})
const isReferenceOnly = computed(() => (active.value?.flags ?? []).includes('reference_only_prompt'))
const previewKey = computed(() => `${props.paperId}:${props.scope ?? ''}`)
const paperHeading = ref<HTMLElement | null>(null)
const slotHeading = ref<HTMLElement | null>(null)
const answerInputs = ref<HTMLElement | null>(null)

onMounted(async () => {
  await nextTick()
  const heading = paperHeading.value
  if (!heading) return
  heading.focus({ preventScroll: true })
  const rect = heading.getBoundingClientRect()
  if (rect.top < 0 || rect.bottom > window.innerHeight) {
    heading.scrollIntoView({ block: 'start', behavior: 'instant' })
  }
})
async function focusSlotHeading() {
  await nextTick()
  const heading = slotHeading.value
  if (!heading) return
  heading.focus({ preventScroll: true })
  heading.scrollIntoView({ block: 'nearest', behavior: 'instant' })
}
async function openNumber(number: number) {
  open(number)
  await focusSlotHeading()
}
function jumpTo(number: number) { void openNumber(number) }
function step(delta: number) {
  const target = slots.value[index.value + delta]
  if (target) void openNumber(target.number)
}
async function focusAnswer() {
  await nextTick()
  const group = answerInputs.value
  if (!group) return
  const target = group.querySelector<HTMLInputElement>('input[type="radio"]:checked')
    ?? group.querySelector<HTMLInputElement | HTMLTextAreaElement>('input[type="radio"], textarea')
  if (!target) return
  target.focus({ preventScroll: true })
  target.scrollIntoView({ block: 'nearest', behavior: 'instant' })
}
function pick(id: string) { choose(id as BankSlotChoice) }
function draft(key: string) { return drafts.value[key] ?? '' }
function write(key: string, event: Event) { setDraft(key, (event.target as HTMLTextAreaElement).value) }
function refLink(ref: BankPaperRef) {
  const { top, bottom } = ref as BankPaperRef & { top?: number; bottom?: number }
  const material = (props.materials ?? []).find(item => item.id === ref.material_id)
  if (!material) return null
  const page = ref.page
  const end = ref.end_page
  const suffix = page === null ? '' : end != null && end > page ? ` · PDF 第 ${page}–${end} 页` : ` · PDF 第 ${page} 页`
  return {
    href: `/api/v1/bank/materials/${encodeURIComponent(ref.material_id)}?qualification=project-manager${page === null ? '' : `#page=${page}`}`,
    label: `${material.label}${suffix}`,
    materialId: ref.material_id,
    page: ref.page,
    endPage: ref.end_page,
    top,
    bottom,
  }
}
function linksFor(refs: BankPaperRef[]) {
  const seen = new Set<string>()
  const links: Array<NonNullable<ReturnType<typeof refLink>>> = []
  for (const ref of refs) {
    const link = refLink(ref)
    if (link && !seen.has(link.href)) { seen.add(link.href); links.push(link) }
  }
  return links
}
type PracticeFigure = { key: string; src: string; pdfHref: string; alt: string }
const figureMaterialPattern = /^pm-20\d{2}-h[12](?:-b[1-9]\d*)?-choice-prompt$/
const brokenFigures = reactive(new Set<string>())
watch(() => active.value?.number, () => { brokenFigures.clear() })

function nonEmptyText(value: unknown): boolean {
  return typeof value === 'string' && value.trim() !== ''
}
function partText(part: BankPaperPart): boolean {
  return nonEmptyText(part.text)
}
const written = computed(() => {
  const value = active.value?.written
  return value && value.source === 'local_ocr' ? value : null
})
const writtenTitle = computed(() => (written.value?.title ?? '').trim())
const writtenStem = computed(() => (written.value?.stem ?? '').trim())
const writtenAttribution = computed(() => (written.value?.attribution ?? '').trim())
const writtenRequirements = computed<string[]>(() => {
  const value = written.value?.requirements
  if (Array.isArray(value)) return value.filter(item => typeof item === 'string' && item.trim() !== '')
  return typeof value === 'string' && value.trim() !== '' ? [value] : []
})
const hasWritten = computed(() => {
  const slot = active.value
  const subject = data.value?.subject
  if (!slot || (subject !== 'case' && subject !== 'essay')) return false
  if (written.value) {
    if (nonEmptyText(written.value.title) || nonEmptyText(written.value.stem) || writtenRequirements.value.length) return true
    if (Array.isArray(written.value.figures)
      && written.value.figures.some(figure => !!figure && nonEmptyText(figure.material_id))) return true
  }
  return subject === 'case' && Array.isArray(slot.parts) && slot.parts.some(part => partText(part))
})
const writtenMaterialId = computed(() => {
  if (data.value?.subject === 'case') return props.paperId === '2023-h1-case' ? 'pm-2023-h1-case-prompt' : `pm-${props.paperId}-reference`
  if (data.value?.subject === 'essay') return `pm-${props.paperId}-prompt`
  return ''
})
function writtenFigureReady(figure: BankPaperFigure): boolean {
  if (!figure || figure.material_id !== writtenMaterialId.value) return false
  if (!Number.isSafeInteger(figure.page) || figure.page <= 0) return false
  if (!Number.isInteger(figure.top) || !Number.isInteger(figure.bottom)) return false
  if (figure.top < 0 || figure.bottom > 1000 || figure.top >= figure.bottom) return false
  if (figure.bottom - figure.top >= 1000) return false
  const { left, right } = figure
  if (left === undefined && right === undefined) return true
  if (typeof left !== 'number' || typeof right !== 'number') return false
  return Number.isInteger(left) && Number.isInteger(right) && left >= 0 && left < right && right <= 1000
}
const questionFigures = computed<PracticeFigure[]>(() => {
  const figures = hasWritten.value ? written.value?.figures : active.value?.question?.figures
  if (!Array.isArray(figures)) return []
  const seen = new Set<string>()
  const result: PracticeFigure[] = []
  for (const figure of figures) {
    if (!figure || typeof figure.material_id !== 'string') continue
    const { page, top, bottom } = figure
    if (!Number.isSafeInteger(page) || page <= 0) continue
    if (!Number.isInteger(top) || !Number.isInteger(bottom)) continue
    if (top < 0 || bottom > 1000 || top >= bottom) continue
    let horizontal: { left: number; right: number } | null = null
    if (hasWritten.value) {
      if (!writtenFigureReady(figure)) continue
      horizontal = typeof figure.left === 'number' && typeof figure.right === 'number'
        ? { left: figure.left, right: figure.right }
        : null
    } else {
      if (!figureMaterialPattern.test(figure.material_id)) continue
      horizontal = typeof figure.left === 'number'
        && typeof figure.right === 'number'
        && Number.isInteger(figure.left)
        && Number.isInteger(figure.right)
        && figure.left >= 0
        && figure.left < figure.right
        && figure.right <= 1000
        ? { left: figure.left, right: figure.right }
        : null
    }
    const pdfLink = refLink(figure)
    if (!pdfLink) continue
    const key = `${figure.material_id}:${page}:${top}:${bottom}${horizontal ? `:${horizontal.left}:${horizontal.right}` : ''}`
    if (seen.has(key)) continue
    seen.add(key)
    result.push({
      key,
      src: `/api/v1/bank/materials/${encodeURIComponent(figure.material_id)}/pages/${page}?qualification=project-manager&top=${top}&bottom=${bottom}${horizontal ? `&left=${horizontal.left}&right=${horizontal.right}` : ''}`,
      pdfHref: pdfLink.href,
      alt: typeof figure.alt === 'string' && figure.alt.trim() ? figure.alt.trim() : '题面图表',
    })
  }
  return result
})
const originLinks = computed(() => {
  const slot = active.value
  if (!slot) return []
  return linksFor([...(slot.question_refs ?? []), ...(slot.parts ?? []).flatMap(part => part.question_refs ?? [])])
})
const answerLinks = computed(() => active.value ? linksFor(active.value.answer_refs ?? []) : [])
const manualNote = computed(() => {
  if (!answered.value) return ''
  if (canCheck.value && !checkBlocked.value) return ''
  if (answerLinks.value.length) return '按参考页自行核对。'
  return '现有资料没有参考页。'
})
function partLinks(part: BankPaperPart) { return linksFor(part.question_refs ?? []) }
</script>
<template>
  <section class="practice" aria-labelledby="practice-title">
    <header class="head">
      <button type="button" class="back" @click="emit('back')"><UiIcon name="back" :size="15" />返回历年试卷</button>
      <h2 id="practice-title" ref="paperHeading" tabindex="-1">{{ heading }}</h2>
    </header>
    <div v-if="loading" class="state" role="status">正在读取资料题号…</div>
    <div v-else-if="error" class="state" role="alert">
      <p>暂时无法读取资料题号。</p>
      <button type="button" @click="reload">重试</button>
    </div>
    <template v-else-if="data">
      <div v-if="!slots.length" class="state">暂无资料题号。</div>
      <div v-else class="workbench">
        <nav class="rail" aria-label="资料题号导航">
          <button type="button" class="nav-step" :disabled="index <= 0" @click="step(-1)">上一题</button>
          <span class="position" :aria-label="positionLabel">{{ positionText }}</span>
          <button type="button" class="nav-step" :disabled="index < 0 || index >= slots.length - 1" @click="step(1)">下一题</button>
        </nav>
        <article v-if="active" class="slot">
          <h3 ref="slotHeading" tabindex="-1" class="slot-title">第 {{ active.number }} 题</h3>

          <template v-if="hasWritten">
            <h4 v-if="writtenTitle" class="written-title">{{ writtenTitle }}</h4>
            <h4 v-if="isCase && writtenStem && (active.flags ?? []).includes('case_context_missing')" class="written-section-title">资料摘录</h4>
            <p v-if="writtenStem" class="written-stem">{{ writtenStem }}</p>
            <section v-if="writtenRequirements.length" class="written-requirements" :aria-label="isEssay ? '写作要求' : '作答要求'">
              <h5 class="written-section-title">{{ isEssay ? '写作要求' : '作答要求' }}</h5>
              <p v-for="(requirement, requirementIndex) in writtenRequirements" :key="requirementIndex" class="written-requirement">{{ requirement }}</p>
            </section>
          </template>
          <p v-else-if="active.question" class="stem">{{ active.question.stem }}</p>
          <figure v-for="figure in questionFigures" :key="figure.key" class="stem-figure">
            <a v-if="brokenFigures.has(figure.key)" class="figure-link" :href="figure.pdfHref" target="_blank" rel="noopener noreferrer">查看 PDF 原图</a>
            <template v-else>
              <a class="figure-open" :href="figure.src" target="_blank" rel="noopener noreferrer">
                <img :src="figure.src" :alt="figure.alt" loading="lazy" @error="brokenFigures.add(figure.key)">
              </a>
              <figcaption><a class="figure-link" :href="figure.src" target="_blank" rel="noopener noreferrer">查看大图</a></figcaption>
            </template>
          </figure>
          <p v-if="!hasWritten && attributionText" class="attribution">{{ attributionText }}</p>
          <p v-if="visibleWarnings" class="warnings">{{ visibleWarnings }}</p>

          <template v-if="canAnswer">
            <BankPaperPreview
              v-if="!hasWritten && !active.question && originLinks.length"
              :key="previewKey"
              :links="originLinks"
              :position="active.number"
              :allow-follow="!isReferenceOnly"
              @answer="focusAnswer"
            />
            <p v-else-if="!hasWritten && !active.question" class="state small">现有资料未定位到题面页，暂无可核对依据。</p>

            <div ref="answerInputs" class="answer-inputs">
              <template v-if="choiceReady">
                <p v-if="!active.question" class="group-label">选择答案</p>
                <div :key="active.number" :class="['choices', letterOnlyChoices ? 'letters' : 'options']" role="radiogroup" aria-label="选择答案">
                  <label v-for="option in choiceOptions" :key="option.id" class="choice">
                    <input type="radio" :name="'slot-' + active.number" :value="option.id" :checked="selection === option.id" @change="pick(option.id)">
                    <span class="choice-copy"><b>{{ option.id }}</b><template v-if="option.text">. {{ option.text }}</template></span>
                  </label>
                </div>
              </template>
              <template v-else-if="incompleteChoice">
                <label class="draft">作答草稿
                  <textarea :value="draft('main')" rows="5" @input="write('main', $event)"></textarea>
                </label>
              </template>
              <template v-else-if="isEssay">
                <p v-if="!hasWritten" class="notice">请参考上方版式原页展开论文作答。</p>
                <label class="draft">论文草稿
                  <textarea :value="draft('main')" rows="10" @input="write('main', $event)"></textarea>
                </label>
              </template>
              <template v-else>
                <div v-if="active.parts.length" class="parts">
                  <section v-for="part in active.parts" :key="part.number" class="part">
                    <h4>小问 {{ part.number }}</h4>
                    <p v-if="hasWritten && partText(part)" class="part-text">{{ part.text }}</p>
                    <p v-else-if="hasWritten" class="part-missing">该小问未保留题面文字，可参考原页作答。</p>
                    <ul v-if="!hasWritten && partLinks(part).length" class="links">
                      <li v-for="link in partLinks(part)" :key="link.href">
                        <a :href="link.href" target="_blank" rel="noopener noreferrer">{{ link.label }}</a>
                      </li>
                    </ul>
                    <p v-else-if="!hasWritten && active.parts.length > 1" class="muted">该小问未定位到单独页</p>
                    <label class="draft">作答草稿
                      <textarea :aria-label="`小问 ${part.number} 作答草稿`" :value="draft(String(part.number))" rows="5" @input="write(String(part.number), $event)"></textarea>
                    </label>
                  </section>
                </div>
                <template v-else>
                  <p v-if="hasWritten" class="written-hint">现有资料未保留完整小问题面，可在下方记录整题作答。</p>
                  <label class="draft">作答草稿
                    <textarea :value="draft('main')" rows="7" @input="write('main', $event)"></textarea>
                  </label>
                </template>
              </template>
            </div>

            <div class="actions">
              <button v-if="canCheck && !checkBlocked" type="button" class="primary" :disabled="!answered || checkBusy" @click="check">
                {{ checkBusy ? '核对中…' : '核对答案' }}
              </button>
              <span v-if="checkBlocked" class="muted">自动评分暂不可用。</span>
            </div>
            <p v-if="manualNote" class="manual">{{ manualNote }}</p>

            <div v-if="answered && answerLinks.length" class="reference">
              <button type="button" :aria-expanded="showReference" @click="showReference = !showReference">
                {{ showReference ? '隐藏参考页' : '查看参考页' }}
              </button>
              <ul v-if="showReference" class="links">
                <li v-for="link in answerLinks" :key="link.href">
                  <a :href="link.href" target="_blank" rel="noopener noreferrer">{{ link.label }}</a>
                </li>
              </ul>
            </div>
            <p class="live" role="status" aria-live="polite">
              <span v-if="saveMessage">{{ saveMessage }}</span>
              <span v-if="checkMessage">{{ checkMessage }}</span>
            </p>
          </template>
          <p v-else class="state small">现有资料未定位到可作答页面。</p>

          <details class="review">
            <summary>题源与核验</summary>
            <p class="guide">题号随下载资料版本，缺位表示现有资料未找到。</p>
            <p v-if="hasWritten && writtenAttribution" class="muted">文字来源：{{ writtenAttribution }}</p>
            <ul v-if="originLinks.length && (active.question || ((isCase || isEssay) && (hasWritten || !!active.written)))" class="links">
              <li v-for="link in originLinks" :key="link.href">
                <a :href="link.href" target="_blank" rel="noopener noreferrer">{{ link.label }}</a>
              </li>
            </ul>
            <p class="badges">
              <span class="badge" :class="'status-' + active.status">{{ statusText(active) }}</span>
              <span v-for="flag in active.flags ?? []" :key="flag" class="badge flag">{{ flagText(flag) }}</span>
            </p>
            <p v-if="active.note" class="muted">{{ active.note }}</p>
          </details>
        </article>

        <div class="answer-card">
          <BankAnswerCard :entries="answerEntries" :active-number="active?.number" @select="jumpTo" />
        </div>
      </div>
    </template>
  </section>
</template>

<style scoped>
.practice { inline-size: 100%; min-inline-size: 0; max-inline-size: 100%; color: var(--ink); overflow-wrap: anywhere; }
.head { display: flex; flex-wrap: wrap; align-items: center; gap: .25rem .85rem; margin-block-end: .65rem; }
.head h2 { min-inline-size: 0; margin: 0; font-size: clamp(1.1rem, 2.4vw, 1.4rem); line-height: 1.3; }

button { box-sizing: border-box; }
button, .reference > button { min-height: 44px; padding: .45rem 1rem; border: 1px solid var(--border); border-radius: var(--control); background: var(--surface); color: var(--ink); font: inherit; font-weight: 650; cursor: pointer; }
button:disabled { cursor: not-allowed; opacity: .55; }
.primary { border-color: var(--blue); background: var(--blue); color: var(--surface); }
button:focus-visible, input:focus-visible, textarea:focus-visible, a:focus-visible { outline: 2px solid var(--blue); outline-offset: 2px; }
.back { display: inline-flex; align-items: center; gap: 4px; padding-inline: .35rem; border-color: transparent; background: transparent; color: var(--blue); }

.state { padding: .75rem 1rem; border: 1px solid var(--border); border-radius: var(--control); background: var(--surface); }
.state.small { margin-block-start: .5rem; color: var(--muted); font-size: .875rem; }

.workbench { display: grid; grid-template-columns: minmax(0, 1fr) auto; grid-template-areas: "rail card" "slot slot"; align-items: start; gap: .6rem .75rem; min-inline-size: 0; }
.rail { grid-area: rail; display: flex; align-items: center; gap: .4rem; min-inline-size: 0; }
.nav-step { flex: 0 0 auto; min-inline-size: 44px; padding-inline: .55rem; white-space: nowrap; }
.position { flex: 1 1 auto; min-inline-size: 0; color: var(--muted); font-size: .9rem; font-variant-numeric: tabular-nums; font-weight: 650; text-align: center; white-space: nowrap; }
.answer-card { grid-area: card; align-self: start; justify-self: end; min-inline-size: 0; }

.slot { grid-area: slot; min-inline-size: 0; padding: clamp(.75rem, 2.2vw, 1.1rem); border: 1px solid var(--border); border-radius: var(--panel-radius, 16px); background: var(--surface); }
.slot-title { margin: 0 0 .35rem; font-size: 1.1rem; }
.stem { margin: 0 0 .35rem; white-space: pre-wrap; line-height: 1.6; }
.attribution { margin: 0 0 .5rem; color: var(--muted); font-size: .8125rem; }
.warnings { margin: 0 0 .5rem; font-size: .8125rem; font-weight: 650; }
.group-label { margin: .5rem 0 .35rem; color: var(--muted); font-size: .8125rem; font-weight: 650; }

.choices { display: grid; gap: .5rem; margin-block-start: .5rem; }
.choice { position: relative; display: flex; align-items: flex-start; gap: .5rem; min-height: 44px; padding: .5rem; border: 1px solid var(--border); border-radius: var(--control); background: var(--surface); cursor: pointer; }
.choice input { flex: 0 0 auto; inline-size: 1.25rem; block-size: 1.25rem; margin-block-start: .2rem; accent-color: var(--blue); }
.choice-copy { min-inline-size: 0; white-space: pre-wrap; overflow-wrap: anywhere; }
.stem-figure { display: grid; gap: .25rem; justify-items: start; min-inline-size: 0; margin: 0 0 .5rem; }
.figure-open { display: block; min-inline-size: 0; max-inline-size: 100%; }
.stem-figure img { display: block; min-inline-size: 0; max-inline-size: 100%; block-size: auto; border: 1px solid var(--border); border-radius: var(--control); background: var(--surface); }
.figure-link { display: inline-flex; align-items: center; min-height: 44px; color: var(--blue); overflow-wrap: anywhere; }
.choices.letters { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.choices.letters .choice { align-items: center; justify-content: center; padding: .25rem; }
.choices.letters .choice input { position: absolute; inset: 0; inline-size: 100%; block-size: 100%; margin: 0; opacity: 0; cursor: pointer; }
.choices.letters .choice input:focus-visible { outline: none; }
.choices .choice:has(input:checked) { border-color: var(--blue); background: var(--selected); color: var(--blue); font-weight: 750; }
.choice:has(input:focus-visible) { outline: 2px solid var(--blue); outline-offset: 2px; }

.parts { display: grid; gap: .5rem; margin-block-start: .5rem; }
.part { min-inline-size: 0; padding-block-start: .5rem; border-block-start: 1px solid var(--border); }
.part h4 { margin: .5rem 0; font-size: .95rem; }
.written-title { margin: .35rem 0; font-size: 1rem; line-height: 1.4; white-space: pre-wrap; }
.written-section-title { margin: .35rem 0; font-size: .95rem; }
.written-stem, .part-text { margin: 0 0 .5rem; white-space: pre-wrap; line-height: 1.6; }
.written-requirements { margin-block: .5rem; }
.written-requirement { margin: 0 0 .35rem; white-space: pre-wrap; line-height: 1.6; }
.written-hint, .part-missing { margin: .35rem 0 .5rem; color: var(--muted); font-size: .875rem; }
.notice { margin: .5rem 0; color: var(--muted); }
.draft { display: grid; gap: .35rem; margin-block: .75rem; min-inline-size: 0; color: var(--muted); font-size: .8125rem; font-weight: 650; }
.draft textarea { inline-size: 100%; min-inline-size: 0; min-height: 6.5rem; padding: .5rem .65rem; border: 1px solid var(--border); border-radius: var(--control); background: var(--surface); color: var(--ink); font: inherit; font-size: .9375rem; line-height: 1.6; resize: vertical; }

.links { display: grid; gap: .25rem; margin: .5rem 0; padding: 0; list-style: none; }
.links a, .reference a { display: inline-flex; align-items: center; min-height: 44px; color: var(--blue); overflow-wrap: anywhere; }

.actions, .reference { display: flex; flex-wrap: wrap; align-items: center; gap: .5rem; margin-block-start: .75rem; }
.manual { margin: .5rem 0 0; font-size: .875rem; }
.live { display: grid; gap: .25rem; min-height: 1.5rem; margin: .5rem 0 0; color: var(--muted); font-size: .8125rem; }

.review { margin-block-start: .75rem; padding-block-start: .35rem; border-block-start: 1px solid var(--border); color: var(--muted); font-size: .8125rem; }
.review summary { display: list-item; inline-size: fit-content; min-height: 44px; padding-block: .55rem; color: var(--ink); font-weight: 650; cursor: pointer; }
.review summary::marker { color: var(--blue); }
.review .guide { margin: .25rem 0 .5rem; color: var(--muted); font-size: .8125rem; }
.badges { display: flex; flex-wrap: wrap; gap: .35rem; margin: 0 0 .5rem; }
.badge { padding: .1rem .5rem; border: 1px solid var(--border); border-radius: 999px; color: var(--muted); font-size: .75rem; font-weight: 650; }
.status-located, .status-verified { border-color: var(--blue); color: var(--blue); }
.status-conflict, .status-missing { font-weight: 750; }
.muted { color: var(--muted); font-size: .8125rem; }

@media (min-width: 60rem) {
  .workbench { grid-template-columns: minmax(0, 1fr) clamp(15rem, 19vw, 16.75rem); grid-template-rows: max-content minmax(0, 1fr); grid-template-areas: "rail card" "slot card"; gap: .75rem 1.25rem; }
  .position { flex: 0 0 auto; text-align: left; }
  .answer-card { justify-self: stretch; position: sticky; top: .75rem; }
}

@media (max-width: 47.99rem) {
  .head { margin-block-end: .5rem; }
  .head h2 { font-size: 1.1rem; }
  .workbench { gap: .5rem .5rem; }
  .rail { gap: .3rem; }
  .nav-step { padding-inline: .45rem; font-size: .875rem; }
  .position { font-size: .8125rem; }
  .slot { padding: .75rem; }
  .stem { font-size: .9375rem; }
}
</style>
