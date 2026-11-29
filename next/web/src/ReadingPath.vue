<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import UiIcon from './UiIcon.vue'

defineProps<{ conceptHref: (slug: string) => string }>()

const readingPath = [
 { slug: 'service-decomposition', title: '服务拆分', purpose: '划清规则和数据由谁维护。' },
 { slug: 'transaction-consistency', title: '事务一致性', purpose: '确定哪些业务约束必须同步成立。' },
 { slug: 'transactional-outbox', title: '事务发件箱', purpose: '在业务提交时一并记录待发事件。' },
]
const desktop = window.matchMedia('(min-width: 54rem)')
const guideOpen = ref(desktop.matches)

function resizeGuide(event: MediaQueryListEvent) {
 guideOpen.value = event.matches
}

onMounted(() => desktop.addEventListener('change', resizeGuide))
onUnmounted(() => desktop.removeEventListener('change', resizeGuide))
</script>

<template>
 <details :open="guideOpen" class="reading-path">
  <summary><UiIcon name="select" :size="14" />从服务拆分到可靠投递</summary>
  <ol class="path-steps" aria-label="推荐阅读顺序">
   <li v-for="step in readingPath" :key="step.slug">
    <a :href="conceptHref(step.slug)">{{ step.title }}</a>
    <p>{{ step.purpose }}</p>
   </li>
  </ol>
 </details>
</template>
