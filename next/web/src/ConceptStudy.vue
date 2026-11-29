<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { patchStudy, type StudyEntry, type StudyPatch } from './study'
import UiIcon from './UiIcon.vue'

const props = defineProps<{ slug: string; scope: string }>()
const entry = ref<StudyEntry>()
const note = ref('')
const pending = ref(true)
const loadingError = ref(false)
const updateError = ref('')
const status = ref('')
const draftKey = 'cazzexam-note-draft:' + (props.scope === 'guest' ? '' : `${props.scope}:`) + props.slug
const changed = computed(() => note.value !== (entry.value?.note ?? ''))
let active = true

function readDraft() {
 try {
  return sessionStorage.getItem(draftKey)
 } catch {
  return null
 }
}

function rememberDraft() {
 try {
  if (changed.value) sessionStorage.setItem(draftKey, note.value)
  else sessionStorage.removeItem(draftKey)
 } catch {
  // In-memory editing still works if browser storage is disabled.
 }
}

async function startReading() {
 pending.value = true
 loadingError.value = false
 try {
  const result = await patchStudy(props.slug, { mark_read: true }, props.scope)
  if (!active) return
  entry.value = result
  note.value = readDraft() ?? result.note ?? ''
 } catch {
  loadingError.value = true
 } finally {
  pending.value = false
 }
}

async function update(patch: StudyPatch, success: string, failure: string) {
 if (pending.value) return
 const originalNote = note.value
 const syncNote = patch.note !== undefined || !changed.value
 pending.value = true
 updateError.value = ''
 status.value = ''
 try {
  const result = await patchStudy(props.slug, patch, props.scope)
  if (!active) return
  entry.value = result
  if (syncNote && note.value === originalNote) note.value = result.note
  rememberDraft()
  status.value = success
 } catch {
  updateError.value = failure
 } finally {
  pending.value = false
 }
}

function toggleSaved() {
 const saved = !entry.value?.saved
 return update({ saved }, saved ? '已加入收藏' : '已取消收藏', '收藏更新失败，请重试。')
}

function saveNote() {
 if (!changed.value || pending.value) return
 const value = note.value.trim() ? note.value : ''
 return update({ note: value }, value ? '笔记已保存' : '笔记已删除', '笔记保存失败。草稿已保留，请重试。')
}

function editNote() {
 rememberDraft()
 status.value = ''
}

onMounted(startReading)
onUnmounted(() => { active = false })
</script>

<template>
 <section class="personal-study" aria-labelledby="personal-title">
  <div class="personal-top">
   <h2 id="personal-title"><UiIcon name="edit-note" :size="21" />阅读笔记</h2>
   <button v-if="entry" class="bookmark-button" type="button" :aria-pressed="Boolean(entry.saved)" :disabled="pending" @click="toggleSaved">
    <UiIcon :name="entry.saved ? 'bookmark-filled' : 'bookmark'" :size="17" />
    {{ entry.saved ? '已收藏' : '收藏' }}
   </button>
  </div>
  <div v-if="loadingError" class="personal-load" role="status">
   <p>暂时无法读取个人记录。</p>
   <button type="button" class="reload-note" @click="startReading"><UiIcon name="retry" :size="17" />重新读取</button>
  </div>
  <p v-else-if="!entry" class="personal-load quiet" role="status">正在读取个人记录…</p>
  <form v-else class="note-form" @submit.prevent="saveNote">
   <div class="note-label">
    <label for="study-note">学习笔记</label>
    <span class="quiet note-length">{{ note.length }} / 2000</span>
   </div>
   <textarea id="study-note" v-model="note" maxlength="2000" rows="4" placeholder="记下自己的理解或想再查的问题" @input="editNote"></textarea>
   <div class="note-actions">
    <button class="primary" type="submit" :disabled="pending || !changed">保存笔记</button>
    <p v-if="status" class="note-status" role="status"><UiIcon name="correct" :size="17" /><span>{{ status }}</span></p>
    <span v-if="changed" class="quiet">有未保存的修改</span>
   </div>
   <p v-if="updateError" class="note-error" role="alert"><UiIcon name="incorrect" :size="17" /><span>{{ updateError }}</span></p>
  </form>
 </section>
</template>

<style scoped>
.personal-study {
  --note-padding: clamp(13px, 2.2vw, 23px);
  grid-area: 2 / 1;
  min-width: 0;
  padding: 0;
  border: 1px solid var(--border);
  border-radius: var(--panel-radius, 16px);
  background: var(--surface);
}

.personal-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px 12px;
  margin: 0;
  padding: 12px var(--note-padding);
  border-bottom: 1px solid var(--border);
  border-radius: calc(var(--panel-radius, 16px) - 1px) calc(var(--panel-radius, 16px) - 1px) 0 0;
  background: var(--surface-muted);
}

.personal-top h2 {
  display: flex;
  align-items: center;
  gap: 8px;
}

.bookmark-button,
.reload-note {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex: none;
  min-height: 44px;
  padding-inline: 10px;
  border-color: var(--border);
  background: var(--surface);
  color: var(--ink);
  font-size: .875rem;
  font-weight: 600;
}

.bookmark-button[aria-pressed="true"] {
  border-color: transparent;
  background: var(--action, var(--blue));
  color: #fff;
}

.bookmark-button[aria-pressed="true"] :deep(img) {
  filter: brightness(0) invert(1);
}

.bookmark-button[aria-pressed="true"]:hover:not(:disabled) {
  filter: brightness(.92);
}

.personal-load,
.note-form {
  padding: 14px var(--note-padding) 18px;
}

.personal-load p {
  margin-bottom: 9px;
  color: var(--muted);
}

.note-label {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 6px;
}

.note-label label {
  margin: 0;
  font-size: .875rem;
  font-weight: 600;
}

.note-length {
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.note-form textarea {
  display: block;
  width: 100%;
  min-height: 112px;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: var(--control);
  background: var(--surface);
  color: var(--ink);
  resize: vertical;
}

.note-form textarea::placeholder {
  color: var(--muted);
}

.note-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 11px;
}

.note-status,
.note-error {
  display: flex;
  align-items: start;
  gap: 7px;
  padding: 6px 10px;
  border: 1px solid;
  border-radius: var(--control);
  font-size: .875rem;
  margin: 0;
}

.note-status :deep(img),
.note-error :deep(img) {
  margin-top: 2px;
}

.note-status {
  border-color: var(--success-border);
  background: var(--success-surface);
  color: var(--success-ink);
}

.note-error {
  margin-top: 9px;
  border-color: var(--error-border);
  background: var(--error-surface);
  color: var(--error-ink);
}
</style>
