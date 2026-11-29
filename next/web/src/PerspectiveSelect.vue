<script setup lang="ts">
import type { Qualification } from './api'
import UiIcon from './UiIcon.vue'

defineProps<{ options: Qualification[]; unavailable: boolean }>()
const selection = defineModel<string>({ required: true })
const emit = defineEmits<{ change: [] }>()
</script>

<template>
  <label class="perspective">
    <span class="perspective-label">科目</span>
    <span class="perspective-control">
      <select v-model="selection" :disabled="unavailable" @change="emit('change')">
        <option value="">全部科目</option>
        <option v-for="item in options" :key="item.id" :value="item.id">
          {{ item.name }}{{ item.has_content ? '' : '（暂无内容）' }}
        </option>
        <option v-if="selection && !options.some(item => item.id === selection)" :value="selection">
          未知科目，请重新选择
        </option>
      </select>
      <UiIcon name="select" :size="14" />
    </span>
  </label>
</template>
