<script setup lang="ts">
import BaseIcon from '@/components/ui/BaseIcon.vue'
import type { InputValidationResult } from '@/types/inspection'
defineProps<{ validation: InputValidationResult }>()
</script>

<template>
  <!-- Same charcoal checklist card as Layer1Panel: title with a large number, then round icons -->
  <section
    class="flex flex-col gap-5 rounded-[1.75rem] bg-primary p-6 text-white shadow-[0_12px_32px_-16px_rgb(0_0_0/0.4)]"
    aria-labelledby="input-validation-title"
  >
    <div class="flex items-baseline justify-between gap-4">
      <h2 id="input-validation-title" class="text-xl">입력 확인</h2>
      <p
        v-if="validation.characterCount !== null"
        class="font-heading text-4xl font-light tabular-nums"
      >
        <span class="sr-only"
          >입력 {{ validation.characterCount }}자, 최대 {{ validation.maxCharacters }}자</span
        >
        <span aria-hidden="true">{{ validation.characterCount }}자</span>
      </p>
    </div>

    <p class="text-sm" :class="validation.status === 'PASSED' ? 'text-accent' : 'text-red-300'">
      {{ validation.status === 'PASSED' ? '검사 접수 조건 확인 완료' : '검사할 수 없는 요청입니다' }}
    </p>

    <ul class="flex flex-col gap-2">
      <li
        v-for="check in validation.checks"
        :key="check.code"
        class="flex items-center justify-between gap-3 rounded-2xl bg-white/[0.06] px-4 py-3 text-sm"
      >
        <span>
          <span class="sr-only">{{ check.passed ? '통과: ' : '미통과: ' }}</span
          >{{ check.label }}
        </span>
        <span
          v-if="check.passed"
          class="flex size-6 shrink-0 items-center justify-center rounded-full bg-accent text-ink-900"
        >
          <BaseIcon name="check" :size="14" />
        </span>
        <span
          v-else
          class="flex size-6 shrink-0 items-center justify-center rounded-full bg-red-400/20 text-red-300"
        >
          <BaseIcon name="x" :size="14" />
        </span>
      </li>
    </ul>

    <p
      v-for="notice in validation.notices"
      :key="notice"
      class="flex items-start gap-2 text-sm text-white/70"
    >
      <BaseIcon name="info" :size="16" class="mt-0.5 shrink-0" />
      {{ notice }}
    </p>
    <p class="mt-auto text-xs text-white/60">
      접수 전 입력 확인 결과입니다. 광고 내용은 문장별 판정에서 확인해 주세요.
    </p>
  </section>
</template>
