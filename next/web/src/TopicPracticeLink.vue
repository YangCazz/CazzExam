<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { getPractice } from './study'
import { isResumableTopicRound, parseTopicRoundSnapshot, readTopicRoundCandidate } from './topicRound'

const props = defineProps<{
  scope?: string
  topic: string
  href: string
  startLabel?: string
}>()

const resumable = ref(false)
let controller: AbortController | undefined
let generation = 0

function cancel() {
  generation += 1
  controller?.abort()
  controller = undefined
}

async function refresh() {
  cancel()
  resumable.value = false
  const scope = props.scope
  const topic = props.topic
  // Before the account resolves an undefined scope must never fall back to guest data.
  if (!scope || !topic) return
  const candidate = readTopicRoundCandidate(scope, topic)
  if (!candidate) return
  const request = new AbortController()
  controller = request
  const current = generation
  try {
    // A stored snapshot only counts once it matches the real topic bank.
    const bank = (await getPractice(undefined, undefined, undefined, request.signal, topic)).questions
    if (request.signal.aborted || current !== generation) return
    const snapshot = parseTopicRoundSnapshot(candidate, bank)
    resumable.value = isResumableTopicRound(snapshot, bank)
  } catch {
    if (!request.signal.aborted && current === generation) resumable.value = false
  }
}

const label = computed(() => resumable.value ? '继续练习' : (props.startLabel ?? ''))

watch(() => [props.scope, props.topic], refresh, { immediate: true })
onUnmounted(cancel)
</script>

<template>
  <a v-if="label" :href="href">{{ label }}</a>
</template>
