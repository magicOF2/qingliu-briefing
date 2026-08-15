<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api'
import { useI18n } from '../i18n'

const { t } = useI18n()
const topics = ref([])
const articles = ref([])
const loading = ref(true)
const error = ref('')

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await api.favorites()
    topics.value = data.topics || []
    articles.value = data.articles || []
  } catch (err) {
    error.value = err.message
  } finally {
    loading.value = false
  }
}

async function removeTopicFavorite(topic) {
  await api.setFavorite('topic', topic.id, false)
  await load()
}

async function removeArticleFavorite(article) {
  await api.setFavorite('article', article.id, false)
  await load()
}

async function toggleLater(article) {
  const next = article.read_state === 'later' ? 'unread' : 'later'
  await api.markRead(article.id, next)
  article.read_state = next
}

async function markRead(article) {
  await api.markRead(article.id, 'read')
  article.read_state = 'read'
}

onMounted(load)
</script>

<template>
  <div class="space-y-6">
    <div>
      <h1 class="text-2xl font-semibold">{{ t('favorites_title') }}</h1>
      <p class="text-sm text-slate-500">{{ t('favorites_subtitle') }}</p>
    </div>

    <div v-if="error" class="rounded-lg bg-red-50 p-3 text-sm text-red-700">{{ error }}</div>

    <section v-if="topics.length" class="rounded-xl border border-slate-200 bg-white p-4">
      <h2 class="mb-3 font-medium text-slate-700">{{ t('favorite_topics') }}</h2>
      <div class="space-y-3">
        <div v-for="topic in topics" :key="topic.id" class="flex items-start justify-between gap-4 border-b border-slate-100 pb-3 last:border-0">
          <div class="min-w-0">
            <h3 class="font-medium">{{ topic.name }}</h3>
            <p class="mt-1 text-sm text-slate-500">{{ topic.description }}</p>
          </div>
          <button class="shrink-0 rounded-lg border border-slate-200 px-2 py-1 text-xs text-slate-500" @click="removeTopicFavorite(topic)">
            {{ t('unfavorite') }}
          </button>
        </div>
      </div>
    </section>

    <section v-if="articles.length" class="rounded-xl border border-slate-200 bg-white p-4">
      <h2 class="mb-3 font-medium text-slate-700">{{ t('favorite_articles') }}</h2>
      <div class="space-y-3">
        <div v-for="article in articles" :key="article.id" class="flex items-start justify-between gap-4 border-b border-slate-100 pb-3 last:border-0">
          <div class="min-w-0">
            <router-link :to="`/read/${article.id}`" class="font-medium hover:text-brand-600">{{ article.title }}</router-link>
            <div class="mt-1 text-xs text-slate-500">{{ article.source_name }} · {{ article.published_at?.slice(0, 10) }} ·
              <a :href="article.url" target="_blank" rel="noreferrer" class="text-brand-600 hover:underline">{{ t('view_original') }}</a>
            </div>
          </div>
          <div class="flex shrink-0 items-center gap-2">
            <button class="rounded px-2 py-1 text-xs border border-slate-200 text-slate-500" @click="removeArticleFavorite(article)">
              {{ t('unfavorite') }}
            </button>
            <button
              class="rounded px-2 py-1 text-xs border"
              :class="article.read_state === 'later' ? 'border-amber-300 text-amber-700' : 'border-brand-500 text-brand-600'"
              @click="toggleLater(article)"
            >
              {{ article.read_state === 'later' ? t('remove_later') : t('read_later') }}
            </button>
            <button v-if="article.read_state !== 'read'" class="rounded px-2 py-1 text-xs border border-slate-200 text-slate-500" @click="markRead(article)">
              {{ t('mark_read') }}
            </button>
          </div>
        </div>
      </div>
    </section>

    <div
      v-if="!loading && !topics.length && !articles.length"
      class="rounded-xl border border-dashed border-slate-200 bg-white p-10 text-center text-sm text-slate-400"
    >
      {{ t('favorites_empty') }}
    </div>
  </div>
</template>
