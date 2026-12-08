<script setup lang="ts">
import { ref, useId } from 'vue'
import BaseIcon from '@/components/ui/BaseIcon.vue'
import type { CaseRef, LawRef } from '@/types/inspection'

defineProps<{ lawRefs: LawRef[]; cases: CaseRef[] }>()

const lawsOpen = ref(false)
const casesOpen = ref(false)

const id = useId()

// 백엔드는 사례 출처로 원문 URL을 보내기도 함. URL이면 글자 대신 링크로 보여 줌
function isUrl(source: string) {
  return /^https?:\/\//.test(source)
}
</script>

<template>
  <!-- 근거도 사례도 없으면 아무것도 그리지 않음 -->
  <div v-if="lawRefs.length > 0 || cases.length > 0" class="flex flex-col gap-3">
    <div class="flex flex-wrap gap-2">
      <button
        v-if="lawRefs.length > 0"
        type="button"
        class="inline-flex items-center gap-1.5 rounded-full border border-black/10 bg-white px-3.5 py-1.5 text-xs text-ink-700 transition-colors duration-200 hover:border-black/20"
        :aria-expanded="lawsOpen"
        :aria-controls="`${id}-laws`"
        @click="lawsOpen = !lawsOpen"
      >
        {{ lawsOpen ? '근거 닫기' : '근거 보기' }} ({{ lawRefs.length }})
        <BaseIcon
          name="chevron-down"
          :size="14"
          class="transition-transform duration-200"
          :class="{ 'rotate-180': lawsOpen }"
        />
      </button>
      <button
        v-if="cases.length > 0"
        type="button"
        class="inline-flex items-center gap-1.5 rounded-full border border-black/10 bg-white px-3.5 py-1.5 text-xs text-ink-700 transition-colors duration-200 hover:border-black/20"
        :aria-expanded="casesOpen"
        :aria-controls="`${id}-cases`"
        @click="casesOpen = !casesOpen"
      >
        {{ casesOpen ? '참고 사례 닫기' : '참고 사례 보기' }} ({{ cases.length }})
        <BaseIcon
          name="chevron-down"
          :size="14"
          class="transition-transform duration-200"
          :class="{ 'rotate-180': casesOpen }"
        />
      </button>
    </div>

    <!-- aria-controls가 가리키는 요소가 항상 있도록 v-if 대신 v-show로 접는다 -->
    <ul
      v-show="lawsOpen"
      :id="`${id}-laws`"
      aria-label="근거 조항"
      class="space-y-3 rounded-2xl bg-black/[0.03] px-4 py-3 text-sm"
    >
      <li v-for="law in lawRefs" :key="law.id">
        <p class="text-ink-900">{{ law.title }} {{ law.article }}</p>
        <!-- 조문 요지가 아직 없으면(빈 문자열) 빈 줄을 남기지 않음 -->
        <p v-if="law.text" class="mt-0.5 text-ink-700">{{ law.text }}</p>
      </li>
    </ul>
    <ul
      v-show="casesOpen"
      :id="`${id}-cases`"
      aria-label="참고 적발 사례"
      class="space-y-3 rounded-2xl bg-black/[0.03] px-4 py-3 text-sm"
    >
      <li v-for="item in cases" :key="item.id">
        <p class="break-words text-ink-900">“{{ item.excerpt }}”</p>
        <p class="mt-0.5 text-xs text-ink-600 tabular-nums">
          {{ item.year }}년 ·
          <a
            v-if="isUrl(item.source)"
            :href="item.source"
            target="_blank"
            rel="noopener noreferrer"
            class="underline underline-offset-2 hover:text-ink-900"
          >
            출처 보기<span class="sr-only"> (새 탭에서 열림)</span>
          </a>
          <template v-else>{{ item.source }}</template>
        </p>
      </li>
    </ul>
  </div>
</template>
