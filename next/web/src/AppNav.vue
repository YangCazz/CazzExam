<script setup lang="ts">
import { computed } from 'vue'
import UiIcon from './UiIcon.vue'

type NavIcon = 'search' | 'knowledge-map' | 'practice' | 'bookmark' | 'study-records'

interface NavItem {
  id: string
  text: string
  href: string
  icon: NavIcon
}

const props = defineProps<{
  label: string
  active: string
  exploreHref: string
  mapHref: string
  practiceHref: string
  bankHref?: string
  studyHref: string
}>()

const items = computed<NavItem[]>(() => {
  const entries: NavItem[] = [
    { id: 'explore', text: '探索', href: props.exploreHref, icon: 'search' },
    { id: 'map', text: '知识地图', href: props.mapHref, icon: 'knowledge-map' },
    { id: 'practice', text: '自由练习', href: props.practiceHref, icon: 'practice' },
  ]
  if (props.bankHref) entries.push({ id: 'bank', text: '题库', href: props.bankHref, icon: 'bookmark' })
  entries.push({ id: 'study', text: '学习记录', href: props.studyHref, icon: 'study-records' })
  return entries
})

// The mobile navigation keeps its four existing entries; 题库 belongs to practice there.
const activeId = computed(() => props.active === 'bank' && !props.bankHref ? 'practice' : props.active)
</script>

<template>
 <nav :aria-label="label" class="app-nav">
  <a v-for="item in items" :key="item.id" :href="item.href" :aria-current="activeId === item.id ? 'page' : undefined">
   <UiIcon :name="item.icon" :size="21" />
   <span>{{ item.text }}</span>
  </a>
 </nav>
</template>
