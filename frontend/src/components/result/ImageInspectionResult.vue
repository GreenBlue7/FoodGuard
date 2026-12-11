<script setup lang="ts">
import { computed, nextTick, onMounted, ref, shallowRef } from 'vue'
import { inspectionApi } from '@/api/inspection'
import InspectionImageSource from './InspectionImageSource.vue'
import InputCheckNotice from './InputCheckNotice.vue'
import BaseBadge from '@/components/ui/BaseBadge.vue'
import BaseIcon from '@/components/ui/BaseIcon.vue'
import type { IconName } from '@/components/ui/icon-names'
import type {
  CaseRef,
  Finding,
  ImageInspectionResult,
  ImageLocation,
  InspectionImageInfo, LawRef,
} from '@/types/inspection'
import { inputCheckOf } from '@/utils/inputCheck'
import FindingEvidence from '@/components/result/FindingEvidence.vue'

const props = defineProps<{
  jobId: string
  findings: Finding[]
}>()
const result = shallowRef<ImageInspectionResult | null>(null)
const loadFailed = ref(false)
const selection = shallowRef<ImageLocation | null>(null)
const imageResults = ref<HTMLElement | null>(null)
// Same tones and icons as the text result (BaseBadge, utils/verdict): red violation, orange review,
// gray hold, emerald approved. border and badge color the boxes drawn on the image
const marks: Record<
  'VIOLATION' | 'REVIEW' | 'HOLD' | 'APPROVED',
  {
    label: string
    tone: 'red' | 'orange' | 'gray' | 'emerald'
    icon: IconName
    border: string
    badge: string
  }
> = {
  VIOLATION: {
    label: '위반',
    tone: 'red',
    icon: 'x',
    border: 'border-red-600',
    badge: 'bg-red-700',
  },
  REVIEW: {
    label: '검토 필요',
    tone: 'orange',
    icon: 'alert',
    border: 'border-orange-500',
    badge: 'bg-orange-700',
  },
  HOLD: {
    label: '판단 보류',
    tone: 'gray',
    icon: 'help',
    border: 'border-ink-600',
    badge: 'bg-ink-700',
  },
  APPROVED: {
    label: '인정 기능성 범위',
    tone: 'emerald',
    icon: 'check',
    border: 'border-emerald-600',
    badge: 'bg-emerald-700',
  },
}

const inputCheck = computed(() =>
  result.value ? inputCheckOf(result.value.results.map((item) => item.reason)) : null,
)
// A non-food ad was not judged: its REVIEW marks are placeholders, so no list items or boxes
const notJudged = computed(() => inputCheck.value?.kind === 'NOT_FOOD')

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
      lawRefs: LawRef[]
      cases: CaseRef[]
    }
  >()
  if (notJudged.value) return []
  const sentences = new Map(result.value?.sentences.map(({ id, text }) => [id, text]))
  for (const [index, finding] of (result.value?.results ?? []).entries()) {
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
        lawRefs: props.findings[index]?.lawRefs ?? [],
        cases: props.findings[index]?.cases ?? []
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

// Number badges sit just outside the box's left edge, level with its top, so they do not cover the text.
// When the box starts at the left edge of the image there is no room (the frame clips it), so they go to the right
function badgeOnRight(image: InspectionImageInfo, box: ImageLocation['box']) {
  return box[0] < image.width * 0.04
}

onMounted(load)
</script>

<template>
  <div v-if="loadFailed" class="card flex flex-col items-start gap-3 p-6">
    <p role="alert" class="text-ink-900">이미지 결과를 불러오지 못했습니다.</p>
    <button
      type="button"
      class="inline-flex items-center gap-2 rounded-full border border-black/10 bg-white px-5 py-2.5 text-sm text-ink-900 transition-colors duration-200 hover:border-black/20"
      @click="load"
    >
      <BaseIcon name="refresh" :size="14" />
      다시 불러오기
    </button>
  </div>
  <p v-else-if="!result" role="status" class="card p-6 text-sm text-ink-700">
    이미지 결과를 불러오는 중…
  </p>
  <template v-else>
    <InputCheckNotice v-if="inputCheck" :notice="inputCheck" />
    <!-- Same informational style as the product info note on the summary card -->
    <p
      v-if="result.unreadRegions.length"
      class="flex items-start gap-2 rounded-2xl bg-black/[0.04] px-4 py-3 text-sm text-ink-700"
    >
      <BaseIcon name="info" :size="16" class="mt-0.5 shrink-0" />
      회색으로 표시된 {{ result.unreadRegions.length }}개 구간은 글자를 읽지 못해 판정하지
      못했습니다.
    </p>
    <!-- Images 3 : findings 2. The findings panel stays in view and scrolls on its own -->
    <div class="grid min-w-0 gap-5 lg:grid-cols-[minmax(0,3fr)_minmax(20rem,2fr)]">
      <section
        aria-labelledby="image-findings-title"
        class="card flex flex-col overflow-hidden lg:sticky lg:top-6 lg:col-start-2 lg:row-start-1 lg:max-h-[calc(100vh-3rem)] lg:self-start"
      >
        <div class="space-y-3 p-6 [scrollbar-width:thin] lg:overflow-y-auto">
          <h2 id="image-findings-title" class="text-xl text-ink-900">
            {{ findings.length ? `판정 ${findings.length}건` : '판정 결과' }}
          </h2>
          <p
            v-if="notJudged"
            class="flex items-center gap-2 rounded-2xl border border-black/10 bg-black/[0.04] px-4 py-3 text-sm text-ink-700"
          >
            <BaseIcon name="minus" :size="16" />
            판정하지 않음
          </p>
          <p
            v-else-if="!findings.length"
            class="flex items-center gap-2 rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700"
          >
            <BaseIcon name="check" :size="16" />
            검토 필요 항목 없음
          </p>
          <!-- Each item follows FindingCard on the text result: badge, quoted text, reason,
             suggestion box, and a round button that shows the location -->
          <ol class="divide-y divide-black/10">
            <li v-for="finding in findings" :key="finding.number" class="flex flex-col gap-3 py-4">
              <div class="flex items-start justify-between gap-3">
                <div class="flex flex-wrap items-center gap-2 pt-1.5">
                  <span
                    class="flex size-5 items-center justify-center rounded-full text-xs font-semibold text-white"
                    :class="marks[finding.mark].badge"
                    >{{ finding.number }}</span
                  >
                  <BaseBadge :tone="marks[finding.mark].tone">
                    <BaseIcon :name="marks[finding.mark].icon" :size="12" />
                    {{ marks[finding.mark].label }}
                  </BaseBadge>
                </div>
                <button
                  v-if="finding.locations[0]"
                  type="button"
                  title="이미지에서 보기"
                  class="flex size-9 shrink-0 items-center justify-center rounded-full bg-white text-ink-700 shadow-sm ring-1 ring-black/5 transition-colors duration-200 hover:bg-primary hover:text-white"
                  @click="jumpTo(finding.locations[0])"
                >
                  <BaseIcon name="eye" :size="16" />
                  <span class="sr-only">{{ finding.number }}번 문구를 이미지에서 보기</span>
                </button>
              </div>
              <p v-if="finding.text" class="break-words text-ink-900">“{{ finding.text }}”</p>
              <p class="text-sm leading-relaxed text-ink-700">{{ finding.reason }}</p>
              <div
                v-if="finding.revision?.trim()"
                class="rounded-2xl bg-black/[0.03] px-4 py-3 text-sm"
              >
                <p class="text-xs text-ink-600">수정 제안</p>
                <p class="mt-1 break-words text-ink-900">“{{ finding.revision.trim() }}”</p>
              </div>
              <div v-if="finding.locations.length > 1" class="flex flex-wrap items-center gap-2">
                <span class="text-sm text-ink-600"
                  >같은 문구가 {{ finding.locations.length }}곳에 있습니다.</span
                >
                <button
                  v-for="(location, index) in finding.locations"
                  :key="index"
                  type="button"
                  :aria-label="`${finding.number}번 문구 위치 ${index + 1}`"
                  class="rounded-full border border-black/10 bg-white px-3.5 py-1.5 text-xs text-ink-700 transition-colors duration-200 hover:border-black/20"
                  @click="jumpTo(location)"
                >
                  <!-- Prefix the image only when several images were uploaded -->
                  {{ result.images.length > 1 ? `${imageLabel(location.image)} ` : '' }}위치
                  {{ index + 1 }}
                </button>
              </div>
              <FindingEvidence :law-refs="finding.lawRefs" :cases="finding.cases" />
            </li>
          </ol>
        </div>
      </section>
      <section
        ref="imageResults"
        aria-label="검사한 이미지"
        class="min-w-0 space-y-5 lg:col-start-1 lg:row-start-1"
      >
        <figure v-for="image in result.images" :key="image.index" class="space-y-2">
          <figcaption class="text-sm text-ink-700">{{ imageLabel(image.index) }}</figcaption>
          <div class="overflow-hidden rounded-2xl border border-black/10 bg-white">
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
                      class="absolute top-0 flex size-5 items-center justify-center rounded-full text-xs font-semibold text-white ring-1 ring-white"
                      :class="[
                        marks[finding.mark].badge,
                        badgeOnRight(image, location.box) ? 'left-full ml-1' : 'right-full mr-1',
                      ]"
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
