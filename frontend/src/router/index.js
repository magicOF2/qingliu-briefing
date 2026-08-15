import { createRouter, createWebHistory } from 'vue-router'
import { useAppStore } from '../stores/app'
import HomeView from '../views/HomeView.vue'
import OnboardingView from '../views/OnboardingView.vue'
import TopicsView from '../views/TopicsView.vue'
import SourcesView from '../views/SourcesView.vue'
import SettingsView from '../views/SettingsView.vue'
import FavoritesView from '../views/FavoritesView.vue'
import ReaderView from '../views/ReaderView.vue'
import StatsView from '../views/StatsView.vue'

const routes = [
  { path: '/', name: 'home', component: HomeView },
  { path: '/digest/:id', name: 'digest', component: HomeView },
  { path: '/read/:id', name: 'reader', component: ReaderView },
  { path: '/onboarding', name: 'onboarding', component: OnboardingView },
  { path: '/topics', name: 'topics', component: TopicsView },
  { path: '/sources', name: 'sources', component: SourcesView },
  { path: '/favorites', name: 'favorites', component: FavoritesView },
  { path: '/stats', name: 'stats', component: StatsView },
  { path: '/settings', name: 'settings', component: SettingsView }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.beforeEach(async (to) => {
  const store = useAppStore()
  if (!store.health) await store.bootstrap()
  if (to.name !== 'onboarding' && store.health && !store.health.onboarding_completed) {
    return { name: 'onboarding' }
  }
  return true
})

export default router
