<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { getStudy, getStudyExport, type StudyEntry, type StudySummary } from './study'
import UiIcon from './UiIcon.vue'

const props = defineProps<{
  scope: string
  conceptHref: (slug: string) => string
  reviewHref: (id: string, lastAnsweredAt: string) => string
  practiceHref: string
  exploreHref: string
}>()

const filters = {
  all: { label: '全部', matches: () => true, empty: '开始阅读后，概念和你的记录会出现在这里。' },
  saved: { label: '收藏', matches: (entry: StudyEntry) => entry.saved, empty: '读到想回看的概念时，可以把它收藏到这里。' },
  note: { label: '笔记', matches: (entry: StudyEntry) => Boolean(entry.note.trim()), empty: '在概念页写下自己的理解，保存后就能在这里回看。' },
  recent: { label: '最近阅读', matches: (entry: StudyEntry) => Boolean(entry.last_read_at), empty: '打开任意概念即可留下阅读记录。' },
}
const filter = ref<keyof typeof filters>('all')
const data = ref<StudySummary>()
const loading = ref(true)
const failed = ref(false)
const exporting = ref(false)
const exportMessage = ref('')
const exportError = ref(false)
let controller: AbortController | undefined

const entries = computed(() => {
  const items = data.value?.entries.filter(filters[filter.value].matches) ?? []
  if (filter.value === 'recent') {
    items.sort((a, b) => (b.last_read_at ?? '').localeCompare(a.last_read_at ?? ''))
  }
  return items
})
const reviews = computed(() => data.value?.review ?? [])

const dateFormat = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' })

function formatDate(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : dateFormat.format(date)
}

async function load() {
  controller?.abort()
  const request = new AbortController()
  controller = request
  loading.value = true
  failed.value = false
  try {
    data.value = await getStudy(props.scope, request.signal)
  } catch {
    if (!request.signal.aborted) failed.value = true
  } finally {
    if (!request.signal.aborted) loading.value = false
  }
}

async function download() {
  if (exporting.value) return
  exporting.value = true
  exportMessage.value = ''
  exportError.value = false
  try {
    const records = await getStudyExport(props.scope)
    const url = URL.createObjectURL(new Blob(
      [JSON.stringify(records, null, 2) + '\n'],
      { type: 'application/json;charset=utf-8' },
    ))
    const link = document.createElement('a')
    link.href = url
    link.download = 'CazzExam-学习记录-' + records.exported_at.slice(0, 10) + '.json'
    document.body.append(link)
    try {
      link.click()
    } finally {
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    }
    exportMessage.value = '学习记录已生成，请查看浏览器下载列表。'
  } catch {
    exportError.value = true
    exportMessage.value = '暂时无法导出，请检查本地服务后重新下载。'
  } finally {
    exporting.value = false
  }
}

onMounted(load)
onUnmounted(() => controller?.abort())
</script>

<template>
  <section aria-labelledby="library-title" class="study-library">
    <header class="library-heading">
      <h1 id="library-title" tabindex="-1">学习记录</h1>
      <button type="button" class="download-button" :disabled="exporting" @click="download">
        <UiIcon name="download" :size="18" />
        {{ exporting ? '正在导出…' : '下载学习记录' }}
      </button>
    </header>
    <p v-if="exportMessage" class="export-message" :role="exportError ? 'alert' : 'status'">
      <UiIcon :name="exportError ? 'incorrect' : 'correct'" :size="18" />
      <span>{{ exportMessage }}</span>
    </p>

    <div v-if="loading" class="library-state" role="status">
      <p>正在读取学习记录…</p>
      <div class="records-skeleton" aria-hidden="true"><span></span><span></span></div>
    </div>
    <div v-else-if="failed" class="library-state" role="alert">
      <h2>暂时无法读取学习记录</h2>
      <p>请检查本地服务，或稍后重试。</p>
      <button type="button" class="outline-action state-action" @click="load">
        <UiIcon name="retry" :size="17" />重试
      </button>
    </div>
    <template v-else-if="data">
      <div class="library-grid" :class="{ 'has-review': reviews.length }">
        <section v-if="reviews.length" class="wrong-review" aria-labelledby="wrong-review-title">
          <div class="review-heading">
            <UiIcon name="retry" :size="20" />
            <h2 id="wrong-review-title">错题回练</h2>
            <span class="review-count">{{ reviews.length }} 道待回练</span>
          </div>
          <ul class="wrong-list" role="list">
            <li v-for="item in reviews.slice(0, 1)" :key="item.id">
              <span class="quiet">{{ item.concept_title }}</span>
              <a :href="reviewHref(item.id, item.last_answered_at)">
                <span>{{ item.prompt }}</span><UiIcon name="open" :size="15" />
              </a>
            </li>
          </ul>
          <details v-if="reviews.length > 1" class="more-review">
            <summary>查看其余 {{ reviews.length - 1 }} 道</summary>
            <ul class="wrong-list" role="list">
              <li v-for="item in reviews.slice(1)" :key="item.id">
                <span class="quiet">{{ item.concept_title }}</span>
                <a :href="reviewHref(item.id, item.last_answered_at)">
                  <span>{{ item.prompt }}</span><UiIcon name="open" :size="15" />
                </a>
              </li>
            </ul>
          </details>
        </section>
        <section class="reading-records" aria-labelledby="entries-title">
          <div class="filters" role="group" aria-label="筛选学习记录">
            <button
              v-for="(item, key) in filters"
              :key="key"
              type="button"
              :aria-pressed="filter === key"
              @click="filter = key"
            >
              {{ item.label }}
            </button>
          </div>
          <div class="records-panel">
            <header class="records-heading">
              <h2 id="entries-title">阅读与笔记</h2>
              <span class="entry-count" aria-live="polite">{{ entries.length }} 条</span>
            </header>
            <div v-if="entries.length === 0" class="library-state empty">
              <h3>这里还没有记录</h3>
              <p>{{ filters[filter].empty }}</p>
              <a :href="exploreHref" class="primary state-action">探索知识</a>
            </div>
            <ul v-else class="entry-list" role="list">
              <li v-for="entry in entries" :key="entry.slug" class="entry">
                <h3>
                  <a :href="conceptHref(entry.slug)"><span>{{ entry.title }}</span><UiIcon name="open" :size="15" /></a>
                </h3>
                <p v-if="entry.note.trim()" class="entry-note">{{ entry.note }}</p>
                <div v-if="entry.last_read_at || entry.saved" class="entry-meta">
                  <span v-if="entry.last_read_at">
                    最近阅读 <time :datetime="entry.last_read_at">{{ formatDate(entry.last_read_at) }}</time>
                  </span>
                  <span v-if="entry.saved" class="saved-label">已收藏</span>
                </div>
              </li>
            </ul>
          </div>
        </section>
        <section class="practice-history" aria-labelledby="practice-history-title">
          <div class="practice-history-heading">
            <h2 id="practice-history-title">练习记录</h2>
            <a :href="practiceHref" class="text-action">去练习<UiIcon name="open" :size="15" /></a>
          </div>
          <p v-if="data.practice.answered">
            已作答 {{ data.practice.answered }} 次，答对 {{ data.practice.correct }} 次。
          </p>
          <p v-else>完成练习后，这里会记录作答和待回练的错题。</p>
          <p v-if="!reviews.length && data.practice.answered">暂无待回练的错题。</p>
        </section>
      </div>
    </template>
  </section>
</template>

<style scoped>
.study-library {
  --library-padding: clamp(18px, 3vw, 30px);
  color: var(--ink);
}

.library-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 20px;
  margin-bottom: clamp(18px, 2.3vw, 28px);
}

.download-button,
.outline-action {
  border-color: var(--blue);
  background: var(--surface);
  color: var(--blue);
}

.download-button,
.outline-action,
.filters button,
.text-action {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-height: 44px;
  font-size: 0.875rem;
  font-weight: 650;
}

.download-button:hover:not(:disabled),
.outline-action:hover {
  background: var(--tint);
}

.export-message {
  display: flex;
  align-items: start;
  gap: 8px;
  margin: 0 0 18px;
  padding: 8px 12px;
  border: 1px solid var(--success-border);
  border-radius: var(--control);
  background: var(--success-surface);
  color: var(--success-ink);
  font-size: 0.875rem;
}

.export-message :deep(img) {
  margin-top: 2px;
}

.export-message[role="alert"] {
  border-color: var(--error-border);
  background: var(--error-surface);
  color: var(--error-ink);
}

.library-grid {
  display: grid;
  grid-template-areas: "entries history";
  grid-template-columns: minmax(0, 1fr) minmax(270px, 32%);
  align-items: start;
  gap: clamp(16px, 2vw, 24px);
}

.library-grid.has-review {
  grid-template-areas:
    "entries review"
    "entries history";
  grid-template-rows: auto 1fr;
}

.reading-records {
  grid-area: entries;
  min-width: 0;
}

.records-panel,
.practice-history,
.library-state:not(.empty) {
  border: 1px solid var(--border);
  border-radius: var(--panel-radius, 16px);
  background: var(--surface);
}

.records-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 15px var(--library-padding);
  border-bottom: 1px solid var(--border);
  border-radius: calc(var(--panel-radius, 16px) - 1px) calc(var(--panel-radius, 16px) - 1px) 0 0;
  background: var(--surface-muted);
}

.records-heading h2 {
  display: flex;
  align-items: center;
  gap: 9px;
}

.records-heading h2::before {
  content: '';
  width: 4px;
  height: 17px;
  border-radius: 3px;
  background: var(--blue);
}

.entry-count {
  flex-shrink: 0;
  color: var(--muted);
  font-size: .875rem;
  font-variant-numeric: tabular-nums;
}

.filters {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr)) minmax(0, 1.25fr);
  gap: clamp(5px, 1vw, 10px);
  margin-bottom: 15px;
}

.filters button {
  justify-content: center;
  min-width: 0;
  padding: 6px 3px;
  border-color: var(--border);
  border-radius: var(--control);
  background: var(--surface);
  color: var(--ink);
  white-space: nowrap;
}

.filters button[aria-pressed="false"]:hover {
  border-color: var(--blue);
  color: var(--blue);
  background: var(--tint);
}

.filters button[aria-pressed="true"] {
  border-color: transparent;
  background: var(--action, var(--blue));
  color: #fff;
  font-weight: 700;
}

.entry-list,
.wrong-list {
  padding: 0;
  list-style: none;
}

.entry-list {
  margin: 0;
  padding: 0 var(--library-padding);
}

.entry {
  padding-block: 9px 16px;
}

.entry + .entry {
  border-block-start: 1px solid var(--border);
}

.entry h3 > a {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 13px;
  min-height: 44px;
  color: var(--blue);
  font-size: 1.125rem;
  overflow-wrap: anywhere;
}

.entry h3 > a:hover,
.text-action:hover {
  color: var(--blue);
  text-decoration: underline;
  text-underline-offset: .2em;
}

.entry-note {
  max-width: var(--measure, 42rem);
  margin-block: 0 9px;
  white-space: pre-wrap;
}

.entry-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 12px;
  color: var(--muted);
  font-size: 0.875rem;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}

.saved-label {
  padding: 1px 8px;
  border-radius: 20px;
  background: var(--tint);
  color: var(--blue);
  font-size: .78rem;
  font-weight: 650;
}

.library-state {
  padding: 26px var(--library-padding);
}

.library-state.empty {
  padding-block: 28px 32px;
}

.records-skeleton {
  display: grid;
  gap: 8px;
  max-width: 33rem;
  margin-top: 15px;
}

.records-skeleton span {
  height: 11px;
  border-radius: 999px;
  background: var(--tint);
}

.records-skeleton span + span {
  width: 63%;
}

.library-state p,
.practice-history p {
  margin-top: 6px;
  color: var(--muted);
}

.library-state .state-action {
  margin-top: 12px;
}

.practice-history {
  grid-area: history;
  min-width: 0;
  padding: 14px 20px 18px;
  font-variant-numeric: tabular-nums;
}

.practice-history-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0 8px;
}

.wrong-review {
  grid-area: review;
  min-width: 0;
  padding: 19px 20px 20px;
  border: 1px solid var(--border);
  border-radius: var(--panel-radius, 16px);
  background: linear-gradient(120deg, var(--surface-muted), #f0ecff);
  color: var(--ink);
}

:root[data-theme="dark"] .wrong-review {
  background: linear-gradient(120deg, var(--surface-muted), #2b294b);
}

.review-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
}

.review-count {
  margin-inline-start: auto;
  padding: 2px 8px;
  border-radius: 20px;
  background: #e0e6ff;
  color: var(--ink);
  font-size: .75rem;
  font-variant-numeric: tabular-nums;
  font-weight: 675;
}

:root[data-theme="dark"] .review-count {
  background: var(--selected);
}

.wrong-list {
  margin: 13px 0 0;
}

.wrong-list li {
  display: grid;
  gap: 5px;
}

.wrong-list .quiet {
  color: var(--muted);
}

.wrong-list li + li {
  margin-top: 11px;
}

.wrong-list a {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  min-height: 44px;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: var(--control);
  background: var(--surface);
  color: var(--ink);
  font-size: .9375rem;
  line-height: 1.55;
  font-weight: 650;
  overflow-wrap: anywhere;
}

.wrong-list a:hover {
  border-color: var(--blue);
  color: var(--blue);
}

.wrong-list a:focus-visible,
.more-review summary:focus-visible {
  outline-color: var(--blue);
}

.more-review {
  margin-top: 12px;
  border-block-start: 1px solid var(--border);
}

.more-review summary {
  min-height: 44px;
  padding-block: 10px 6px;
  color: var(--blue);
  cursor: pointer;
  font-size: .875rem;
}

.more-review summary:hover {
  text-decoration: underline;
}

.more-review .wrong-list {
  margin-top: 0;
}

@media (max-width: 850px) {
  .library-grid {
    grid-template-areas: "entries" "history";
    grid-template-columns: 1fr;
  }

  .library-grid.has-review {
    grid-template-areas: "review" "entries" "history";
    grid-template-rows: auto;
  }
}

@media (max-width: 420px) {
  .download-button {
    padding-inline: 10px;
  }

  .wrong-review,
  .practice-history {
    padding-inline: var(--library-padding);
  }
}
</style>
