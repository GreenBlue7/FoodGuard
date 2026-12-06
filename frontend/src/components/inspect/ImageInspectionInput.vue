<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ApiError } from '@/api/errors'
import { inspectionApi } from '@/api/inspection'
import { useInspectionStore } from '@/stores/inspection'
import BaseIcon from '@/components/ui/BaseIcon.vue'

const props = defineProps<{ productReady: boolean }>()
const store = useInspectionStore()
const router = useRouter()
const maxFiles = 10
const mib = 1024 * 1024
const images = ref<{ id: number; file: File }[]>([])
let nextId = 0
const submitting = defineModel<boolean>('submitting', { required: true })
const error = ref('')
// Shown under the button, the same way text mode explains why it cannot submit yet
const disabledReason = computed(() => {
  if (!props.productReady) return '제품을 선택하거나 제품 종류를 알려 주세요.'
  if (images.value.length === 0) return '검사할 이미지를 선택해 주세요.'
  return null
})

function add(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (files.length === 0) return
  error.value = ''
  const all = [...images.value.map(({ file }) => file), ...files]
  if (all.length > maxFiles) error.value = '이미지는 최대 10장까지 올릴 수 있습니다.'
  else if (files.some((file) => !/\.(jpe?g|png)$/i.test(file.name))) {
    error.value = 'PNG 또는 JPEG 이미지를 선택해 주세요.'
  } else if (
    all.some((file) => file.size > 50 * mib) ||
    all.reduce((sum, file) => sum + file.size, 0) > 100 * mib
  ) {
    error.value = '한 장당 50 MiB, 합계 100 MiB까지 올릴 수 있습니다.'
  } else {
    images.value.push(...files.map((file) => ({ id: nextId++, file })))
  }
}

function move(from: number, step: number) {
  const to = from + step
  if (to < 0 || to >= images.value.length) return
  const [image] = images.value.splice(from, 1)
  if (image) images.value.splice(to, 0, image)
}

function remove(index: number) {
  images.value.splice(index, 1)
  error.value = ''
}

async function submit() {
  if (!props.productReady || images.value.length === 0 || submitting.value) return
  submitting.value = true
  error.value = ''
  const { productIds, productTypeAnswer } = store.toRequest()
  try {
    const { jobId } = await inspectionApi.createImage(
      { productIds, productTypeAnswer },
      images.value.map(({ file }) => file),
    )
    await router.push({ name: 'inspection-result', params: { jobId } })
  } catch (failure) {
    if (failure instanceof ApiError && failure.status === 413) {
      error.value = '이미지 용량 한도를 초과했습니다. 파일 크기를 줄여 주세요.'
    } else if (failure instanceof ApiError && failure.status !== null && failure.status < 500) {
      error.value = failure.message
    } else {
      error.value = '접수 응답을 확인하지 못했습니다. 다시 접수하기 전에 검수 이력을 확인해 주세요.'
    }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="flex min-w-0 flex-col gap-5">
    <section aria-labelledby="image-section-title" class="card flex flex-col gap-5 p-6">
    <h2 id="image-section-title" class="text-xl text-ink-900">광고 이미지</h2>
    <p class="text-sm text-ink-700">PNG, JPEG 최대 10장 (장당 50MB, 합계 100MB)</p>
    <!-- The native file input is visually hidden; the label is the click target and focus ring -->
    <label
      class="flex cursor-pointer flex-col items-center gap-2 rounded-2xl border border-dashed border-black/20 bg-white/60 px-6 py-8 text-center transition hover:border-primary hover:bg-white has-[:disabled]:cursor-not-allowed has-[:disabled]:opacity-40 has-[:focus-visible]:border-primary has-[:focus-visible]:ring-4 has-[:focus-visible]:ring-accent/40"
    >
      <BaseIcon name="upload" :size="24" class="text-ink-700" />
      <span class="text-sm text-ink-900">
        {{ images.length === 0 ? '이미지 선택' : '이미지 추가' }}
      </span>
      <span class="text-xs tabular-nums text-ink-600">{{ images.length }} / {{ maxFiles }}장</span>
      <input
        type="file"
        accept=".jpg,.jpeg,.png,image/jpeg,image/png"
        multiple
        aria-label="광고 이미지 선택"
        class="sr-only"
        :disabled="submitting || images.length === maxFiles"
        @change="add"
      />
    </label>
    <div v-if="images.length > 0" class="space-y-2">
      <p class="px-1 text-sm text-ink-700">아래 순서대로 위에서부터 검사합니다.</p>
      <ol class="divide-y divide-black/5">
        <li
          v-for="({ file, id }, index) in images"
          :key="id"
          class="flex items-center justify-between gap-3 py-2.5 text-sm"
        >
          <span class="min-w-0 truncate text-ink-900" :title="file.name"
            >{{ index + 1 }}. {{ file.name }}</span
          >
          <!-- Small round icon buttons, the same shape as the "원문에서 보기" button on result cards -->
          <div class="flex shrink-0 gap-1.5">
            <button
              type="button"
              :disabled="submitting || index === 0"
              class="flex size-8 items-center justify-center rounded-full bg-white text-ink-700 shadow-sm ring-1 ring-black/5 transition-colors duration-200 enabled:hover:bg-primary enabled:hover:text-white disabled:opacity-35"
              :aria-label="`${file.name} 위로 이동`"
              @click="move(index, -1)"
            >
              <BaseIcon name="chevron-down" :size="14" class="rotate-180" />
            </button>
            <button
              type="button"
              :disabled="submitting || index === images.length - 1"
              class="flex size-8 items-center justify-center rounded-full bg-white text-ink-700 shadow-sm ring-1 ring-black/5 transition-colors duration-200 enabled:hover:bg-primary enabled:hover:text-white disabled:opacity-35"
              :aria-label="`${file.name} 아래로 이동`"
              @click="move(index, 1)"
            >
              <BaseIcon name="chevron-down" :size="14" />
            </button>
            <button
              type="button"
              :disabled="submitting"
              class="flex size-8 items-center justify-center rounded-full bg-white text-ink-700 shadow-sm ring-1 ring-black/5 transition-colors duration-200 enabled:hover:bg-red-600 enabled:hover:text-white disabled:opacity-35"
              :aria-label="`${file.name} 삭제`"
              @click="remove(index)"
            >
              <BaseIcon name="x" :size="14" />
            </button>
          </div>
        </li>
      </ol>
    </div>
    </section>

    <!-- Same action area as text mode: error box, main pill button, and the reason it is disabled -->
    <div class="space-y-3">
      <p
        v-if="error"
        role="alert"
        class="rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
      >
        {{ error }}
      </p>
      <button
        type="button"
        class="group flex w-full items-center justify-between gap-3 rounded-full bg-primary py-2 pr-2 pl-7 text-base text-white shadow-sm transition-colors duration-200 enabled:hover:bg-black disabled:cursor-not-allowed disabled:bg-black/[0.07] disabled:text-ink-600 disabled:shadow-none"
        :disabled="disabledReason !== null || submitting"
        :aria-describedby="disabledReason ? 'image-disabled-reason' : undefined"
        @click="submit"
      >
        {{ submitting ? '이미지 접수 중…' : '이미지 검사' }}
        <span
          class="flex size-11 shrink-0 items-center justify-center rounded-full bg-accent text-ink-900 group-disabled:bg-white/70 group-disabled:text-ink-400"
        >
          <BaseIcon name="arrow-up-right" :size="18" />
        </span>
      </button>
      <p v-if="disabledReason" id="image-disabled-reason" class="px-2 text-sm text-ink-700">
        {{ disabledReason }}
      </p>
    </div>
  </div>
</template>
