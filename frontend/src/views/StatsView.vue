<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api'
import { useI18n } from '../i18n'

const { t } = useI18n()

const data = ref(null)
const error = ref('')

onMounted(async () => {
  try {
    data.value = await api.stats()
  } catch (err) {
    error.value = err.message
  }
})

function durationLabel(seconds) {
  if (seconds == null) return '—'
  return seconds < 60 ? `${seconds}s` : `${Math.floor(seconds / 60)}m${Math.round(seconds % 60)}s`
}
</script>

<template>
  <div class="space-y-6">
    <div>
      <h1 class="text-2xl font-semibold">{{ t('stats_title') }}</h1>
      <p class="text-sm text-slate-500">{{ t('stats_subtitle') }}</p>
    </div>

    <div v-if="error" class="rounded-lg bg-red-50 p-3 text-sm text-red-700">{{ error }}</div>

    <template v-if="data">
      <section class="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div class="rounded-xl border border-slate-200 bg-white p-4">
          <div class="text-sm text-slate-500">{{ t('stats_runs') }}</div>
          <div class="mt-1 text-2xl font-semibold">{{ data.totals.runs }}</div>
        </div>
        <div class="rounded-xl border border-slate-200 bg-white p-4">
          <div class="text-sm text-slate-500">{{ t('stats_collected') }}</div>
          <div class="mt-1 text-2xl font-semibold">{{ data.totals.collected }}</div>
        </div>
        <div class="rounded-xl border border-slate-200 bg-white p-4">
          <div class="text-sm text-slate-500">{{ t('stats_selected') }}</div>
          <div class="mt-1 text-2xl font-semibold">{{ data.totals.selected }}</div>
        </div>
        <div class="rounded-xl border border-slate-200 bg-white p-4">
          <div class="text-sm text-slate-500">{{ t('stats_avg_duration') }}</div>
          <div class="mt-1 text-2xl font-semibold">{{ durationLabel(data.totals.avg_duration) }}</div>
        </div>
      </section>

      <section class="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
        <h2 class="font-medium">{{ t('stats_llm') }}</h2>
        <div class="flex items-center gap-3">
          <div class="h-2 flex-1 overflow-hidden rounded-full bg-slate-100">
            <div
              class="h-full rounded-full bg-brand-500 transition-all"
              :style="{ width: `${Math.min(100, (data.llm.count / Math.max(1, data.llm.daily_call_limit)) * 100)}%` }"
            />
          </div>
          <span class="text-sm text-slate-500">{{ data.llm.count }} / {{ data.llm.daily_call_limit }}</span>
        </div>
      </section>

      <section class="rounded-xl border border-slate-200 bg-white p-4 space-y-2">
        <h2 class="font-medium">{{ t('stats_recent_runs') }}</h2>
        <div v-if="!data.runs.length" class="py-4 text-center text-sm text-slate-400">{{ t('stats_no_runs') }}</div>
        <template v-else>
          <!-- 桌面：表格 -->
          <div class="hidden sm:block overflow-x-auto">
            <table class="w-full text-sm">
            <thead>
              <tr class="border-b border-slate-100 text-left text-xs text-slate-500">
                <th class="py-2 pr-3 whitespace-nowrap">{{ t('stats_time') }}</th>
                <th class="py-2 pr-3">{{ t('stats_duration') }}</th>
                <th class="py-2 pr-3">{{ t('stats_collected') }}</th>
                <th class="py-2 pr-3">{{ t('stats_candidates') }}</th>
                <th class="py-2 pr-3">{{ t('stats_selected') }}</th>
                <th class="py-2 pr-3">{{ t('stats_digests') }}</th>
                <th class="py-2 pr-3">{{ t('stats_push') }}</th>
                <th class="py-2">{{ t('stats_status') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="run in data.runs" :key="run.id" class="border-b border-slate-50 last:border-0">
                <td class="py-2 pr-3 whitespace-nowrap text-slate-600">{{ run.started_at?.slice(0, 19) }}</td>
                <td class="py-2 pr-3">{{ durationLabel(run.duration_seconds) }}</td>
                <td class="py-2 pr-3">{{ run.collected }}</td>
                <td class="py-2 pr-3">{{ run.candidates }}</td>
                <td class="py-2 pr-3">{{ run.selected }}</td>
                <td class="py-2 pr-3">{{ run.digests }}</td>
                <td class="py-2 pr-3">
                  <span v-if="run.push_failed" class="text-amber-600" :title="JSON.stringify(run.push_errors)">
                    {{ run.push_ok }}✓ / {{ run.push_failed }}✗
                  </span>
                  <span v-else>{{ run.push_ok }}</span>
                </td>
                <td class="py-2">
                  <span
                    class="rounded px-1.5 py-0.5 text-xs font-medium"
                    :class="run.status === 'success' ? 'bg-emerald-100 text-emerald-700' : 'bg-amber-100 text-amber-700'"
                  >
                    {{ run.status }}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <!-- 手机：卡片列表 -->
        <div class="space-y-2 sm:hidden">
          <div v-for="run in data.runs" :key="run.id" class="rounded-lg border border-slate-100 p-3">
            <div class="flex items-center justify-between gap-2">
              <span class="text-sm text-slate-600">{{ run.started_at?.slice(5, 16) }}</span>
              <span
                class="rounded px-1.5 py-0.5 text-xs font-medium"
                :class="run.status === 'success' ? 'bg-emerald-100 text-emerald-700' : 'bg-amber-100 text-amber-700'"
              >
                {{ run.status }}
              </span>
            </div>
            <div class="mt-2 grid grid-cols-3 gap-2 text-center text-xs">
              <div class="rounded bg-slate-50 py-1.5">
                <div class="text-slate-400">{{ t('stats_collected') }}</div>
                <div class="font-medium text-slate-700">{{ run.collected }}</div>
              </div>
              <div class="rounded bg-slate-50 py-1.5">
                <div class="text-slate-400">{{ t('stats_selected') }}</div>
                <div class="font-medium text-slate-700">{{ run.selected }}</div>
              </div>
              <div class="rounded bg-slate-50 py-1.5">
                <div class="text-slate-400">{{ t('stats_digests') }}</div>
                <div class="font-medium text-slate-700">{{ run.digests }}</div>
              </div>
            </div>
            <div class="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">
              <span>{{ t('stats_duration') }}: {{ durationLabel(run.duration_seconds) }}</span>
              <span>{{ t('stats_candidates') }}: {{ run.candidates }}</span>
              <span>
                {{ t('stats_push') }}:
                <span v-if="run.push_failed" class="text-amber-600" :title="JSON.stringify(run.push_errors)">
                  {{ run.push_ok }}✓ / {{ run.push_failed }}✗
                </span>
                <span v-else>{{ run.push_ok }}</span>
              </span>
            </div>
          </div>
        </div>
        </template>
      </section>

      <section class="rounded-xl border border-slate-200 bg-white p-4 space-y-2">
        <h2 class="font-medium">{{ t('stats_source_health') }}</h2>
        <div v-if="!data.source_health.length" class="py-4 text-center text-sm text-slate-400">{{ t('stats_no_sources') }}</div>
        <template v-else>
        <!-- 桌面：表格 -->
        <div class="hidden sm:block overflow-x-auto">
          <table class="w-full text-sm">
            <thead>
              <tr class="border-b border-slate-100 text-left text-xs text-slate-500">
                <th class="py-2 pr-3 whitespace-nowrap">{{ t('source_name') }}</th>
                <th class="py-2 pr-3">{{ t('stats_status') }}</th>
                <th class="py-2 pr-3">{{ t('stats_success') }}</th>
                <th class="py-2 pr-3">{{ t('stats_failures') }}</th>
                <th class="py-2 pr-3">{{ t('stats_consecutive') }}</th>
                <th class="py-2">{{ t('stats_last_error') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="source in data.source_health" :key="source.id" class="border-b border-slate-50 last:border-0">
                <td class="py-2 pr-3 whitespace-nowrap text-slate-700">{{ source.name }}</td>
                <td class="py-2 pr-3">
                  <span
                    class="rounded px-1.5 py-0.5 text-xs font-medium"
                    :class="source.enabled ? 'bg-emerald-100 text-emerald-700' : 'bg-red-100 text-red-700'"
                  >
                    {{ source.enabled ? t('enabled_status') : t('disabled_status') }}
                  </span>
                </td>
                <td class="py-2 pr-3">{{ source.total_success }}</td>
                <td class="py-2 pr-3">{{ source.total_failures }}</td>
                <td class="py-2 pr-3">{{ source.consecutive_failures }}</td>
                <td class="max-w-[200px] truncate py-2 text-xs text-slate-400" :title="source.last_error">{{ source.last_error }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <!-- 手机：卡片列表 -->
        <div class="space-y-2 sm:hidden">
          <div v-for="source in data.source_health" :key="source.id" class="rounded-lg border border-slate-100 p-3">
            <div class="flex items-center justify-between gap-2">
              <span class="min-w-0 truncate text-sm font-medium text-slate-700">{{ source.name }}</span>
              <span
                class="shrink-0 rounded px-1.5 py-0.5 text-xs font-medium"
                :class="source.enabled ? 'bg-emerald-100 text-emerald-700' : 'bg-red-100 text-red-700'"
              >
                {{ source.enabled ? t('enabled_status') : t('disabled_status') }}
              </span>
            </div>
            <div class="mt-2 grid grid-cols-3 gap-2 text-center text-xs">
              <div class="rounded bg-slate-50 py-1.5">
                <div class="text-slate-400">{{ t('stats_success') }}</div>
                <div class="font-medium text-slate-700">{{ source.total_success }}</div>
              </div>
              <div class="rounded bg-slate-50 py-1.5">
                <div class="text-slate-400">{{ t('stats_failures') }}</div>
                <div class="font-medium text-slate-700">{{ source.total_failures }}</div>
              </div>
              <div class="rounded bg-slate-50 py-1.5">
                <div class="text-slate-400">{{ t('stats_consecutive') }}</div>
                <div class="font-medium text-slate-700">{{ source.consecutive_failures }}</div>
              </div>
            </div>
            <p v-if="source.last_error" class="mt-2 truncate text-xs text-slate-400" :title="source.last_error">{{ source.last_error }}</p>
          </div>
        </div>
        </template>
      </section>
    </template>
  </div>
</template>
