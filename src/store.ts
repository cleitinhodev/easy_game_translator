import { useCallback } from 'react'
import { create } from 'zustand'
import { api, connectEvents, configureApi, type WsMessage } from '@/api/client'
import type { AutoCheck, Channel, ChannelView, CompJob, Metrics, OcrScriptInfo, Profile, ScriptInfo, Settings, Snapshot, TrEngine, OcrEngine } from '@/lib/types'
import { mapBackend } from '@/lib/backendMsg'
import { resolveLang, systemLanguages, translate, type Lang } from '@/lib/i18n'

export type ToastKind = 'info' | 'ok' | 'warn' | 'error'
export interface Toast { id: number; kind: ToastKind; text: string; ttl: number }
export type ModalId = null | 'manual' | 'help' | 'profile-save' | 'about'
export type TabId = 'general' | 'ocr' | 'translation' | 'replace' | 'ai' | 'scripts' | 'history' | 'updates' | 'bugs'

const emptyView = (): ChannelView => ({ original: '', translated: '', ok: true, error: '', engine: '', cached: false, confidence: null, ms: 0, src: '', rev: 0, orev: 0, ts: 0, empty: false, pending: false })

interface State {
  conn: 'connecting' | 'online' | 'offline'
  ready: boolean
  snapshot: Snapshot | null
  profile: Profile | null
  settings: Settings | null
  profiles: string[]
  ocr: OcrEngine[]
  engines: TrEngine[]
  autocheck: AutoCheck | null
  script: ScriptInfo | null
  ocrScript: OcrScriptInfo | null
  metrics: Metrics | null
  running: boolean
  channels: Record<Channel, ChannelView>
  thumbs: Record<Channel, string>
  toasts: Toast[]
  drawer: { open: boolean; tab: TabId }
  modal: ModalId
  boxOpen: boolean
  clickThrough: boolean
  logs: string[]
  historyTick: number
  historyEvent: any | null
  compJobs: Record<string, CompJob>
  compTick: number
  confirm: { text: string; ok: string; danger?: boolean; resolve: (v: boolean) => void } | null
  lang: Lang
  /** versão do app (Electron); o backend pode ser reaproveitado de uma build anterior */
  appVersion: string
  /** 4.1 beta 5: modo correção — o usuário edita o texto capturado e só traduz quando pede */
  correction: boolean
  corrTexts: Partial<Record<Channel, string>>
  corrBusy: boolean
  // ações
  init: () => Promise<void>
  toast: (kind: ToastKind, text: string, ttl?: number) => void
  dismissToast: (id: number) => void
  t: (key: string, params?: Record<string, string | number>) => string
  openDrawer: (tab?: TabId) => void
  closeDrawer: () => void
  setTab: (tab: TabId) => void
  setModal: (m: ModalId) => void
  ask: (text: string, ok: string, danger?: boolean) => Promise<boolean>
  patchProfile: (p: Record<string, unknown>) => Promise<void>
  patchSettings: (changes: Record<string, unknown>) => Promise<Settings | null>
  toggle: () => Promise<void>
  translateNow: () => Promise<void>
  selectRegion: (ch: Channel) => Promise<void>
  clearRegion: (ch: Channel) => Promise<void>
  refreshThumb: (ch: Channel) => Promise<void>
  toggleBox: () => Promise<void>
  setCorrection: (on: boolean) => Promise<boolean>
  setCorrText: (ch: Channel, text: string) => void
  translateCorrection: () => Promise<void>
}

let toastId = 1
let initialized = false
const pendingTimers: Record<string, ReturnType<typeof setTimeout>> = {}
/** canais que o modo correção edita: os dois no canal duplo (o mapeamento A/B é mantido), senão o único */
export const corrChannels = (p: Profile | null): Channel[] => (p?.mode === 'dual' ? ['a', 'b'] : ['uni'])

export const useStore = create<State>((set, get) => {
  const handle = (m: WsMessage) => {
    switch (m.type) {
      case 'hello': {
        const s = m.data as Snapshot
        applySnapshot(s)
        break
      }
      case 'profile': set({ profile: m.data as Profile }); break
      case 'profiles': set({ profiles: m.data as string[] }); break
      case 'settings': set({ settings: m.data as Settings, lang: resolveLang((m.data as Settings).ui.language, systemLanguages()) }); break
      case 'engines': set({ engines: m.data as TrEngine[] }); break
      case 'autocheck': set({ autocheck: m.data as AutoCheck }); break
      case 'script': set({ script: m.data as ScriptInfo }); break
      case 'ocr_script': set({ ocrScript: m.data as OcrScriptInfo }); break
      case 'metrics': {
        const mt = m.data as Metrics
        set({ metrics: mt, running: mt.running })
        break
      }
      case 'state': {
        const d = m.data as { running: boolean; single_shot?: boolean }
        set({ running: !!d.running })
        break
      }
      case 'correction': {
        const on = !!m.data?.active
        const was = get().correction
        if (on && !was) set((s) => ({ correction: true, corrTexts: seedCorr(s) }))
        else if (!on && was) {
          // o backend saiu sozinho (Iniciar, troca de perfil/canal/região): avisa e volta ao automático
          set({ correction: false, corrTexts: {}, corrBusy: false })
          window.egt?.hotkeys.suspend?.(false)
          get().toast('info', get().t('corr.auto_exit'))
        }
        break
      }
      case 'pending': {
        if (get().correction && !get().corrBusy) break
        const ch = (m.channel || 'uni') as Channel
        set((s) => ({ channels: { ...s.channels, [ch]: { ...s.channels[ch], pending: true } } }))
        clearTimeout(pendingTimers[ch])      // rede de segurança: nunca fica preso em "Traduzindo…"
        pendingTimers[ch] = setTimeout(() => set((s) => ({ channels: { ...s.channels, [ch]: { ...s.channels[ch], pending: false } } })), 20000)
        break
      }
      case 'preview': {
        // miniatura da captura que gerou o texto: chega a cada imagem nova (data URL novo => <img> atualiza)
        const ch = (m.channel || 'uni') as Channel
        if (m.data?.image) set((s) => ({ thumbs: { ...s.thumbs, [ch]: m.data.image } }))
        break
      }
      case 'ocr': {
        if (get().correction) break        // modo correção: a captura nunca troca o texto editado
        const ch = (m.channel || 'uni') as Channel
        const d = m.data
        set((s) => ({ channels: { ...s.channels, [ch]: { ...s.channels[ch], original: d.text, confidence: d.confidence ?? null, ocrEngine: d.engine || '', orev: s.channels[ch].orev + 1, empty: false } } }))
        break
      }
      case 'empty': {
        if (get().correction) break
        const ch = (m.channel || 'uni') as Channel
        const clear = get().settings?.ui.clear_on_empty
        set((s) => ({ channels: { ...s.channels, [ch]: { ...s.channels[ch], original: clear ? '' : s.channels[ch].original, translated: clear ? '' : s.channels[ch].translated, empty: true, pending: false } } }))
        break
      }
      case 'translation': {
        const ch = (m.channel || 'uni') as Channel
        const d = m.data
        if (get().correction && !d.manual) break     // só o "Traduzir" do modo correção atualiza a tela
        if (d.ok) {
          set((s) => ({
            channels: {
              ...s.channels,
              [ch]: { ...s.channels[ch], original: d.original, translated: d.translated, ok: true, error: '', engine: d.engine, cached: !!d.cached, ms: d.ms ?? 0, src: d.src || '', rev: s.channels[ch].rev + 1, ts: Date.now(), empty: false, pending: false },
            },
            historyTick: s.historyTick + 1,
            historyEvent: d.history || null,
          }))
        } else {
          set((s) => ({ channels: { ...s.channels, [ch]: { ...s.channels[ch], ok: false, error: d.error || '', pending: false } } }))
        }
        break
      }
      case 'history_cleared': set((s) => ({ historyTick: s.historyTick + 1, historyEvent: null })); break
      case 'error': {
        set((s) => ({ channels: Object.fromEntries(Object.entries(s.channels).map(([k, c]) => [k, { ...c, pending: false }])) as typeof s.channels }))
        const text = String(m.data?.message || '')
        if (text) get().toast('warn', mapError(text, get().t), 6000)
        break
      }
      case 'component_job': {
        const j = m.data as CompJob
        set((s) => ({ compJobs: { ...s.compJobs, [j.id]: j } }))
        break
      }
      case 'component_changed':
        set((s) => ({ compTick: s.compTick + 1 }))
        // componente instalado/removido: reconfere os motores de OCR (e passa para o motor pedido se ele passou a ler)
        api.get<OcrEngine[]>('/api/ocr/engines').then((r) => set({ ocr: r })).catch(() => {})
        break
      case 'log': set((s) => ({ logs: [...s.logs.slice(-199), m.line || ''] })); break
      default: break
    }
  }

  // textos iniciais do modo correção = o que está na tela agora (cada canal com o seu)
  const seedCorr = (st: State, prof?: Profile | null) =>
    Object.fromEntries(corrChannels(prof ?? st.profile).map((c) => [c, st.channels[c].original])) as Partial<Record<Channel, string>>

  const applySnapshot = (s: Snapshot) => {
    set((st) => ({
      snapshot: s, profile: s.profile, settings: s.settings, profiles: s.profiles, ocr: s.ocr, engines: s.engines,
      metrics: s.metrics, running: s.running, correction: !!s.correction, corrTexts: s.correction ? (st.correction ? st.corrTexts : seedCorr(st, s.profile)) : {}, autocheck: s.autocheck ?? st.autocheck, script: s.script ?? st.script, ocrScript: s.ocr_script ?? st.ocrScript, lang: resolveLang(s.settings.ui.language, systemLanguages()), ready: true,
      boxOpen: st.boxOpen,
    }))
  }

  return {
    conn: 'connecting', ready: false, snapshot: null, profile: null, settings: null, profiles: [], ocr: [], engines: [], autocheck: null, script: null, ocrScript: null,
    metrics: null, running: false,
    channels: { uni: emptyView(), a: emptyView(), b: emptyView() },
    thumbs: { uni: '', a: '', b: '' },
    toasts: [], drawer: { open: false, tab: 'general' }, modal: null, boxOpen: false, clickThrough: false, logs: [],
    historyTick: 0, historyEvent: null, compJobs: {}, compTick: 0, confirm: null, lang: resolveLang('auto', systemLanguages()), appVersion: '',
    correction: false, corrTexts: {}, corrBusy: false,

    t: (key, params) => translate(get().lang, key, params),

    async init() {
      if (initialized) return
      initialized = true
      let cfg: EgtConfig | undefined
      if (window.egt) cfg = await window.egt.getConfig()
      else {
        const q = new URLSearchParams(location.search)   // modo navegador (testes/dev sem Electron)
        cfg = { port: Number(q.get('port')), token: q.get('token') || '', platform: 'linux', version: '4.1.0-beta.5', isDev: true, material: 'none', appOrigin: '', e2e: false, userData: '' }
      }
      configureApi(cfg.port, cfg.token)
      set({ appVersion: cfg.version || '' })
      if (cfg.e2e) { (window as unknown as Record<string, unknown>).__egt = useStore; (window as unknown as Record<string, unknown>).__egtResolve = resolveLang }   // só no modo E2E de desenvolvimento
      try {
        const snap = await api.state()
        applySnapshot(snap)
        for (const n of snap.notices || []) {     // 4.1 beta 2: arquivo danificado recuperado (cópia guardada ao lado)
          const key = n.code === 'db_reset' ? 'notice.db_reset' : 'notice.file_repaired'
          get().toast('warn', get().t(key, { file: n.file, backup: n.backup || '-' }), 15000)
        }
      } catch { /* o WS tenta de novo */ }
      connectEvents(handle, (up) => {
        set({ conn: up ? 'online' : 'offline' })
        if (up) get().refreshThumb('uni')
      })
      window.egt?.onBackendChange(async (info) => {
        if (info.state === 'up' && info.port) { configureApi(info.port, info.token || ''); window.location.reload() }
        else set({ conn: 'offline' })
      })
      window.egt?.box.onState((s) => set({ boxOpen: s.open, clickThrough: s.clickThrough }))
      window.egt?.box.isOpen().then((o) => set({ boxOpen: o }))
      window.egt?.app.onAction((a) => {
        if (a.type === 'toast') get().toast((a.kind as ToastKind) || 'info', get().t(String(a.key)))
        else if (a.type === 'open') {
          if (a.what === 'settings') get().openDrawer()
          else get().setModal(a.what as ModalId)
        } else if (a.type === 'correction-translate') get().translateCorrection()
        else if (a.type === 'always-on-top') get().patchSettings({ 'ui.always_on_top': !!a.value })
      })
    },

    toast(kind, text, ttl = 4200) {
      const id = toastId++
      set((s) => ({ toasts: [...s.toasts.filter((x) => x.text !== text).slice(-3), { id, kind, text, ttl }] }))
    },
    dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((x) => x.id !== id) })),
    openDrawer: (tab) => set((s) => ({ drawer: { open: true, tab: tab || s.drawer.tab } })),
    closeDrawer: () => set((s) => ({ drawer: { ...s.drawer, open: false } })),
    setTab: (tab) => set((s) => ({ drawer: { ...s.drawer, tab } })),
    setModal: (modal) => set({ modal }),
    ask: (text, ok, danger) => new Promise((resolve) => set({ confirm: { text, ok, danger, resolve: (v) => { set({ confirm: null }); resolve(v) } } })),

    async patchProfile(p) {
      if (get().running && ('target' in p || 'alphabet' in p || 'ocr_engine' in p || 'preprocess' in p))   // feedback imediato, antes do backend responder
        set((s) => ({ channels: Object.fromEntries(Object.entries(s.channels).map(([k, c]) => [k, { ...c, pending: c.translated !== '' || c.original !== '' }])) as typeof s.channels }))
      try { await api.patch('/api/profile', p) } catch (e: any) { get().toast('error', mapError(String(e.message), get().t)) }
    },
    async patchSettings(changes) {
      try {
        const r = await api.patch<{ settings: Settings }>('/api/settings', { changes })
        set({ settings: r.settings, lang: resolveLang(r.settings.ui.language, systemLanguages()) })
        return r.settings
      } catch (e: any) { get().toast('error', mapError(String(e.message), get().t)); return null }
    },
    async toggle() {
      const r = await api.post<{ ok: boolean; running: boolean; error: string }>('/api/pipeline/toggle')
      if (!r.ok) get().toast('warn', r.error === 'no_region' ? get().t('toast.no_region') : r.error || get().t('toast.action_failed'))
      set({ running: r.running })
    },
    async translateNow() {
      if (get().correction) { await get().translateCorrection(); return }
      const r = await api.post<{ ok: boolean; error: string }>('/api/pipeline/translate-now')
      if (!r.ok) get().toast('warn', r.error === 'no_region' ? get().t('toast.no_region') : r.error)
    },
    async setCorrection(on) {
      if (on === get().correction) return true
      if (!on) {
        // sair nunca falha do lado da tela: mesmo sem resposta do backend a janela volta ao automático
        set({ correction: false, corrTexts: {}, corrBusy: false })
        window.egt?.hotkeys.suspend?.(false)
        try { await api.post('/api/correction', { active: false }) } catch { /* backend reiniciado já volta ao automático */ }
        return true
      }
      try {
        await api.post('/api/correction', { active: true })
        set((s) => ({
          correction: true, corrTexts: s.correction ? s.corrTexts : seedCorr(s),
          channels: Object.fromEntries(Object.entries(s.channels).map(([k, c]) => [k, { ...c, pending: false }])) as typeof s.channels,
        }))
        return true
      } catch (e: any) { get().toast('error', mapError(String(e.message), get().t)); return false }
    },
    setCorrText: (ch, text) => set((s) => ({ corrTexts: { ...s.corrTexts, [ch]: text } })),
    async translateCorrection() {
      const st = get()
      if (!st.correction || st.corrBusy) return
      const chs = corrChannels(st.profile)
      const texts = Object.fromEntries(chs.map((c) => [c, (st.corrTexts[c] ?? '').slice(0, 5000)]))
      if (!chs.some((c) => texts[c].trim())) { st.toast('info', st.t('corr.empty')); return }
      set((s) => ({ corrBusy: true, channels: { ...s.channels, ...Object.fromEntries(chs.filter((c) => texts[c].trim()).map((c) => [c, { ...s.channels[c], pending: true }])) } }))
      try {
        const r = await api.post<{ ok: boolean; results: Record<string, { ok: boolean; error?: string; skipped?: boolean }> }>('/api/correction/translate', { texts })
        const err = Object.values(r.results || {}).find((x) => !x.ok && !x.skipped && x.error)
        if (err) st.toast('warn', mapError(String(err.error), get().t), 6000)
      } catch (e: any) { get().toast('error', mapError(String(e.message), get().t)) }
      finally {
        set((s) => ({ corrBusy: false, channels: { ...s.channels, ...Object.fromEntries(chs.map((c) => [c, { ...s.channels[c], pending: false }])) } }))
      }
    },
    async selectRegion(ch) {
      if (!window.egt) { get().toast('info', 'Electron necessário para selecionar a região'); return }
      const res = await window.egt.region.select(ch)
      if (!res) return
      try {
        await api.post('/api/profile/region', { channel: ch, bbox: res.bbox })
        const w = Math.abs(res.bbox[2] - res.bbox[0]), h = Math.abs(res.bbox[3] - res.bbox[1])
        get().toast('ok', get().t('toast.region_set', { w, h }))
        get().refreshThumb(ch)
      } catch (e: any) { get().toast('error', mapError(String(e.message), get().t)) }
    },
    async clearRegion(ch) {
      await api.post('/api/profile/region', { channel: ch, bbox: null })
      set((s) => ({ thumbs: { ...s.thumbs, [ch]: '' } }))
    },
    async refreshThumb(ch) {
      try {
        const r = await api.post<{ image: string }>('/api/capture/preview', { channel: ch, max_width: 520 })
        set((s) => ({ thumbs: { ...s.thumbs, [ch]: r.image } }))
      } catch { set((s) => ({ thumbs: { ...s.thumbs, [ch]: '' } })) }
    },
    async toggleBox() {
      if (!window.egt) return
      await window.egt.box.toggle()
    },
  }
})

const mapError = mapBackend

export function useT() {
  const lang = useStore((s) => s.lang)
  return useCallback((key: string, params?: Record<string, string | number>) => translate(lang, key, params), [lang])
}
