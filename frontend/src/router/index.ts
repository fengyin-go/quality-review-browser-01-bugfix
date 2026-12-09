import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import ReviewView from '@/views/ReviewView.vue'
import IssueMarkView from '@/views/IssueMarkView.vue'
import KpiView from '@/views/KpiView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/ai-review', name: 'ai-review', component: ReviewView },
    // 生产审查台别名：与 /ai-review 同一个并发安全的审查工作台。
    { path: '/review-desk', name: 'review-desk', component: ReviewView },
    // 问题标注模块使用专属标注待办工作台（原编号/版次/行号核对/改进清单）。
    { path: '/issue_mark', name: 'issue-mark-desk', component: IssueMarkView },
    { path: '/kpi-dashboard', name: 'kpi-dashboard', component: KpiView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
