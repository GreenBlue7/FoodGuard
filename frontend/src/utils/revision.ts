import type { Finding, Sentence, TextRange } from '@/types/inspection'

interface Replacement {
  range: TextRange // Code point offsets in the original ad text
  text: string
}

// A suggestion is applied only when it targets exactly one sentence.
// For findings that span several sentences it is unclear which part the rewrite replaces
// (the backend recommendation API skips them for the same reason)
function replacementsOf(
  sentences: readonly Sentence[],
  findings: readonly Finding[],
): Replacement[] {
  const sentenceByIndex = new Map(sentences.map((sentence) => [sentence.index, sentence]))
  return findings.flatMap((finding) => {
    const revision = finding.revision?.trim()
    const [sentenceIndex] = finding.sentenceIndexes
    if (!revision || finding.sentenceIndexes.length !== 1 || sentenceIndex === undefined) return []
    const sentence = sentenceByIndex.get(sentenceIndex)
    return sentence ? [{ range: sentence.range, text: revision }] : []
  })
}

// Returns the ad text with every applicable suggestion applied, and how many were applied.
// Replacements run from the end of the text so the offsets of earlier sentences stay valid.
// When two suggestions target the same sentence, only the first one reached is kept
export function applyRevisions(
  adText: string,
  sentences: readonly Sentence[],
  findings: readonly Finding[],
): { text: string; appliedCount: number } {
  const chars = Array.from(adText)
  const byStartDescending = replacementsOf(sentences, findings).sort(
    (a, b) => b.range.start - a.range.start,
  )
  let untouchedEnd = chars.length // Everything from here on has already been replaced
  let appliedCount = 0
  for (const { range, text } of byStartDescending) {
    if (range.start < 0 || range.end <= range.start || range.end > untouchedEnd) continue
    chars.splice(range.start, range.end - range.start, text)
    untouchedEnd = range.start
    appliedCount++
  }
  return { text: chars.join(''), appliedCount }
}
