<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import InspectionTicket from '@/components/inspect/InspectionTicket.vue'

const route = useRoute()
const ids = computed(() => {
  const value = route.query.jobs
  if (typeof value !== 'string' || !/^\d+(,\d+){0,2}$/.test(value)) return []
  return value.split(',')
})
</script>

<template>
  <div class="flex flex-col gap-8">
    <!-- Title row follows the result and report pages: title on the left, actions on the right -->
    <div class="flex flex-wrap items-center justify-between gap-4">
      <h1 class="text-5xl tracking-tight text-ink-900">검사 접수 현황</h1>
      <div class="flex flex-wrap items-center gap-2">
        <RouterLink
          :to="{ name: 'history' }"
          class="rounded-full border border-black/10 bg-white px-5 py-2.5 text-sm text-ink-900 transition-colors duration-200 hover:border-black/20"
        >
          검수 이력 보기
        </RouterLink>
        <RouterLink
          :to="{ name: 'inspect' }"
          class="rounded-full bg-primary px-5 py-2.5 text-sm text-white transition-colors duration-200 hover:bg-black"
        >
          새 검사 작성
        </RouterLink>
      </div>
    </div>

    <p class="px-1 text-sm text-ink-700">
      접수한 항목을 차례로 검사합니다. 끝난 항목부터 결과를 볼 수 있고, 한 항목이 실패해도 나머지
      검사는 계속됩니다. 이 화면을 닫아도 검사는 유지되며 검수 이력에서 다시 확인할 수 있습니다.
    </p>

    <ol v-if="ids.length" class="flex flex-col gap-4" aria-label="접수한 검사">
      <InspectionTicket
        v-for="(id, index) in ids"
        :key="`${index}:${id}`"
        :job-id="id"
        :index="index"
      />
    </ol>
    <p
      v-else
      role="alert"
      class="rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
    >
      조회할 검사 번호를 확인해 주세요.
    </p>
  </div>
</template>
