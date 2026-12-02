'use strict'
// 4.1 beta 3 — Modo compacto lateral (estilo ShadowPlay): geometria pura, sem Electron, para dar para testar com Node.
// A janela fica encostada na borda da área de trabalho (direita ou esquerda). Recolhida, sobra só a aba com a seta.

const PANEL_W = 300          // largura do painel (texto capturado + tradução)
const TAB_W = 26             // largura da aba com a seta (fica visível mesmo recolhido)
const TAB_H = 96             // altura da aba: recolhido, a janela fica só deste tamanho (não cobre o resto da borda)
const MIN_H = 300
const MAX_H = 620
const ANIM_MAX = 600         // ms — teto de segurança para o tempo de animação pedido pelo renderer

const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), hi)

/** Normaliza o estado salvo (arquivo pode estar estragado ou ser de outra versão). */
function normalizeState(s) {
  const o = s && typeof s === 'object' ? s : {}
  const yFrac = Number(o.yFrac)
  return {
    side: o.side === 'left' ? 'left' : 'right',
    yFrac: Number.isFinite(yFrac) ? clamp(yFrac, 0, 1) : 0.5,
    collapsed: o.collapsed === true,
    displayId: Number.isFinite(Number(o.displayId)) ? Number(o.displayId) : null,
  }
}

/** Altura do painel para uma área de trabalho: ~48% da altura, entre MIN_H e MAX_H, nunca maior que a tela. */
function panelHeight(wa) {
  const h = Math.min(wa.height, clamp(Math.round(wa.height * 0.48), MIN_H, MAX_H))
  return h - (h % 2)          // par: a aba recolhida fica exatamente no meio (sem meio pixel)
}

/** Retângulo da janela compacta (DIP) na área de trabalho `wa` = {x, y, width, height}. */
function compactBounds(wa, { side = 'right', collapsed = false, yFrac = 0.5 } = {}) {
  const h = panelHeight(wa)
  const cy = wa.y + clamp(Number(yFrac) || 0, 0, 1) * wa.height
  const y = Math.round(clamp(cy - h / 2, wa.y, wa.y + wa.height - h))
  if (collapsed) {          // só a aba, no meio da altura que o painel ocupa (a aba não sai do lugar ao recolher)
    const th = Math.min(TAB_H, h)
    const x = side === 'left' ? wa.x : wa.x + wa.width - TAB_W
    return { x: Math.round(x), y: Math.round(y + (h - th) / 2), width: TAB_W, height: th }
  }
  const w = PANEL_W + TAB_W
  const x = side === 'left' ? wa.x : wa.x + wa.width - w
  return { x: Math.round(x), y, width: w, height: h }
}

/** Depois de o usuário arrastar a janela: em que borda encaixar e em que altura (fração da área de trabalho). */
function snapFromBounds(wa, b) {
  const cx = b.x + b.width / 2
  const cy = b.y + b.height / 2
  return {
    side: cx < wa.x + wa.width / 2 ? 'left' : 'right',
    yFrac: clamp((cy - wa.y) / Math.max(1, wa.height), 0, 1),
  }
}

/** Tempo de animação seguro (o renderer manda 0 com movimento reduzido). */
function animMs(v) {
  const n = Number(v)
  return Number.isFinite(n) ? clamp(Math.round(n), 0, ANIM_MAX) : 0
}

module.exports = { PANEL_W, TAB_W, TAB_H, MIN_H, MAX_H, normalizeState, panelHeight, compactBounds, snapFromBounds, animMs }
