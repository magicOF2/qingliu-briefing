<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api'
import { useI18n } from '../i18n'

const { t } = useI18n()

const sources = ref([])
const topics = ref([])
const sourceTopics = ref({})
const form = ref({ name: '', url: '', category: '', weight: 1, enabled: true, rsshub_url: '' })
const editingId = ref(null)
const error = ref('')
const message = ref('')
const opmlInput = ref(null)

async function load() {
  sources.value = await api.sources()
  topics.value = await api.topics()
  const map = {}
  for (const topic of topics.value) {
    const rows = await api.topicSources(topic.id)
    for (const row of rows) {
      if (!map[row.source_id]) map[row.source_id] = []
      map[row.source_id].push(topic.name)
    }
  }
  sourceTopics.value = map
}

function resetForm() {
  form.value = { name: '', url: '', category: '', weight: 1, enabled: true, rsshub_url: '' }
  editingId.value = null
}

function edit(item) {
  editingId.value = item.id
  form.value = { name: item.name, url: item.url, category: item.category, weight: item.weight, enabled: !!item.enabled, rsshub_url: item.rsshub_url }
}

async function save() {
  error.value = ''
  try {
    if (editingId.value) await api.updateSource(editingId.value, form.value)
    else await api.createSource(form.value)
    resetForm()
    await load()
  } catch (err) { error.value = err.message }
}

async function remove(item) {
  if (!window.confirm(t('confirm_delete_source', { name: item.name }))) return
  await api.deleteSource(item.id)
  await load()
}

async function exportOpml() {
  error.value = ''
  message.value = ''
  try {
    const data = await api.opml()
    const blob = new Blob([data.opml], { type: 'application/xml' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = 'qingliu-sources.opml'
    link.click()
    URL.revokeObjectURL(url)
  } catch (err) {
    error.value = err.message
  }
}

async function onOpmlFile(event) {
  const file = event.target.files?.[0]
  if (!file) return
  error.value = ''
  message.value = ''
  try {
    const text = await file.text()
    const result = await api.importOpml(text)
    message.value = t('opml_imported', { count: result.created })
    await load()
  } catch (err) {
    error.value = err.message
  } finally {
    event.target.value = ''
  }
}

onMounted(load)
</script>

<template>
  <div class="space-y-6">
    <div>
      <h1 class="text-2xl font-semibold">{{ t('sources_title') }}</h1>
      <p class="text-sm text-slate-500">{{ t('sources_subtitle') }}</p>
      <div class="mt-3 flex gap-2">
        <button class="rounded-lg border border-brand-500 px-3 py-1.5 text-sm text-brand-600" @click="exportOpml">{{ t('export_opml') }}</button>
        <button class="rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-600" @click="opmlInput?.click()">{{ t('import_opml') }}</button>
        <input ref="opmlInput" type="file" accept=".opml,.xml,text/xml" class="hidden" @change="onOpmlFile" />
      </div>
    </div>

    <form class="rounded-xl border border-slate-200 bg-white p-4 space-y-3" @submit.prevent="save">
      <div v-if="error" class="rounded-lg bg-red-50 p-3 text-sm text-red-700">{{ error }}</div>
      <div v-if="message" class="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-700">{{ message }}</div>
      <div class="grid gap-3 sm:grid-cols-2">
        <input v-model="form.name" required :placeholder="t('source_name')" class="rounded-lg border border-slate-300 px-3 py-2" />
        <input v-model="form.url" required :placeholder="t('source_url')" class="rounded-lg border border-slate-300 px-3 py-2" />
      </div>
      <div class="grid gap-3 sm:grid-cols-[1fr_120px_120px]">
        <input v-model="form.category" :placeholder="t('category')" class="rounded-lg border border-slate-300 px-3 py-2" />
        <input v-model.number="form.weight" type="number" min="1" max="5" class="rounded-lg border border-slate-300 px-3 py-2" />
        <label class="flex items-center gap-2 text-sm text-slate-600"><input v-model="form.enabled" type="checkbox" />{{ t('enabled') }}</label>
      </div>
      <input v-model="form.rsshub_url" :placeholder="t('rsshub_url')" class="rounded-lg border border-slate-300 px-3 py-2" />
      <button class="rounded-lg bg-brand-600 px-4 py-2 text-white">{{ editingId ? t('save_changes') : t('add_source') }}</button>
    </form>

    <div class="grid gap-3 md:grid-cols-2">
      <div v-for="item in sources" :key="item.id" class="rounded-xl border border-slate-200 bg-white p-4">
        <div class="flex items-start justify-between">
          <div class="min-w-0">
            <h2 class="font-medium">{{ item.name }} <span v-if="!item.enabled" class="text-xs text-slate-400">{{ t('disabled') }}</span></h2>
            <p class="mt-1 truncate text-xs text-slate-500">{{ item.url }}</p>
            <p class="mt-1 text-xs text-slate-400">{{ item.category }} · {{ t('weight') }} {{ item.weight }}</p>
            <p v-if="item.total_success || item.total_failures" class="mt-1 text-xs" :class="item.consecutive_failures >= 3 ? 'text-red-600' : 'text-slate-400'">
              {{ t('source_health', { ok: item.total_success || 0, fail: item.total_failures || 0, consecutive: item.consecutive_failures || 0 }) }}
              <span v-if="item.consecutive_failures >= 3">{{ t('source_auto_disabled') }}</span>
            </p>
            <div v-if="sourceTopics[item.id]?.length" class="mt-2 flex flex-wrap gap-1">
              <span v-for="name in sourceTopics[item.id]" :key="name" class="rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-500">{{ name }}</span>
            </div>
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
