import { onScopeDispose, ref, toValue, watch, type MaybeRefOrGetter } from 'vue'

// Seconds since startedAt (ISO 8601), ticking once a second while active.
// Based on the server's submission time, so the count continues after a page reload.
// Clamped at 0 because the client clock can run slightly behind the server's
export function useElapsedSeconds(
  startedAt: MaybeRefOrGetter<string | null | undefined>,
  active: MaybeRefOrGetter<boolean>,
) {
  const seconds = ref(0)
  let timer: ReturnType<typeof setInterval> | undefined

  function update() {
    const start = Date.parse(toValue(startedAt) ?? '')
    seconds.value = Number.isNaN(start) ? 0 : Math.max(0, Math.floor((Date.now() - start) / 1000))
  }

  watch(
    () => [toValue(startedAt), toValue(active)] as const,
    ([, isActive]) => {
      clearInterval(timer)
      update()
      if (isActive) timer = setInterval(update, 1000)
    },
    { immediate: true },
  )
  onScopeDispose(() => clearInterval(timer))

  return seconds
}

export function formatDuration(totalSeconds: number): string {
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60
  return minutes > 0 ? `${minutes}분 ${seconds}초` : `${seconds}초`
}
