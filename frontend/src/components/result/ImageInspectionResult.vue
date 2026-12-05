<script setup lang="ts">
import { computed, nextTick, onMounted, ref, shallowRef } from 'vue'
import { inspectionApi } from '@/api/inspection'
import InspectionImageSource from './InspectionImageSource.vue'
import type { ImageInspectionResult, ImageLocation, InspectionImageInfo } from '@/types/inspection'

const props = defineProps<{ jobId: string }>()
const result = shallowRef<ImageInspectionResult | null>(null)
const loadFailed = ref(false)
const selection = shallowRef<ImageLocation | null>(null)
const imageResults = ref<HTMLElement | null>(null)
const marks = {
  VIOLATION: {
    label: '위반',
    class: 'text-red-800 bg-red-50',
    border: 'border-red-600',
    badge: 'bg-red-700',
  },
  REVIEW: {
    label: '검토 필요',
    class: 'text-orange-800 bg-orange-50',
    border: 'border-orange-500',
    badge: 'bg-orange-700',
  },
  HOLD: {
    label: '판단 보류',
    class: 'text-blue-800 bg-blue-50',
    border: 'border-blue-600',
    badge: 'bg-blue-700',
  },
  APPROVED: {
    label: '인정 기능성 범위',
    class: 'text-emerald-800 bg-emerald-50',
    border: 'border-emerald-600',
    badge: 'bg-emerald-700',
  },
}

const findings = computed(() => {
  const groups = new Map<
    number,
    {
      number: number
      mark: keyof typeof marks
      text: string
      reason: string
      revision: string | null
      locations: ImageLocation[]
    }
  >()
  const sentences = new Map(result.value?.sentences.map(({ id, text }) => [id, text]))
  for (const finding of result.value?.results ?? []) {
    const { number, mark, locations, reason, revision } = finding
    if (number === null || mark === null) continue
    const current = groups.get(number)
    if (current) {
      for (const location of locations) {
        if (
          !current.locations.some(
            (other) => other.image === location.image && String(other.box) === String(location.box),
          )
        ) {
          current.locations.push(location)
        }
      }
    } else {
      groups.set(number, {
        number,
        mark,
        reason,
        revision,
        locations: [...locations],
        text: finding.sentenceIds
          .map((id) => sentences.get(id))
          .filter(Boolean)
          .join(' '),
      })
    }
  }
  return [...groups.values()].sort((a, b) => a.number - b.number)
})

function imageLabel(index: number) {
  return result.value?.images[index]?.renderedPage ? `${index + 1}페이지` : `${index + 1}번 이미지`
}

// Reason codes come from judge/app/ocr.py (NOTICE, SMALL)
const excludedReasonLabels: Record<string, string> = {
  NOTICE: '안내 문구',
  SMALL: '작은 글자',
}

async function load() {
  loadFailed.value = false
  try {
    result.value = await inspectionApi.getImageResult(props.jobId)
  } catch {
    loadFailed.value = true
  }
}

async function jumpTo(location: ImageLocation) {
  selection.value = location
  await nextTick()
  const focusedBox = imageResults.value?.querySelector<HTMLElement>('[data-selected-location]')
  focusedBox?.scrollIntoView({ block: 'center', inline: 'nearest' })
  focusedBox?.focus({ preventScroll: true })
}

function highlightStyle(image: InspectionImageInfo, box: ImageLocation['box']) {
  const [left, top, right, bottom] = box
  return {
    left: `${(100 * left) / image.width}%`,
    top: `${(100 * top) / image.height}%`,
    width: `${(100 * (right - left)) / image.width}%`,
    height: `${(100 * (bottom - top)) / image.height}%`,
  }
}

onMounted(load)
</script>

<template>
  <div v-if="loadFailed" class="card space-y-3 p-6">
    <p role="alert">이미지 결과를 불러오지 못했습니다.</p>
    <button type="button" class="text-sm underline" @click="load">다시 불러오기</button>
  </div>
  <p v-else-if="!result" role="status" class="card p-6">이미지 결과를 불러오는 중…</p>
  <template v-else>
    <p v-if="result.unreadRegions.length" class="card p-5 text-sm text-ink-700">
      회색으로 표시된 {{ result.unreadRegions.length }}개 구간은 글자를 읽지 못해 판정하지
      못했습니다.
    </p>
    <!-- Images 3 : findings 2. The findings panel stays in view and scrolls on its own -->
    <div class="grid min-w-0 gap-5 lg:grid-cols-[minmax(0,3fr)_minmax(20rem,2fr)]">
      <section
        aria-labelledby="image-findings-title"
        class="card space-y-3 p-6 [scrollbar-gutter:stable] [scrollbar-width:thin] lg:sticky lg:top-6 lg:col-start-2 lg:row-start-1 lg:max-h-[calc(100vh-3rem)] lg:self-start lg:overflow-y-auto"
      >
        <h2 id="image-findings-title" class="text-xl text-ink-900">이미지에 표시된 판정</h2>
        <p v-if="!findings.length" class="text-sm text-ink-700">번호가 표시된 문구가 없습니다.</p>
        <ol class="divide-y divide-black/10">
          <li v-for="finding in findings" :key="finding.number" class="space-y-2 py-3 text-sm">
            <button
              v-if="finding.locations[0]"
              type="button"
              class="rounded-full px-3 py-1.5 font-medium underline"
              :class="marks[finding.mark].class"
              @click="jumpTo(finding.locations[0])"
            >
              {{ finding.number }}. {{ marks[finding.mark].label }}
            </button>
            <p v-else class="font-medium">{{ finding.number }}. {{ marks[finding.mark].label }}</p>
            <p class="break-words font-medium">{{ finding.text }}</p>
            <p class="break-words text-ink-700">{{ finding.reason }}</p>
            <p v-if="finding.revision" class="break-words text-ink-700">
              <span class="font-medium">수정 제안</span> {{ finding.revision }}
            </p>
            <div v-if="finding.locations.length > 1" class="flex flex-wrap gap-2">
              <button
                v-for="(location, index) in finding.locations"
                :key="index"
                type="button"
                class="underline"
                @click="jumpTo(location)"
              >
                {{ imageLabel(location.image) }} · 위치 {{ index + 1 }}
              </button>
            </div>
          </li>
        </ol>
      </section>
      <section
        ref="imageResults"
        aria-label="검사한 이미지"
        class="min-w-0 space-y-5 lg:col-start-1 lg:row-start-1"
      >
        <figure v-for="image in result.images" :key="image.index" class="space-y-2">
          <figcaption class="text-sm text-ink-700">{{ imageLabel(image.index) }}</figcaption>
          <div class="overflow-hidden rounded-lg border border-black/10 bg-white">
            <div class="relative" :style="{ aspectRatio: `${image.width} / ${image.height}` }">
              <InspectionImageSource
                :job-id="jobId"
                :image="image"
                :label="imageLabel(image.index)"
              />
              <template v-if="!image.renderedPage">
                <span
                  v-for="(region, index) in result.unreadRegions.filter(
                    (item) => item.image === image.index,
                  )"
                  :key="index"
                  aria-hidden="true"
                  class="pointer-events-none absolute bg-gray-600/40"
                  :style="highlightStyle(image, [0, region.top, image.width, region.bottom])"
                />
                <template v-for="finding in findings" :key="finding.number">
                  <span
                    v-for="(location, index) in finding.locations.filter(
                      (item) => item.image === image.index,
                    )"
                    :key="index"
                    aria-hidden="true"
                    class="pointer-events-none absolute rounded border-2"
                    :class="marks[finding.mark].border"
                    :style="highlightStyle(image, location.box)"
                  >
                    <span
                      class="absolute top-0 left-0 flex size-5 items-center justify-center rounded-full text-xs font-semibold text-white ring-1 ring-white"
                      :class="marks[finding.mark].badge"
                      >{{ finding.number }}</span
                    >
                  </span>
                </template>
              </template>
              <span
                v-if="selection?.image === image.index"
                data-selected-location
                tabindex="-1"
                :aria-label="`${imageLabel(image.index)}에서 선택한 문구 위치`"
                class="pointer-events-none absolute rounded-sm border-2 border-indigo-700 bg-indigo-500/10 focus:ring-2 focus:ring-indigo-400"
                :style="highlightStyle(image, selection.box)"
              />
            </div>
          </div>
        </figure>
      </section>
    </div>
    <!-- Lines the judge read but left out of judgment. Secondary info, so it sits below and starts collapsed -->
    <details v-if="result.excludedLines.length" class="card p-5 text-sm text-ink-700">
      <summary class="cursor-pointer">
        판정에서 제외한 문구 {{ result.excludedLines.length }}줄 (배송, 결제 안내와 작은 글자)
      </summary>
      <ul class="mt-3 list-disc space-y-1 pl-5">
        <li v-for="(line, index) in result.excludedLines" :key="index">
          <button type="button" class="text-left underline" @click="jumpTo(line)">
            [{{ excludedReasonLabels[line.reason] ?? '기타' }}] {{ imageLabel(line.image) }} ·
            {{ line.text }}
          </button>
        </li>
      </ul>
    </details>
  </template>
</template>
