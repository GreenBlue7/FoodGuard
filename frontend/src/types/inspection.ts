// 제품 종류. UNDETERMINED는 2a 흐름의 "판단 보류"
export type ProductType = 'HEALTH_FUNCTIONAL' | 'FUNCTIONAL_GENERAL' | 'GENERAL' | 'UNDETERMINED'
export type ProductStatus = 'ACTIVE' | 'DISCONTINUED' | 'EXPORT_ONLY'

export interface Product {
  id: string
  name: string
  manufacturer: string
  reportNo: string | null // 신고번호. 일반식품은 없을 수 있음
  type: ProductType
  approvedFunctions: string[] // 식약처 인정 기능성. 건기식이 아니면 빈 배열
  status: ProductStatus | null // 현재 식약처 제품 데이터에 판매 상태가 없어 백엔드는 null로 보냄
}

// 2a 흐름에서 사용자가 고른 답
export type ProductTypeAnswer = 'HEALTH_FUNCTIONAL' | 'FUNCTIONAL_GENERAL' | 'GENERAL' | 'UNKNOWN'

export interface InspectionRequest {
  productIds: string[] // 후보 없음 흐름이면 빈 배열
  productTypeAnswer?: ProductTypeAnswer
  adText: string
}

export type JobStatus = 'PENDING' | 'RUNNING' | 'DONE' | 'FAILED' | 'TIMEOUT'

// 제품 종류를 어디서 알았는지
// - MFDS: 식약처 데이터 (제품을 선택함)
// - USER_DECLARED: 2a에서 판매자가 "일반식품"이라고 답함 → 일반식품 기준으로 검사
//   (화면: "판매자가 선택한 제품 종류(일반식품)로 검사했습니다")
// - UNVERIFIED: 확인 못 함(판단 보류). 2a 답이 모름 / 기능성 표시 일반식품 / 신고번호 없는 건기식
//   (화면: "제품 정보를 확인하지 못해 제품 종류를 특정하지 않고 검사했습니다")
export type ProductInfoSource = 'MFDS' | 'USER_DECLARED' | 'UNVERIFIED'

export interface InspectionJob {
  inspectionKind?: 'IMAGE'
  failureMessage?: string | null
  productSnapshot?: { judgeProduct?: { names?: string[] } }
  jobId: string
  status: JobStatus
  createdAt: string // ISO 8601 형식
  request: InspectionRequest // 검사에 쓴 요청. 결과 화면의 원문 표시와 재시도에 사용
  productInfoSource: ProductInfoSource
  layer1: Layer1Result | InputValidationResult | null // RUNNING 중에도 올 수 있음
  layer2: Layer2Result | null // DONE일 때만
}

type ImageBox = [number, number, number, number]
export type ImageLocation = { image: number; box: ImageBox }

export interface InspectionImageInfo {
  index: number
  width: number
  height: number
  renderedPage?: string
}

interface ImageInspectionFields<Reference> {
  results: {
    sentenceIds: string[]
    mark: 'VIOLATION' | 'REVIEW' | 'HOLD' | 'APPROVED' | null
    number: number | null
    reason: string
    revision: string | null
    locations: (Reference & { box: ImageBox })[]
  }[]
  sentences: { id: string; text: string }[]
  excludedLines: (Reference & { box: ImageBox; text: string; reason: string })[]
  unreadRegions: (Reference & { top: number; bottom: number })[]
}

export type ImageInspectionResult = ImageInspectionFields<{ image: number }> & {
  images: InspectionImageInfo[]
}

export type LegacyImageInspectionResult = ImageInspectionFields<{ page: number }> & {
  pages: { index: number; width: number; height: number; image: string }[]
}

// 원문 안의 위치
// 단위는 유니코드 코드 포인트, end는 미포함(exclusive)
export interface TextRange {
  start: number
  end: number
}

export interface Layer1Item {
  ruleId: string
  label: string // 예: "의약품 아님 고지 문구"
  found: boolean
  range: TextRange | null // found가 true일 때 원문 위치
}

export interface Layer1Result {
  kind?: 'MANDATORY_PHRASES'
  appliedProductType: ProductType // 어떤 규칙 세트를 적용했는지
  // 빈 배열이면 확인할 필수 문구가 없는 제품 종류
  items: Layer1Item[]
  allPassed: boolean
}

export interface Sentence {
  index: number
  text: string
  range: TextRange
  isMandatory: boolean // 의무 문구라서 판정 대상에서 제외
}

// HOLD: 판단 보류. 제품 종류를 몰라서 기능성 표현을 판정하지 못한 문장
// (judge 모드 C에서 제품 종류가 UNKNOWN일 때 나옴)
export type Verdict = 'VIOLATION' | 'REVIEW' | 'OK' | 'HOLD'

export interface LawRef {
  id: string
  title: string // 예: "식품 등의 표시·광고에 관한 법률"
  article: string // 예: "제8조 제1항 제1호"
  text: string // 조문 요지. 판정엔진이 아직 주지 않아 빈 문자열일 수 있음
}

export interface CaseRef {
  id: string
  year: number
  excerpt: string // 적발된 문구
  source: string // 출처 이름(예: "식약처 보도자료 2024-03") 또는 원문 URL
}

export interface Finding {
  id: string
  verdict: Verdict
  sentenceIndexes: number[] // 길이 2 이상이면 여러 문장에 걸친 위반
  reason: string
  lawRefs: LawRef[]
  cases: CaseRef[] // 비어 있을 수 있음
  isTestimonial: boolean | null // 후기 형식 문장 여부. null이면 판정엔진이 알려 주지 않음
  // Rewritten ad text suggested by the judge, already re-judged by it (judge #32).
  // Empty or null when there is no suggestion (OK, HOLD, or the rewrite did not pass)
  revision: string | null
}

export interface Layer2Result {
  sentences: Sentence[]
  findings: Finding[]
  model: string // 예: "gemini-2.5-pro"
  dataAsOf: string | null // 판단 기준일 YYYY-MM-DD. 사례 DB가 비어 있으면 null
  judgedAt: string // ISO 8601 형식
}

export interface InspectionHistoryPage {
  items: InspectionHistoryItem[]
  page: number // 0부터 시작, 화면 번호는 1부터(변환은 composable에서)
  size: number
  totalElements: number
  totalPages: number
}

export interface InspectionHistoryItem {
  jobId: string
  status: JobStatus
  productName: string | null
  adTextPreview: string
  createdAt: string
  countsAvailable: boolean
  violationCount: number | null
  reviewCount: number | null
  dataAsOf: string | null
  previousJobId: string | null
}

// New layer1: request readiness only. Legacy phrase-check results remain readable.
export interface InputValidationResult {
  kind: 'INPUT_VALIDATION'
  status: 'PASSED' | 'REJECTED'
  checkedAt: string
  characterCount: number | null
  maxCharacters: number
  checks: { code: string; label: string; passed: boolean }[]
  notices: string[]
}
