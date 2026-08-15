<script setup>
import { computed, onMounted, watch } from 'vue'
import { RouterLink, RouterView } from 'vue-router'
import { useAppStore } from './stores/app'
import { useI18n } from './i18n'

const store = useAppStore()
const { t } = useI18n()
onMounted(() => store.bootstrap())

const FONTS = {
  system: '"Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif',
  noto: '"Noto Sans SC", "PingFang SC", "Microsoft YaHei", sans-serif',
  yahei: '"Microsoft YaHei", "PingFang SC", sans-serif',
  songti: '"Songti SC", "SimSun", serif',
  kaiti: '"Kaiti SC", "KaiTi", serif',
  mono: '"JetBrains Mono", "Cascadia Code", Consolas, monospace'
}

const fontFamily = computed(() => store.settings?.appearance?.font_family || 'system')
const theme = computed(() => store.settings?.appearance?.theme || 'system')
const fontSize = computed(() => store.settings?.appearance?.font_size || 'medium')
const language = computed(() => store.settings?.appearance?.language || 'zh')

const FONT_SIZES = {
  small: '14px',
  medium: '16px',
  large: '18px',
  xlarge: '20px'
}

function applyFont(key) {
  document.documentElement.style.setProperty('--app-font', FONTS[key] || FONTS.system)
}

function applyTheme(value) {
  const dark = value === 'dark' || (value === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
}

function applyFontSize(value) {
  document.documentElement.style.fontSize = FONT_SIZES[value] || FONT_SIZES.medium
}

watch(fontFamily, applyFont, { immediate: true })
watch(language, (value) => {
  localStorage.setItem('qingliu_lang', value)
}, { immediate: true })
watch([theme, fontSize], ([themeValue, fontSizeValue]) => {
  applyTheme(themeValue)
  applyFontSize(fontSizeValue)
}, { immediate: true })

if (window.matchMedia) {
  const systemTheme = window.matchMedia('(prefers-color-scheme: dark)')
  systemTheme.addEventListener('change', () => {
    if ((store.settings?.appearance?.theme || 'system') === 'system') applyTheme('system')
  })
}
</script>

<template>
  <div class="min-h-screen text-slate-900">
    <header class="bg-white border-b border-slate-200 sticky top-0 z-20">
      <div class="mx-auto max-w-6xl px-4 h-14 flex items-center justify-between">
        <RouterLink to="/" class="font-semibold text-brand-700">
          {{ t('app_name') }}<span v-if="store.health?.version" class="ml-1 text-xs font-normal text-slate-400">v{{ store.health.version }}</span>
        </RouterLink>
        <nav class="hidden sm:flex items-center gap-4 text-sm text-slate-600">
          <RouterLink to="/" class="hover:text-brand-600">{{ t('nav_home') }}</RouterLink>
          <RouterLink to="/topics" class="hover:text-brand-600">{{ t('nav_topics') }}</RouterLink>
          <RouterLink to="/sources" class="hover:text-brand-600">{{ t('nav_sources') }}</RouterLink>
          <RouterLink to="/favorites" class="hover:text-brand-600">{{ t('nav_favorites') }}</RouterLink>
          <RouterLink to="/stats" class="hover:text-brand-600">{{ t('nav_stats') }}</RouterLink>
          <RouterLink to="/settings" class="hover:text-brand-600">{{ t('nav_settings') }}</RouterLink>
        </nav>
      </div>
    </header>

    <main class="mx-auto max-w-6xl px-4 py-6 pb-24 sm:pb-6">
      <div v-if="store.error" class="rounded-lg bg-red-50 text-red-700 p-4 mb-4">
        {{ store.error }}
      </div>
      <RouterView />
    </main>

    <!-- 移动端底部导航 -->
    <nav class="fixed bottom-0 inset-x-0 z-20 bg-white border-t border-slate-200 sm:hidden pb-[env(safe-area-inset-bottom)]">
      <div class="flex items-stretch justify-around h-14 text-xs text-slate-500">
        <RouterLink to="/" class="flex flex-col items-center justify-center gap-0.5 flex-1">
          <span class="text-base leading-none">📰</span>{{ t('nav_home') }}
        </RouterLink>
        <RouterLink to="/topics" class="flex flex-col items-center justify-center gap-0.5 flex-1">
          <span class="text-base leading-none">🎯</span>{{ t('nav_topics') }}
        </RouterLink>
        <RouterLink to="/favorites" class="flex flex-col items-center justify-center gap-0.5 flex-1">
          <span class="text-base leading-none">⭐</span>{{ t('nav_favorites') }}
        </RouterLink>
        <RouterLink to="/stats" class="flex flex-col items-center justify-center gap-0.5 flex-1">
          <span class="text-base leading-none">📊</span>{{ t('nav_stats') }}
        </RouterLink>
        <RouterLink to="/settings" class="flex flex-col items-center justify-center gap-0.5 flex-1">
          <span class="text-base leading-none">⚙️</span>{{ t('nav_settings') }}
        </RouterLink>
      </div>
    </nav>
  </div>
</template>
