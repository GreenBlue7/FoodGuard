import type {
  InspectionJob,
  ImageInspectionResult,
  LegacyImageInspectionResult,
  InspectionRequest,
  Product,
  InspectionHistoryPage,
} from '@/types/inspection'
import { request } from './http'

// 모두 상대 경로로 부르고, 백엔드 주소는 코드에 두지 않음
// 개발 서버는 vite.config.ts의 프록시가, 운영 환경은 nginx가 /api를 백엔드로 넘긴다
const ENDPOINTS = {
  products: '/api/products', // GET ?query= --> Product[]
  // POST InspectionRequest --> { jobId }
  // GET ?page=&size= --> InspectionHistoryPage
  inspections: '/api/inspections',
  inspection: (jobId: string) => `/api/inspections/${encodeURIComponent(jobId)}`, // GET → InspectionJob
}

// 화면 컴포넌트는 이 인터페이스로만 API를 호출
export interface InspectionApi {
  searchProducts(query: string): Promise<Product[]>
  createInspection(req: InspectionRequest): Promise<{ jobId: string }>
  createImage(req: Omit<InspectionRequest, 'adText'>, images: File[]): Promise<{ jobId: string }>
  getImageResult(jobId: string): Promise<ImageInspectionResult>
  getOriginalImage(jobId: string, position: number): Promise<Blob>
  createBatch(items: InspectionRequest[]): Promise<{ items: { index: number; jobId: string }[] }>
  // 없는 jobId면 NotFoundError(./errors)로 reject
  getJob(jobId: string): Promise<InspectionJob>
  // page는 0부터, 백엔드에서 음수는 0, size는 1-50으로 보정
  getHistory(page: number, size: number): Promise<InspectionHistoryPage>
  getReport(jobId: string): Promise<string>
  // Re-inspects edited ad text with the same product as the previous job. Creates a new job
  reinspect(jobId: string, adText: string): Promise<{ jobId: string; previousJobId: string }>
}

export const inspectionApi: InspectionApi = {
  searchProducts(query) {
    return request<Product[]>(`${ENDPOINTS.products}?${new URLSearchParams({ query })}`)
  },
  createInspection(req) {
    return request<{ jobId: string }>(ENDPOINTS.inspections, { method: 'POST', body: req })
  },
  createImage(req, images) {
    const body = new FormData()
    body.append('request', JSON.stringify(req))
    for (const image of images) body.append('images', image)
    return request<{ jobId: string }>(`${ENDPOINTS.inspections}/image`, { method: 'POST', body })
  },
  async getImageResult(jobId) {
    const result = await request<ImageInspectionResult | LegacyImageInspectionResult>(
      `${ENDPOINTS.inspection(jobId)}/image-result`,
    )
    if ('images' in result) return result
    // Earlier results contain pre-rendered pages; their upload bytes were already discarded.
    return {
      images: result.pages.map(({ index, width, height, image }) => ({
        index,
        width,
        height,
        renderedPage: image,
      })),
      sentences: result.sentences,
      results: result.results.map((finding) => ({
        ...finding,
        locations: finding.locations.map(({ page, box }) => ({ image: page, box })),
      })),
      excludedLines: result.excludedLines.map(({ page, ...line }) => ({ ...line, image: page })),
      unreadRegions: result.unreadRegions.map(({ page, ...region }) => ({
        ...region,
        image: page,
      })),
    }
  },
  getOriginalImage(jobId, position) {
    return request<Blob>(`${ENDPOINTS.inspection(jobId)}/images/${position}`, {
      responseType: 'image',
    })
  },
  createBatch(items) {
    return request<{ items: { index: number; jobId: string }[] }>(
      `${ENDPOINTS.inspections}/batch`,
      {
        method: 'POST',
        body: { items },
      },
    )
  },
  getJob(jobId) {
    return request<InspectionJob>(ENDPOINTS.inspection(jobId))
  },
  getHistory(page, size) {
    const query = new URLSearchParams({ page: String(page), size: String(size) })
    return request<InspectionHistoryPage>(`${ENDPOINTS.inspections}?${query}`)
  },
  getReport(jobId) {
    return request<string>(`${ENDPOINTS.inspection(jobId)}/report`, { responseType: 'html' })
  },
  reinspect(jobId, adText) {
    return request<{ jobId: string; previousJobId: string }>(
      `${ENDPOINTS.inspection(jobId)}/reinspections`,
      { method: 'POST', body: { adText } },
    )
  },
}
