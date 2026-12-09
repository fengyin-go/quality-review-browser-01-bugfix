<template>
  <section class="archive-panel" data-testid="review-archive">
    <div class="section-head">
      <div>
        <h3>审查结果列表（按原审查编号核对）</h3>
        <p class="section-desc">
          每次提交都生成独立审查编号并原样保存提交内容；同一文件的旧版与修订版分别编号，
          结果与问题原编号在标注待办中一一对应。
        </p>
      </div>
      <button class="btn ghost" type="button" data-testid="refresh-archive" @click="desk.refresh()">刷新列表</button>
    </div>

    <div class="table-scroll">
      <table class="data-table archive-table">
        <thead>
          <tr>
            <th>审查编号</th>
            <th>文件 · 版次</th>
            <th>提交时间</th>
            <th>问题数</th>
            <th>优先级</th>
            <th>采用状态</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="rv in desk.reviews.value"
            :key="rv.review_no"
            data-testid="review-record"
            :data-review-no="rv.review_no"
            :data-file="rv.file_path"
            :data-version="rv.version_label"
          >
            <td><code class="review-no-cell" data-testid="record-review-no">{{ rv.review_no }}</code></td>
            <td>
              <span data-testid="record-file-version">{{ rv.file_path }} · {{ rv.version_label }}</span>
              <span v-if="rv.is_file_adopted_version" class="adopted-flag" data-testid="record-adopted">实际采用版次</span>
            </td>
            <td class="nowrap">{{ rv.created_at.replace('T', ' ') }}</td>
            <td>{{ rv.total_violations }}（待办 {{ rv.extracted_count }} / 已确认 {{ rv.confirmed_count }}）</td>
            <td>
              <select
                class="priority-select"
                data-testid="review-priority"
                :data-review-no="rv.review_no"
                :value="rv.priority"
                @change="onPriority(rv.review_no, Number(($event.target as HTMLSelectElement).value) as Priority)"
              >
                <option :value="1">高</option>
                <option :value="2">中</option>
                <option :value="3">低</option>
              </select>
            </td>
            <td>
              <span v-if="rv.adopted" class="status-pill adopted">已采纳</span>
              <span v-else class="status-pill">未采纳</span>
            </td>
            <td class="row-actions">
              <button class="link" type="button" data-testid="reopen-review" :data-review-no="rv.review_no" @click="openDetail(rv.review_no)">
                按原编号复查
              </button>
              <button
                class="link"
                type="button"
                data-testid="extract-review"
                :data-review-no="rv.review_no"
                :disabled="busy === rv.review_no"
                @click="onExtract(rv.review_no)"
              >
                {{ busy === rv.review_no ? '提取中…' : '提取标注' }}
              </button>
              <button
                class="link adopt-link"
                type="button"
                data-testid="adopt-review"
                :data-review-no="rv.review_no"
                :disabled="busy === rv.review_no"
                @click="onAdopt(rv.review_no)"
              >
                {{ rv.adopted ? '再次采纳回写' : '采纳并回写待办' }}
              </button>
            </td>
          </tr>
          <tr v-if="!desk.reviews.value.length">
            <td colspan="7" class="empty-state">暂无审查记录，提交代码后将在此生成原编号。</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-for="errKey in Object.keys(extractErrors)" :key="errKey" class="extract-error-box" data-testid="extract-error" :data-review-no="errKey">
      <span>提取标注中断：{{ extractErrors[errKey] }}。原审查编号与已标注问题保持对应，可重试且不会重复记一条。</span>
      <button class="btn primary small" type="button" data-testid="retry-extract" :data-review-no="errKey" @click="onRetry(errKey)">
        重试提取
      </button>
    </div>

    <ReviewDetailModal :review-no="detailNo" @close="detailNo = null" />
  </section>
</template>

<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useReviewDesk } from '@/composables/useReviewDesk'
import type { Priority } from '@/api/reviewDesk'
import ReviewDetailModal from './ReviewDetailModal.vue'

const desk = useReviewDesk()
const detailNo = ref<string | null>(null)
const busy = ref('')
const extractErrors = reactive<Record<string, string>>({})

function openDetail(no: string) {
  detailNo.value = no
}

async function onPriority(no: string, priority: Priority) {
  try {
    await desk.changePriority(no, priority)
  } catch (e) {
    extractErrors[no] = e instanceof Error ? e.message : '优先级更新失败'
  }
}

async function onExtract(no: string) {
  delete extractErrors[no]
  busy.value = no
  try {
    await desk.extract(no)
  } catch (e) {
    extractErrors[no] = e instanceof Error ? e.message : '提取请求失败'
  } finally {
    busy.value = ''
  }
}

async function onRetry(no: string) {
  delete extractErrors[no]
  busy.value = no
  try {
    await desk.retryExtract(no)
  } catch (e) {
    extractErrors[no] = e instanceof Error ? e.message : '重试失败'
  } finally {
    busy.value = ''
  }
}

async function onAdopt(no: string) {
  delete extractErrors[no]
  busy.value = no
  try {
    await desk.adopt(no)
  } catch (e) {
    extractErrors[no] = e instanceof Error ? e.message : '采纳回写失败'
  } finally {
    busy.value = ''
  }
}
</script>

<style scoped>
.archive-panel { background: #fff; border: 1px solid var(--border); border-radius: 12px; padding: 18px 20px; margin-top: 22px; }
.section-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 12px; }
.section-head h3 { margin: 0 0 4px; font-size: 18px; }
.section-desc { margin: 0; font-size: 12.5px; color: var(--muted); max-width: 820px; line-height: 1.6; }
.review-no-cell { font-family: 'IBM Plex Mono', monospace; font-size: 12.5px; color: #163e32; background: #e6ede7; padding: 2px 6px; border-radius: 4px; white-space: nowrap; }
.nowrap { white-space: nowrap; font-size: 12.5px; }
.priority-select { padding: 4px 6px; border: 1px solid #9eafa4; border-radius: 6px; font-size: 13px; }
.status-pill { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 12px; background: #eef2f0; color: var(--muted); }
.status-pill.adopted { background: #dce9cc; color: #163e32; font-weight: 700; }
.adopted-flag { display: inline-block; margin-left: 6px; padding: 1px 8px; border-radius: 999px; font-size: 11px; background: #175849; color: #fff; }
.adopt-link { color: #175849; font-weight: 600; }
.extract-error-box { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: 10px; padding: 10px 14px; border: 1px solid #f0c2b8; background: #fdf3f1; color: #b42318; border-radius: 8px; font-size: 13px; }
.btn.small { min-height: 32px; padding: 4px 12px; font-size: 13px; }
</style>
