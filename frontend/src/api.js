const TOKEN_KEY = 'qingliu_token'

const UI_MESSAGES = {
  zh: {
    tokenPrompt: '请输入局域网访问令牌',
    unauthorized: '未授权',
    requestFailed: '请求失败'
  },
  en: {
    tokenPrompt: 'Enter LAN access token',
    unauthorized: 'Unauthorized',
    requestFailed: 'Request failed'
  }
}

function uiMessage(key) {
  const language = localStorage.getItem('qingliu_lang') || 'zh'
  return UI_MESSAGES[language]?.[key] || UI_MESSAGES.zh[key]
}

async function request(path, options = {}) {
  const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) }
  const token = localStorage.getItem(TOKEN_KEY)
  if (token) headers.Authorization = `Bearer ${token}`
  const resp = await fetch(`/api${path}`, { ...options, headers })
  if (resp.status === 401) {
    const entered = window.prompt(uiMessage('tokenPrompt'))
    if (entered) {
      localStorage.setItem(TOKEN_KEY, entered)
      return request(path, options)
    }
    throw new Error(uiMessage('unauthorized'))
  }
  if (!resp.ok) {
    let message = `${uiMessage('requestFailed')} (${resp.status})`
    try {
      const data = await resp.json()
      message = data.detail || message
    } catch {
      // 响应体不是 JSON 时使用默认错误消息
    }
    throw new Error(message)
  }
  return resp.json()
}

export const api = {
  health: () => request('/health'),
  stats: () => request('/stats'),
  topics: () => request('/topics'),
  createTopic: (data) => request('/topics', { method: 'POST', body: JSON.stringify(data) }),
  updateTopic: (id, data) => request(`/topics/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteTopic: (id) => request(`/topics/${id}`, { method: 'DELETE' }),
  topicSources: (id) => request(`/topics/${id}/sources`),
  updateTopicSources: (id, sources) => request(`/topics/${id}/sources`, { method: 'PUT', body: JSON.stringify({ sources }) }),
  suggestTopicSources: (id) => request(`/topics/${id}/suggest-sources`, { method: 'POST', body: JSON.stringify({}) }),
  sources: () => request('/sources'),
  createSource: (data) => request('/sources', { method: 'POST', body: JSON.stringify(data) }),
  updateSource: (id, data) => request(`/sources/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteSource: (id) => request(`/sources/${id}`, { method: 'DELETE' }),
  opml: () => request('/opml'),
  importOpml: (opml) => request('/opml', { method: 'POST', body: JSON.stringify({ opml }) }),
  settings: () => request('/settings'),
  updateSettings: (data) => request('/settings', { method: 'PUT', body: JSON.stringify(data) }),
  resetToken: () => request('/settings/reset-token', { method: 'POST' }),
  onboardingStatus: () => request('/onboarding/status'),
  completeOnboarding: (data) => request('/onboarding/complete', { method: 'POST', body: JSON.stringify(data) }),
  latestDigests: (limit = 20) => request(`/digests/latest?limit=${limit}`),
  digestGroups: () => request('/digests/groups'),
  digest: (id) => request(`/digests/${id}`),
  translateStories: (digestId = null) => request('/digests/translate-stories', {
    method: 'POST',
    body: JSON.stringify(digestId ? { digest_id: digestId } : {})
  }),
  job: (id) => request(`/jobs/${id}`),
  articles: (params = {}) => {
    const q = new URLSearchParams()
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') q.set(key, value)
    })
    return request(`/articles?${q.toString()}`)
  },
  articleContent: (id) => request(`/articles/${id}/content`),
  markRead: (id, state) => request(`/articles/${id}/read`, { method: 'PUT', body: JSON.stringify({ state }) }),
  feedback: (id, feedback) => request(`/articles/${id}/feedback`, { method: 'PUT', body: JSON.stringify({ feedback }) }),
  favorites: () => request('/favorites'),
  setFavorite: (itemType, itemId, favorite) => request('/favorites', {
    method: 'PUT',
    body: JSON.stringify({ item_type: itemType, item_id: itemId, favorite })
  }),
  runPipeline: (data = {}) => request('/pipeline/run', { method: 'POST', body: JSON.stringify(data) }),
  pipelineStatus: () => request('/pipeline/status'),
  testPush: (channel = 'all') => request('/push/test', { method: 'POST', body: JSON.stringify({ channel }) })
}

export function setToken(token) { localStorage.setItem(TOKEN_KEY, token) }
export function getToken() { return localStorage.getItem(TOKEN_KEY) }
