import { motion } from 'motion/react'
import { useEffect, useRef } from 'react'
import helpPng from '@/assets/nina_window_help.png'
import { useStore, useT } from '@/store'
import { Modal } from './Modal'
import { Tip } from './ui'
import { SOFT_RAINBOW, displayVersion } from '@/lib/format'

// Links do help_window.py do v3 (CleitinhoDEV)
export const LINKS = {
  website: 'https://www.bugzinho.com/',
  tutorial: 'https://cleitinhodev.github.io/homepage/projects/easy-game-translator-tutorial/',
  donate: 'https://www.bugzinho.com/donate',
  channel: 'https://www.youtube.com/@CleitinhoDEV',
  patreon: 'https://www.patreon.com/CleitinhoDEV',
  github: 'https://github.com/cleitinhodev',
}

function openLink(url: string) {
  if (window.egt) window.egt.app.openExternal(url)
  else window.open(url, '_blank', 'noopener')
}

/** Movimento reduzido: opção do app (Opções › Geral) ou, em "sistema", a preferência do sistema. */
export function stillMotion() {
  const m = document.documentElement.dataset.motion
  return m === 'reduce' || (m !== 'full' && window.matchMedia('(prefers-reduced-motion: reduce)').matches)
}

function Fireflies() {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const cv = ref.current!
    const ctx = cv.getContext('2d')!
    const dpr = Math.min(2, window.devicePixelRatio || 1)
    const W = cv.clientWidth, H = cv.clientHeight
    cv.width = W * dpr; cv.height = H * dpr
    ctx.scale(dpr, dpr)
    const ps = Array.from({ length: 26 }, (_, i) => ({ x: Math.random() * W, y: Math.random() * H, r: 1 + Math.random() * 2.2, dx: (Math.random() - 0.5) * 0.35, dy: (Math.random() - 0.5) * 0.35, ph: Math.random() * 6.28, c: SOFT_RAINBOW[(i * 3) % SOFT_RAINBOW.length] }))
    const still = stillMotion()
    let raf = 0
    const draw = () => {
      ctx.clearRect(0, 0, W, H)
      for (const p of ps) {
        if (!still) { p.x += p.dx; p.y += p.dy; p.ph += 0.03 }
        if (p.x < 0 || p.x > W) p.dx *= -1
        if (p.y < 0 || p.y > H) p.dy *= -1
        const a = 0.25 + 0.55 * (0.5 + 0.5 * Math.sin(p.ph))
        ctx.beginPath(); ctx.fillStyle = p.c; ctx.globalAlpha = a; ctx.shadowColor = p.c; ctx.shadowBlur = 10
        ctx.arc(p.x, p.y, p.r, 0, 6.28); ctx.fill()
      }
      raf = requestAnimationFrame(draw)
    }
    draw()
    return () => cancelAnimationFrame(raf)
  }, [])
  return <canvas ref={ref} className="fireflies" aria-hidden />
}

export function HelpModal() {
  const t = useT()
  const open = useStore((s) => s.modal === 'help')
  const setModal = useStore((s) => s.setModal)
  const version = useStore((s) => s.appVersion || s.snapshot?.app.version || '4.1.0-beta.4')
  const links: [string, string, string][] = [
    [t('help.website'), LINKS.website, 'site'], [t('help.tutorial'), LINKS.tutorial, 'tut'], [t('help.donate'), LINKS.donate, 'don'],
    [t('help.channel'), LINKS.channel, 'yt'], [t('help.support'), LINKS.patreon, 'pat'], [t('help.projects'), LINKS.github, 'git'],
  ]
  return (
    <Modal open={open} onClose={() => setModal(null)} width={620} title={t('help.title')} className="help">
      {/* 4.1 beta 3: título e versão centralizados no topo; imagem e botões com borda RGB animada */}
      <header className="about-head">
        <motion.h2 className="about-title" initial={{ opacity: 0, y: -8, letterSpacing: '0.2em' }} animate={{ opacity: 1, y: 0, letterSpacing: '0.06em' }} transition={{ duration: 0.6, ease: [0.22, 0.9, 0.24, 1] }}>Easy Game Translator</motion.h2>
        <motion.p className="about-ver" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.35, duration: 0.5 }}>
          <span className="about-pill">v{displayVersion(version, true)}</span> <span className="about-by">by CleitinhoDEV</span>
        </motion.p>
      </header>
      <div className="rgb-frame about-frame">
        <div className="help-hero">
          <Fireflies />
          <motion.img src={helpPng} alt="Nina" className="help-img" draggable={false} initial={{ opacity: 0, scale: 1.12 }} animate={{ opacity: 1, scale: 1 }} transition={{ duration: 0.7, ease: [0.22, 0.9, 0.24, 1] }} />
        </div>
      </div>
      <div className="link-grid about-links">
        {links.map(([label, url, id], i) => (
          <motion.div key={id} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.12 + i * 0.05 }}>
            <Tip label={url.replace('https://', '')}>
              <button type="button" className={`rgb-btn link-btn ${id}`} onClick={() => openLink(url)}><span>{label}</span></button>
            </Tip>
          </motion.div>
        ))}
      </div>
    </Modal>
  )
}
