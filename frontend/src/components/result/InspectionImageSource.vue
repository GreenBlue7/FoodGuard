<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { inspectionApi } from '@/api/inspection'
import BaseIcon from '@/components/ui/BaseIcon.vue'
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
    <!-- Hatched placeholder, the pattern the app uses for things that are not ready yet -->
    <div v-else class="flex h-full items-center justify-center bg-hatch text-sm text-ink-700">
      <button
        v-if="failed"
        type="button"
        class="inline-flex items-center gap-2 rounded-full border border-black/10 bg-white px-5 py-2.5 text-sm text-ink-900 transition-colors duration-200 hover:border-black/20"
        @click="load"
      >
        <BaseIcon name="refresh" :size="14" />
        {{ label }} 다시 불러오기
      </button>
      <span v-else class="rounded-full bg-white px-4 py-2 shadow-sm" role="status"
        >{{ label }} 불러오는 중…</span
      >
    </div>
  </div>
</template>
