import { useEffect, useState } from 'react'
import ninaIcon from '@/assets/nina.png'
import { IChevronRight, IEye, PngIcon, PNG } from '@/components/icons'
import { stillMotion } from '@/components/HelpModal'
import { RevealText } from '@/components/ui'
import { isRtl } from '@/lib/i18n'
import type { Channel } from '@/lib/types'
import { useStore, useT } from '@/store'

// 4.1 beta 3 — Modo compacto lateral (estilo ShadowPlay): só o texto capturado (pequeno) e a tradução, um embaixo do
// outro, num painel estreito encostado na borda da tela. A seta da aba recolhe/expande; o olho volta ao modo normal.
const ANIM_MS = 240

/** Ícone "trocar de lado" (duas setas opostas). */
const ISwap = ({ size = 15 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
    <path d="M7 7h12l-3-3M17 17H5l3 3" />
  </svg>
)

function Block({ ch, label }: { ch: Channel; label?: string }) {
  const t = useT()
  const v = useStore((s) => s.channels[ch])
  const typewriter = useStore((s) => s.settings?.ui.typewriter ?? false)
  return (
    <section className="cp-block" data-ch={ch}>
      {label && <span className="cp-ch">{label}</span>}
      <p className={`cp-orig selectable ${v.original ? '' : 'muted'}`} title={t('compact.original')}>{v.original || t('compact.no_text')}</p>
      <div className={`cp-tr selectable ${v.pending ? 'pending' : ''}`}>
        {v.translated
          ? <RevealText text={v.translated} rev={v.rev} typewriter={typewriter} className="cp-tr-text" />
          : <p className="cp-wait">{t('box.waiting')}</p>}
        {!v.ok && v.error && <p className="cp-err">{t('main.translate_fail')}</p>}
      </div>
    </section>
  )
}

export function CompactView() {
  const t = useT()
  const lang = useStore((s) => s.lang)
  const ready = useStore((s) => s.ready)
  const profile = useStore((s) => s.profile)
  const running = useStore((s) => s.running)
  const toggle = useStore((s) => s.toggle)
  const [st, setSt] = useState<CompactState>({ active: true, side: 'right', collapsed: false })

  useEffect(() => {
    document.documentElement.style.background = 'transparent'
    document.body.style.background = 'transparent'
    document.documentElement.dataset.view = 'compact'
    window.egt?.compact.getState().then(setSt)
    return window.egt?.compact.onState(setSt)
  }, [])
  useEffect(() => { window.egt?.app.setState({ running, dual: profile?.mode === 'dual' }) }, [running, profile?.mode])

  const ms = stillMotion() ? 0 : ANIM_MS
  const collapse = (v: boolean) => window.egt?.compact.setCollapsed(v, ms)
  const left = st.side === 'left'
  const dual = profile?.mode === 'dual'
  // a seta aponta para onde o painel vai: aberto → para a borda; recolhido → para dentro da tela
  const pointsRight = st.collapsed ? left : !left
  const fs = Math.max(13, Math.min(22, Math.round((profile?.font_size ?? 16) * 0.85)))

  return (
    <div className={`cp-root ${left ? 'left' : 'right'} ${st.collapsed ? 'collapsed' : ''}`} style={{ ['--cp-ms' as string]: `${ms}ms`, ['--cp-fs' as string]: `${fs}px`, ['--cp-h' as string]: `${st.height || window.innerHeight}px` }}>
      <div className="cp-strip">
        <button type="button" className="cp-tab" data-testid="compact-tab" onClick={() => collapse(!st.collapsed)}
          aria-label={st.collapsed ? t('compact.expand') : t('compact.collapse')} title={st.collapsed ? t('compact.expand') : t('compact.collapse')} aria-expanded={!st.collapsed}>
          <img src={ninaIcon} alt="" draggable={false} className="cp-tab-nina" />
          <IChevronRight size={16} className={`cp-arrow ${pointsRight ? '' : 'flip'}`} />
          {running && <i className="cp-live" aria-hidden />}
        </button>
        <div className="cp-panel" dir={isRtl(lang) ? 'rtl' : 'ltr'} aria-hidden={st.collapsed}>
          <header className="cp-head">
            <span className="cp-title"><img src={ninaIcon} alt="" draggable={false} />EGT</span>
            <span className="grow" />
            <button type="button" className={`cp-btn ${running ? 'on' : ''}`} onClick={() => toggle()} title={running ? t('main.stop') : t('main.start')} aria-label={running ? t('main.stop') : t('main.start')} data-testid="compact-toggle">
              <PngIcon src={running ? PNG.stop : PNG.start} size={14} />
            </button>
            <button type="button" className="cp-btn" onClick={() => window.egt?.compact.swapSide()} title={t('compact.swap_side')} aria-label={t('compact.swap_side')}>
              <ISwap size={15} />
            </button>
            <button type="button" className="cp-btn eye" onClick={() => window.egt?.compact.exit()} title={t('compact.exit')} aria-label={t('compact.exit')} data-testid="compact-exit">
              <IEye size={15} />
            </button>
          </header>
          <div className="cp-body">
            {!ready || !profile ? <div className="cp-loading"><span className="spinner" /></div>
              : dual ? <><Block ch="a" label="A" /><Block ch="b" label="B" /></> : <Block ch="uni" />}
          </div>
        </div>
      </div>
    </div>
  )
}
