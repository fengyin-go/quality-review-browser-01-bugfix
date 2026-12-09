<template>
  <section class="todo-panel" data-testid="mark-todo">
    <div class="section-head">
      <div>
        <h3>问题标注待办</h3>
        <p class="section-desc">
          待办编号与审查结果列表的原编号一致（审查编号 + 问题序号）。
          标注人员按<strong>审查编号 + 文件版次</strong>对照提交内容核对实际行号，确认后才进入改进清单。
        </p>
      </div>
      <label class="todo-filter">
        <span>按文件筛选</span>
        <select v-model="fileFilter" data-testid="todo-file-filter">
          <option value="">全部文件</option>
          <option v-for="g in desk.fileGroups.value" :key="g.file_path" :value="g.file_path">
            {{ g.file_path }}（{{ g.versions.length }} 版）
          </option>
        </select>
      </label>
    </div>

    <!-- 各文件实际采用版次 -->
    <div class="adoption-strip" data-testid="adoption-summary">
      <article v-for="g in desk.fileGroups.value" :key="g.file_path" class="adoption-chip" :data-file="g.file_path">
        <span class="adoption-file">{{ g.file_path }}</span>
        <span v-if="g.adopted_review_no" class="adoption-value" data-testid="adopted-version">
          实际采用：{{ g.adopted_version_label }}（{{ g.adopted_review_no }}）
        </span>
        <span v-else class="adoption-none">两版均未人工采纳，可先办理已完成审查</span>
      </article>
      <p v-if="!desk.fileGroups.value.length" class="muted">暂无文件版次信息。</p>
    </div>

    <!-- 下一件要办：优先级 + 实际采用版次共同决定 -->
    <div v-if="nextItem" class="next-banner" data-testid="next-todo" :data-issue-no="nextItem.issue_no">
      <span class="next-label">下一件待办</span>
      <strong data-testid="next-todo-review">{{ nextItem.review_no }} · {{ nextItem.file_path }} · {{ nextItem.version_label }}</strong>
      <span class="next-issue" data-testid="next-todo-issue">{{ nextItem.issue_no }}</span>
      <span class="next-priority">优先级：{{ nextItem.priority_label }}</span>
      <button class="link" type="button" @click="scrollToItem(nextItem.issue_no)">定位</button>
    </div>

    <div class="todo-list">
      <article
        v-for="(item, idx) in filteredTodo"
        :key="item.issue_no"
        class="todo-card"
        :class="{ 'todo-confirmed': item.status === 'confirmed' }"
        data-testid="todo-item"
        :data-issue-no="item.issue_no"
        :data-review-no="item.review_no"
        :data-file="item.file_path"
        :data-version="item.version_label"
        :data-status="item.status"
        :data-rank="idx"
        :data-next="item.issue_no === nextItem?.issue_no ? 'true' : 'false'"
        :ref="(el) => setCardRef(item.issue_no, el)"
      >
        <div class="todo-head">
          <code class="issue-no-tag" data-testid="todo-issue-no">{{ item.issue_no }}</code>
          <code class="review-no-tag" data-testid="todo-review-no">{{ item.review_no }}</code>
          <span class="file-version-tag" data-testid="todo-file-version">{{ item.file_path }} · {{ item.version_label }}</span>
          <span v-if="item.adopted_version" class="adopted-flag" data-testid="todo-adopted-version">实际采用版次</span>
          <span class="severity-badge" :style="{ background: severityColor(item.severity) }">{{ item.severity }}</span>
          <strong class="rule-name">{{ item.rule_name }}</strong>
          <code class="rule-id">{{ item.rule_id }}</code>
          <label class="priority-edit">
            优先级
            <select
              :value="item.priority"
              data-testid="todo-priority"
              :data-issue-no="item.issue_no"
              @change="onPriority(item, Number(($event.target as HTMLSelectElement).value) as Priority)"
            >
              <option :value="1">高</option>
              <option :value="2">中</option>
              <option :value="3">低</option>
            </select>
          </label>
          <span class="status-tag" :class="'st-' + item.status" data-testid="todo-status">{{ statusText(item.status) }}</span>
        </div>

        <p class="todo-message">{{ item.message }}</p>

        <div class="line-check">
          <div class="line-check-label">
            <span>对照该版次提交内容核对实际行号：</span>
            <span class="reported-line" data-testid="todo-reported-line">审查报告第 {{ item.engine_line }} 行</span>
          </div>
          <div class="line-code" data-testid="todo-line-code" :data-line="item.engine_line">
            <span class="line-no">{{ item.engine_line }}</span>
            <code>{{ item.engine_line_text || item.code_snippet || '（该行内容为空）' }}</code>
          </div>
          <div class="line-actions">
            <label class="corrected-line">
              行号修正（可选）
              <input
                type="number"
                min="1"
                class="line-input"
                data-testid="verified-line-input"
                :data-issue-no="item.issue_no"
                :placeholder="String(item.engine_line)"
                :value="lineDrafts[item.issue_no] ?? ''"
                @input="onLineInput(item.issue_no, ($event.target as HTMLInputElement).value)"
              />
            </label>
            <button
              class="btn"
              type="button"
              data-testid="verify-line"
              :data-issue-no="item.issue_no"
              :disabled="busyIssue === item.issue_no || item.status === 'confirmed'"
              @click="onVerify(item)"
            >
              {{ item.status === 'line_verified' || item.status === 'confirmed' ? '重新核对行号' : '核对行号无误' }}
            </button>
            <button
              class="btn primary"
              type="button"
              data-testid="confirm-mark"
              :data-issue-no="item.issue_no"
              :disabled="busyIssue === item.issue_no || item.status === 'confirmed'"
              @click="onConfirm(item)"
            >
              {{ item.status === 'confirmed' ? `已进入改进清单 ${item.improvement_no ?? ''}` : '确认标注，进入改进清单' }}
            </button>
            <button class="link" type="button" data-testid="view-version-code" :data-review-no="item.review_no" @click="openVersionCode(item.review_no)">
              查看该版完整代码
            </button>
          </div>
          <p v-if="item.status === 'line_verified'" class="verified-note" data-testid="line-verified-note">
            已按 {{ item.verified_line || item.engine_line }} 行核对通过，可确认标注。
          </p>
          <p v-if="cardErrors[item.issue_no]" class="error-text card-error" data-testid="todo-action-error">{{ cardErrors[item.issue_no] }}</p>
        </div>
      </article>

      <div v-if="!filteredTodo.length" class="todo-empty" data-testid="todo-empty">
        <p>
          {{ desk.todoItems.value.length ? '当前文件筛选下没有待办。' : '暂无标注待办：请先在上方审查结果列表中对某版审查执行「采纳并回写待办」或「提取标注」。' }}
        </p>
      </div>
    </div>

    <ReviewDetailModal :review-no="detailNo" @close="detailNo = null" />
  </section>
</template>

<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useReviewDesk } from '@/composables/useReviewDesk'
import { SEVERITY_COLORS } from '@/domain/severityGrading'
import type { TodoItem, Priority } from '@/api/reviewDesk'
import ReviewDetailModal from './ReviewDetailModal.vue'

const desk = useReviewDesk()

const fileFilter = ref('')
const lineDrafts = reactive<Record<string, string>>({})
const cardErrors = reactive<Record<string, string>>({})
const busyIssue = ref('')
const detailNo = ref<string | null>(null)
const cardRefs = new Map<string, HTMLElement>()

const filteredTodo = computed<TodoItem[]>(() =>
  fileFilter.value ? desk.todoItems.value.filter((i) => i.file_path === fileFilter.value) : desk.todoItems.value,
)

const nextItem = computed<TodoItem | null>(() => {
  const pending = filteredTodo.value.find((i) => i.status !== 'confirmed')
  return pending ?? null
})

function severityColor(sev: string): string {
  return SEVERITY_COLORS[sev as keyof typeof SEVERITY_COLORS] ?? '#64748b'
}

function statusText(status: string): string {
  return { pending: '待核对行号', line_verified: '行号已核对', confirmed: '已入改进清单' }[status] ?? status
}

function onLineInput(issueNo: string, value: string) {
  lineDrafts[issueNo] = value
}

function setCardRef(issueNo: string, el: Element | unknown) {
  if (el instanceof HTMLElement) cardRefs.set(issueNo, el)
}

function scrollToItem(issueNo: string) {
  cardRefs.get(issueNo)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

function openVersionCode(reviewNo: string) {
  detailNo.value = reviewNo
}

async function onPriority(item: TodoItem, priority: 1 | 2 | 3) {
  try {
    await desk.changePriority(item.review_no, priority)
  } catch (e) {
    cardErrors[item.issue_no] = e instanceof Error ? e.message : '优先级更新失败'
  }
}

async function onVerify(item: TodoItem) {
  cardErrors[item.issue_no] = ''
  busyIssue.value = item.issue_no
  try {
    const draft = lineDrafts[item.issue_no]
    const line = draft && draft.trim() ? Number(draft.trim()) : undefined
    if (line !== undefined && (!Number.isInteger(line) || line < 1)) {
      throw new Error('行号必须是正整数')
    }
    await desk.verifyLine(item.issue_no, line)
  } catch (e) {
    cardErrors[item.issue_no] = e instanceof Error ? e.message : '行号核对失败'
  } finally {
    busyIssue.value = ''
  }
}

async function onConfirm(item: TodoItem) {
  cardErrors[item.issue_no] = ''
  busyIssue.value = item.issue_no
  try {
    // 容错：若标注人员直接点确认，先按卡片展示的实际行号完成核对，再进入改进清单；
    // 严格的两步核对仍可通过「核对行号无误」按钮单独完成，后端同样强制核对闸门。
    if (item.status === 'pending') {
      const draft = lineDrafts[item.issue_no]
      const line = draft && draft.trim() ? Number(draft.trim()) : undefined
      await desk.verifyLine(item.issue_no, line)
    }
    await desk.confirm(item.issue_no)
  } catch (e) {
    cardErrors[item.issue_no] = e instanceof Error ? e.message : '确认标注失败'
  } finally {
    busyIssue.value = ''
  }
}
</script>

<style scoped>
.todo-panel { background: #fff; border: 1px solid var(--border); border-radius: 12px; padding: 18px 20px; margin-top: 22px; }
.section-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 14px; margin-bottom: 12px; flex-wrap: wrap; }
.section-head h3 { margin: 0 0 4px; font-size: 18px; }
.section-desc { margin: 0; font-size: 12.5px; color: var(--muted); max-width: 760px; line-height: 1.7; }
.todo-filter { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.todo-filter select { padding: 7px 10px; border: 1px solid #9eafa4; border-radius: 6px; font-size: 13px; min-width: 180px; }
.adoption-strip { display: flex; flex-direction: column; gap: 6px; margin-bottom: 12px; }
.adoption-chip { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; background: #f2f6f3; border: 1px solid var(--border); border-radius: 8px; padding: 8px 12px; font-size: 13px; }
.adoption-file { font-weight: 700; font-family: 'IBM Plex Mono', monospace; }
.adoption-value { color: #175849; font-weight: 700; }
.adoption-none { color: var(--muted); }
.next-banner { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; background: #173c32; color: #eaf3ec; border-radius: 8px; padding: 10px 14px; margin-bottom: 14px; font-size: 13px; }
.next-label { background: #dce9cc; color: #163e32; font-weight: 700; border-radius: 999px; padding: 2px 10px; font-size: 12px; }
.next-issue { font-family: 'IBM Plex Mono', monospace;; background: rgb(255 255 255 / 12%); padding: 2px 8px; border-radius: 4px; }
.next-priority { opacity: 0.85; }
.next-banner .link { color: #dce9cc; }
.todo-list { display: flex; flex-direction: column; gap: 12px; }
.todo-card { border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; background: #fcfdfc; }
.todo-card.todo-confirmed { background: #f4f9f2; border-color: #b9d4b4; }
.todo-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 13px; }
.issue-no-tag { background: #173c32; color: #dce9cc; padding: 2px 8px; border-radius: 4px; font-size: 12px; }
.review-no-tag { background: #e6ede7; color: #163e32; padding: 2px 8px; border-radius: 4px; font-size: 12px; }
.file-version-tag { font-weight: 700; }
.adopted-flag { padding: 1px 8px; border-radius: 999px; font-size: 11px; background: #175849; color: #fff; }
.severity-badge { padding: 2px 8px; border-radius: 4px; color: #fff; font-size: 11px; font-weight: 600; }
.rule-name { font-size: 13.5px; }
.rule-id { color: var(--muted); font-size: 12px; }
.priority-edit { display: inline-flex; align-items: center; gap: 4px; font-size: 12px; color: var(--muted); margin-left: auto; }
.priority-edit select, .line-input { padding: 3px 6px; border: 1px solid #9eafa4; border-radius: 6px; font-size: 13px; }
.status-tag { padding: 2px 10px; border-radius: 999px; font-size: 11.5px; font-weight: 700; }
.st-pending { background: #fdf0e3; color: #b3541e; }
.st-line_verified { background: #e3edfb; color: #1f5fbf; }
.st-confirmed { background: #dce9cc; color: #163e32; }
.todo-message { margin: 8px 0; font-size: 13.5px; }
.line-check { border-top: 1px dashed var(--border); padding-top: 10px; }
.line-check-label { display: flex; gap: 10px; align-items: baseline; font-size: 12.5px; color: var(--muted); margin-bottom: 6px; flex-wrap: wrap; }
.reported-line { font-weight: 700; color: #b3541e; }
.line-code { display: flex; background: #1e293b; color: #e2e8f0; border-radius: 6px; padding: 8px 12px; font-family: 'Fira Code', monospace; font-size: 12.5px; line-height: 1.6; overflow-x: auto; }
.line-code .line-no { display: inline-block; width: 34px; flex: none; color: #7d93a6; text-align: right; margin-right: 12px; user-select: none; }
.line-code code { font-family: inherit; white-space: pre; }
.line-actions { display: flex; align-items: center; gap: 10px; margin-top: 10px; flex-wrap: wrap; }
.corrected-line { display: inline-flex; align-items: center; gap: 6px; font-size: 12.5px; color: var(--muted); }
.line-input { width: 84px; }
.verified-note { margin: 8px 0 0; font-size: 12.5px; color: #175849; font-weight: 600; }
.card-error { margin: 8px 0 0; font-size: 13px; }
.todo-empty { padding: 28px; text-align: center; color: var(--muted); border: 1px dashed var(--border); border-radius: 10px; background: #fafbfa; }
</style>
