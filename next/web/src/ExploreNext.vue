<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { getStudy, type StudyEntry } from './study'
import UiIcon from './UiIcon.vue'

const props = defineProps<{
 conceptHref: (slug: string) => string
 scope: string
}>()

type RecentEntry = StudyEntry & { last_read_at: string }
const recent = ref<RecentEntry[]>([])
const dateFormat = new Intl.DateTimeFormat('zh-CN', {
 month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit',
})
const controller = new AbortController()
onMounted(async () => {
 try {
  const { entries } = await getStudy(props.scope, controller.signal)
  recent.value = entries.filter((entry): entry is RecentEntry => Boolean(entry.last_read_at))
   .sort((a, b) => b.last_read_at.localeCompare(a.last_read_at))
   .slice(0, 2)
 } catch {
  // Study history is optional here. A local database error should leave the knowledge library usable.
 }
})

onUnmounted(() => controller.abort())
</script>

<template>
 <section v-if="recent.length" class="resume-section" aria-labelledby="resume-title">
  <h2 id="resume-title">接着读</h2>
  <ul class="resume-list" role="list">
   <li v-for="entry in recent" :key="entry.slug">
    <a :href="conceptHref(entry.slug)" class="resume-link">
     <span class="resume-emblem"><UiIcon name="study-records" :size="22" /></span>
     <span class="resume-copy">
      <strong>{{ entry.title }}</strong>
      <span>上次阅读 <time :datetime="entry.last_read_at">{{ dateFormat.format(new Date(entry.last_read_at)) }}</time></span>
     </span>
     <UiIcon name="open" :size="17" />
    </a>
   </li>
  </ul>
 </section>
</template>
