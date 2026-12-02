// npm run test:compact — testes da geometria do modo compacto lateral (electron/compact.cjs), sem abrir o Electron.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
const require = createRequire(import.meta.url)
const C = require('../electron/compact.cjs')

const wa = { x: 0, y: 0, width: 1920, height: 1040 }            // 1080p com barra de tarefas
const full = C.PANEL_W + C.TAB_W
let b = C.compactBounds(wa, { side: 'right' })
assert.equal(b.x + b.width, 1920, 'encostado na borda direita')
assert.equal(b.width, full)
assert.ok(b.height >= C.MIN_H && b.height <= C.MAX_H && b.y >= 0 && b.y + b.height <= 1040)
const open = C.compactBounds(wa, { side: 'right' })
b = C.compactBounds(wa, { side: 'right', collapsed: true })
assert.equal(b.width, C.TAB_W, 'recolhido: só a aba'); assert.equal(b.x + b.width, 1920); assert.equal(b.height, C.TAB_H)
assert.equal(b.y + b.height / 2, open.y + open.height / 2, 'a aba fica no meio do painel (não pula ao recolher)')
b = C.compactBounds(wa, { side: 'left', collapsed: true })
assert.equal(b.x, 0); assert.equal(b.width, C.TAB_W)
// segundo monitor à esquerda, com coordenadas negativas e barra no topo
const wa2 = { x: -1280, y: 40, width: 1280, height: 984 }
b = C.compactBounds(wa2, { side: 'right', yFrac: 1 })
assert.equal(b.x + b.width, 0); assert.equal(b.y + b.height, 40 + 984, 'nunca passa da borda de baixo')
b = C.compactBounds(wa2, { side: 'left', yFrac: 0 })
assert.equal(b.x, -1280); assert.equal(b.y, 40, 'nunca passa da borda de cima')
// tela pequena: o painel não fica maior que a área de trabalho
b = C.compactBounds({ x: 0, y: 0, width: 800, height: 260 }, {})
assert.equal(b.height, 260)
assert.equal(C.compactBounds({ x: 0, y: 0, width: 800, height: 261 }, {}).height, 260, 'altura par')
// encaixe depois de arrastar
assert.deepEqual(C.snapFromBounds(wa, { x: 100, y: 0, width: 326, height: 520 }).side, 'left')
assert.deepEqual(C.snapFromBounds(wa, { x: 1500, y: 0, width: 326, height: 520 }).side, 'right')
assert.equal(C.snapFromBounds(wa, { x: 1500, y: 260, width: 326, height: 520 }).yFrac, 0.5)
// estado salvo estragado volta ao padrão
assert.deepEqual(C.normalizeState('lixo'), { side: 'right', yFrac: 0.5, collapsed: false, displayId: null })
assert.deepEqual(C.normalizeState({ side: 'left', yFrac: 9, collapsed: true, displayId: 7 }), { side: 'left', yFrac: 1, collapsed: true, displayId: 7 })
assert.equal(C.animMs(-5), 0); assert.equal(C.animMs(99999), 600); assert.equal(C.animMs('x'), 0); assert.equal(C.animMs(220), 220)
console.log('compact: ok')
