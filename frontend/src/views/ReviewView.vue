<template>
  <section class="page review-desk-page" data-module="ai-review" data-testid="review-console">
    <header class="page-head">
      <div>
        <h2>AI 代码审查台（生产审查台）</h2>
        <p class="page-desc">
          提交代码片段获得带原审查编号的审查答复；清空只重置当前编辑区，在途旧答复不会占用当前结果区。
          同一文件的多个版次独立编号、按各自实际行号保存，并与问题标注待办的原编号一一对应。
        </p>
      </div>
    </header>

    <div class="review-layout">
      <!-- 代码输入区 -->
      <div class="review-panel">
        <label class="review-label">
          <span>文件路径（同一文件再次提交会自动生成新版本版次）</span>
          <input
            v-model="filePath"
            class="review-input"
            data-testid="review-file-path"
            placeholder="src/services/payment.py"
          />
        </label>
        <div class="review-label-row">
          <label class="review-label grow">
            <span>编程语言</span>
            <select v-model="language" class="review-input" data-testid="review-language">
              <option value="python">Python</option>
              <option value="javascript">JavaScript</option>
              <option value="typescript">TypeScript</option>
              <option value="go">Go</option>
            </select>
          </label>
          <label class="review-label">
            <span>版次标签（可空）</span>
            <input
              v-model="versionLabel"
              class="review-input version-input"
              data-testid="review-version"
              placeholder="留空自动 v1 / v2"
            />
          </label>
          <label class="review-label">
            <span>优先级</span>
            <select v-model.number="priority" class="review-input" data-testid="submit-priority">
              <option :value="1">高</option>
              <option :value="2">中</option>
              <option :value="3">低</option>
            </select>
          </label>
        </div>
        <label class="review-label">
          <span>代码内容</span>
          <textarea
            v-model="codeInput"
            class="review-textarea"
            rows="16"
            data-testid="review-code-input"
            placeholder="# 请输入待审查的代码...&#10;def get_order(order_id):&#10;    sql = f'SELECT * FROM orders WHERE id={order_id}'&#10;    result = db.execute(sql)&#10;    return result"
          ></textarea>
        </label>
        <div class="review-actions">
          <button
            class="btn primary"
            type="button"
            data-testid="run-review"
            :disabled="!codeInput.trim()"
            @click="handleReview"
          >
            执行代码审查
          </button>
          <button class="btn ghost" type="button" data-testid="clear-review" @click="handleClear">清空</button>
          <span v-if="desk.pendingCount.value > 0" class="inflight-hint" data-testid="submit-inflight">
            {{ desk.pendingCount.value }} 份审查答复在途，可继续提交其他文件
          </span>
        </div>
        <p v-if="submitError" class="error-text" data-testid="submit-error">{{ submitError }}</p>
      </div>

      <!-- 当前审查结果区：只显示当前编辑区活跃提交的答复 -->
      <div class="result-panel" data-testid="current-result-panel">
        <template v-if="desk.currentRecord.value">
          <div class="result-header">
            <h3>当前审查结果</h3>
            <div class="result-summary">
              <span class="summary-badge" :class="'badge-' + scoreClass(scoreOf(desk.currentRecord.value))">
                得分：{{ scoreOf(desk.currentRecord.value) }}
              </span>
              <span class="summary-text">共 {{ desk.currentRecord.value.total_violations }} 个问题</span>
            </div>
          </div>

          <div class="current-identity" data-testid="current-identity">
            <code class="review-no-tag" data-testid="current-review-no">{{ desk.currentRecord.value.review_no }}</code>
            <span data-testid="current-review-file">{{ desk.currentRecord.value.file_path }}</span>
            <span class="version-tag" data-testid="current-review-version">{{ desk.currentRecord.value.version_label }}</span>
            <span class="priority-tag">优先级：{{ desk.currentRecord.value.priority_label }}</span>
          </div>

          <div class="severity-stats">
            <span v-for="(count, sev) in desk.currentRecord.value.by_severity" :key="sev" class="severity-stat">
              <span class="severity-dot" :style="{ background: severityColors[sev as keyof typeof severityColors] ?? '#999' }"></span>
              <strong>{{ sev }}</strong>：{{ count }} 项
            </span>
          </div>

          <div class="violation-list">
            <article
              v-for="issue in desk.currentRecord.value.issues"
              :key="issue.issue_no"
              class="violation-item"
              data-testid="current-issue"
              :data-issue-no="issue.issue_no"
              :data-line="issue.line"
            >
              <div class="violation-head">
                <code class="issue-no-tag" data-testid="current-issue-no">{{ issue.issue_no }}</code>
                <span class="severity-badge" :style="{ background: severityColors[issue.severity as keyof typeof severityColors] ?? '#64748b' }">{{ issue.severity }}</span>
                <strong>{{ issue.rule_name }}</strong>
                <code>{{ issue.rule_id }}</code>
                <span class="violation-line">第 {{ issue.line }} 行</span>
              </div>
              <p class="violation-msg">{{ issue.message }}</p>
              <pre class="violation-code" v-if="issue.code_snippet"><code>{{ issue.code_snippet }}</code></pre>
            </article>
            <p v-if="!desk.currentRecord.value.issues.length" class="muted">该版次未发现规则问题。</p>
          </div>

          <div class="current-actions">
            <button
              class="btn primary"
              type="button"
              data-testid="adopt-current"
              :data-review-no="desk.currentRecord.value.review_no"
              :disabled="adopting"
              @click="handleAdoptCurrent"
            >
              {{ adopting ? '采纳回写中…' : '实质采纳并回写问题标注待办' }}
            </button>
            <button class="btn" type="button" data-testid="view-current-detail" @click="detailNo = desk.currentRecord.value?.review_no ?? null">
              按原编号复查完整结果
            </button>
            <span v-if="adoptMessage" class="adopt-ok" data-testid="adopt-current-ok">{{ adoptMessage }}</span>
          </div>
        </template>

        <div v-else class="empty-panel">
          <p class="empty-text">
            提交代码后，AI 审查引擎将自动分析并报告结果。<br />
            若上一份答复尚未到达就清空并提交新文件，旧答复只会进入下方审查记录，不会错位显示在这里。
          </p>
        </div>
      </div>
    </div>

    <!-- 旧答复晚到但不属于当前草稿时的提示 -->
    <p v-if="desk.staleNotice.value" class="stale-notice" data-testid="stale-notice" role="status">
      {{ desk.staleNotice.value }}
    </p>
    <p v-if="desk.error.value" class="error-text page-error" data-testid="desk-error">{{ desk.error.value }}</p>

    <!-- 审查结果列表：三个/多个结果都按原编号核对 -->
    <ReviewArchiveList />

    <!-- 问题标注待办：原编号与审查列表对齐 -->
    <MarkingTodoBoard />

    <!-- 确认后的改进清单 -->
    <ImprovementList />

    <ReviewDetailModal :review-no="detailNo" @close="detailNo = null" />
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useReviewDesk } from '@/composables/useReviewDesk'
import { SEVERITY_COLORS } from '@/domain/severityGrading'
import type { DeskReview, Priority } from '@/api/reviewDesk'
import ReviewArchiveList from '@/components/ReviewArchiveList.vue'
import MarkingTodoBoard from '@/components/MarkingTodoBoard.vue'
import ImprovementList from '@/components/ImprovementList.vue'
import ReviewDetailModal from '@/components/ReviewDetailModal.vue'

const desk = useReviewDesk()
const severityColors = SEVERITY_COLORS

const codeInput = ref('')
const filePath = ref('review.py')
const language = ref('python')
const versionLabel = ref('')
const priority = ref<Priority>(2)
const submitError = ref('')
const adopting = ref(false)
const adoptMessage = ref('')
const detailNo = ref<string | null>(null)

function scoreOf(record: DeskReview): number {
  const weights: Record<string, number> = { 阻断: 25, 严重: 10, 警告: 3, 建议: 1 }
  let penalty = 0
  for (const issue of record.issues) penalty += weights[issue.severity] ?? 1
  return Math.max(0, Math.round(100 - penalty))
}

function scoreClass(score: number): 'good' | 'warn' | 'bad' {
  return score >= 80 ? 'good' : score >= 50 ? 'warn' : 'bad'
}

async function handleReview() {
  // 注意：不能用全局 in-flight 状态禁用按钮——第一份答复晚到时，
  // 用户清空并提交另一文件必须能立即发出并发提交。
  if (!codeInput.value.trim()) return
  submitError.value = ''
  try {
    await desk.submit({
      code: codeInput.value,
      filePath: filePath.value.trim() || 'review.py',
      language: language.value,
      versionLabel: versionLabel.value.trim(),
      priority: priority.value,
    })
  } catch (e) {
    submitError.value = e instanceof Error ? e.message : '审查执行失败'
  }
}

/** 清空只重置当前编辑区与当前结果区；后端记录与另一窗口的提交不受影响。 */
function handleClear() {
  codeInput.value = ''
  submitError.value = ''
  adoptMessage.value = ''
  versionLabel.value = ''
  desk.clearDraftView()
}

async function handleAdoptCurrent() {
  const record = desk.currentRecord.value
  if (!record || adopting.value) return
  adopting.value = true
  adoptMessage.value = ''
  try {
    const extraction = await desk.adopt(record.review_no)
    adoptMessage.value = `已采纳 ${record.review_no}，回写待办 ${extraction.created} 条新问题（已有 ${extraction.existing} 条，不重复）。`
  } catch (e) {
    submitError.value = e instanceof Error ? e.message : '采纳回写失败'
  } finally {
    adopting.value = false
  }
}

onMounted(() => {
  desk.startDeskSync()
  void desk.refresh()
})
</script>

<style scoped>
.review-layout { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 24px; margin-top: 16px; align-items: start; }
.review-panel { background: var(--panel-bg, #fff); border-radius: 12px; padding: 20px; border: 1px solid var(--border-color, var(--border)); }
.review-label { display: flex; flex-direction: column; gap: 4px; margin-bottom: 12px; }
.review-label span { font-weight: 600; font-size: 13px; color: var(--text-secondary, var(--muted)); }
.review-label-row { display: flex; gap: 10px; }
.review-label-row .grow { flex: 1; }
.version-input { min-width: 130px; }
.review-input { padding: 8px 12px; border: 1px solid #9eafa4; border-radius: 6px; font-size: 14px; width: 100%; }
.review-textarea { padding: 12px; border: 1px solid #9eafa4; border-radius: 6px; font-family: 'Fira Code', monospace; font-size: 13px; line-height: 1.5; resize: vertical; width: 100%; }
.review-actions { display: flex; gap: 8px; margin-top: 12px; align-items: center; flex-wrap: wrap; }
.inflight-hint { font-size: 12.5px; color: #175849; font-weight: 600; }
.result-panel { background: var(--panel-bg, #fff); border-radius: 12px; padding: 20px; border: 1px solid var(--border-color, var(--border)); overflow-y: auto; max-height: 86vh; }
.result-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; gap: 10px; flex-wrap: wrap; }
.result-header h3 { margin: 0; }
.result-summary { display: flex; align-items: center; gap: 10px; }
.summary-badge { padding: 4px 12px; border-radius: 20px; font-weight: 700; font-size: 13px; color: #fff; }
.badge-good { background: #27ae60; }
.badge-warn { background: #e67e22; }
.badge-bad { background: #e74c3c; }
.summary-text { font-size: 14px; color: var(--text-secondary, var(--muted)); }
.current-identity { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding: 8px 12px; background: #f2f6f3; border: 1px solid var(--border); border-radius: 8px; margin-bottom: 12px; font-size: 13px; }
.review-no-tag { background: #173c32; color: #dce9cc; padding: 2px 8px; border-radius: 4px; font-size: 12px; }
.version-tag { background: #dce9cc; color: #163e32; padding: 2px 8px; border-radius: 4px; font-weight: 700; font-size: 12px; }
.priority-tag { color: var(--muted); font-size: 12px; margin-left: auto; }
.severity-stats { display: flex; gap: 16px; margin-bottom: 16px; flex-wrap: wrap; }
.severity-stat { display: flex; align-items: center; gap: 4px; font-size: 14px; }
.severity-dot { width: 10px; height: 10px; border-radius: 50%; }
.violation-list { display: flex; flex-direction: column; gap: 12px; }
.violation-item { padding: 12px; border: 1px solid var(--border); border-radius: 8px; background: #fafafa; }
.violation-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.issue-no-tag { background: #173c32; color: #dce9cc; padding: 2px 7px; border-radius: 4px; font-size: 11.5px; font-family: 'IBM Plex Mono', monospace; }
.severity-badge { padding: 2px 8px; border-radius: 4px; color: #fff; font-size: 11px; font-weight: 600; }
.violation-line { font-size: 12px; color: var(--text-muted, var(--muted)); }
.violation-msg { margin: 6px 0; font-size: 14px; }
.violation-code { background: #f5f5f5; padding: 8px; border-radius: 4px; font-size: 12px; margin: 6px 0 0; overflow-x: auto; }
.current-actions { display: flex; gap: 10px; margin-top: 16px; align-items: center; flex-wrap: wrap; }
.adopt-ok { font-size: 12.5px; color: #175849; font-weight: 600; }
.empty-panel { display: flex; align-items: center; justify-content: center; min-height: 320px; }
.empty-text { font-size: 15px; color: var(--text-muted, var(--muted)); text-align: center; line-height: 1.9; }
.muted { color: var(--muted); font-size: 13px; }
.stale-notice { margin: 14px 0 0; padding: 10px 14px; background: #fff7e8; border: 1px solid #ecd9a8; color: #8a5a12; border-radius: 8px; font-size: 13.5px; line-height: 1.6; }
.page-error { margin-top: 12px; }
@media (max-width: 1080px) { .review-layout { grid-template-columns: 1fr; } .result-panel { max-height: none; } }
</style>
