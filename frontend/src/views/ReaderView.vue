<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api'
import { useI18n } from '../i18n'

const { t } = useI18n()
const route = useRoute()

const article = ref(null)
const loading = ref(true)
const error = ref('')

onMounted(async () => {
  const id = Number(route.params.id)
  if (!id) {
    error.value = 'invalid id'
    loading.value = false
    return
  }
  try {
    article.value = await api.articleContent(id)
    // 阅读后自动标记已读
    try {
      await api.markRead(id, 'read')
    } catch {
      // 标记失败不影响阅读
    }
  } catch (err) {
    error.value = err.message
  } finally {
    loading.value = false
  }
})

function formattedDate(value) {
  return value ? String(value).slice(0, 10) : ''
}
</script>

<template>
  <div class="mx-auto max-w-3xl space-y-6">
    <div v-if="loading" class="rounded-xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-400">
      {{ t('reader_loading') }}
    </div>
    <div v-else-if="error" class="rounded-xl border border-slate-200 bg-white p-10 text-center text-sm text-red-500">
      {{ error }}
    </div>
    <article v-else-if="article" class="rounded-xl border border-slate-200 bg-white p-6 sm:p-10">
      <a class="text-sm text-brand-600 hover:underline" href="/" @click.prevent="$router.push('/')">← {{ t('nav_home') }}</a>
      <h1 class="mt-4 text-2xl font-semibold leading-snug text-slate-900">{{ article.title }}</h1>
      <div class="mt-3 flex flex-wrap items-center gap-2 text-sm text-slate-500">
        <span>{{ article.source_name }}</span>
        <span v-if="article.published_at">· {{ formattedDate(article.published_at) }}</span>
        <a :href="article.url" target="_blank" rel="noreferrer" class="text-brand-600 hover:underline">{{ t('view_original') }}</a>
      </div>
      <p v-if="article.takeaway" class="mt-4 rounded-lg bg-slate-50 p-3 text-sm font-medium text-slate-700">
        {{ article.takeaway }}
      </p>
      <div
        v-if="article.full_text"
        class="reader-body mt-6 space-y-4 text-[17px] leading-8 text-slate-800"
      >
        <p
          v-for="(para, index) in article.full_text.split(/\n\s*\n/)"
          :key="index"
        >
          {{ para }}
        </p>
      </div>
      <div v-else class="mt-6 rounded-lg bg-slate-50 p-4 text-sm text-slate-500">
        <p>{{ t('reader_no_fulltext') }}</p>
        <a :href="article.url" target="_blank" rel="noreferrer" class="mt-2 inline-block text-brand-600 hover:underline">{{ t('view_original') }}</a>
      </div>
    </article>
  </div>
</template>
