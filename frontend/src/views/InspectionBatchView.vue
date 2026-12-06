<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import InspectionTicket from '@/components/inspect/InspectionTicket.vue'

const route = useRoute()
const ids = computed(() => {
  const value = route.query.jobs
  if (typeof value !== 'string' || !/^\d+(,\d+){0,2}$/.test(value)) return []
  return value.split(',')
})
</script>

<template>
  <div class="space-y-6">
    <h1 class="text-4xl text-ink-900">검사 접수 현황</h1>
    <ol v-if="ids.length" class="space-y-4" aria-label="접수한 검사 번호표">
      <InspectionTicket
        v-for="(id, index) in ids"
        :key="`${index}:${id}`"
        :job-id="id"
        :index="index"
      />
    </ol>
    <p v-else role="alert" class="text-sm text-red-700">조회할 번호표를 확인해 주세요.</p>
    <div class="flex gap-6 text-sm underline">
      <RouterLink :to="{ name: 'history' }">검수 이력 보기</RouterLink>
      <RouterLink :to="{ name: 'inspect' }">새 검사 작성</RouterLink>
    </div>
  </div>
</template>
