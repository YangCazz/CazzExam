<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'

type PaperLink = {
  href: string
  label: string
  materialId?: string
  page?: number | null
  endPage?: number | null
  top?: number
  bottom?: number
}
type SourceLink = {
  key: string
  label: string
  origHref: string | null
  basePath: string | null
  firstPage: number | null
  endPage: number | null
  previewable: boolean
  top?: number
  bottom?: number
}

const props = withDefaults(defineProps<{
  links: PaperLink[]
  position?: number
  allowFollow?: boolean
}>(), {
  position: 0,
  allowFollow: false,
})
const emit = defineEmits<{ answer: [] }>()

const panelId = useId()
const titleId = `${panelId}-title`
const viewerId = `${panelId}-viewer`

const materialPath = /^\/api\/v1\/bank\/materials\/([A-Za-z0-9_-]+)$/
const pageHash = /^#page=([1-9]\d*)$/
// Only choice-prompt materials have a verified prompt-page PNG renderer.
const choicePromptId = /^pm-20\d{2}-h[12](?:-b[1-9]\d*)?-choice-prompt$/
const answerWords = /有答案|含答案|含解析|参考答案/

function positiveInt(value: unknown): number | null {
  return typeof value === 'number' && Number.isInteger(value) && value > 0 ? value : null
}

// "无答案版" / "不含答案" are safe labels; strip those phrases before the answer scan.
function labelIsSafe(label: string): boolean {
  return !answerWords.test(label.replace(/不含(?:参考)?(?:答案|解析)|无(?:参考)?(?:答案|解析)版?/g, ' '))
}

// Every link is re-validated here; optional materialId/page/endPage never override the href.
function inspectLink(link: PaperLink, index: number): SourceLink {
  const href = typeof link.href === 'string' ? link.href : ''
  const label = typeof link.label === 'string' && link.label.trim() ? link.label : '来源 PDF'
  const result: SourceLink = {
    key: `${index}:${href}`,
    label,
    origHref: null,
    basePath: null,
    firstPage: null,
    endPage: null,
    previewable: false,
  }

  const origin = window.location.origin
  let url: URL
  try {
    url = new URL(href, origin)
  } catch {
    return result
  }
  if (url.origin !== origin || url.username || url.password) return result
  const match = materialPath.exec(url.pathname)
  if (!match || url.search !== '?qualification=project-manager') return result

  const materialId = match[1]
  result.basePath = `${origin}${url.pathname}`
  result.origHref = `${result.basePath}?qualification=project-manager`

  const dataId = typeof link.materialId === 'string' && link.materialId ? link.materialId : null
  const dataPageValue = link.page ?? null
  const dataPage = positiveInt(dataPageValue)
  const dataEnd = positiveInt(link.endPage)
  let conflict = Boolean(dataId && dataId !== materialId)
  if (dataPageValue !== null && dataPage === null) conflict = true

  const hashMatch = url.hash && pageHash.test(url.hash) ? pageHash.exec(url.hash) : null
  const hashPage = hashMatch ? Number(hashMatch[1]) : null
  if (url.hash && !hashMatch) conflict = true
  if (hashPage !== null && dataPage !== null && hashPage !== dataPage) conflict = true
  if (hashPage !== null) result.origHref += '#page=' + hashPage

  const firstPage = hashPage ?? dataPage
  result.firstPage = firstPage
  result.endPage = dataEnd !== null && firstPage !== null && dataEnd >= firstPage ? dataEnd : null
  result.previewable = Boolean(
    props.allowFollow !== false &&
    !conflict &&
    choicePromptId.test(materialId) &&
    firstPage !== null &&
    labelIsSafe(label)
  )
  if (
    result.previewable &&
    typeof link.top === 'number' && typeof link.bottom === 'number' &&
    Number.isInteger(link.top) && Number.isInteger(link.bottom) &&
    link.top >= 0 && link.top < link.bottom && link.bottom <= 1000
  ) {
    result.top = link.top
    result.bottom = link.bottom
  }
  return result
}

const sources = computed<SourceLink[]>(() => props.links.map(inspectLink))

const activeKey = ref<string | null>(null)
const shownPage = ref<number | null>(null)
const zoomed = ref(false)
const status = ref<'idle' | 'loading' | 'loaded' | 'error'>('idle')
const imgKey = ref(0)

const active = computed<SourceLink | null>(() => sources.value.find(item => item.key === activeKey.value) ?? null)
const firstPageNumber = computed(() => active.value?.firstPage ?? 0)
const lastPageNumber = computed(() => {
  const item = active.value
  if (!item || item.firstPage === null) return 0
  return item.endPage !== null && item.endPage > item.firstPage ? item.endPage : item.firstPage
})
const hasRange = computed(() => lastPageNumber.value > firstPageNumber.value)
const pageNote = computed(() => hasRange.value ? `(PDF 第 ${firstPageNumber.value}–${lastPageNumber.value} 页)` : '')
const pageLabel = computed(() => {
  const page = shownPage.value
  return page === null ? '' : `第 ${page} / ${lastPageNumber.value} 页`
})
const imageSrc = computed(() => {
  const item = active.value
  const page = shownPage.value
  if (!item || !item.previewable || !item.basePath || page === null) return ''
  const params = new URLSearchParams({ qualification: 'project-manager' })
  if (page === item.firstPage && item.top !== undefined && item.bottom !== undefined) {
    params.set('top', String(item.top))
    params.set('bottom', String(item.bottom))
  }
  return `${item.basePath}/pages/${page}?${params.toString()}`
})
const viewerVisible = computed(() => Boolean(active.value?.previewable && shownPage.value !== null && imageSrc.value))
const hasPreviewable = computed(() => sources.value.some(item => item.previewable))
const originalPdf = computed(() => active.value?.origHref ?? '')
const imageAlt = computed(() => {
  const item = active.value
  const page = shownPage.value
  if (!item || page === null) return ''
  return `${item.label} · PDF 第 ${page} 页题面图片`
})
const canPrev = computed(() => {
  const item = active.value
  return Boolean(item && item.firstPage !== null && shownPage.value !== null && shownPage.value > item.firstPage)
})
const canNext = computed(() => {
  const item = active.value
  return Boolean(item && item.firstPage !== null && shownPage.value !== null && shownPage.value < lastPageNumber.value)
})
const statusText = computed(() => {
  const page = shownPage.value
  if (page === null || !active.value) return ''
  if (status.value === 'loading') return `正在加载 PDF 第 ${page} 页…`
  if (status.value === 'loaded') return `已显示 PDF 第 ${page} 页`
  if (status.value === 'error') return `PDF 第 ${page} 页图片加载失败。`
  return ''
})

// Keep the mounted image when the same PDF page stays on screen across questions.
function syncActive() {
  const list = sources.value
  const current = list.find(item => item.key === activeKey.value) ?? null
  const target = current?.previewable ? current : list.find(item => item.previewable) ?? null

  if (!target) {
    activeKey.value = null
    shownPage.value = null
    return
  }

  activeKey.value = target.key
  if (target.firstPage === null) {
    shownPage.value = null
    return
  }

  const last = target.endPage !== null && target.endPage > target.firstPage ? target.endPage : target.firstPage
  if (target !== current || shownPage.value === null || shownPage.value < target.firstPage || shownPage.value > last) {
    shownPage.value = target.firstPage
  }
}

watch([sources, () => props.position, () => props.allowFollow], syncActive, { immediate: true })

// Different questions on the same page may crop different bands, so any src change remounts the image.
watch(imageSrc, src => {
  zoomed.value = Boolean(src && window.matchMedia('(max-width: 47.99rem)').matches)
  status.value = src ? 'loading' : 'idle'
  imgKey.value += 1
}, { immediate: true })

// A new question starts from its own first associated page even when the source is unchanged.
watch(() => props.position, () => {
  const item = active.value
  shownPage.value = item && item.firstPage !== null ? item.firstPage : null
})

function toggle(link: SourceLink) {
  if (!link.previewable) return
  if (activeKey.value === link.key) {
    activeKey.value = null
    shownPage.value = null
    status.value = 'idle'
    return
  }
  activeKey.value = link.key
  shownPage.value = link.firstPage
  zoomed.value = false
  status.value = 'loading'
  imgKey.value += 1
}

function stepPage(delta: number) {
  const item = active.value
  if (!item || item.firstPage === null || shownPage.value === null) return
  const next = shownPage.value + delta
  if (next < item.firstPage || next > lastPageNumber.value) return
  shownPage.value = next
  zoomed.value = false
  status.value = 'loading'
  imgKey.value += 1
}

function onLoad() {
  status.value = 'loaded'
}

function onError() {
  status.value = 'error'
}

function retry() {
  if (!imageSrc.value) return
  status.value = 'loading'
  imgKey.value += 1
}
</script>

<template>
  <section class="bank-paper-preview" :aria-labelledby="titleId">
    <p :id="titleId" class="panel-title">
      题面原页<template v-if="position > 0"> · 第 {{ position }} 题</template>
    </p>

    <div class="preview">
      <div v-if="viewerVisible" :id="viewerId" class="viewer">
        <div v-if="status === 'error'" class="state error" role="alert">
          <span>{{ statusText }}</span>
          <button type="button" class="action" @click="retry">重试</button>
          <a v-if="originalPdf" :href="originalPdf" target="_blank" rel="noopener noreferrer">打开原 PDF</a>
        </div>
        <template v-else>
          <div class="canvas" :class="{ zoomed }" :tabindex="zoomed ? 0 : undefined">
            <img
              :key="imgKey"
              class="page-img"
              :src="imageSrc"
              :alt="imageAlt"
              loading="eager"
              decoding="async"
              referrerpolicy="no-referrer"
              @load="onLoad"
              @error="onError"
            >
          </div>
          <p v-if="statusText" class="state" :class="{ 'preview-sr-only': status === 'loaded' }" role="status">{{ statusText }}</p>
        </template>
        <p v-if="pageNote" class="range-note">{{ pageNote }}</p>
        <div v-if="hasRange" class="page-nav" role="group" aria-label="参考页切换">
          <button type="button" :disabled="!canPrev" @click="stepPage(-1)">上一页</button>
          <span class="page-index">{{ pageLabel }}</span>
          <button type="button" :disabled="!canNext" @click="stepPage(1)">下一页</button>
        </div>
        <p v-if="zoomed && status === 'loaded'" class="zoom-hint">左右滑动查看完整题面</p>
      </div>

      <p v-else-if="!sources.length" class="state">暂无来源资料。</p>
      <p v-else-if="!hasPreviewable" class="state">当前来源未提供可安全预览的题面页，可打开原 PDF 查看。</p>

      <div class="preview-head">
        <button type="button" class="answer-jump" @click="emit('answer')">跳到作答</button>
        <button
          v-if="viewerVisible"
          type="button"
          class="action zoom"
          :aria-pressed="zoomed"
          @click="zoomed = !zoomed"
        >{{ zoomed ? '适应宽度' : '放大' }}</button>
      </div>
    </div>

    <ul class="sources">
      <li v-for="link in sources" :key="link.key" class="source">
        <a
          v-if="link.origHref"
          :href="link.origHref"
          class="source-link"
          target="_blank"
          rel="noopener noreferrer"
          :aria-label="`${link.label}，在新标签打开原 PDF`"
        >{{ link.label }}</a>
        <span v-else class="source-link unavailable">{{ link.label }}</span>
        <span v-if="!link.previewable" class="tag">可能含参考答案</span>
        <button
          v-else
          type="button"
          class="action toggle"
          :aria-expanded="activeKey === link.key"
          :aria-controls="viewerId"
          @click="toggle(link)"
        >{{ activeKey === link.key ? '收起本页' : '页内预览' }}</button>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.bank-paper-preview {
  display: grid;
  gap: .5rem;
  min-width: 0;
  padding: .5rem .65rem .65rem;
  border: 1px solid var(--border);
  border-radius: var(--control);
  background: var(--surface-muted);
  color: var(--ink);
}
.panel-title {
  margin: 0;
  color: var(--muted);
  font-size: .8125rem;
  font-weight: 700;
  letter-spacing: .02em;
}
.sources { display: grid; gap: .25rem; margin: 0; padding: 0; list-style: none; }
.source {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: .375rem .5rem;
  min-width: 0;
}
.source-link {
  display: flex;
  flex: 1 1 12rem;
  align-items: center;
  min-width: 0;
  min-height: 44px;
  padding: .125rem 0;
  color: var(--ink);
  font-weight: 650;
  line-height: 1.35;
  text-decoration: underline;
  text-decoration-color: var(--rule);
  text-underline-offset: .19em;
  overflow-wrap: anywhere;
  word-break: break-word;
}
.source-link:hover { color: var(--blue); text-decoration-color: currentColor; }
.source-link.unavailable { color: var(--muted); font-weight: 600; text-decoration: none; }
.tag {
  flex: 0 0 auto;
  padding: .125rem .45rem;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--surface);
  color: var(--muted);
  font-size: .75rem;
  font-weight: 650;
  white-space: nowrap;
}
.action, .answer-jump, .page-nav button {
  min-width: 44px;
  min-height: 44px;
  padding: 0 .75rem;
  border: 1px solid var(--border);
  border-radius: var(--control);
  background: var(--surface);
  color: var(--blue);
  font-weight: 650;
  white-space: nowrap;
}
.action:hover, .answer-jump:hover, .page-nav button:hover:not(:disabled) { border-color: var(--blue); background: var(--tint); }
.action[aria-expanded="true"], .action[aria-pressed="true"] {
  border-color: var(--highlight-border);
  background: var(--selected);
  color: var(--ink);
}
.page-nav button:disabled { color: var(--muted); opacity: .65; }
.answer-jump { border-color: var(--highlight-border); }
.preview { display: grid; gap: .375rem; min-width: 0; }
.preview-head { display: flex; flex-wrap: wrap; align-items: center; gap: .375rem; }
.viewer { display: grid; gap: .375rem; min-width: 0; }
.range-note {
  margin: 0;
  color: var(--muted);
  font-size: .8125rem;
  font-variant-numeric: tabular-nums;
}
.page-nav { display: flex; flex-wrap: wrap; align-items: center; gap: .375rem; }
.page-index { color: var(--muted); font-size: .8125rem; font-variant-numeric: tabular-nums; }
.canvas {
  max-width: 100%;
  min-inline-size: 0;
  overflow: auto;
  border: 1px solid var(--border);
  border-radius: var(--control);
  background: var(--surface);
  overscroll-behavior: contain;
}
.canvas.zoomed { max-height: min(70dvh, 44rem); }
.page-img { display: block; width: 100%; height: auto; max-width: 100%; }
.canvas.zoomed .page-img { width: max(640px, 175%); max-width: none; }
.state {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: .375rem .5rem;
  margin: 0;
  color: var(--muted);
  font-size: .8125rem;
}
.state.error { color: var(--ink); }
.preview-sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  margin: -1px;
  padding: 0;
  overflow: hidden;
  clip: rect(0 0 0 0);
  clip-path: inset(50%);
  white-space: nowrap;
  border: 0;
}
.zoom-hint {
  margin: 0;
  color: var(--muted);
  font-size: .8125rem;
}
.state a {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  padding: 0 .25rem;
  color: var(--blue);
  font-weight: 650;
}
.source-link:focus-visible,
.action:focus-visible,
.answer-jump:focus-visible,
.page-nav button:focus-visible,
.state a:focus-visible { outline: 2px solid var(--blue); outline-offset: 2px; }
@media (max-width: 420px) {
  .preview-head { display: grid; grid-template-columns: 1fr 1fr; }
  .preview-head > * { width: 100%; }
  .toggle { width: 100%; }
}
@media (min-width: 48rem) {
  .zoom-hint { display: none; }
}
</style>
