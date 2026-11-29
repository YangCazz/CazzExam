<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import {
  getBankSyllabus,
  httpUrl,
  type BankQualification,
  type BankSyllabus,
  type BankSyllabusNode as SyllabusNode,
} from './bankApi'

interface SyllabusEntry { node: SyllabusNode; depth: number }

const props = defineProps<{ meta: BankSyllabus; qualification?: BankQualification }>()

const nodes = ref<SyllabusNode[]>([])
const loading = ref(false)
const loaded = ref(false)
const error = ref('')
const open = ref(false)
const query = ref('')
const openGroups = ref(new Set<string>())
let controller: AbortController | null = null

function clean(value: unknown): string {
  return String(value ?? '')
    .replace(/<[^>]*>/g, '')
    .replace(/[\u0000-\u001f\u007f]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

const title = computed(() =>
  clean(props.meta.title) ||
  (props.qualification === 'project-manager' ? '信息系统项目管理师考试大纲' : '系统架构设计师考试大纲'),
)
const version = computed(() => clean(props.meta.version))
const note = computed(() => clean(props.meta.note))
const reference = computed(() => httpUrl(props.meta.reference_url))
const publisher = computed(() => httpUrl(props.meta.publisher_url))
const needle = computed(() => query.value.trim().toLowerCase())

function matches(node: SyllabusNode): boolean {
  if (!needle.value) return true
  return [node.code, node.name, node.description].join(' ').toLowerCase().includes(needle.value)
}

function flatten(byParent: Map<string, SyllabusNode[]>, parent: string, depth: number): SyllabusEntry[] {
  return (byParent.get(parent) ?? []).flatMap(node => [
    { node, depth },
    ...flatten(byParent, node.code, depth + 1),
  ])
}

const groups = computed(() => {
  const byParent = new Map<string, SyllabusNode[]>()
  for (const node of nodes.value) {
    const key = node.parent_code ?? ''
    const list = byParent.get(key)
    if (list) list.push(node)
    else byParent.set(key, [node])
  }
  return (byParent.get('') ?? []).map(root => ({
    root,
    entries: flatten(byParent, root.code, 1),
  }))
})

const filtered = computed(() => {
  if (!needle.value) return groups.value
  return groups.value.flatMap(group => {
    if (matches(group.root)) return [group]
    const entries = group.entries.filter(entry => matches(entry.node))
    return entries.length ? [{ root: group.root, entries }] : []
  })
})

function indentFor(depth: number): string {
  return `${Math.min(depth * 10, 80)}px`
}

function isGroupOpen(code: string): boolean {
  return !!needle.value || openGroups.value.has(code)
}

async function load() {
  if (loading.value || loaded.value) return
  controller?.abort()
  controller = new AbortController()
  const signal = controller.signal
  const requestQualification = props.qualification
  loading.value = true
  error.value = ''
  try {
    const data = await getBankSyllabus(signal, requestQualification)
    if (signal.aborted || props.qualification !== requestQualification) return
    nodes.value = Array.isArray(data?.knowledge)
      ? data.knowledge.filter(node => node && typeof node.code === 'string')
      : []
    loaded.value = true
  } catch {
    if (!signal.aborted) error.value = '考纲加载失败，请重试。'
  } finally {
    if (!signal.aborted) loading.value = false
  }
}

function onMainToggle(event: Event) {
  open.value = (event.target as HTMLDetailsElement).open
  if (open.value && !loaded.value) load()
}

function onGroupToggle(code: string, event: Event) {
  const el = event.currentTarget as HTMLDetailsElement
  if (el.open) openGroups.value.add(code)
  else openGroups.value.delete(code)
}

onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <details class="bank-syllabus" @toggle="onMainToggle">
    <summary>
      浏览考纲
      <span v-if="meta.knowledge_count > 0" class="bank-syllabus-count">{{ meta.knowledge_count }} 条</span>
    </summary>
    <p v-if="loading" class="quiet" role="status">正在加载考纲…</p>
    <div v-else-if="error" class="quiet" role="alert">
      {{ error }}
      <button type="button" @click="load">重试</button>
    </div>
    <div v-else-if="loaded" class="bank-syllabus-body">
      <p class="bank-syllabus-head">
        <strong>{{ title }}</strong>
        <span v-if="version" class="quiet"> · {{ version }}</span>
      </p>
      <p class="bank-syllabus-links quiet">
        <a v-if="reference" :href="reference" target="_blank" rel="noopener noreferrer">考纲预览</a>
        <a v-if="publisher" :href="publisher" target="_blank" rel="noopener noreferrer">发布方</a>
        <span v-if="!reference && !publisher">官方来源暂缺</span>
      </p>
      <p v-if="note" class="quiet">{{ note }}</p>
      <label class="bank-syllabus-search">
        <span class="quiet">搜索考纲</span>
        <input v-model="query" type="search" autocomplete="off" placeholder="输入代码或名称" />
      </label>
      <p v-if="needle && !filtered.length" class="quiet" role="status">没有匹配的考纲条目。</p>
      <ul v-else class="bank-syllabus-groups">
        <li v-for="group in filtered" :key="group.root.code">
          <details :open="isGroupOpen(group.root.code)" @toggle="onGroupToggle(group.root.code, $event)">
            <summary>
              <code>{{ group.root.code }}</code>
              <span>{{ clean(group.root.name) }}</span>
              <span class="quiet"> {{ group.entries.length }}</span>
            </summary>
            <ul v-if="isGroupOpen(group.root.code)">
              <li
                v-for="entry in group.entries"
                :key="entry.node.code"
                :style="{ paddingInlineStart: indentFor(entry.depth) }"
              >
                <span class="bank-syllabus-node">
                  <code>{{ entry.node.code }}</code>
                  <span>{{ clean(entry.node.name) }}</span>
                </span>
                <p v-if="entry.node.description" class="quiet">{{ clean(entry.node.description) }}</p>
              </li>
            </ul>
          </details>
        </li>
      </ul>
    </div>
  </details>
</template>

<style scoped>
.bank-syllabus { min-width: 0; padding: 0 12px; border: 1px solid var(--border); border-radius: var(--control); background: var(--surface); overflow-wrap: anywhere; }
.bank-syllabus > summary { display: list-item; min-height: 44px; padding: 10px 0; cursor: pointer; color: var(--ink); font-weight: 650; }
.bank-syllabus > summary:hover { color: var(--blue); }
.bank-syllabus-count { margin-left: 6px; color: var(--muted); font-size: .8125rem; font-weight: 500; font-variant-numeric: tabular-nums; }
.bank-syllabus-body { display: grid; gap: 8px; min-width: 0; padding-bottom: 12px; }
.bank-syllabus-head { line-height: 1.45; }
.bank-syllabus-links { display: flex; flex-wrap: wrap; gap: 4px 12px; }
.bank-syllabus-links a { display: inline-flex; align-items: center; min-height: 32px; }
.bank-syllabus-links a:hover { text-decoration: underline; }
.bank-syllabus-search { display: grid; gap: 3px; min-width: 0; }
.bank-syllabus-search input { width: 100%; min-width: 0; min-height: 44px; border: 1px solid var(--rule); border-radius: 8px; background: var(--surface-muted); color: var(--ink); padding: 5px 9px; }
.bank-syllabus-search input::placeholder { color: var(--muted); }
.bank-syllabus-groups, .bank-syllabus-groups ul { margin: 0; padding: 0; list-style: none; }
.bank-syllabus-groups details > summary { display: list-item; min-height: 44px; padding: 10px 0; cursor: pointer; color: var(--ink); }
.bank-syllabus-groups details > summary:hover { color: var(--blue); }
.bank-syllabus-groups li + li { margin-top: 2px; }
.bank-syllabus-node { display: flex; flex-wrap: wrap; gap: 2px 6px; padding: 4px 0; }
.bank-syllabus code { color: var(--muted); font-size: .8125rem; font-variant-numeric: tabular-nums; white-space: nowrap; }
.bank-syllabus-groups details > summary code { margin-right: 6px; }
.bank-syllabus-node + p { margin: 0 0 2px; line-height: 1.5; }
</style>
