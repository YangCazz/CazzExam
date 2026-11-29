<template>
  <div class="bank-answer-card">
  <button
    v-if="!isDesktop"
    ref="triggerRef"
    type="button"
    class="bank-trigger"
    aria-haspopup="dialog"
    aria-controls="bank-answer-card"
    :aria-expanded="isOpen ? 'true' : 'false'"
    @click="openPanel"
  >
    答题卡
  </button>

  <component
    :is="isDesktop ? 'aside' : 'dialog'"
    v-if="isDesktop || isOpen"
    id="bank-answer-card"
    ref="panelRef"
    class="bank-panel"
    :class="isDesktop ? 'bank-panel--desktop' : 'bank-panel--dialog'"
    aria-labelledby="bank-answer-card-title"
    @cancel.prevent="dismiss"
  >
    <header class="bank-panel__head">
      <div class="bank-panel__heading">
        <h3 id="bank-answer-card-title" class="bank-panel__title">答题卡</h3>
        <p class="bank-panel__summary">
          <span class="bank-panel__progress">
            已答 <strong>{{ answeredCount }}</strong> / 可作答 <strong>{{ availableCount }}</strong>
          </span>
          <span class="bank-panel__slots">{{ slotCount }} 个题位</span>
        </p>
      </div>

      <button
        v-if="!isDesktop"
        ref="closeRef"
        type="button"
        class="bank-close"
        aria-label="关闭答题卡"
        @click="dismiss"
      >
        关闭
      </button>
    </header>

    <ul class="bank-legend" aria-label="答题状态图例">
      <li>
        <span class="bank-legend__swatch bank-legend__swatch--current" aria-hidden="true"></span>
        当前
      </li>
      <li>
        <span class="bank-legend__swatch bank-legend__swatch--answered" aria-hidden="true"></span>
        已答
      </li>
      <li>
        <span class="bank-legend__swatch bank-legend__swatch--unanswered" aria-hidden="true"></span>
        未答
      </li>
      <li>
        <span class="bank-legend__swatch bank-legend__swatch--missing" aria-hidden="true"></span>
        缺位
      </li>
    </ul>

    <div class="bank-grid" role="group" aria-label="题号">
      <button
        v-for="entry in entries"
        :key="entry.number"
        type="button"
        class="bank-slot"
        :class="slotClasses(entry)"
        :data-question-number="entry.number"
        :aria-current="entry.number === activeNumber ? 'step' : undefined"
        :aria-label="slotLabel(entry)"
        @click="selectNumber(entry.number)"
      >
        <span class="bank-slot__number">{{ entry.number }}</span>
      </button>
    </div>
  </component>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'

interface BankEntry {
  number: number
  available: boolean
  answered: boolean
}

const props = defineProps<{
  entries: BankEntry[]
  activeNumber?: number
}>()

const emit = defineEmits<{
  (event: 'select', number: number): void
}>()

const DESKTOP_QUERY = '(min-width: 60rem)'

const isDesktop = ref(false)
const isOpen = ref(false)
const triggerRef = ref<HTMLButtonElement | null>(null)
const closeRef = ref<HTMLButtonElement | null>(null)
const panelRef = ref<HTMLElement | null>(null)
let mediaQuery: MediaQueryList | null = null

const availableEntries = computed(() => props.entries.filter((entry) => entry.available))
const answeredCount = computed(
  () => availableEntries.value.filter((entry) => entry.answered).length,
)
const availableCount = computed(() => availableEntries.value.length)
const slotCount = computed(() => props.entries.length)

function slotClasses(entry: BankEntry) {
  return {
    'bank-slot--current': entry.number === props.activeNumber,
    'bank-slot--answered': entry.available && entry.answered,
    'bank-slot--missing': !entry.available,
  }
}

function slotLabel(entry: BankEntry) {
  const state = entry.available ? (entry.answered ? '已答' : '未答') : '缺位'
  const current = entry.number === props.activeNumber ? '当前，' : ''
  return `资料题号 ${entry.number}，${current}${state}`
}

function getDialog(): HTMLDialogElement | null {
  const element = panelRef.value
  return element && 'showModal' in element ? (element as HTMLDialogElement) : null
}

function focusActiveOrClose() {
  const panel = panelRef.value
  if (panel && props.activeNumber !== undefined) {
    const activeButton = Array.from(
      panel.querySelectorAll<HTMLButtonElement>('[data-question-number]'),
    ).find((button) => button.dataset.questionNumber === String(props.activeNumber))

    if (activeButton) {
      activeButton.focus({ preventScroll: true })

      if (!isDesktop.value) {
        const grid = activeButton.closest<HTMLElement>('.bank-grid')
        if (grid) {
          const buttonRect = activeButton.getBoundingClientRect()
          const gridRect = grid.getBoundingClientRect()
          const overflowTop = buttonRect.top - gridRect.top - grid.clientTop
          const overflowBottom = buttonRect.bottom - gridRect.bottom + grid.clientTop

          if (overflowTop < 0) {
            grid.scrollTop += overflowTop
          } else if (overflowBottom > 0) {
            grid.scrollTop += overflowBottom
          }
        }
      }

      return
    }
  }

  closeRef.value?.focus()
}

async function openPanel() {
  if (isDesktop.value || isOpen.value) return

  isOpen.value = true
  await nextTick()

  if (!isOpen.value || isDesktop.value) return

  const dialog = getDialog()
  if (!dialog) return

  try {
    if (!dialog.open) dialog.showModal()
  } catch {
    isOpen.value = false
    return
  }

  focusActiveOrClose()
}

function closeDialog(restoreFocus: boolean) {
  const dialog = getDialog()
  if (dialog?.open) dialog.close()

  isOpen.value = false

  if (restoreFocus) {
    void nextTick(() => {
      if (!isDesktop.value) triggerRef.value?.focus()
    })
  }
}

function dismiss() {
  if (isDesktop.value) return
  closeDialog(true)
}

function selectNumber(number: number) {
  if (!isDesktop.value) {
    closeDialog(false)
  }

  emit('select', number)
}

function handleMediaChange(event: MediaQueryListEvent) {
  if (event.matches) {
    if (isOpen.value) {
      closeDialog(false)
    }
    isDesktop.value = true
    return
  }

  isDesktop.value = false
}

onMounted(() => {
  mediaQuery = window.matchMedia(DESKTOP_QUERY)
  isDesktop.value = mediaQuery.matches
  mediaQuery.addEventListener('change', handleMediaChange)
})

onBeforeUnmount(() => {
  mediaQuery?.removeEventListener('change', handleMediaChange)
  mediaQuery = null

  if (isOpen.value) {
    const dialog = getDialog()
    if (dialog?.open) dialog.close()
  }
})
</script>

<style scoped>
.bank-panel,
.bank-panel *,
.bank-panel *::before,
.bank-panel *::after {
  box-sizing: border-box;
}

.bank-answer-card {
  min-inline-size: 0;
}

.bank-trigger {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 44px;
  min-height: 44px;
  min-height: max(44px, var(--control, 44px));
  padding-block: 0.5rem;
  padding-inline: 0.65rem;
  border: 1px solid var(--border, #d0d7de);
  border-radius: var(--panel-radius, 0.75rem);
  background: var(--surface, #ffffff);
  color: var(--ink, #1f2328);
  font-family: inherit;
  font-size: 0.875rem;
  font-variant-numeric: tabular-nums;
  font-weight: 600;
  line-height: 1.2;
  cursor: pointer;
}

.bank-panel {
  min-width: 0;
  padding: 0.75rem;
  border: 1px solid var(--border, #d0d7de);
  border-radius: var(--panel-radius, 0.75rem);
  background: var(--surface, #ffffff);
  color: var(--ink, #1f2328);
  font-variant-numeric: tabular-nums;
  box-shadow: none;
}

.bank-panel--desktop {
  width: 100%;
  margin: 0;
}

dialog.bank-panel {
  position: fixed;
  top: auto;
  right: 0;
  bottom: calc(64px + env(safe-area-inset-bottom));
  left: 0;
  width: min(30rem, calc(100vw - 1rem));
  max-width: none;
  max-height: 78vh;
  max-height: min(68dvh, 40rem);
  margin: 0 auto;
  overflow-x: hidden;
  overflow: hidden;
  overscroll-behavior: contain;
  -webkit-overflow-scrolling: touch;
  box-shadow: none;
}

dialog.bank-panel[open] {
  display: grid;
  grid-template-rows: auto auto minmax(0, 1fr);
}

dialog.bank-panel .bank-grid {
  min-block-size: 0;
  overflow-y: auto;
  overflow-x: hidden;
  overscroll-behavior: contain;
  padding: 0.25rem;
}

dialog.bank-panel::backdrop {
  background: rgb(15 23 42 / 0.35);
}

.bank-panel__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 0.75rem;
}

.bank-panel__heading {
  min-width: 0;
}

.bank-panel__title {
  margin: 0;
  color: var(--ink, #1f2328);
  font-size: 1rem;
  font-weight: 700;
  line-height: 1.3;
}

.bank-panel__summary {
  display: flex;
  flex-wrap: wrap;
  gap: 0.125rem 0.75rem;
  margin: 0.25rem 0 0;
  color: var(--muted, #656d76);
  font-size: 0.8125rem;
  line-height: 1.4;
}

.bank-panel__summary strong {
  color: var(--ink, #1f2328);
  font-weight: 600;
}

.bank-close {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  min-width: 44px;
  min-height: 44px;
  padding: 0;
  border: 1px solid transparent;
  border-radius: var(--panel-radius, 0.75rem);
  background: transparent;
  color: var(--muted, #656d76);
  font-family: inherit;
  font-size: 0.8125rem;
  line-height: 1;
  cursor: pointer;
}

.bank-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 0.375rem 0.75rem;
  margin: 0.875rem 0 0.75rem;
  padding: 0;
  color: var(--muted, #656d76);
  font-size: 0.75rem;
  line-height: 1.4;
  list-style: none;
}

.bank-legend li {
  display: inline-flex;
  align-items: center;
  gap: 0.375rem;
}

.bank-legend__swatch {
  display: inline-block;
  flex: 0 0 auto;
  width: 0.75rem;
  height: 0.75rem;
  border: 1px solid var(--border, #d0d7de);
  border-radius: 0.1875rem;
}

.bank-legend__swatch--current {
  border-color: var(--blue, #0969da);
  outline: 2px solid var(--blue, #0969da);
  outline-offset: 1px;
}

.bank-legend__swatch--answered {
  background: var(--selected, #ddf4ff);
  border-color: var(--highlight-border, #54aeff);
}

.bank-legend__swatch--unanswered {
  background: var(--surface, #ffffff);
}

.bank-legend__swatch--missing {
  background: var(--surface-muted, #f6f8fa);
  border-color: var(--muted, #656d76);
  border-style: dashed;
}

.bank-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  grid-auto-rows: minmax(44px, auto);
  gap: 0.375rem;
  min-width: 0;
}

.bank-slot {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 44px;
  min-height: 44px;
  min-height: max(44px, var(--control, 44px));
  padding: 0.25rem;
  border: 1px solid var(--border, #d0d7de);
  border-radius: var(--panel-radius, 0.75rem);
  background: var(--surface, #ffffff);
  color: var(--ink, #1f2328);
  font-family: inherit;
  font-size: 0.9375rem;
  font-variant-numeric: tabular-nums;
  font-weight: 600;
  line-height: 1;
  cursor: pointer;
}

.bank-slot--answered {
  background: var(--selected, #ddf4ff);
  border-color: var(--highlight-border, #54aeff);
}

.bank-slot--missing {
  background: var(--surface-muted, #f6f8fa);
  border-color: var(--border, #d0d7de);
  border-style: dashed;
  color: var(--muted, #656d76);
}

.bank-slot--current {
  border-color: var(--blue, #0969da);
  outline: 2px solid var(--blue, #0969da);
  outline-offset: 2px;
  color: var(--ink, #1f2328);
  font-weight: 700;
}

.bank-slot__number {
  display: block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
}

.bank-trigger:focus-visible,
.bank-close:focus-visible,
.bank-slot:focus-visible {
  outline: 2px solid var(--blue, #0969da);
  outline-offset: 2px;
}

@media (hover: hover) {
  .bank-trigger:hover,
  .bank-close:hover {
    background: var(--surface-muted, #f6f8fa);
  }

  .bank-slot:hover {
    border-color: var(--blue, #0969da);
  }
}

@media (min-width: 60rem) {
  .bank-panel--desktop .bank-grid {
    grid-template-columns: repeat(7, minmax(0, 1fr));
    gap: 0.25rem;
    grid-auto-rows: minmax(32px, auto);
    min-inline-size: 0;
    max-block-size: min(57dvh, 31rem);
    overflow-y: auto;
    padding: 0.25rem;
  }

  .bank-panel--desktop .bank-slot {
    min-inline-size: 24px;
    min-block-size: 32px;
    font-size: 0.8125rem;
    border-radius: var(--control);
  }
}

@media (min-width: 60rem) and (pointer: coarse) {
  .bank-panel--desktop .bank-grid {
    grid-template-columns: repeat(5, minmax(0, 1fr));
  }

  .bank-panel--desktop .bank-slot {
    min-inline-size: 44px;
    min-block-size: 44px;
    font-size: 0.9375rem;
  }
}
</style>
