export type Channel = 'uni' | 'a' | 'b'

export interface Profile {
  name: string
  mode: 'single' | 'dual'
  region_single: number[] | null
  region_a: number[] | null
  region_b: number[] | null
  ocr_engine: string
  alphabet: string
  target: string
  interval: number
  preprocess: { scale: number; grayscale: boolean; auto_invert: boolean; contrast: boolean; threshold: boolean; sharpen: boolean; pad: number }
  font_size: number
  font_family: string
  box_geometry: string
  box_open: boolean
  channels: Record<string, number[]>
}

export interface OcrEngine { id: string; name: string; available: boolean; detail: string; pip_hint: string; note: string }
export interface TrField { key: string; kind: 'secret' | 'text' | 'url' | 'select' | 'email'; label: string; placeholder: string; options: string[] }
export interface TrMeta {
  id: string; name: string; kind: 'free' | 'key' | 'self' | 'offline'; official: boolean; receiver: string; country: string
  limit: { period: 'month' | 'day' | 'once' | 'fair' | 'credit' | 'local' | 'self'; amount: number }
  fields: TrField[]; site: string; key_url: string; docs: string; howto: string; note: string; default_on: boolean
  key_state?: Record<string, 'none' | 'ok' | 'unreadable'>
}
export interface TrProbe { ok: boolean; code: string; ms: number; at: number; source: 'auto' | 'manual' }
export interface TrEngine { id: string; name: string; online: boolean; available: boolean; detail: string; enabled: boolean; cooldown: number; error: string; code?: string; last_ok?: number; meta?: TrMeta; probe?: TrProbe | null }
/** verificação automática dos tradutores ao abrir o app (4.0.9) */
export interface AutoCheck { state: 'idle' | 'running' | 'done' | 'skipped' | 'error'; reason?: string; done: number; total: number; passed: string[]; failed: string[]; activated: string[]; running: string[] }
/** modo Scripts (4.0.9): script de tradução do próprio usuário */
export interface ScriptInfo {
  enabled: boolean; path: string; name: string; sha256: string; exists: boolean; timeout: number; runs: number; last_ok: number
  error: string; error_detail: string; current_sha256: string; changed: boolean; size?: number
  runtime?: string; runtime_found?: boolean; runtime_path?: string; runtime_error?: string
}
/** script de OCR (4.1 beta): lê a imagem capturada no lugar dos motores de OCR */
export interface OcrScriptInfo extends ScriptInfo { send_base64: boolean; last_format: string }
export interface OcrScriptImage { channel: string; thumb: string; processed: string; width: number; height: number; text?: string; raw_text?: string; confidence?: number | null }
export interface OcrScriptTest { ok: boolean; images: OcrScriptImage[]; format?: string; ms?: number; stderr?: string; payload?: Record<string, unknown>; code?: string; detail?: string; message?: string }
export interface ScriptInspect { ok: boolean; path: string; name: string; size: number; sha256: string; runtime: string; runtime_found: boolean; runtime_path?: string; runtime_error?: string; code?: string; detail?: string; message?: string }
export interface TrTest { engine: string; ok: boolean; text: string; code: string; message: string; ms: number; instance?: string }
export interface Alphabet { key: string; title: string; tesseract: string; cjk: boolean }
export interface Language { code: string; name: string }
export interface Monitor { left: number; top: number; width: number; height: number }

export interface Metrics {
  running: boolean
  busy: boolean
  fps: number
  ocr_ms: number
  cycle_ms: number
  latency_ms: number
  hit_rate: number
  cache_count: number
  stats: { requests: number; cache_hits: number; live: number; errors: number; passthrough: number }
  ocr_engine: string
  net: 'online' | 'offline' | 'cache' | 'unknown'
  engines: Record<string, { fails: number; cooldown: number; error: string; code?: string; last_ok?: number }>
  uptime: number
}

export interface Settings {
  ui: { language: string; play_intro: boolean; intro_full: boolean; always_on_top: boolean; font_size: number; clear_on_empty: boolean; material: string; close_to_tray: boolean; reduce_motion: 'system' | 'on' | 'off'; typewriter: boolean }
  capture: { interval: number }
  filters: { stable_ms: number; max_wait_ms: number; min_chars: number; min_alnum_ratio: number; min_confidence: number; diff_mean: number; similarity: number }
  ocr: { engine: string; tesseract_path: string; tesseract_psm: number; easyocr_gpu: boolean }
  translation: {
    order: string[]; enabled: string[]; cache_only: boolean; timeout: number; autocheck: boolean
    mymemory_email: string; mozhi_url: string; mozhi_engine: string; apertium_url: string; libre_url: string; libre_key: string
    deepl_key: string; microsoft_key: string; microsoft_region: string; gcloud_key: string; baidu_appid: string; baidu_key: string
    youdao_appkey: string; youdao_secret: string; niutrans_key: string
    [k: string]: string | string[] | boolean | number
  }
  script: { enabled: boolean; path: string; sha256: string; timeout: number }
  ocr_script: { enabled: boolean; path: string; sha256: string; timeout: number; send_base64: boolean }
  ai: { mode: 'off' | 'gemini' | 'ollama'; gemini_key: string; gemini_model: string; ollama_url: string; ollama_model: string; context: string; env_key_found: boolean; env_key_names?: string[] }
  secrets?: { state: Record<string, 'none' | 'ok' | 'unreadable'>; scheme: string }
  box: { alpha: number; borderless: boolean; click_through: boolean; auto_font: boolean; font_size: number; text_color: string; bg_color: string; show_original: boolean; exclude_from_capture: boolean }
  hotkeys: { enabled: boolean; toggle: string; translate_now: string; toggle_box: string }
  config_path: string
}

export interface Snapshot {
  app: { name: string; version: string; author: string }
  profile: Profile
  profiles: string[]
  settings: Settings
  running: boolean
  /** 4.1 beta 5: modo correção ligado (só na memória do backend) */
  correction?: boolean
  ocr: OcrEngine[]
  alphabets: Alphabet[]
  languages: Language[]
  monitors: Monitor[]
  engines: TrEngine[]
  metrics: Metrics
  autocheck?: AutoCheck
  script?: ScriptInfo
  ocr_script?: OcrScriptInfo
  /** 4.1 beta 2: arquivos danificados recuperados na abertura (a interface avisa uma vez) */
  notices?: { code: string; file: string; backup: string }[]
}

export interface ChannelView {
  original: string
  translated: string
  ok: boolean
  error: string
  engine: string
  cached: boolean
  confidence: number | null
  /** motor que leu o texto original ("script" = script de OCR) */
  ocrEngine?: string
  ms: number
  src: string
  /** incrementa a cada tradução nova (dispara a animação de revelação) */
  rev: number
  /** incrementa a cada texto original novo */
  orev: number
  ts: number
  empty: boolean
  /** reprocessando após mudar idioma/OCR/regras (mostra "Traduzindo…") */
  pending: boolean
}

export interface HistoryItem { id: number; ts: number; channel: string; original: string; translated: string; src: string; tgt: string; engine: string; from_cache: number; profile: string }

// ---- gerenciador de componentes (Configurações > Atualizações)
export type CompStatus = 'ok' | 'update' | 'missing' | 'unavailable'
export type CompAction = 'install' | 'update' | 'howto' | 'goto_ai' | 'none'
export interface CompItem { id: string; name?: string; installed: boolean | null; user?: boolean; size?: number | null; needed?: boolean }
export interface CompJob {
  id: string; component: string; item: string; label: string; state: 'queued' | 'running' | 'done' | 'error' | 'cancelled'
  done: number; total: number; speed: number; eta: number | null; error: string; remedy: string; verified: string; dest: string
  phase: 'downloading' | 'installing' | 'working' | 'done'; installer: boolean; host: string
}
export interface CompView {
  id: string; category: string; status: CompStatus; installed: boolean; builtin: boolean; version: string; latest: string; location: string
  needed: boolean; offer: boolean; primary: { action: CompAction; item?: string; optional?: boolean }; blocker: string; heavy: boolean
  size: number | null; checked: boolean; check_error: string; offline: boolean; note: string; folder: string | null; folder_custom: boolean
  items: CompItem[]; removable: boolean
  manual: { links: { label: string; url: string }[]; commands: { label: string; cmd: string }[]; notes: string[] }
  add_files: { key: string; exts: string[] } | null; job: CompJob | null
  detect_extra: Record<string, any>
}
export interface CompList {
  components: CompView[]; summary: { all_ok: boolean; needed: string[] }
  paths: { root: string; default_root: string; dirs: Record<string, string | null>; downloads: string }
  demo: boolean; frozen: boolean; platform: string; jobs: CompJob[]
}
