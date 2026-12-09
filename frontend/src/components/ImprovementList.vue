<template>
  <section class="improve-panel" data-testid="improvement-list-panel">
    <div class="section-head">
      <div>
        <h3>改进清单</h3>
        <p class="section-desc">
          只有按审查编号和文件版次核对实际行号并确认标注的问题才会进入本清单；
          每条都保留原审查编号与问题原编号，可回溯到对应版次的实际行号。
        </p>
      </div>
      <span class="count-pill" data-testid="improvement-count">{{ desk.improvements.value.length }} 项</span>
    </div>

    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>改进编号</th>
            <th>问题原编号</th>
            <th>审查编号 / 版次</th>
            <th>文件 · 实际行号</th>
            <th>问题</th>
            <th>修复建议</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="imp in desk.improvements.value"
            :key="imp.improvement_no"
            data-testid="improvement-item"
            :data-issue-no="imp.issue_no"
            :data-review-no="imp.review_no"
            :data-improvement-no="imp.improvement_no"
          >
            <td><code class="imp-no" data-testid="improvement-no">{{ imp.improvement_no }}</code></td>
            <td><code class="issue-no-cell" data-testid="improvement-issue-no">{{ imp.issue_no }}</code></td>
            <td>
              <code data-testid="improvement-review-no">{{ imp.review_no }}</code>
              <span class="ver-tag">{{ imp.version_label }}</span>
            </td>
            <td data-testid="improvement-location">{{ imp.file_path }} 第 {{ imp.line }} 行</td>
            <td>
              <span class="severity-badge" :style="{ background: severityColor(imp.severity) }">{{ imp.severity }}</span>
              {{ imp.rule_name }}
            </td>
            <td class="fix-cell">{{ imp.fix_suggestion }}</td>
          </tr>
          <tr v-if="!desk.improvements.value.length">
            <td colspan="6" class="empty-state">改进清单为空：标注人员核对行号并确认后，问题才会进入这里。</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<script setup lang="ts">
import { useReviewDesk } from '@/composables/useReviewDesk'
import { SEVERITY_COLORS } from '@/domain/severityGrading'

const desk = useReviewDesk()

function severityColor(sev: string): string {
  return SEVERITY_COLORS[sev as keyof typeof SEVERITY_COLORS] ?? '#64748b'
}
</script>

<style scoped>
.improve-panel { background: #fff; border: 1px solid var(--border); border-radius: 12px; padding: 18px 20px; margin-top: 22px; }
.section-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 12px; }
.section-head h3 { margin: 0 0 4px; font-size: 18px; }
.section-desc { margin: 0; font-size: 12.5px; color: var(--muted); max-width: 820px; line-height: 1.6; }
.count-pill { background: #173c32; color: #dce9cc; border-radius: 999px; padding: 4px 12px; font-size: 13px; font-weight: 700; white-space: nowrap; }
.imp-no, .issue-no-cell { font-family: 'IBM Plex Mono', monospace; font-size: 12px; background: #e6ede7; color: #163e32; padding: 2px 6px; border-radius: 4px; white-space: nowrap; }
.ver-tag { display: inline-block; margin-left: 6px; font-size: 11px; background: #dce9cc; color: #163e32; border-radius: 4px; padding: 1px 6px; }
.severity-badge { padding: 2px 8px; border-radius: 4px; color: #fff; font-size: 11px; font-weight: 600; margin-right: 6px; }
.fix-cell { max-width: 360px; font-size: 12.5px; line-height: 1.6; color: #2c3e50; }
</style>
