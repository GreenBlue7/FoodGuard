// The judge's input check (judge/app/input_check.py) reports its outcome only through result reasons:
// - Not a food ad: every sentence gets HOLD (shown as REVIEW) with NOT_FOOD_REASON
// - Another product's ad: the evidence sentences get a note, either as the whole reason (was OK)
//   or appended to the existing reason after "참고: " (was VIOLATION or REVIEW)
const NOT_FOOD_PREFIX = '식품 광고가 아닌 것으로 보여 판정하지 않았습니다'
// Lazy groups stop at the literal ")이 아닌" / ")의 광고", so names that contain parentheses still match
const MISMATCH_PATTERN = /선택한 제품\((.+?)\)이 아닌 다른 제품\((.+?)\)의 광고로 보입니다/

export type InputCheckNotice =
  | { kind: 'NOT_FOOD' }
  | { kind: 'MISMATCH'; chosenProduct: string; adProduct: string }

export function inputCheckOf(reasons: readonly string[]): InputCheckNotice | null {
  if (reasons.length > 0 && reasons.every((reason) => reason.startsWith(NOT_FOOD_PREFIX))) {
    return { kind: 'NOT_FOOD' }
  }
  for (const reason of reasons) {
    const [, chosenProduct, adProduct] = MISMATCH_PATTERN.exec(reason) ?? []
    if (chosenProduct && adProduct) return { kind: 'MISMATCH', chosenProduct, adProduct }
  }
  return null
}
