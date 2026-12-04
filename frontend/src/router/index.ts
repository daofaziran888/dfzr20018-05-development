import { createRouter, createWebHistory } from 'vue-router'

import LoadingBoardView from '@/views/LoadingBoardView.vue'
import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/loading-board', name: 'loading-board', component: LoadingBoardView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
