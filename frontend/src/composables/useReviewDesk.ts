/**
 * 生产审查台共享状态（模块级单例）。
 *
 * 并发提交安全：
 * - 每次提交持有一个单调 token；只有「当前编辑区对应」的那次答复可以写入当前结果区。
 * - 清空只把当前结果区与活跃 token 置空，不取消在途请求、不影响后端已落库的审查。
 * - 晚到的旧答复只进入审查记录列表，并给出错位提示，绝不占用当前审查区。
 */
import { computed, ref } from 'vue'
import {
  adoptReview as apiAdopt,
  confirmTodoMark as apiConfirm,
  extractAnnotations as apiExtract,
  fetchDeskState,
  fetchReviewDetail,
  setReviewPriority as apiPriority,
  submitReviewRun,
  verifyTodoLine as apiVerifyLine,
  type DeskReview,
  type DeskState,
  type ExtractResult,
  type Priority,
  type TodoItem,
} from '@/api/reviewDesk'

const EMPTY_STATE: DeskState = { reviews: [], todo: [], improvements: [], files: [], next_todo: null }

const state = ref<DeskState>({ ...EMPTY_STATE })
const loading = ref(false)
const error = ref('')

/** 当前编辑区最近一次提交对应的完整审查记录（只允许活跃提交写入）。 */
const currentRecord = ref<DeskReview | null>(null)
/** 旧答复晚到、被挡在当前区之外时的提示。 */
const staleNotice = ref('')
/** 在途提交数（仅用于按钮旁的轻量状态，不用于禁用按钮）。 */
const pendingCount = ref(0)
/** 最近一次提交的客户端 ID，便于排查并发。 */
const lastClientSubmitId = ref('')

let activeToken = 0
let pollTimer: number | null = null
let focusBound = false
const extractionKeys = new Map<string, string>()

function loadExtractionKey(reviewNo: string): string {
  const cached = extractionKeys.get(reviewNo)
  if (cached) return cached
  let key = ''
  try {
    const raw = window.localStorage.getItem(`review-desk:extract-key:${reviewNo}`)
    if (raw) key = raw
  } catch {
    // localStorage 不可用时退化为内存键
  }
  if (!key) {
    key = `ext-${reviewNo.replace(/[^A-Za-z0-9_-]/g, '')}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`
    try {
      window.localStorage.setItem(`review-desk:extract-key:${reviewNo}`, key)
    } catch {
      // 忽略持久化失败
    }
  }
  extractionKeys.set(reviewNo, key)
  return key
}

async function refresh(silent = false): Promise<void> {
  if (!silent) loading.value = true
  try {
    state.value = await fetchDeskState()
    error.value = ''
  } catch (e) {
    if (!silent) error.value = e instanceof Error ? e.message : '审查台数据读取失败'
  } finally {
    if (!silent) loading.value = false
  }
}

function startDeskSync(): void {
  if (pollTimer === null) {
    void refresh(true)
    pollTimer = window.setInterval(() => {
      void refresh(true)
    }, 2500)
  }
  if (!focusBound && typeof window !== 'undefined') {
    focusBound = true
    window.addEventListener('focus', () => void refresh(true))
    window.addEventListener('storage', (e) => {
      if (e.key && e.key.startsWith('review-desk:')) void refresh(true)
    })
  }
}

/**
 * 提交一次审查。永不因上一次在途而阻塞本次点击：
 * 按钮是否可点只取决于编辑区是否有内容。
 */
async function submit(input: {
  code: string
  filePath: string
  language: string
  versionLabel?: string
  priority?: Priority
}): Promise<DeskReview> {
  const token = ++activeToken
  const clientSubmitId =
    typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID()
      : `submit-${Date.now()}-${Math.random().toString(36).slice(2)}`
  lastClientSubmitId.value = clientSubmitId
  pendingCount.value += 1
  staleNotice.value = ''
  error.value = ''
  try {
    const record = await submitReviewRun({
      code: input.code,
      file_path: input.filePath,
      language: input.language,
      version_label: input.versionLabel,
      priority: input.priority,
      client_submit_id: clientSubmitId,
    })
    await refresh(true)
    if (token === activeToken) {
      currentRecord.value = record
    } else {
      // 答复到达时用户已经清空/转向另一份草稿：旧结果只进记录列表。
      staleNotice.value =
        `旧审查 ${record.review_no}（${record.file_path}${record.version_label ? ' · ' + record.version_label : ''}）的答复刚到达，已按原编号存入审查记录，未占用当前审查区。`
    }
    return record
  } catch (e) {
    if (token === activeToken) {
      error.value = e instanceof Error ? e.message : '审查执行失败'
    }
    throw e
  } finally {
    pendingCount.value = Math.max(0, pendingCount.value - 1)
  }
}

/** 清空只影响当前编辑区与当前结果区；不取消在途请求、不清后端记录。 */
function clearDraftView(): void {
  activeToken += 1
  currentRecord.value = null
  staleNotice.value = ''
  error.value = ''
}

async function reopenReview(reviewNo: string): Promise<DeskReview> {
  const detail = await fetchReviewDetail(reviewNo)
  return detail
}

async function adopt(reviewNo: string, issueNos?: string[]): Promise<ExtractResult> {
  const result = await apiAdopt(reviewNo, issueNos)
  await refresh(true)
  if (currentRecord.value?.review_no === reviewNo) {
    currentRecord.value = await fetchReviewDetail(reviewNo)
  }
  return result.extraction
}

async function extract(reviewNo: string, options: { reuseKey?: boolean; issueNos?: string[] } = {}): Promise<ExtractResult> {
  const key = options.reuseKey === false ? undefined : loadExtractionKey(reviewNo)
  const result = await apiExtract({
    review_no: reviewNo,
    issue_nos: options.issueNos,
    idempotency_key: key,
    source: 'manual',
  })
  await refresh(true)
  return result
}

/** 中断后的重试：复用同一次提取的幂等键，服务端保证只记一次。 */
async function retryExtract(reviewNo: string): Promise<ExtractResult> {
  return extract(reviewNo, { reuseKey: true })
}

async function changePriority(reviewNo: string, priority: Priority): Promise<void> {
  await apiPriority(reviewNo, priority)
  await refresh(true)
  if (currentRecord.value?.review_no === reviewNo) {
    currentRecord.value = await fetchReviewDetail(reviewNo)
  }
}

async function verifyLine(issueNo: string, line?: number): Promise<TodoItem> {
  const result = await apiVerifyLine(issueNo, line)
  await refresh(true)
  return result.item
}

async function confirm(issueNo: string): Promise<void> {
  await apiConfirm(issueNo)
  await refresh(true)
}

const todoItems = computed(() => state.value.todo)
const improvements = computed(() => state.value.improvements)
const reviews = computed(() => state.value.reviews)
const fileGroups = computed(() => state.value.files)
const nextTodo = computed(() => state.value.next_todo)

export function useReviewDesk() {
  return {
    state,
    loading,
    error,
    currentRecord,
    staleNotice,
    pendingCount,
    lastClientSubmitId,
    todoItems,
    improvements,
    reviews,
    fileGroups,
    nextTodo,
    refresh,
    startDeskSync,
    submit,
    clearDraftView,
    reopenReview,
    adopt,
    extract,
    retryExtract,
    changePriority,
    verifyLine,
    confirm,
  }
}
