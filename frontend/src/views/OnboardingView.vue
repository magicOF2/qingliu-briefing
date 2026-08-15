<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { useAppStore } from '../stores/app'
import { useI18n } from '../i18n'

const router = useRouter()
const store = useAppStore()
const { t } = useI18n()
const status = ref(null)
const form = ref({
  llm: { provider: 'deepseek', base_url: 'https://api.deepseek.com/v1', api_key: '', model: 'deepseek-chat' },
  push: { enabled: false, ntfy_server: 'https://ntfy.sh', ntfy_topic: '', feishu_app_id: '', feishu_app_secret: '', feishu_recipient_type: 'mobile', feishu_recipient: '' }
})
const busy = ref(false)
const loading = ref(true)
const error = ref('')

async function load() {
  try {
    status.value = await api.onboardingStatus()
    const settings = await api.settings()
    if (settings.llm) Object.assign(form.value.llm, settings.llm)
    if (settings.push) Object.assign(form.value.push, settings.push)
  } catch (err) {
    error.value = t('load_error', { message: err.message })
  } finally {
    loading.value = false
  }
}

async function save(skip = false) {
  busy.value = true
  error.value = ''
  try {
    await api.completeOnboarding(skip ? { push: { enabled: false } } : form.value)
    if (store.health) store.health = { ...store.health, onboarding_completed: true }
    await store.bootstrap()
    await router.replace('/')
  } catch (err) {
    error.value = err.message
  } finally {
    busy.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="mx-auto max-w-2xl">
    <div class="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <h1 class="text-2xl font-semibold">{{ t('onboarding_title') }}</h1>
      <p class="mt-2 text-sm text-slate-500">{{ t('onboarding_subtitle') }}</p>

      <div v-if="error" class="mt-4 rounded-lg bg-red-50 p-3 text-sm text-red-700">{{ error }}</div>

      <div class="mt-6 space-y-6">
        <section>
          <h2 class="font-medium text-slate-800">{{ t('llm_scoring') }}</h2>
          <label class="mt-3 block text-sm text-slate-600">{{ t('api_key_label') }}</label>
          <input v-model="form.llm.api_key" type="password" autocomplete="new-password" :placeholder="t('api_key_placeholder')" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
          <div class="mt-3 grid gap-3 sm:grid-cols-2">
            <label class="block text-sm text-slate-600">{{ t('base_url') }}
              <input v-model="form.llm.base_url" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
            </label>
            <label class="block text-sm text-slate-600">{{ t('model_label') }}
              <input v-model="form.llm.model" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
            </label>
          </div>
        </section>

        <section>
          <h2 class="font-medium text-slate-800">{{ t('mobile_push') }}</h2>
          <label class="mt-3 flex items-center gap-2 text-sm text-slate-700">
            <input v-model="form.push.enabled" type="checkbox" class="h-4 w-4 rounded border-slate-300" />
            {{ t('enable_push') }}
          </label>
          <div class="mt-3 grid gap-3 sm:grid-cols-2">
            <label class="block text-sm text-slate-600">{{ t('ntfy_server') }}
              <input v-model="form.push.ntfy_server" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
            </label>
            <label class="block text-sm text-slate-600">{{ t('ntfy_topic') }}
              <input v-model="form.push.ntfy_topic" :placeholder="t('ntfy_topic_placeholder')" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
            </label>
          </div>
          <div class="mt-3 grid gap-3 sm:grid-cols-2">
            <label class="block text-sm text-slate-600">{{ t('feishu_app_id') }}
              <input v-model="form.push.feishu_app_id" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
            </label>
            <label class="block text-sm text-slate-600">{{ t('feishu_app_secret') }}
              <input v-model="form.push.feishu_app_secret" type="password" autocomplete="new-password" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
            </label>
            <label class="block text-sm text-slate-600">{{ t('recipient_type') }}
              <select v-model="form.push.feishu_recipient_type" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2">
                <option value="mobile">{{ t('recipient_mobile') }}</option>
                <option value="email">{{ t('recipient_email') }}</option>
              </select>
            </label>
            <label class="block text-sm text-slate-600">{{ t('recipient') }}
              <input v-model="form.push.feishu_recipient" :placeholder="t('recipient_placeholder')" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
            </label>
          </div>
        </section>
      </div>

      <div class="mt-8 flex gap-3">
        <button type="button" class="rounded-lg bg-brand-600 px-4 py-2 text-white disabled:opacity-50" :disabled="busy || loading" @click="save(false)">
          {{ busy ? t('saving') : t('save_start') }}
        </button>
        <button type="button" class="rounded-lg border border-slate-300 px-4 py-2 disabled:opacity-50" :disabled="busy || loading" @click="save(true)">{{ t('skip_later') }}</button>
      </div>
    </div>
  </div>
</template>
