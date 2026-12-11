<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import JobStatusBadge from '@/components/result/JobStatusBadge.vue'
import BaseIcon from '@/components/ui/BaseIcon.vue'
import { useInspectionJob } from '@/composables/useInspectionJob'

const props = defineProps<{ jobId: string; index: number }>()
const { job, loadState, timedOut, recheck } = useInspectionJob(() => props.jobId)
const productName = computed(
  () => job.value?.productSnapshot?.judgeProduct?.names?.join(', ') || '제품 선택 없이 검사',
)
</script>

<template>
  <li class="card flex flex-col gap-3 p-6">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <h2 class="text-lg text-ink-900">
        {{ index + 1 }}번 항목
        <span class="ml-1 font-mono text-sm text-ink-600">#{{ jobId }}</span>
      </h2>
      <!-- Same status badge as the result page and the history list -->
      <JobStatusBadge v-if="job && loadState === 'ready' && !timedOut" :status="job.status" />
    </div>

    <template v-if="job">
      <p class="truncate text-sm text-ink-600">{{ productName }}</p>
      <p class="line-clamp-2 break-words text-ink-900">{{ job.request.adText }}</p>
      <p
        v-if="job.failureMessage"
        class="rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
      >
        {{ job.failureMessage }}
      </p>
      <RouterLink
        :to="{ name: 'inspection-result', params: { jobId } }"
        class="self-start rounded-full border border-black/10 bg-white px-5 py-2.5 text-sm text-ink-900 transition-colors duration-200 hover:border-black/20"
      >
        {{ job.status === 'DONE' ? '검사 결과 보기' : '진행 상황 보기' }}
      </RouterLink>
    </template>
    <p v-else-if="loadState === 'loading'" role="status" class="text-sm text-ink-700">
      접수 상태를 확인하는 중…
    </p>

    <p
      v-if="loadState === 'not-found'"
      class="rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
    >
      조회할 수 없는 작업입니다.
    </p>
    <p
      v-if="loadState === 'error'"
      class="rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
    >
      상태를 불러오지 못했습니다. 새로 접수하지 말고 다시 확인해 주세요.
    </p>
    <p v-if="timedOut" class="text-sm text-ink-700">
      응답이 늦어지고 있습니다. 검사는 계속 진행 중일 수 있으며 검수 이력에서도 확인할 수
      있습니다.
    </p>
    <button
      v-if="timedOut || loadState === 'error'"
      type="button"
      class="inline-flex items-center gap-2 self-start rounded-full border border-black/10 bg-white px-5 py-2.5 text-sm text-ink-900 transition-colors duration-200 hover:border-black/20"
      @click="recheck"
    >
      <BaseIcon name="refresh" :size="14" />
      결과 다시 확인
    </button>
  </li>
</template>
