<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api'
import { useI18n } from '../i18n'

const { t } = useI18n()

const topics = ref([])
const catalogSources = ref([])
const sourceSelections = ref({})
const suggestions = ref([])
const form = ref({ name: '', description: '', keywords: '', threshold: 0.5, enabled: true })
const editingId = ref(null)
const error = ref('')
const sourceError = ref('')
const suggestLoading = ref(false)

async function load() { topics.value = await api.topics() }

function makeSelections() {
  const selections = {}
  for (const item of catalogSources.value) {
    selections[item.id] = { id: item.id, checked: false, weight: item.weight || 1, enabled: true }
  }
  sourceSelections.value = selections
}

async function loadCatalogSources() {
  catalogSources.value = await api.sources()
}

async function loadTopicSources(topicId) {
  const rows = await api.topicSources(topicId)
  for (const row of rows) {
    const entry = sourceSelections.value[row.source_id]
    if (entry) {
      entry.checked = true
      entry.weight = row.weight
      entry.enabled = !!row.enabled
    }
  }
}

function resetForm() {
  form.value = { name: '', description: '', keywords: '', threshold: 0.5, enabled: true }
  editingId.value = null
  suggestions.value = []
  sourceError.value = ''
  makeSelections()
}

async function edit(item) {
  editingId.value = item.id
  form.value = { name: item.name, description: item.description, keywords: item.keywords, threshold: item.threshold, enabled: !!item.enabled }
  suggestions.value = []
  sourceError.value = ''
  await loadTopicSources(item.id)
}

async function save() {
  error.value = ''
  sourceError.value = ''
  try {
    let topicId = editingId.value
    if (topicId) await api.updateTopic(topicId, form.value)
    else topicId = (await api.createTopic(form.value)).id
    const selected = Object.values(sourceSelections.value)
      .filter((entry) => entry && entry.checked)
      .map((entry) => ({ source_id: entry.id, weight: entry.weight || 1, enabled: !!entry.enabled }))
    await api.updateTopicSources(topicId, selected)
    resetForm()
    await Promise.all([load(), loadCatalogSources()])
  } catch (err) {
    error.value = err.message
  }
}

async function remove(item) {
  if (!window.confirm(t('confirm_delete_topic', { name: item.name }))) return
  await api.deleteTopic(item.id)
  await load()
}

async function suggest() {
  if (!editingId.value) return
  suggestLoading.value = true
  sourceError.value = ''
  try {
    suggestions.value = await api.suggestTopicSources(editingId.value)
  } catch (err) {
    sourceError.value = err.message
  } finally {
    suggestLoading.value = false
  }
}

function useSuggestion(item) {
  if (item.source_id) {
    const entry = sourceSelections.value[item.source_id]
    if (entry) {
      entry.checked = true
      entry.weight = item.weight || entry.weight || 1
    }
    return
  }
  addSuggestedSource(item)
}

async function addSuggestedSource(item) {
  sourceError.value = ''
  try {
    const created = await api.createSource({
      name: item.name,
      url: item.url,
      category: t('recommended_category'),
      weight: item.weight || 1,
      enabled: true
    })
    await loadCatalogSources()
    sourceSelections.value[created.id] = {
      id: created.id,
      checked: true,
      weight: item.weight || 1,
      enabled: true
    }
  } catch (err) {
    sourceError.value = err.message
  }
}

onMounted(async () => {
  await Promise.all([load(), loadCatalogSources()])
  makeSelections()
})
</script>

<template>
  <div class="space-y-6">
    <div>
      <h1 class="text-2xl font-semibold">{{ t('topics_title') }}</h1>
      <p class="text-sm text-slate-500">{{ t('topics_subtitle') }}</p>
    </div>

    <form class="rounded-xl border border-slate-200 bg-white p-4 space-y-3" @submit.prevent="save">
      <div v-if="error" class="rounded-lg bg-red-50 p-3 text-sm text-red-700">{{ error }}</div>
      <div class="grid gap-3 sm:grid-cols-2">
        <input v-model="form.name" required :placeholder="t('topic_name')" class="rounded-lg border border-slate-300 px-3 py-2" />
        <input v-model="form.keywords" :placeholder="t('keywords')" class="rounded-lg border border-slate-300 px-3 py-2" />
      </div>
      <div class="grid gap-3 sm:grid-cols-[1fr_120px_80px]">
        <input v-model="form.description" :placeholder="t('description')" class="rounded-lg border border-slate-300 px-3 py-2" />
        <input v-model.number="form.threshold" type="number" min="0" max="1" step="0.05" class="rounded-lg border border-slate-300 px-3 py-2" />
        <label class="flex items-center gap-2 text-sm text-slate-600"><input v-model="form.enabled" type="checkbox" />{{ t('enabled') }}</label>
      </div>

      <section class="rounded-lg border border-slate-200 p-3 space-y-3">
        <div class="flex items-center justify-between">
          <h2 class="font-medium">{{ t('sources_label') }}</h2>
          <button type="button" class="rounded-lg bg-brand-50 px-3 py-1.5 text-sm text-brand-700 disabled:opacity-50" :disabled="suggestLoading || !editingId" @click="suggest">
            {{ suggestLoading ? t('recommending') : t('recommend_sources') }}
          </button>
        </div>
        <p v-if="!editingId" class="text-xs text-slate-400">{{ t('new_topic_hint') }}</p>
        <div v-if="sourceError" class="rounded-lg bg-red-50 p-3 text-sm text-red-700">{{ sourceError }}</div>

        <div v-if="suggestions.length" class="space-y-2">
          <div v-for="item in suggestions" :key="item.url" class="flex items-center gap-2 rounded-lg border border-brand-200 bg-brand-50 p-2 text-sm">
            <button v-if="item.source_id" type="button" class="rounded-lg bg-brand-600 px-2 py-1 text-xs text-white" @click="useSuggestion(item)">{{ t('select') }}</button>
            <button v-else type="button" class="rounded-lg bg-brand-600 px-2 py-1 text-xs text-white" @click="useSuggestion(item)">{{ t('add') }}</button>
            <div class="min-w-0 flex-1">
              <p class="truncate font-medium">{{ item.name }}</p>
              <p class="truncate text-xs text-slate-500">{{ item.url }}</p>
            </div>
            <span class="text-xs text-slate-400">{{ item.already_associated ? t('already_associated') : item.reason }}</span>
          </div>
        </div>

        <div class="max-h-72 space-y-2 overflow-y-auto">
          <div v-for="item in catalogSources" :key="item.id" class="flex items-center gap-3 rounded-lg border border-slate-200 p-2">
            <input type="checkbox" v-model="sourceSelections[item.id].checked" class="h-4 w-4" />
            <div class="min-w-0 flex-1">
              <p class="truncate text-sm font-medium">{{ item.name }}</p>
              <p class="truncate text-xs text-slate-400">{{ item.category }} · {{ item.url }}</p>
            </div>
            <input v-model.number="sourceSelections[item.id].weight" type="number" min="1" max="5" :disabled="!sourceSelections[item.id].checked" class="w-16 rounded-lg border border-slate-300 px-2 py-1 text-sm" />
            <label class="flex items-center gap-1 text-xs text-slate-500">
              <input type="checkbox" v-model="sourceSelections[item.id].enabled" :disabled="!sourceSelections[item.id].checked" />{{ t('enabled') }}
            </label>
          </div>
        </div>
      </section>

      <button class="rounded-lg bg-brand-600 px-4 py-2 text-white">{{ editingId ? t('save_changes') : t('add_topic') }}</button>
    </form>

    <div class="grid gap-3 md:grid-cols-2">
      <div v-for="item in topics" :key="item.id" class="rounded-xl border border-slate-200 bg-white p-4">
        <div class="flex items-start justify-between">
          <div>
            <h2 class="font-medium">{{ item.name }}</h2>
            <p class="mt-1 text-sm text-slate-500">{{ item.description }}</p>
            <p class="mt-1 text-xs text-slate-400">{{ t('threshold') }} {{ item.threshold }} · {{ item.enabled ? t('enabled_status') : t('disabled_status') }}</p>
            <p class="mt-1 text-xs text-slate-400">{{ item.keywords }}</p>
          </div>
          <div class="flex gap-2">
            <button class="text-sm text-brand-600" @click="edit(item)">{{ t('edit') }}</button>
            <button class="text-sm text-red-500" @click="remove(item)">{{ t('delete') }}</button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
