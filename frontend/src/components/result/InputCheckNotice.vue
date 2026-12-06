<script setup lang="ts">
import { RouterLink } from 'vue-router'
import BaseIcon from '@/components/ui/BaseIcon.vue'
import type { InputCheckNotice } from '@/utils/inputCheck'

defineProps<{ notice: InputCheckNotice }>()
</script>

<template>
  <!-- Same shape as the "검토 필요 항목 없음" box on the text result, in the review (orange) tone -->
  <section
    role="note"
    class="flex items-start gap-3 rounded-[1.75rem] border border-orange-200 bg-orange-50 px-6 py-5 text-sm text-orange-800"
  >
    <BaseIcon name="alert" :size="16" class="mt-0.5 shrink-0" />
    <div class="space-y-1.5">
      <template v-if="notice.kind === 'NOT_FOOD'">
        <p class="font-medium">식품 광고가 아닌 것으로 보여 판정하지 않았습니다.</p>
        <p>식품이나 건강기능식품의 광고 문구인지 확인해 주세요.</p>
      </template>
      <template v-else>
        <p class="font-medium">제품 선택 확인</p>
        <p>
          선택한 제품({{ notice.chosenProduct }})이 아닌 다른 제품({{ notice.adProduct }})의 광고로
          보입니다. 선택한 제품의 등록 정보로 판정해서 결과가 맞지 않을 수 있습니다.
        </p>
      </template>
      <RouterLink
        :to="{ name: 'inspect' }"
        class="inline-block pt-1 underline underline-offset-4 hover:text-orange-900"
      >
        {{ notice.kind === 'NOT_FOOD' ? '새로 검사하기' : '제품 다시 선택하기' }}
      </RouterLink>
    </div>
  </section>
</template>
