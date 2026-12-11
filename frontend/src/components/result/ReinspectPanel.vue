<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ApiError } from '@/api/errors'
import { inspectionApi } from '@/api/inspection'
import BaseIcon from '@/components/ui/BaseIcon.vue'
import type { Layer2Result } from '@/types/inspection'
import { applyRevisions } from '@/utils/revision'
import { countCodePoints, MAX_AD_TEXT_CHARACTERS } from '@/utils/text'

// The parent renders this with :key="jobId" so the draft starts over for each job
const props = defineProps<{
  jobId: string
  adText: string // Ad text of this job
  layer2: Layer2Result
}>()

const router = useRouter()

// Computed once from the original text, so no offset bookkeeping is needed while the user edits
const suggestion = applyRevisions(props.adText, props.layer2.sentences, props.layer2.findings)
const draft = ref(suggestion.text)
const length = computed(() => countCodePoints(draft.value))
const submitting = ref(false)
const error = ref<string | null>(null)

// The backend rejects text identical to the previous inspection, so block it here first
const disabledReason = computed(() => {
  if (draft.value.trim() === '') return '검사할 문구를 입력해 주세요.'
  if (length.value > MAX_AD_TEXT_CHARACTERS) return '광고 문구를 3,000자 이내로 줄여 주세요.'
  if (draft.value.trim() === props.adText.trim()) return '이전 검사와 같은 문구입니다. 고친 뒤 다시 검사해 주세요.'
  return null
})

function resetDraft() {
  draft.value = suggestion.text
  error.value = null
}

async function submit() {
  if (disabledReason.value !== null || submitting.value) return
  submitting.value = true
  error.value = null
  try {
    const { jobId } = await inspectionApi.reinspect(props.jobId, draft.value)
    await router.push({ name: 'inspection-result', params: { jobId } })
  } catch (failure) {
    // 400 (input validation) and 429 (admission limit) carry a user-facing message from the backend.
    // 409 comes from ResponseStatusException, whose body has no message
    if (failure instanceof ApiError && failure.status === 409) {
      error.value = '진행 중인 검사가 끝난 뒤 다시 시도해 주세요.'
    } else if (failure instanceof ApiError && (failure.status === 400 || failure.status === 429)) {
      error.value = failure.message
    } else {
      error.value =
        '접수 응답을 확인하지 못했습니다. 다시 접수하기 전에 검수 이력에서 접수 여부를 확인해 주세요.'
    }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <section aria-labelledby="reinspect-title" class="flex flex-col gap-5">
    <h2 id="reinspect-title" class="text-2xl text-ink-900">고쳐서 다시 검사</h2>
    <div class="card flex flex-col gap-4 p-6">
      <p class="text-sm text-ink-700">
        <template v-if="suggestion.appliedCount > 0">
          수정 제안 {{ suggestion.appliedCount }}건을 반영해 두었습니다. 필요하면 더 고친 뒤 다시
          검사하세요. 같은 제품 정보로 검사합니다.
        </template>
        <template v-else>
          반영할 수정 제안이 없습니다. 문구를 직접 고친 뒤 다시 검사하세요. 같은 제품 정보로
          검사합니다.
        </template>
      </p>
      <div>
        <label for="reinspect-text" class="sr-only">다시 검사할 광고 문구</label>
        <textarea
          id="reinspect-text"
          v-model="draft"
          rows="10"
          :aria-invalid="length > MAX_AD_TEXT_CHARACTERS"
          :disabled="submitting"
          class="block w-full resize-y rounded-2xl border border-black/10 bg-white/90 px-4 py-3 text-sm leading-relaxed outline-hidden transition focus:border-primary focus:ring-4 focus:ring-accent/40"
        />
        <p
          class="mt-2 px-1 text-right text-xs tabular-nums"
          :class="length > MAX_AD_TEXT_CHARACTERS ? 'text-red-700' : 'text-ink-600'"
        >
          {{ length }} / {{ MAX_AD_TEXT_CHARACTERS }}자
        </p>
      </div>
      <p v-if="disabledReason && !submitting" class="text-sm text-ink-700">{{ disabledReason }}</p>
      <p v-if="error" role="alert" class="text-sm text-red-700">{{ error }}</p>
      <div class="flex flex-wrap items-center gap-2">
        <button
          type="button"
          class="inline-flex items-center gap-2 rounded-full bg-primary px-6 py-3 text-sm text-white transition-colors duration-200 enabled:hover:bg-black disabled:cursor-not-allowed disabled:opacity-40"
          :disabled="disabledReason !== null || submitting"
          @click="submit"
        >
          <BaseIcon name="refresh" :size="14" />
          {{ submitting ? '재검사 요청 중…' : '재검사' }}
        </button>
        <button
          type="button"
          class="rounded-full border border-black/10 bg-white px-5 py-2.5 text-sm text-ink-900 transition-colors hover:border-black/20 disabled:opacity-40"
          :disabled="submitting || draft === suggestion.text"
          @click="resetDraft"
        >
          처음 상태로
        </button>
      </div>
    </div>
  </section>
</template>
