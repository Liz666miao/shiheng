import { createRouter, createWebHashHistory } from 'vue-router'
import { adminToken } from './api/http'

const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('./views/LoginView.vue'),
      meta: { public: true, title: '登录' },
    },
    {
      path: '/',
      name: 'dashboard',
      component: () => import('./views/DashboardView.vue'),
      meta: { title: '概览' },
    },
    {
      path: '/recipes',
      name: 'recipes',
      component: () => import('./views/RecipesView.vue'),
      meta: { title: '菜谱管理' },
    },
    {
      path: '/review',
      name: 'review',
      component: () => import('./views/ReviewView.vue'),
      meta: { title: '审核队列' },
    },
    {
      path: '/knowledge',
      name: 'knowledge',
      component: () => import('./views/KnowledgeView.vue'),
      meta: { title: '向量知识库' },
    },
    {
      path: '/calls',
      name: 'calls',
      component: () => import('./views/CallsView.vue'),
      meta: { title: '调用日志' },
    },
    {
      path: '/eval',
      name: 'eval',
      component: () => import('./views/EvalView.vue'),
      meta: { title: '评测回归' },
    },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach((to) => {
  if (to.meta.public) return true
  if (!adminToken.value) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
  return true
})

export default router
