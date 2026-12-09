<template>
  <div v-if="reviewNo" class="modal-backdrop" data-testid="review-detail-modal" @click.self="close">
    <div class="modal review-detail-modal" role="dialog" aria-modal="true" aria-label="审查结果复查">
      <div class="modal-head">
        <div>
          <h3>按原编号复查审查结果</h3>
          <p class="modal-sub" v-if="detail">
            <code data-testid="detail-review-no">{{ detail.review_no }}</code>
            <span data-testid="detail-file-version">{{ detail.file_path }} · {{ detail.version_label }}</span>
            <span class="modal-time">{{ detail.created_at }}</span>
          </p>
        </div>
        <button class="btn ghost" type="button" data-testid="close-detail" @click="close">关闭</button>
      </div>

      <p v-if="loading" class="muted">正在读取该审查编号保存的提交内容与结果…</p>
      <p v-else-if="error" class="error-text">{{ error }}</p>
      <template v-else-if="detail">
        <div class="detail-grid">
          <section class="detail-code-col">
            <h4>提交内容（按版次实际行号保存，共 {{ detail.line_count }} 行）</h4>
            <div class="code-view" data-testid="detail-code">
              <div
                v-for="(line, idx) in codeLines"
                :key="idx"
                class="code-line"
                :class="{ 'code-line-hit': hitLines.has(idx + 1) }"
                :data-line="idx + 1"
              >
                <span class="line-no">{{ idx + 1 }}</span>
                <code>{{ line || ' ' }}</code>
              </div>
            </div>
          </section>
          <section class="detail-issues-col">
            <h4>审查问题（原编号与待办一一对应）</h4>
            <article
              v-for="issue in detail.issues"
              :key="issue.issue_no"
              class="detail-issue"
              data-testid="detail-issue"
              :data-issue-no="issue.issue_no"
              :data-line="issue.line"
            >
              <div class="detail-issue-head">
                <code class="issue-no-tag" data-testid="detail-issue-no">{{ issue.issue_no }}</code>
                <span class="severity-badge" :style="{ background: severityColor(issue.severity) }">{{ issue.severity }}</span>
                <strong>{{ issue.rule_name }}</strong>
                <code>{{ issue.rule_id }}</code>
                <span class="line-tag" data-testid="detail-issue-line">第 {{ issue.line }} 行</span>
              </div>
              <p class="detail-msg">{{ issue.message }}</p>
              <pre v-if="issue.code_snippet" class="detail-snippet">{{ issue.code_snippet }}</pre>
              <p v-if="issue.todo_status" class="todo-state-line">
                标注待办状态：{{ statusText(issue.todo_status) }}
                <span v-if="issue.verified_line"> · 核对行号 第 {{ issue.verified_line }} 行</span>
              </p>
            </article>
            <p v-if="!detail.issues.length" class="muted">该版次未发现规则问题。</p>
          </section>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useReviewDesk } from '@/composables/useReviewDesk'
import { SEVERITY_COLORS } from '@/domain/severityGrading'
import type { DeskReview } from '@/api/reviewDesk'

const props = defineProps<{ reviewNo: string | null }>()
const emit = defineEmits<{ (e: 'close'): void }>()

const desk = useReviewDesk()
const detail = ref<DeskReview | null>(null)
const loading = ref(false)
const error = ref('')

const codeLines = computed(() => (detail.value?.content ?? '').split('\n'))
const hitLines = computed(() => new Set((detail.value?.issues ?? []).map((i) => i.line)))

function severityColor(sev: string): string {
  return SEVERITY_COLORS[sev as keyof typeof SEVERITY_COLORS] ?? '#64748b'
}

function statusText(status: string): string {
  return { pending: '待核对行号', line_verified: '行号已核对', confirmed: '已确认入改进清单' }[status] ?? status
}

function close() {
  emit('close')
}

watch(
  () => props.reviewNo,
  async (no) => {
    detail.value = null
    error.value = ''
    if (!no) return
    loading.value = true
    try {
      detail.value = await desk.reopenReview(no)
    } catch (e) {
      error.value = e instanceof Error ? e.message : '复查结果读取失败'
    } finally {
      loading.value = false
    }
  },
  { immediate: true },
)
</script>

<style scoped>
.review-detail-modal { width: min(1100px, 100%); }
.modal-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 12px; }
.modal-head h3 { margin: 0 0 6px; }
.modal-sub { margin: 0; display: flex; gap: 10px; flex-wrap: wrap; align-items: center; font-size: 13px; color: var(--muted); }
.modal-sub code { background: #e6ede7; padding: 2px 6px; border-radius: 4px; color: #163e32; }
.modal-time { font-size: 12px; }
.muted { color: var(--muted); font-size: 13px; }
.detail-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
.detail-grid h4 { margin: 0 0 8px; font-size: 14px; }
.code-view { background: #1e293b; color: #e2e8f0; border-radius: 8px; padding: 10px 0; overflow-x: auto; max-height: 56vh; overflow-y: auto; font-family: 'Fira Code', monospace; font-size: 12.5px; line-height: 1.6; }
.code-line { display: flex; padding: 0 12px; white-space: pre; }
.code-line-hit { background: rgb(230 126 34 / 28%); }
.line-no { display: inline-block; width: 38px; flex: none; color: #7d93a6; user-select: none; text-align: right; margin-right: 12px; }
.code-line code { font-family: inherit; }
.detail-issues-col { max-height: 60vh; overflow-y: auto; padding-right: 4px; }
.detail-issue { border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; margin-bottom: 10px; background: #fafbfc; }
.detail-issue-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 13px; }
.issue-no-tag { background: #173c32; color: #dce9cc; padding: 2px 7px; border-radius: 4px; font-size: 11.5px; }
.severity-badge { padding: 2px 8px; border-radius: 4px; color: #fff; font-size: 11px; font-weight: 600; }
.line-tag { margin-left: auto; font-size: 12px; color: var(--muted); }
.detail-msg { margin: 6px 0; font-size: 13px; }
.detail-snippet { background: #f1f5f9; padding: 6px 8px; border-radius: 4px; font-size: 12px; margin: 4px 0; overflow-x: auto; }
.todo-state-line { font-size: 12px; color: #175849; margin: 4px 0 0; }
@media (max-width: 900px) { .detail-grid { grid-template-columns: 1fr; } }
</style>
