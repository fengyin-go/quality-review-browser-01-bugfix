/** 生产审查台接口封装：带原编号的审查提交、版次记录、标注待办与改进清单。 */
import { request } from './client'

export type Priority = 1 | 2 | 3

export interface DeskIssue {
  issue_no: string
  seq: number
  rule_id: string
  rule_name: string
  severity: string
  line: number
  code_snippet: string
  message: string
  fix_suggestion?: string
  category?: string
  todo_status?: string | null
  verified_line?: number | null
}

export interface DeskSuggestion {
  issue_no?: string
  rule_id: string
  rule_name: string
  severity: string
  file_path: string
  line: number
  code_snippet: string
  issue: string
  fix_suggestion: string
  estimated_impact: string
  category: string
}

export interface DeskReview {
  review_no: string
  review_id: string
  file_path: string
  file_name: string
  version_no: number
  version_label: string
  language: string
  priority: Priority
  priority_label: string
  adopted: boolean
  adopted_at?: string | null
  created_at: string
  line_count: number
  total_violations: number
  by_severity: Record<string, number>
  extracted_count?: number
  confirmed_count?: number
  content?: string
  issues: DeskIssue[]
  violations?: DeskIssue[]
  fix_suggestions?: DeskSuggestion[]
  file_adopted_review_no?: string | null
  is_file_adopted_version?: boolean
}

export interface ReviewSummary {
  review_no: string
  review_id: string
  file_path: string
  file_name: string
  version_no: number
  version_label: string
  language: string
  priority: Priority
  priority_label: string
  adopted: boolean
  adopted_at?: string | null
  created_at: string
  line_count: number
  total_violations: number
  by_severity: Record<string, number>
  extracted_count: number
  confirmed_count: number
  file_adopted_review_no?: string | null
  is_file_adopted_version?: boolean
}

export type TodoStatus = 'pending' | 'line_verified' | 'confirmed'

export interface TodoItem {
  issue_no: string
  review_no: string
  file_path: string
  file_name: string
  version_no: number
  version_label: string
  priority: Priority
  priority_label: string
  status: TodoStatus
  seq: number
  rule_id: string
  rule_name: string
  severity: string
  line: number
  engine_line: number
  verified_line?: number | null
  engine_line_text: string
  verified_line_text: string
  code_snippet: string
  message: string
  fix_suggestion: string
  idem_key?: string | null
  extract_runs: number
  extracted_at: string
  verified_at?: string | null
  confirmed_at?: string | null
  improvement_no?: string | null
  adopted_version: boolean
  review_created_at: string
}

export interface Improvement {
  improvement_no: string
  issue_no: string
  review_no: string
  file_path: string
  version_label: string
  line: number
  rule_id: string
  rule_name: string
  severity: string
  problem: string
  fix_suggestion: string
  created_at: string
}

export interface FileVersionGroup {
  file_path: string
  file_name: string
  versions: ReviewSummary[]
  adopted_review_no: string | null
  adopted_version_label: string | null
}

export interface DeskState {
  reviews: ReviewSummary[]
  todo: TodoItem[]
  improvements: Improvement[]
  files: FileVersionGroup[]
  next_todo: TodoItem | null
}

export interface ExtractResult {
  ok: boolean
  idempotency_key?: string
  replayed?: boolean
  review_no: string
  source?: string
  created: number
  existing: number
  total: number
  items: TodoItem[]
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body ?? {}) })
  if (!response.ok) {
    const detail = await response.json().catch(() => ({} as { detail?: string }))
    throw new Error(typeof detail.detail === 'string' ? detail.detail : `请求失败（${response.status}）`)
  }
  return (await response.json()) as T
}

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error(`请求失败（${response.status}）`)
  return (await response.json()) as T
}

/** 提交审查走既有 /api/review/run，后端会落库并返回审查编号与问题原编号。 */
export function submitReviewRun(input: {
  code: string
  file_path: string
  language: string
  version_label?: string
  priority?: Priority
  client_submit_id: string
}): Promise<DeskReview> {
  return postJson<DeskReview>('/api/review/run', {
    code: input.code,
    file_path: input.file_path,
    language: input.language,
    version_label: input.version_label || null,
    priority: input.priority ?? null,
    client_submit_id: input.client_submit_id,
  })
}

export function fetchDeskState(): Promise<DeskState> {
  return getJson<DeskState>('/api/review-desk/state')
}

export function fetchReviewDetail(reviewNo: string): Promise<DeskReview> {
  return getJson<DeskReview>(`/api/review-desk/reviews/${encodeURIComponent(reviewNo)}`)
}

export function setReviewPriority(reviewNo: string, priority: Priority): Promise<{ ok: boolean; review: DeskReview }> {
  return postJson(`/api/review-desk/reviews/${encodeURIComponent(reviewNo)}/priority`, { priority })
}

export function adoptReview(reviewNo: string, issueNos?: string[]): Promise<{
  ok: boolean
  review: DeskReview
  extraction: ExtractResult
  todo: TodoItem[]
}> {
  return postJson(`/api/review-desk/reviews/${encodeURIComponent(reviewNo)}/adopt`, {
    issue_nos: issueNos ?? null,
  })
}

export function extractAnnotations(input: {
  review_no: string
  issue_nos?: string[]
  idempotency_key?: string
  source?: string
}): Promise<ExtractResult> {
  return postJson<ExtractResult>('/api/review-desk/extract', {
    review_no: input.review_no,
    issue_nos: input.issue_nos ?? null,
    idempotency_key: input.idempotency_key ?? null,
    source: input.source ?? 'manual',
  })
}

export function verifyTodoLine(issueNo: string, line?: number): Promise<{ ok: boolean; item: TodoItem }> {
  return postJson(`/api/review-desk/todo/${encodeURIComponent(issueNo)}/verify-line`, {
    line: line ?? null,
  })
}

export function confirmTodoMark(issueNo: string): Promise<{
  ok: boolean
  todo: TodoItem
  improvement: Improvement | null
  replayed?: boolean
}> {
  return postJson(`/api/review-desk/todo/${encodeURIComponent(issueNo)}/confirm`, {})
}
