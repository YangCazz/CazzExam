<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { readBankWork, writeBankWork, type BankWork } from './bankWork'

const props = defineProps<{ paperId: string; scope?: string }>()
type SaveState = 'idle' | 'restored' | 'saved' | 'local' | 'unavailable'

const details = ref<HTMLDetailsElement | null>(null)
const text = ref('')
const saveState = ref<SaveState>('idle')
let scope = ''
let paper = ''
let loaded = false

const currentScope = computed(() => (typeof props.scope === 'string' ? props.scope.trim() : ''))
const status = computed(() => ({
  idle: '输入时会保存到本浏览器。',
  restored: '已恢复本机草稿。',
  saved: '草稿已保存在本机。',
  local: '账户状态待确认，草稿仅保留在本页。',
  unavailable: '浏览器存储不可用，草稿仅保留在本页。',
}[saveState.value]))

function persist() {
  if (!scope) { saveState.value = 'local'; return }
  const work: BankWork = { selected: '', drafts: { main: text.value } }
  try {
    saveState.value = writeBankWork(scope, 'project-manager:paper:' + paper, work) ? 'saved' : 'unavailable'
  } catch { saveState.value = 'unavailable' }
}

function restore(targetScope: string, targetPaper: string) {
  if (targetScope !== scope || targetPaper !== paper) return
  try {
    const stored = readBankWork(targetScope, 'project-manager:paper:' + targetPaper)
    if (targetScope !== scope || targetPaper !== paper) return
    if (!stored.available) { saveState.value = 'unavailable'; return }
    text.value = typeof stored.work.drafts.main === 'string' ? stored.work.drafts.main : ''
    saveState.value = text.value ? 'restored' : 'idle'
  } catch {
    if (targetScope === scope && targetPaper === paper) saveState.value = 'unavailable'
  }
}

function hydrateOnce() {
  if (!scope || loaded) return
  loaded = true
  restore(scope, paper)
}

function onSummaryClick() {
  if (details.value?.open) return
  hydrateOnce()
}

function onToggle(event: Event) {
  if (!(event.currentTarget as HTMLDetailsElement).open) return
  hydrateOnce()
}

function onInput(event: Event) {
  text.value = (event.target as HTMLTextAreaElement | null)?.value ?? ''
  loaded = true
  persist()
}

watch([() => props.paperId, currentScope], ([nextPaper, nextScope]) => {
  paper = nextPaper
  scope = nextScope
  text.value = ''
  loaded = false
  saveState.value = scope ? 'idle' : 'local'
  if (details.value?.open && scope) {
    loaded = true
    restore(scope, paper)
  }
}, { immediate: true, flush: 'sync' })
</script>

<template>
  <details ref="details" class="paper-draft" @toggle="onToggle">
    <summary @click="onSummaryClick">本卷作答草稿</summary>
    <label class="paper-draft-field">
      <span>按题号记录答案</span>
      <textarea
        :value="text"
        rows="5"
        placeholder="按题号填写，例如：1. …"
        spellcheck="false"
        @input="onInput"
      ></textarea>
    </label>
    <p class="paper-draft-status" role="status">{{ status }}</p>
  </details>
</template>

<style scoped>
.paper-draft { min-inline-size: 0; margin-top: 6px; color: var(--ink); overflow-wrap: anywhere; }
.paper-draft summary { min-height: 44px; padding: 10px 0; color: var(--ink); font-size: .875rem; font-weight: 650; cursor: pointer; }
.paper-draft summary:hover, .paper-draft[open] summary { color: var(--blue); }
.paper-draft-field { display: grid; gap: 4px; min-inline-size: 0; max-inline-size: 46rem; color: var(--muted); font-size: .8125rem; font-weight: 600; }
.paper-draft-field textarea { inline-size: 100%; min-inline-size: 0; min-height: 6.5rem; padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--control); background: var(--surface); color: var(--ink); font: inherit; font-size: .9375rem; line-height: 1.6; overflow-wrap: anywhere; resize: vertical; }
.paper-draft-status { max-inline-size: 46rem; margin: 4px 0 0; color: var(--muted); font-size: .8125rem; }
</style>
