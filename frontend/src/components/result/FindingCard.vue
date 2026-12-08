<script setup lang="ts">
import { ref, useId } from 'vue'
import BaseBadge from '@/components/ui/BaseBadge.vue'
import BaseIcon from '@/components/ui/BaseIcon.vue'
import type { Finding, Sentence, Verdict } from '@/types/inspection'
import { VERDICT_ICONS, VERDICT_LABELS } from '@/utils/verdict'
import FindingEvidence from '@/components/result/FindingEvidence.vue'

defineProps<{
  finding: Finding
  sentences: Sentence[] // 이 판정이 가리키는 문장들 (sentenceIndexes 순서)
}>()

const emit = defineEmits<{
  select: [] // 원문에서 이 판정의 문장을 강조해 달라는 요청
}>()

const BADGE_TONES: Record<Verdict, 'red' | 'orange' | 'emerald' | 'gray'> = {
  VIOLATION: 'red',
  REVIEW: 'orange',
  OK: 'emerald',
  HOLD: 'gray',
}

// 마우스로는 카드 어디를 눌러도 원문을 강조한다. 카드 안의 버튼·링크를 누른 경우는 그 동작만 한다.
// 키보드·화면 낭독기 사용자는 "원문에서 보기" 버튼으로 같은 동작을 한다.
function onCardClick(event: MouseEvent) {
  if (event.target instanceof Element && event.target.closest('button, a')) return
  emit('select')
}
</script>

<template>
  <article
    class="card flex cursor-pointer flex-col gap-3 p-5 transition-colors duration-200 hover:bg-white"
    @click="onCardClick"
  >
    <div class="flex items-start justify-between gap-3">
      <div class="flex flex-wrap gap-2 pt-1.5">
        <BaseBadge :tone="BADGE_TONES[finding.verdict]">
          <BaseIcon :name="VERDICT_ICONS[finding.verdict]" :size="12" />
          {{ VERDICT_LABELS[finding.verdict] }}
        </BaseBadge>
        <BaseBadge v-if="finding.isTestimonial">후기 형식</BaseBadge>
        <BaseBadge v-if="finding.sentenceIndexes.length > 1">여러 문장에 걸친 판정</BaseBadge>
      </div>
      <!-- 흰 원형 버튼. 이름은 sr-only 글자로, 마우스 사용자에게는 title로 알려 준다 -->
      <button
        type="button"
        title="원문에서 보기"
        class="flex size-9 shrink-0 items-center justify-center rounded-full bg-white text-ink-700 shadow-sm ring-1 ring-black/5 transition-colors duration-200 hover:bg-primary hover:text-white"
        @click="emit('select')"
      >
        <BaseIcon name="eye" :size="16" />
        <span class="sr-only">원문에서 보기</span>
      </button>
    </div>

    <ul class="space-y-1">
      <li v-for="sentence in sentences" :key="sentence.index" class="break-words text-ink-900">
        “{{ sentence.text }}”
      </li>
    </ul>

    <p class="text-sm leading-relaxed text-ink-700">{{ finding.reason }}</p>

    <div v-if="finding.revision?.trim()" class="rounded-2xl bg-black/[0.03] px-4 py-3 text-sm">
      <p class="text-xs text-ink-600">수정 제안</p>
      <p class="mt-1 break-words text-ink-900">“{{ finding.revision.trim() }}”</p>
    </div>
    <FindingEvidence :law-refs="finding.lawRefs" :cases="finding.cases" />
  </article>
</template>
