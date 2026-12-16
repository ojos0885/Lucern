import { apiRequest } from '@/shared/api/typed-client'
import { courseParams, type Schema, type Scope } from './api'

export type Paper = Schema['PaperView']
export type Index = Schema['PaperIndex']
export type Count = Schema['PaperCount']
export type Part = Schema['PaperItem']
export type Region = Schema['PaperRegion']
export type Origin = Schema['PaperOrigin']
export type ChapterWeight = Schema['ChapterScoreWeight']
export type DiagnosticReport = Schema['ExamDiagnosticReport']
export type ExamPlaybook = Schema['ExamPlaybook']
export type PlaybookChapter = Schema['PlaybookChapter']
export type PlaybookAnchor = Schema['PlaybookAnchor']
export type RecognitionRule = Schema['RecognitionRule']
export type SopTemplate = Schema['SopTemplate']
export type RecognitionDrill = Schema['RecognitionDrillItem']
export type PaperTarget = { id: string; item?: string; version?: number }

export function listPapers(scope: Scope, signal: AbortSignal, language?: 'zh' | 'en') {
  return apiRequest('get', '/api/courses/{course_id}/study/papers', {
    ...courseParams(scope),
    signal,
    cache: 'no-store',
    ...(language ? { query: { language } } : {}),
  })
}

export function previewPaper(scope: Scope, file: Count, language: 'en' | 'zh', signal: AbortSignal) {
  return apiRequest('post', '/api/courses/{course_id}/study/papers/preview', {
    ...courseParams(scope),
    signal,
    timeoutMs: 90_000,
    body: { material_id: file.material_id, revision: file.revision, language },
  })
}

function paperParams(scope: Scope, id: string) {
  const { workspaceId, path } = courseParams(scope)
  return { workspaceId, path: { ...path, material_id: id } }
}

export function original(scope: Scope, target: PaperTarget, signal?: AbortSignal) {
  return apiRequest('get', '/api/courses/{course_id}/study/papers/{material_id}', {
    ...paperParams(scope, target.id),
    signal,
    cache: 'no-store',
    ...(target.version ? { query: { version: target.version } } : {}),
  })
}

export function publishPaper(scope: Scope, id: string, body: Schema['ConfirmPaper']) {
  return apiRequest('put', '/api/courses/{course_id}/study/papers/{material_id}', {
    ...paperParams(scope, id),
    body,
    timeoutMs: 60_000,
  })
}
