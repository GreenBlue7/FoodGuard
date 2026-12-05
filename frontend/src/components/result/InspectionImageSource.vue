<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { inspectionApi } from '@/api/inspection'
import type { InspectionImageInfo } from '@/types/inspection'

const props = defineProps<{ jobId: string; image: InspectionImageInfo; label: string }>()
const frame = ref<HTMLElement | null>(null)
const src = ref(props.image.renderedPage ?? '')
const failed = ref(false)
let observer: IntersectionObserver | undefined
let disposed = false

async function load() {
  failed.value = false
  try {
    const image = await inspectionApi.getOriginalImage(props.jobId, props.image.index)
    if (!disposed) src.value = URL.createObjectURL(image)
  } catch {
    if (!disposed) failed.value = true
  }
}

onMounted(() => {
  if (props.image.renderedPage) return
  if (!frame.value || typeof IntersectionObserver === 'undefined') {
    void load()
    return
  }
  observer = new IntersectionObserver(
    ([entry]) => {
      if (!entry?.isIntersecting) return
      observer?.disconnect()
      void load()
    },
    { rootMargin: '400px 0px' },
  )
  observer.observe(frame.value)
})

onBeforeUnmount(() => {
  disposed = true
  observer?.disconnect()
  if (src.value.startsWith('blob:')) URL.revokeObjectURL(src.value)
})
</script>

<template>
  <div ref="frame" class="absolute inset-0">
    <img
      v-if="src"
      :src="src"
      :alt="label"
      :width="image.width"
      :height="image.height"
      class="block h-full w-full [image-orientation:from-image]"
    />
    <div v-else class="flex h-full items-center justify-center bg-white text-sm text-ink-700">
      <button v-if="failed" type="button" class="underline" @click="load">
        {{ label }} 다시 불러오기
      </button>
      <span v-else>{{ label }} 불러오는 중…</span>
    </div>
  </div>
</template>
