<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { inspectionApi } from '@/api/inspection'
import { ApiError } from '@/api/errors'

const props = defineProps<{ jobId: string }>()
const html = ref<string | null>(null)
const downloadUrl = ref<string | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)
const frame = ref<HTMLIFrameElement | null>(null)
// Height reported by the report document. Until it arrives the frame uses a fixed fallback height
const frameHeight = ref<number | null>(null)
let generation = 0

function releaseDownload() {
  if (downloadUrl.value !== null) URL.revokeObjectURL(downloadUrl.value)
  downloadUrl.value = null
}

watch(
  () => props.jobId,
  async (jobId) => {
    const current = ++generation
    releaseDownload()
    html.value = null
    frameHeight.value = null
    error.value = null
    loading.value = true
    try {
      const reportHtml = await inspectionApi.getReport(jobId)
      if (current !== generation) return
      html.value = reportHtml
      downloadUrl.value = URL.createObjectURL(
        new Blob([reportHtml], { type: 'text/html;charset=utf-8' }),
      )
    } catch (cause) {
      if (current !== generation) return
      error.value =
        cause instanceof ApiError && cause.status === 409
          ? '완료된 검사만 리포트로 제공할 수 있습니다.'
          : cause instanceof ApiError && cause.status === 422
            ? '저장된 판정 정보가 부족해 리포트를 만들지 못했습니다.'
            : '리포트를 불러오지 못했습니다. 검사 결과로 돌아가 다시 시도해 주세요.'
    } finally {
      if (current === generation) loading.value = false
    }
  },
  { immediate: true },
)

// The report runs in a sandboxed srcdoc frame whose origin is opaque, so messages are sent to '*'
// and incoming ones are trusted only when they come from this frame's window.
// Protocol (see backend report/report.html): embed -> report hides its toolbar and sends its height,
// print -> report opens the print dialog
function postToReport(type: 'foodguard-report-embed' | 'foodguard-report-print') {
  frame.value?.contentWindow?.postMessage({ type }, '*')
}

function onReportMessage(event: MessageEvent) {
  if (event.source !== frame.value?.contentWindow) return
  const data: unknown = event.data
  if (
    data !== null &&
    typeof data === 'object' &&
    'type' in data &&
    data.type === 'foodguard-report-height' &&
    'height' in data &&
    typeof data.height === 'number'
  ) {
    frameHeight.value = Math.ceil(data.height)
  }
}

onMounted(() => window.addEventListener('message', onReportMessage))

onBeforeUnmount(() => {
  generation++
  releaseDownload()
  window.removeEventListener('message', onReportMessage)
})
</script>

<template>
  <div class="flex flex-col gap-5">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <h1 class="text-5xl tracking-tight text-ink-900">검수 리포트</h1>
      <div class="flex flex-wrap items-center gap-2">
        <RouterLink
          :to="{ name: 'inspection-result', params: { jobId: props.jobId } }"
          class="rounded-full border border-black/10 bg-white px-5 py-2.5 text-sm text-ink-900 transition-colors hover:border-black/20"
        >
          검사 결과로 돌아가기
        </RouterLink>
        <template v-if="html && downloadUrl">
          <a
            :href="downloadUrl"
            :download="`foodguard-inspection-${props.jobId}.html`"
            class="rounded-full border border-black/10 bg-white px-5 py-2.5 text-sm text-ink-900 transition-colors hover:border-black/20"
          >
            HTML 파일 저장
          </a>
          <button
            type="button"
            class="rounded-full bg-primary px-5 py-2.5 text-sm text-white transition-opacity hover:opacity-90"
            @click="postToReport('foodguard-report-print')"
          >
            인쇄 / PDF 저장
          </button>
        </template>
      </div>
    </div>
    <p v-if="loading" role="status" class="card p-6 text-sm text-ink-700">리포트를 불러오는 중…</p>
    <p v-else-if="error" role="alert" class="card p-6 text-sm text-red-700">{{ error }}</p>
    <div v-else-if="html" class="card overflow-hidden p-4">
      <iframe
        ref="frame"
        :srcdoc="html"
        title="검수 리포트 미리보기"
        sandbox="allow-scripts allow-modals allow-popups allow-popups-to-escape-sandbox"
        class="block w-full"
        :style="{ height: frameHeight === null ? '70vh' : `${frameHeight}px` }"
        @load="postToReport('foodguard-report-embed')"
      />
    </div>
  </div>
</template>
