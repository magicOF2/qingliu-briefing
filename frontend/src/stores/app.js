import { defineStore } from 'pinia'
import { api } from '../api'

export const useAppStore = defineStore('app', {
  state: () => ({
    health: null,
    settings: null,
    topics: [],
    sources: [],
    loading: false,
    error: ''
  }),
  actions: {
    async bootstrap() {
      this.loading = true
      this.error = ''
      try {
        this.health = await api.health()
        this.settings = await api.settings()
        this.topics = await api.topics()
        this.sources = await api.sources()
      } catch (error) {
        this.error = error.message
      } finally {
        this.loading = false
      }
    },
    async refreshSettings() { this.settings = await api.settings() },
    async refreshTopics() { this.topics = await api.topics() },
    async refreshSources() { this.sources = await api.sources() }
  }
})
