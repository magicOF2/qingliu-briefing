<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api'
import { useI18n } from '../i18n'
import { useAppStore } from '../stores/app'

const { t } = useI18n()
const store = useAppStore()
const route = useRoute()

const groups = ref([])
const articles = ref([])
const laterArticles = ref([])
const searchQuery = ref('')
const articleSort = ref('score')
const favoriteOnly = ref(false)
const activeGroup = ref(null)
const activeVersionId = ref(null)
const activeDigest = ref(null)
const expandedStories = ref({})
const busy = ref(false)
const notice = ref('')

const displayStories = computed(() => {
  const language = store.settings?.appearance?.language || 'zh'
  const clusters = language === 'en' ? activeDigest.value?.story_clusters_en : activeDigest.value?.story_clusters
  return clusters?.length ? clusters : (activeDigest.value?.story_clusters || [])
})

async function refresh() {
  groups.value = await api.digestGroups()
  await loadArticles()
  await refreshLater()
}

async function refreshLater() {
  laterArticles.value = await api.articles({ status: 'selected', read_state: 'later', limit: 100 })
}

async function loadArticles() {
  articles.value = await api.articles({
    status: 'selected',
    limit: 50,
    q: searchQuery.value || undefined,
    sort: articleSort.value,
    favorite: favoriteOnly.value || undefined
  })
}

async function runPipeline() {
  if (busy.value) return
  busy.value = true
  notice.value = ''
  try {
    const result = await api.runPipeline({ collect: true, push: false })
    if (result.skipped) {
      notice.value = t('pipeline_skipped')
      busy.value = false
      return
    }
    notice.value = t('pipeline_started')
    await pollPipelineJob(result.job_id)
  } catch (error) {
    notice.value = error.message
    busy.value = false
  }
}

async function pollPipelineJob(jobId) {
  for (let i = 0; i < 240; i++) {
    await new Promise((resolve) => setTimeout(resolve, 2000))
    const job = await api.job(jobId)
    if (job.status === 'success') {
      notice.value = job.message || t('run_done')
      busy.value = false
      await refresh()
      return
    }
    if (job.status === 'failed') {
      notice.value = job.message || t('run_failed')
      busy.value = false
      return
    }
    notice.value = t('pipeline_progress', { progress: job.progress || 0 })
  }
  notice.value = t('run_timeout')
  busy.value = false
}

// 启动即跑/已有任务时，页面加载后按钮直接显示运行状态
async function checkPipelineStatus() {
  try {
    const status = await api.pipelineStatus()
    if (status.running) {
      busy.value = true
      notice.value = t('pipeline_running')
    }
  } catch {
    // 状态查询失败不阻塞页面
  }
}

async function toggleStoryFavorite(story) {
  if (!activeDigest.value) return
  const key = activeDigest.value.id * 1000 + story.story_id
  const favorite = !story.favorite
  await api.setFavorite('story', key, favorite)
  story.favorite = favorite
}

async function shareArticle(article) {
  const shareData = {
    title: article.title || '',
    text: `${article.title}\n${article.source_name || ''} ${article.url || ''}`,
    url: article.url || ''
  }
  if (navigator.share) {
    try {
      await navigator.share(shareData)
      return
    } catch {
      // 用户取消分享或分享失败，回退到复制链接
    }
  }
  await copyToClipboard(article.url)
}

async function shareDigest() {
  if (!activeDigest.value) return
  const base = store.settings?.push?.public_base_url || ''
  const url = base ? `${base}/digest/${activeDigest.value.id}` : `/digest/${activeDigest.value.id}`
  const shareData = {
    title: activeDigest.value.topic_name || '',
    text: `${activeDigest.value.topic_name || '清流简报'} - ${activeDigest.value.overview || ''}`,
    url
  }
  if (navigator.share) {
    try {
      await navigator.share(shareData)
      return
    } catch {
      // 用户取消分享或分享失败，回退到复制链接
    }
  }
  await copyToClipboard(url)
}

async function copyToClipboard(text) {
  try {
    await navigator.clipboard.writeText(text)
    notice.value = t('copied')
  } catch {
    notice.value = t('copy_failed')
  }
}

async function openGroup(group) {
  if (activeGroup.value?.topic_id === group.topic_id) {
    activeGroup.value = null
    activeDigest.value = null
    return
  }
  activeGroup.value = group
  activeVersionId.value = group.latest.id
  await loadDigest(group.latest.id)
}

async function openDigestById(digestId) {
  const id = Number(digestId)
  const group = groups.value.find((item) => item.versions.some((version) => version.id === id))
  if (!group) return
  activeGroup.value = group
  activeVersionId.value = id
  await loadDigest(id)
}

async function loadDigest(id) {
  activeDigest.value = await api.digest(id)
  // 标记已收藏的话题
  try {
    const fav = await api.favorites()
    const favKeys = new Set(fav.stories.map((item) => item.digest_id * 1000 + item.story_id))
    for (const cluster of [activeDigest.value.story_clusters, activeDigest.value.story_clusters_en]) {
      for (const story of cluster || []) {
        story.favorite = favKeys.has(activeDigest.value.id * 1000 + story.story_id)
      }
    }
  } catch {
    // 收藏状态加载失败不阻塞阅读
  }
}

async function selectVersion() {
  await loadDigest(activeVersionId.value)
}

function toggleStory(storyId) {
  expandedStories.value[storyId] = !expandedStories.value[storyId]
}

function storyArticles(story) {
  const ids = new Set((story.article_ids || []).map(Number))
  return (activeDigest.value?.articles || []).filter((article) => ids.has(Number(article.id)))
}

async function toggleLater(item) {
  const next = item.read_state === 'later' ? 'unread' : 'later'
  await api.markRead(item.id, next)
  item.read_state = next
  await refreshLater()
}

async function markRead(item) {
  await api.markRead(item.id, 'read')
  item.read_state = 'read'
  await refreshLater()
}

async function toggleTopicFavorite(group) {
  if (!group.topic_id) return
  const favorite = !group.favorite
  await api.setFavorite('topic', group.topic_id, favorite)
  group.favorite = favorite
}

async function toggleArticleFavorite(article) {
  const favorite = !article.favorite
  await api.setFavorite('article', article.id, favorite)
  article.favorite = favorite
}

async function dislike(item) {
  if (item.feedback === 'dislike') {
    await api.feedback(item.id, 'none')
    item.feedback = ''
    notice.value = t('notice_cancel')
  } else {
    await api.feedback(item.id, 'dislike')
    item.feedback = 'dislike'
    notice.value = t('notice_dislike')
  }
}

function scoreStyle(score) {
  if (score >= 0.75) return 'bg-emerald-100 text-emerald-700'
  if (score >= 0.55) return 'bg-amber-100 text-amber-700'
  return 'bg-slate-100 text-slate-600'
}

function confidenceLabel(article) {
  const map = {
    verified: t('confidence_verified'),
    'cross-referenced': t('confidence_cross'),
    'single-source': t('confidence_single'),
    opinion: t('confidence_opinion')
  }
  return map[article.confidence] || ''
}

function confidenceStyle(confidence) {
  const map = {
    verified: 'bg-emerald-100 text-emerald-700',
    'cross-referenced': 'bg-sky-100 text-sky-700',
    'single-source': 'bg-slate-100 text-slate-600',
    opinion: 'bg-amber-100 text-amber-700'
  }
  return map[confidence] || 'bg-slate-100 text-slate-600'
}

onMounted(async () => {
  await checkPipelineStatus()
  await refresh()
  if (route.params.id) await openDigestById(route.params.id)
})

watch(() => route.params.id, async (id) => {
  if (id) {
    await refresh()
    await openDigestById(id)
  }
})
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <h1 class="text-2xl font-semibold">{{ t('home_title') }}</h1>
        <p class="text-sm text-slate-500">{{ t('home_subtitle') }}</p>
      </div>
      <button
        class="rounded-lg bg-brand-600 px-4 py-2 text-white disabled:opacity-50"
        :disabled="busy"
        @click="runPipeline"
      >
        {{ busy ? t('running') : t('generate') }}
      </button>
    </div>

    <p v-if="notice" class="rounded-lg bg-brand-50 px-4 py-3 text-sm text-brand-700">{{ notice }}</p>

    <section v-if="groups.length" class="grid gap-4 md:grid-cols-[1fr_2fr]">
      <div class="rounded-xl border border-slate-200 bg-white p-4 h-fit">
        <div class="mb-3 flex items-center justify-between">
          <h2 class="font-medium text-slate-700">{{ t('topic_briefs') }}</h2>
          <button v-if="activeDigest" class="text-xs text-slate-400 hover:text-slate-600" @click="activeGroup = null; activeDigest = null">{{ t('collapse') }}</button>
        </div>
        <ul class="space-y-2">
          <li v-for="group in groups" :key="group.topic_id">
            <div
              class="flex items-center gap-2 rounded-lg border"
              :class="activeGroup?.topic_id === group.topic_id ? 'border-brand-500 bg-brand-50' : 'border-slate-200'"
            >
              <button class="min-w-0 flex-1 px-3 py-2 text-left hover:border-brand-500" @click="openGroup(group)">
                <span class="block min-w-0">
                  <span class="block truncate text-sm font-medium">{{ group.topic_name }}</span>
                  <span class="block text-xs text-slate-500">{{ group.latest.date }} · {{ t('versions', { count: group.version_count }) }} · {{ t('latest') }} {{ group.latest.article_count }} {{ t('articles_unit') }}</span>
                </span>
              </button>
              <button
                v-if="group.topic_id"
                class="px-3 py-2 text-base text-amber-500 hover:opacity-70"
                :title="group.favorite ? t('unfavorite') : t('favorite')"
                @click="toggleTopicFavorite(group)"
              >
                {{ group.favorite ? '★' : '☆' }}
              </button>
            </div>
          </li>
        </ul>
      </div>

      <div v-if="activeDigest" class="rounded-xl border border-slate-200 bg-white p-4">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <h2 class="text-lg font-semibold">{{ activeDigest.topic_name }}</h2>
          <div class="flex flex-wrap items-center gap-2">
            <select
              v-if="activeGroup"
              v-model.number="activeVersionId"
              class="rounded-lg border border-slate-300 px-2 py-1 text-sm"
              @change="selectVersion"
            >
              <option v-for="version in activeGroup.versions" :key="version.id" :value="version.id">
                {{ version.date }} {{ version.created_at?.slice(11, 16) }}（{{ version.article_count }} {{ t('articles_unit') }}）{{ version.id === activeGroup.latest.id ? t('latest') : '' }}
              </option>
            </select>
            <a :href="`/api/digests/${activeDigest.id}/export`" class="text-sm text-brand-600 hover:underline">{{ t('export_markdown') }}</a>
            <button class="text-sm text-brand-600 hover:underline" @click="shareDigest">{{ t('share') }}</button>
          </div>
        </div>
        <p v-if="activeDigest.overview" class="mt-3 rounded-lg bg-slate-50 p-3 text-sm text-slate-700">
          <span class="mb-1 block font-medium text-slate-500">{{ t('today_overview') }}</span>{{ activeDigest.overview }}
        </p>
        <template v-if="displayStories.length">
          <div class="mt-4 space-y-4">
            <div v-for="story in displayStories" :key="story.story_id" class="rounded-xl border border-slate-200 p-4">
              <div class="flex items-start justify-between gap-3">
                <div class="min-w-0">
                  <h3 class="font-semibold text-slate-900">{{ story.story_title }}</h3>
                  <p class="mt-1 text-xs text-slate-500">{{ t('story_sources', { count: story.source_count }) }} · {{ t('story_reports', { count: story.article_ids.length }) }}</p>
                </div>
                <div class="flex shrink-0 items-center gap-1">
                  <button
                    class="text-base text-amber-500 hover:opacity-70"
                    :title="story.favorite ? t('unfavorite') : t('favorite_story')"
                    @click="toggleStoryFavorite(story)"
                  >
                    {{ story.favorite ? '★' : '☆' }}
                  </button>
                  <button
                    class="shrink-0 rounded-lg border px-2 py-1 text-xs text-slate-500 hover:border-brand-500 hover:text-brand-600"
                    @click="toggleStory(story.story_id)"
                  >
                    {{ expandedStories[story.story_id] ? t('hide_sources') : t('view_sources') }}
                  </button>
                </div>
              </div>
              <p class="mt-3 text-sm text-slate-700">{{ story.summary }}</p>
              <div v-if="expandedStories[story.story_id]" class="mt-3 space-y-2 border-t border-slate-100 pt-3">
                <div v-for="article in storyArticles(story)" :key="article.id" class="flex items-start justify-between gap-3 text-sm">
                  <div class="min-w-0">
                    <router-link :to="`/read/${article.id}`" class="font-medium text-slate-800 hover:text-brand-600">
                      {{ article.title }}
                    </router-link>
                    <div class="mt-0.5 text-xs text-slate-500">
                      {{ article.source_name }} · <span class="rounded px-1 py-0.5 font-medium" :class="scoreStyle(article.score)">{{ article.score.toFixed(2) }}</span>
                      <a :href="article.url" target="_blank" rel="noreferrer" class="ml-2 text-brand-600 hover:underline">{{ t('view_original') }}</a>
                    </div>
                  </div>
                  <div class="flex shrink-0 items-center gap-1">
                    <button
                      class="text-base text-amber-500 hover:opacity-70"
                      :title="article.favorite ? t('unfavorite') : t('favorite')"
                      @click="toggleArticleFavorite(article)"
                    >
                      {{ article.favorite ? '★' : '☆' }}
                    </button>
                    <button
                      class="rounded-full border px-2 py-0.5 text-xs transition-colors"
                      :class="article.feedback === 'dislike' ? 'border-red-200 bg-red-50 text-red-600' : 'border-slate-200 text-slate-500 hover:border-red-200 hover:text-red-500'"
                      @click="dislike(article)"
                    >
                      {{ article.feedback === 'dislike' ? t('marked_not_interested') : t('not_interested') }}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </template>
        <article v-else class="mt-4 space-y-4">
          <div v-for="article in activeDigest.articles" :key="article.id" class="border-b border-slate-100 pb-4 last:border-0">
            <div class="flex items-start justify-between gap-3">
              <router-link :to="`/read/${article.id}`" class="font-medium text-slate-900 hover:text-brand-600">
                {{ article.title }}
              </router-link>
              <span class="rounded px-2 py-1 text-xs font-medium" :class="scoreStyle(article.score)">{{ article.score.toFixed(2) }}</span>
            </div>
            <div class="mt-1 text-xs text-slate-500">{{ article.source_name }} · {{ article.published_at?.slice(0, 10) }} ·
              <a :href="article.url" target="_blank" rel="noreferrer" class="text-brand-600 hover:underline">{{ t('view_original') }}</a>
            </div>
            <div class="mt-1 flex items-center gap-2 text-xs">
              <span v-if="article.confidence" class="rounded px-1.5 py-0.5 font-medium" :class="confidenceStyle(article.confidence)">
                {{ confidenceLabel(article) }}
              </span>
              <span v-if="article.source_count > 1" class="text-slate-500">{{ article.source_count }} {{ t('source_count_unit') }}</span>
              <button
                class="rounded-full border px-2 py-0.5 transition-colors"
                :class="article.feedback === 'dislike' ? 'border-red-200 bg-red-50 text-red-600' : 'border-slate-200 text-slate-500 hover:border-red-200 hover:text-red-500'"
                @click="dislike(article)"
              >
                {{ article.feedback === 'dislike' ? t('marked_not_interested') : t('not_interested') }}
              </button>
            </div>
            <p v-if="article.takeaway && article.takeaway !== article.summary" class="mt-1 text-sm font-medium text-slate-800">
              {{ article.takeaway }}
            </p>
            <p v-if="article.reason" class="mt-1 text-sm text-slate-600">{{ article.reason }}</p>
            <p v-if="article.summary" class="mt-1 text-sm text-slate-500 line-clamp-3">{{ article.summary }}</p>
            <div
              v-if="activeDigest.deep_summaries?.[String(article.id)]"
              class="mt-2 rounded-lg bg-brand-50 p-3 text-sm text-slate-700"
            >
              <div class="mb-1 font-medium text-brand-700">{{ t('key_points') }}</div>
              <pre class="whitespace-pre-wrap font-sans">{{ activeDigest.deep_summaries[String(article.id)] }}</pre>
            </div>
          </div>
        </article>
      </div>
    </section>

    <section v-if="articles.length || searchQuery || favoriteOnly" class="rounded-xl border border-slate-200 bg-white p-4">
      <div class="mb-3 flex flex-wrap items-center gap-2">
        <h2 class="font-medium text-slate-700">{{ t('latest_picks') }}</h2>
        <input
          v-model="searchQuery"
          class="rounded-lg border border-slate-300 px-2 py-1 text-sm"
          :placeholder="t('search_placeholder')"
          @input="loadArticles"
        />
        <select v-model="articleSort" class="rounded-lg border border-slate-300 px-2 py-1 text-sm" @change="loadArticles">
          <option value="score">{{ t('sort_score') }}</option>
          <option value="time">{{ t('sort_time') }}</option>
        </select>
        <label class="flex items-center gap-1 text-xs text-slate-500">
          <input v-model="favoriteOnly" type="checkbox" class="h-4 w-4" @change="loadArticles" />{{ t('favorite_only') }}
        </label>
      </div>
      <div v-if="!articles.length" class="py-4 text-center text-sm text-slate-400">{{ t('no_results') }}</div>
      <div class="space-y-3">
        <div v-for="article in articles" :key="article.id" class="border-b border-slate-100 pb-3 last:border-0">
          <div class="min-w-0">
            <router-link :to="`/read/${article.id}`" class="font-medium hover:text-brand-600">{{ article.title }}</router-link>
            <div class="mt-1 text-xs text-slate-500">{{ article.source_name }} · {{ article.published_at?.slice(0, 10) }} ·
              <a :href="article.url" target="_blank" rel="noreferrer" class="text-brand-600 hover:underline">{{ t('view_original') }}</a>
            </div>
            <p v-if="article.reason" class="mt-1 text-xs text-slate-600">{{ article.reason }}</p>
            <div class="mt-1 flex items-center gap-2 text-xs">
              <span v-if="article.confidence" class="rounded px-1.5 py-0.5 font-medium" :class="confidenceStyle(article.confidence)">
                {{ confidenceLabel(article) }}
              </span>
              <button
                class="rounded-full border px-2 py-0.5 transition-colors"
                :class="article.feedback === 'dislike' ? 'border-red-200 bg-red-50 text-red-600' : 'border-slate-200 text-slate-500 hover:border-red-200 hover:text-red-500'"
                @click="dislike(article)"
              >
                {{ article.feedback === 'dislike' ? t('marked_not_interested') : t('not_interested') }}
              </button>
            </div>
          </div>
          <div class="mt-2 flex flex-wrap items-center gap-2">
            <button
              class="flex items-center gap-1 rounded-md border border-amber-300 px-2 py-1 text-xs text-amber-600"
              @click="toggleArticleFavorite(article)"
            >
              <span>{{ article.favorite ? '★' : '☆' }}</span>
              <span>{{ article.favorite ? t('favorite') : t('favorite') }}</span>
            </button>
            <button
              class="rounded-md border px-2 py-1 text-xs"
              :class="article.read_state === 'later' ? 'border-amber-300 bg-amber-50 text-amber-700' : 'border-brand-500 text-brand-600'"
              @click="toggleLater(article)"
            >
              {{ article.read_state === 'later' ? t('remove_later') : t('read_later') }}
            </button>
            <button
              v-if="article.read_state !== 'read'"
              class="rounded-md border border-slate-200 px-2 py-1 text-xs text-slate-500"
              @click="markRead(article)"
            >
              {{ t('mark_read') }}
            </button>
            <button
              class="rounded-md border border-slate-200 px-2 py-1 text-xs text-slate-500"
              @click="shareArticle(article)"
            >
              {{ t('share') }}
            </button>
          </div>
        </div>
      </div>
    </section>

    <section v-if="laterArticles.length" class="rounded-xl border border-slate-200 bg-white p-4">
      <h2 class="mb-3 font-medium text-slate-700">{{ t('read_later') }}</h2>
      <div class="space-y-3">
        <div v-for="article in laterArticles" :key="article.id" class="border-b border-slate-100 pb-3 last:border-0">
          <div class="min-w-0">
            <router-link :to="`/read/${article.id}`" class="font-medium hover:text-brand-600">{{ article.title }}</router-link>
            <div class="mt-1 text-xs text-slate-500">{{ article.source_name }} · {{ article.published_at?.slice(0, 10) }} ·
              <a :href="article.url" target="_blank" rel="noreferrer" class="text-brand-600 hover:underline">{{ t('view_original') }}</a>
            </div>
          </div>
          <div class="mt-2 flex flex-wrap items-center gap-2">
            <button
              class="flex items-center gap-1 rounded-md border border-amber-300 px-2 py-1 text-xs text-amber-600"
              @click="toggleArticleFavorite(article)"
            >
              <span>{{ article.favorite ? '★' : '☆' }}</span>
              <span>{{ t('favorite') }}</span>
            </button>
            <button
              class="rounded-md border border-amber-300 bg-amber-50 px-2 py-1 text-xs text-amber-700"
              @click="toggleLater(article)"
            >
              {{ t('remove_later') }}
            </button>
            <button
              class="rounded-md border border-slate-200 px-2 py-1 text-xs text-slate-500"
              @click="markRead(article)"
            >
              {{ t('mark_read') }}
            </button>
            <button
              class="rounded-md border border-slate-200 px-2 py-1 text-xs text-slate-500"
              @click="shareArticle(article)"
            >
              {{ t('share') }}
            </button>
          </div>
        </div>
      </div>
    </section>

    <div
      v-if="!groups.length && !articles.length && !busy"
      class="rounded-xl border border-dashed border-slate-200 bg-white p-10 text-center text-sm text-slate-400"
    >
      {{ t('empty') }}
    </div>
  </div>
</template>
