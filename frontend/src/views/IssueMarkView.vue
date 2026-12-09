<template>
  <section class="page issue-mark-desk" data-module="issue_mark" data-testid="issue-mark-console">
    <header class="page-head">
      <div>
        <h2>问题标注待办</h2>
        <p class="page-desc">
          标注人员按<strong>审查编号和文件版次</strong>核对实际行号：同一文件的旧版与修订版各自独立保存、
          可按原编号复查；待办编号与审查结果列表严格对应，行号核对确认后才进入改进清单。
        </p>
      </div>
    </header>

    <div class="marker-entry" data-testid="marker-entry">
      <span class="marker-entry-text">
        接手提示：若同一文件两版均未人工采纳，可先办理旧版或修订版中已完成的审查；
        优先级决定下一件办理的文件版次，采纳后待办按实际采用版次继续。
      </span>
      <button class="btn primary" type="button" data-testid="marker-refresh" @click="desk.refresh()">刷新待办</button>
    </div>

    <MarkingTodoBoard />
    <ImprovementList />
    <ReviewArchiveList />
  </section>
</template>

<script setup lang="ts">
import { onMounted } from 'vue'
import { useReviewDesk } from '@/composables/useReviewDesk'
import MarkingTodoBoard from '@/components/MarkingTodoBoard.vue'
import ImprovementList from '@/components/ImprovementList.vue'
import ReviewArchiveList from '@/components/ReviewArchiveList.vue'

const desk = useReviewDesk()

onMounted(() => {
  desk.startDeskSync()
  void desk.refresh()
})
</script>

<style scoped>
.marker-entry { display: flex; align-items: center; justify-content: space-between; gap: 14px; background: #fff; border: 1px solid var(--border); border-left: 4px solid #175849; border-radius: 10px; padding: 12px 16px; margin-top: 16px; flex-wrap: wrap; }
.marker-entry-text { font-size: 13.5px; line-height: 1.7; color: #344e40; }
</style>
