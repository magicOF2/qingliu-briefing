import { describe, expect, it } from 'vitest'
import { api } from '../src/api'

describe('api client', () => {
  it('builds article query params correctly', () => {
    // api.articles 内部构造 URLSearchParams，这里验证 fetch 被调用时的路径
    const originalFetch = globalThis.fetch
    let capturedUrl = ''
    globalThis.fetch = async (url) => {
      capturedUrl = String(url)
      return { ok: true, status: 200, json: async () => [] }
    }
    return api.articles({ status: 'selected', q: 'AI', sort: 'score' }).then(() => {
      expect(capturedUrl).toContain('/api/articles?')
      expect(capturedUrl).toContain('status=selected')
      expect(capturedUrl).toContain('q=AI')
      expect(capturedUrl).toContain('sort=score')
      globalThis.fetch = originalFetch
    })
  })

  it('omits empty params', () => {
    const originalFetch = globalThis.fetch
    let capturedUrl = ''
    globalThis.fetch = async (url) => {
      capturedUrl = String(url)
      return { ok: true, status: 200, json: async () => [] }
    }
    return api.articles({ status: 'selected', q: undefined, favorite: false }).then(() => {
      expect(capturedUrl).not.toContain('q=')
      expect(capturedUrl).toContain('status=selected')
      globalThis.fetch = originalFetch
    })
  })
})
