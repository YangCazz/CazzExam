<script setup lang="ts">
withDefaults(defineProps<{
  name: 'back' | 'bookmark' | 'bookmark-filled' | 'brand' | 'clear' | 'correct' | 'download'
    | 'edit-note' | 'incorrect' | 'knowledge-map' | 'open' | 'practice' | 'retry' | 'search'
    | 'select' | 'study-records'
  size?: number
}>(), { size: 18 })

const iconDirectory = import.meta.env.BASE_URL + 'assets/ui/icons/'
</script>

<template>
  <img class="ui-icon" :src="iconDirectory + name + '.png'" :width="size" :height="size" alt="">
</template>
