<script setup>
import { onMounted, ref } from 'vue'
import { api, setToken } from '../api'
import { useI18n } from '../i18n'

const { t } = useI18n()

const settings = ref(null)
const timesText = ref('')
const message = ref('')
const error = ref('')
const busy = ref(false)
const translating = ref(false)

async function load() {
  settings.value = await api.settings()
  timesText.value = Array.isArray(settings.value.scheduler?.times)
    ? settings.value.scheduler.times.join(',')
    : ''
}

async function save() {
  busy.value = true
  error.value = ''
  message.value = ''
  try {
    const parsedTimes = parseTimes(timesText.value)
    if (settings.value?.scheduler?.enabled && parsedTimes.length === 0) {
      error.value = t('schedule_error')
      return
    }
    settings.value.scheduler.times = parsedTimes
    settings.value = await api.updateSettings(settings.value)
    message.value = t('saved')
    timesText.value = parsedTimes.join(',')
  } catch (err) { error.value = err.message } finally { busy.value = false }
}

function parseTimes(value) {
  return String(value || '')
    .replace(/，/g, ',')
    .split(',')
    .map((item) => item.trim())
    .filter((item) => /^([01]?\d|2[0-3]):[0-5]\d$/.test(item))
}

async function resetToken() {
  const data = await api.resetToken()
  settings.value.security.access_token = data.access_token
  setToken(data.access_token)
  message.value = t('token_reset')
}

async function testPush(channel = 'all') {
  busy.value = true
  error.value = ''
  message.value = ''
  try {
    const data = await api.testPush(channel)
    const ok = data.results.every((item) => item.ok)
    message.value = ok
      ? t('push_test_ok')
      : t('push_test_done', {
          details: data.results.map((item) => `${item.channel}: ${item.ok ? t('success') : item.error}`).join('；')
        })
  } catch (err) { error.value = err.message } finally { busy.value = false }
}

async function translateStories() {
  translating.value = true
  error.value = ''
  message.value = ''
  try {
    const result = await api.translateStories()
    message.value = t('translate_started')
    await pollJob(result.job_id)
  } catch (err) { error.value = err.message } finally { translating.value = false }
}

async function pollJob(jobId) {
  for (let i = 0; i < 180; i++) {
    await new Promise((resolve) => setTimeout(resolve, 2000))
    const job = await api.job(jobId)
    if (job.status === 'success') {
      message.value = t('translate_done')
      return
    }
    if (job.status === 'failed') {
      error.value = t('translate_failed', { message: job.message || '' })
      return
    }
    message.value = t('translate_progress', { progress: job.progress || 0 })
  }
}

onMounted(load)
</script>

<template>
  <div class="space-y-6" v-if="settings">
    <div>
      <h1 class="text-2xl font-semibold">{{ t('settings_title') }}</h1>
      <p class="text-sm text-slate-500">{{ t('settings_subtitle') }}</p>
    </div>

    <div v-if="message" class="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-700">{{ message }}</div>
    <div v-if="error" class="rounded-lg bg-red-50 p-3 text-sm text-red-700">{{ error }}</div>

    <section class="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
      <h2 class="font-medium">{{ t('basic') }}</h2>
      <div class="grid gap-3 sm:grid-cols-3">
        <label class="text-sm text-slate-600">{{ t('port') }}
          <input v-model.number="settings.port" type="number" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
        </label>
        <label class="text-sm text-slate-600">{{ t('rsshub_url_label') }}
          <input v-model="settings.rsshub_url" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
        </label>
        <label class="flex items-center gap-2 text-sm text-slate-600 pt-6">
          <input v-model="settings.auto_open_browser" type="checkbox" class="h-4 w-4" />{{ t('auto_open_browser') }}
        </label>
      </div>
    </section>

    <section class="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
      <h2 class="font-medium">{{ t('appearance') }}</h2>
      <div class="grid gap-3 sm:grid-cols-2">
        <label class="text-sm text-slate-600">{{ t('interface_font') }}
          <select v-model="settings.appearance.font_family" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2">
            <option value="system">{{ t('font_system') }}</option>
            <option value="noto">Noto Sans SC</option>
            <option value="yahei">{{ t('font_yahei') }}</option>
            <option value="songti">{{ t('font_songti') }}</option>
            <option value="kaiti">{{ t('font_kaiti') }}</option>
            <option value="mono">{{ t('font_mono') }}</option>
          </select>
        </label>
        <label class="text-sm text-slate-600">{{ t('language_label') }}
          <select v-model="settings.appearance.language" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2">
            <option value="zh">{{ t('chinese') }}</option>
            <option value="en">{{ t('english') }}</option>
          </select>
        </label>
        <label class="text-sm text-slate-600">{{ t('font_size_label') }}
          <select v-model="settings.appearance.font_size" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2">
            <option value="small">{{ t('font_small') }}</option>
            <option value="medium">{{ t('font_medium') }}</option>
            <option value="large">{{ t('font_large') }}</option>
            <option value="xlarge">{{ t('font_xlarge') }}</option>
          </select>
        </label>
        <label class="text-sm text-slate-600">{{ t('theme_label') }}
          <select v-model="settings.appearance.theme" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2">
            <option value="light">{{ t('theme_light') }}</option>
            <option value="dark">{{ t('theme_dark') }}</option>
            <option value="system">{{ t('theme_system') }}</option>
          </select>
        </label>
      </div>
    </section>

    <section class="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
      <h2 class="font-medium">{{ t('llm') }}</h2>
      <div class="grid gap-3 sm:grid-cols-2">
        <label class="text-sm text-slate-600">{{ t('provider') }}
          <input v-model="settings.llm.provider" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
        </label>
        <label class="text-sm text-slate-600">{{ t('base_url') }}
          <input v-model="settings.llm.base_url" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
        </label>
        <label class="text-sm text-slate-600">{{ t('api_key') }}
          <input v-model="settings.llm.api_key" type="password" autocomplete="new-password" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
        </label>
        <label class="text-sm text-slate-600">{{ t('model') }}
          <input v-model="settings.llm.model" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
        </label>
        <label class="text-sm text-slate-600">{{ t('fallback_model') }}
          <input v-model="settings.llm.fallback_model" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
        </label>
        <label class="text-sm text-slate-600">{{ t('daily_limit') }}
          <input v-model.number="settings.llm.daily_call_limit" type="number" min="0" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
        </label>
        <label class="flex items-center gap-2 text-sm text-slate-600 pt-6">
          <input v-model="settings.llm.fallback_enabled" type="checkbox" class="h-4 w-4" />{{ t('fallback') }}
        </label>
        <label class="flex items-center gap-2 text-sm text-slate-600 pt-6">
          <input v-model="settings.llm.score_include_content" type="checkbox" class="h-4 w-4" />{{ t('include_content') }}
        </label>
        <label class="flex items-center gap-2 text-sm text-slate-600 pt-6">
          <input v-model="settings.llm.score_topic_context" type="checkbox" class="h-4 w-4" />{{ t('topic_context') }}
        </label>
      </div>
    </section>

    <section class="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
      <h2 class="font-medium">{{ t('digest_section') }}</h2>
      <div class="grid gap-3 sm:grid-cols-2">
        <label class="text-sm text-slate-600">{{ t('display_mode') }}
          <select v-model="settings.digest.display_mode" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2">
            <option value="topic">{{ t('mode_topic') }}</option>
            <option value="article">{{ t('mode_article') }}</option>
          </select>
        </label>
        <template v-if="settings.digest.display_mode === 'topic'">
          <label class="text-sm text-slate-600">{{ t('story_count') }}
            <select v-model.number="settings.digest.max_stories_per_digest" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2">
              <option :value="5">5</option>
              <option :value="10">10</option>
              <option :value="15">15</option>
              <option :value="20">20</option>
              <option :value="30">30</option>
            </select>
          </label>
          <p class="text-xs text-slate-400 sm:col-span-2">{{ t('story_mode_hint') }}</p>
        </template>
        <template v-else>
          <label class="flex items-center gap-2 text-sm text-slate-600">
            <input v-model="settings.digest.deep_summary_enabled" type="checkbox" class="h-4 w-4" />{{ t('deep_summary') }}
          </label>
          <label class="text-sm text-slate-600">{{ t('ai_summary_count') }}
            <select v-model.number="settings.digest.deep_summary_count" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2">
              <option :value="0">{{ t('ai_summary_none') }}</option>
              <option :value="1">1</option>
              <option :value="3">3</option>
              <option :value="5">5</option>
              <option :value="10">10</option>
            </select>
          </label>
          <label class="text-sm text-slate-600">{{ t('digest_count') }}
            <select v-model.number="settings.digest.max_articles_per_digest" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2">
              <option :value="10">10</option>
              <option :value="15">15</option>
              <option :value="20">20</option>
              <option :value="30">30</option>
              <option :value="50">50</option>
            </select>
          </label>
          <p class="text-xs text-slate-400 sm:col-span-2">{{ t('summary_cost_hint') }}</p>
        </template>
      </div>
      <button
        class="rounded-lg border border-brand-500 px-3 py-1.5 text-sm text-brand-600 disabled:opacity-50"
        :disabled="translating"
        @click="translateStories"
      >
        {{ translating ? t('translating') : t('translate_stories') }}
      </button>
    </section>

    <section class="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
      <h2 class="font-medium">{{ t('scheduler') }}</h2>
      <div class="grid gap-3 sm:grid-cols-2">
        <label class="text-sm text-slate-600">{{ t('schedule_times') }}
          <input v-model="timesText" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
        </label>
        <div class="flex items-end gap-4 text-sm text-slate-600">
          <label class="flex items-center gap-2"><input v-model="settings.scheduler.enabled" type="checkbox" />{{ t('enable_schedule') }}</label>
          <label class="flex items-center gap-2"><input v-model="settings.scheduler.run_on_startup" type="checkbox" />{{ t('run_on_startup') }}</label>
        </div>
      </div>
    </section>

    <section class="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
      <h2 class="font-medium">{{ t('push') }}</h2>
      <div class="grid gap-3 sm:grid-cols-2">
        <label class="text-sm text-slate-600">{{ t('ntfy_server') }}
          <input v-model="settings.push.ntfy_server" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
        </label>
        <label class="text-sm text-slate-600">{{ t('ntfy_topic') }}
          <input v-model="settings.push.ntfy_topic" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
        </label>
        <label class="text-sm text-slate-600">{{ t('feishu_app_id') }}
          <input v-model="settings.push.feishu_app_id" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
        </label>
        <label class="text-sm text-slate-600">{{ t('feishu_app_secret') }}
          <input v-model="settings.push.feishu_app_secret" type="password" autocomplete="new-password" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
        </label>
        <label class="text-sm text-slate-600">{{ t('feishu_recipient') }}
          <input v-model="settings.push.feishu_recipient" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
        </label>
        <label class="flex items-center gap-2 text-sm text-slate-600 pt-6">
          <input v-model="settings.push.enabled" type="checkbox" class="h-4 w-4" />{{ t('enable_push') }}
        </label>
      </div>
      <div class="mt-3 border-t border-slate-100 pt-3 space-y-3">
        <div class="flex items-center gap-2">
          <h3 class="text-sm font-medium text-slate-700">{{ t('email_push') }}</h3>
          <label class="flex items-center gap-2 text-xs text-slate-500">
            <input v-model="settings.push.email_enabled" type="checkbox" class="h-4 w-4" />{{ t('enabled') }}
          </label>
        </div>
        <div class="grid gap-3 sm:grid-cols-2">
          <label class="text-sm text-slate-600">{{ t('smtp_host') }}
            <input v-model="settings.push.smtp_host" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
          </label>
          <label class="text-sm text-slate-600">{{ t('smtp_port') }}
            <input v-model.number="settings.push.smtp_port" type="number" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
          </label>
          <label class="text-sm text-slate-600">{{ t('smtp_user') }}
            <input v-model="settings.push.smtp_user" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
          </label>
          <label class="text-sm text-slate-600">{{ t('smtp_password') }}
            <input v-model="settings.push.smtp_password" type="password" autocomplete="new-password" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
          </label>
          <label class="text-sm text-slate-600">{{ t('email_from') }}
            <input v-model="settings.push.email_from" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
          </label>
          <label class="text-sm text-slate-600">{{ t('email_to') }}
            <input v-model="settings.push.email_to" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
          </label>
          <label class="flex items-center gap-2 text-sm text-slate-600">
            <input v-model="settings.push.email_use_tls" type="checkbox" class="h-4 w-4" />{{ t('email_use_tls') }}
          </label>
        </div>
      </div>
      <div class="mt-3 border-t border-slate-100 pt-3">
        <label class="text-sm text-slate-600">{{ t('public_base_url') }}
          <input v-model="settings.push.public_base_url" placeholder="http://192.168.1.100:8765" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
        </label>
      </div>
      <div class="flex gap-2">
        <button class="rounded-lg border border-brand-500 px-3 py-1.5 text-sm text-brand-600" @click="testPush('ntfy')">{{ t('test_ntfy') }}</button>
        <button class="rounded-lg border border-brand-500 px-3 py-1.5 text-sm text-brand-600" @click="testPush('feishu')">{{ t('test_feishu') }}</button>
        <button class="rounded-lg border border-brand-500 px-3 py-1.5 text-sm text-brand-600" @click="testPush('email')">{{ t('test_email') }}</button>
      </div>
    </section>

    <section class="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
      <h2 class="font-medium">{{ t('security') }}</h2>
      <label class="flex items-center gap-2 text-sm text-slate-600">
        <input v-model="settings.security.lan_mode" type="checkbox" class="h-4 w-4" />{{ t('lan_mode') }}
      </label>
      <div class="flex items-center gap-2">
        <input :value="settings.security.access_token" readonly class="flex-1 rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm" />
        <button class="rounded-lg border border-slate-300 px-3 py-2 text-sm" @click="resetToken">{{ t('reset_token') }}</button>
      </div>
      <p class="text-xs text-slate-400">{{ t('token_hint') }}</p>
    </section>

    <button class="rounded-lg bg-brand-600 px-5 py-2.5 text-white disabled:opacity-50" :disabled="busy" @click="save">{{ t('save_all') }}</button>
  </div>
</template>
