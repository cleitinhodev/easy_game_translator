'use strict'
// E2E 4.1 beta 4: botões de seleção de região no painel compacto (canal único = 1 botão; canal duplo = A e B),
// o seletor aparece por cima e o painel volta depois, e a correção do "fantasma" ao expandir.
// Uso: EGT_SHOTS=<pasta> bash scripts/e2e/run.sh beta4.cjs
const fs = require('node:fs')
const path = require('node:path')
const { BrowserWindow, screen } = require('electron')
const OUT = process.env.EGT_SHOTS || 'screenshots'
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

module.exports = async ({ app, getMain, getCompact, backend }) => {
  fs.mkdirSync(OUT, { recursive: true })
  const rep = { pass: 0, fail: 0, checks: [] }
  const ok = (name, cond, info) => { rep.checks.push({ name, ok: !!cond, info }); cond ? rep.pass++ : rep.fail++; console.log(cond ? 'PASS' : 'FAIL', name, info === undefined ? '' : JSON.stringify(info)) }
  const main = getMain()
  const js = (code, w = main) => w.webContents.executeJavaScript(code, true)
  const shot = async (name, win = main) => { await sleep(500); const img = await win.webContents.capturePage(); fs.writeFileSync(path.join(OUT, name + '.png'), img.toPNG()); console.log('[shot]', name, img.getSize().width + 'x' + img.getSize().height) }
  const api = async (p, method = 'GET', body) => { const r = await backend.api(p, { method, body: body ? JSON.stringify(body) : undefined }); try { return await r.json() } catch { return null } }
  // a janela do seletor fecha ao responder: não espera o retorno (senão a promessa nunca resolve)
  const fire = (code, w) => { js(code, w).catch(() => {}) }
  const selectors = () => BrowserWindow.getAllWindows().filter((w) => !w.isDestroyed() && /#\/select/.test(w.webContents.getURL()))
  const waitSel = async (n = 1) => { for (let i = 0; i < 60; i++) { if (selectors().length >= n) return true; await sleep(150) } return false }
  const waitNoSel = async () => { for (let i = 0; i < 60; i++) { if (selectors().length === 0) return true; await sleep(150) } return false }
  try {
    main.setSize(1280, 800); main.center()
    await api('/api/settings', 'PATCH', { changes: { 'ui.language': 'pt-BR' } })
    await sleep(1500)
    await js(`document.querySelector('.intro')?.click()`)
    await sleep(1600)

    // ---------------------------------------------------------------- canal único
    await api('/api/profile', 'PATCH', { mode: 'single', target: 'pt' })
    await api('/api/profile/region', 'POST', { channel: 'uni', bbox: [100, 220, 760, 300] })
    await sleep(600)
    await js(`document.querySelector('[data-testid=compact-enter]').click()`)
    await sleep(2500)
    const cw = getCompact()
    ok('compact:open', !!cw && !cw.isDestroyed())
    const heads = await js(`(() => { const h = document.querySelector('.cp-head'); const btns = [...h.querySelectorAll('button')];
      return { n: btns.length, testids: btns.map(b => b.dataset.testid || b.className.replace(/cp-btn\\s*/, '')), region: [...h.querySelectorAll('.cp-region')].map(b => ({ ch: b.dataset.ch, aria: b.getAttribute('aria-label'), title: b.title, w: Math.round(b.getBoundingClientRect().width) })),
        nextOfToggle: document.querySelector('[data-testid=compact-toggle]').nextElementSibling.dataset.testid,
        hasSwap: !!h.querySelector('[aria-label="Trocar de lado"]'), hasExit: !!h.querySelector('[data-testid=compact-exit]'), hasToggle: !!h.querySelector('[data-testid=compact-toggle]'),
        overflow: h.scrollWidth > h.clientWidth } })()`, cw)
    ok('single:one-region-button', heads.region.length === 1 && heads.region[0].ch === 'uni', heads)
    ok('single:next-to-start', heads.nextOfToggle === 'compact-region-uni', heads.nextOfToggle)
    ok('single:kept-buttons', heads.hasSwap && heads.hasExit && heads.hasToggle && heads.n === 4, heads)
    ok('single:tooltip-aria-pt', heads.region[0].aria && /região/i.test(heads.region[0].aria) && heads.region[0].title.startsWith(heads.region[0].aria), heads.region[0])
    ok('single:no-overflow', !heads.overflow)
    await api('/api/pipeline/toggle', 'POST'); await sleep(8000)       // captura de demonstração: texto de exemplo
    await shot('b4-01-compacto-canal-unico', cw)

    // o seletor aparece por cima e o painel volta depois (cancelar)
    const b0 = cw.getBounds()
    await js(`document.querySelector('[data-testid=compact-region-uni]').click()`, cw)
    ok('region:selector-opens', await waitSel(1), selectors().length)
    ok('region:panel-hidden-during', !cw.isVisible())
    const sw = selectors()[0]
    ok('region:selector-on-top', sw.isVisible() && sw.isAlwaysOnTop() && !cw.isVisible())
    ok('region:main-not-shown', !main.isVisible())
    fire(`window.egt.region.cancel(); 1`, sw)
    ok('region:selector-closes-on-cancel', await waitNoSel())
    await sleep(500)
    ok('region:panel-back-after-cancel', cw.isVisible() && JSON.stringify(cw.getBounds()) === JSON.stringify(b0), cw.getBounds())
    ok('region:main-still-hidden', !main.isVisible())
    // seleciona de verdade
    await js(`document.querySelector('[data-testid=compact-region-uni]').click()`, cw)
    await waitSel(1)
    const sw2 = selectors()[0]
    fire(`window.egt.region.done({ x: 120, y: 260, width: 520, height: 110 }); 1`, sw2)
    ok('region:selector-closes-on-done', await waitNoSel())
    await sleep(1200)
    const p1 = await api('/api/profile')
    const w1 = p1.region_single[2] - p1.region_single[0], h1 = p1.region_single[3] - p1.region_single[1]
    ok('region:uni-updated', w1 > 400 && h1 > 80 && JSON.stringify(p1.region_single) !== JSON.stringify([100, 220, 760, 300]), p1.region_single)
    ok('region:panel-back-after-done', cw.isVisible() && JSON.stringify(cw.getBounds()) === JSON.stringify(b0))
    ok('region:set-marker', await js(`document.querySelector('[data-testid=compact-region-uni]').classList.contains('set')`, cw))
    ok('region:main-sees-it', await js(`!!window.__egt.getState().profile.region_single`))

    // ---------------------------------------------------------------- troca ao vivo para canal duplo
    await api('/api/profile', 'PATCH', { mode: 'dual' })
    await api('/api/profile/region', 'POST', { channel: 'a', bbox: [100, 220, 760, 300] })
    await api('/api/profile/region', 'POST', { channel: 'b', bbox: [100, 340, 760, 420] })
    await sleep(1500)
    const d = await js(`(() => { const h = document.querySelector('.cp-head'); return { region: [...h.querySelectorAll('.cp-region')].map(b => ({ ch: b.dataset.ch, letter: b.querySelector('.cp-ab-letter')?.textContent, aria: b.getAttribute('aria-label') })),
      order: [...h.children].map(c => c.dataset.testid || c.className.split(' ')[0]), overflow: h.scrollWidth > h.clientWidth, hasSwap: !!h.querySelector('[aria-label="Trocar de lado"]'), hasExit: !!h.querySelector('[data-testid=compact-exit]') } })()`, cw)
    ok('dual:two-buttons-A-B', d.region.length === 2 && d.region[0].letter === 'A' && d.region[1].letter === 'B' && !d.order.includes('compact-region-uni'), d)
    ok('dual:next-to-start', d.order.indexOf('compact-region-a') === d.order.indexOf('compact-toggle') + 1, d.order)
    ok('dual:aria-per-channel', /A/.test(d.region[0].aria) && /B/.test(d.region[1].aria) && d.region[0].aria !== d.region[1].aria, d.region)
    ok('dual:kept-buttons-no-overflow', d.hasSwap && d.hasExit && !d.overflow, d)
    await sleep(8000)
    await shot('b4-02-compacto-canal-duplo', cw)
    // cada botão seleciona o seu canal
    for (const ch of ['a', 'b']) {
      const before = (await api('/api/profile'))['region_' + ch]
      await js(`document.querySelector('[data-testid=compact-region-${ch}]').click()`, cw)
      await waitSel(1)
      ok(`dual:${ch}-hides-panel`, !cw.isVisible())
      fire(`window.egt.region.done({ x: 300, y: ${ch === 'a' ? 150 : 520}, width: 400, height: 90 }); 1`, selectors()[0])
      await waitNoSel(); await sleep(1200)
      const pr = await api('/api/profile')
      const other = ch === 'a' ? 'region_b' : 'region_a'
      ok(`dual:${ch}-updated-only-its-channel`, JSON.stringify(pr['region_' + ch]) !== JSON.stringify(before) && JSON.stringify(pr[other]) === JSON.stringify(ch === 'a' ? [100, 340, 760, 420] : pr.region_a), { a: pr.region_a, b: pr.region_b })
      ok(`dual:${ch}-panel-back`, cw.isVisible())
    }
    await api('/api/profile', 'PATCH', { mode: 'single' })
    await sleep(1200)
    await api('/api/pipeline/toggle', 'POST')
    const back = await js(`[...document.querySelectorAll('.cp-region')].map(b => b.dataset.ch).join()`, cw)
    ok('live:back-to-single', back === 'uni', back)

    // ---------------------------------------------------------------- recolher/expandir (anti-fantasma)
    const wa = screen.getDisplayMatching(cw.getBounds()).workArea
    await js(`document.querySelector('[data-testid=compact-tab]').click()`, cw); await sleep(900)
    let b = cw.getBounds()
    ok('ghost:collapsed', b.width === 26 && b.x + b.width === wa.x + wa.width, b)
    // ao expandir a aba fica escondida enquanto a janela cresce; depois reaparece e o painel desliza
    const log = []
    await js(`window.__ghost = []; (() => { const root = document.querySelector('.cp-root'); const rec = () => window.__ghost.push({ t: Math.round(performance.now()), hold: root.classList.contains('hold'), col: root.classList.contains('collapsed'), vis: getComputedStyle(document.querySelector('.cp-strip')).visibility, w: innerWidth }); new MutationObserver(rec).observe(root, { attributes: true, attributeFilter: ['class'] }); window.addEventListener('resize', rec); window.__rec = rec })(); 1`, cw)
    await js(`document.querySelector('[data-testid=compact-tab]').click(); window.__rec(); 1`, cw)
    await sleep(1000)
    const g = await js(`window.__ghost`, cw)
    const firstHold = g.findIndex((x) => x.hold && x.vis === 'hidden')
    const firstResize = g.findIndex((x) => x.w > 100)
    const released = g.findIndex((x) => !x.hold && !x.col)
    ok('ghost:hidden-before-window-grows', firstHold >= 0 && (firstResize < 0 || firstHold < firstResize || g[firstResize].vis === 'hidden'), g)
    ok('ghost:released-after-growing', released > firstResize || firstResize < 0, g)
    b = cw.getBounds()
    ok('ghost:expanded', b.width === 326, b)
    const end = await js(`({ hold: document.querySelector('.cp-root').classList.contains('hold'), vis: getComputedStyle(document.querySelector('.cp-strip')).visibility, tabs: document.querySelectorAll('.cp-tab').length })`, cw)
    ok('ghost:tab-visible-single-element', !end.hold && end.vis === 'visible' && end.tabs === 1, end)
    // várias trocas rápidas não deixam a aba escondida
    for (let i = 0; i < 4; i++) { await js(`document.querySelector('[data-testid=compact-tab]').click(); 1`, cw); await sleep(i % 2 ? 700 : 120) }
    await sleep(1200)
    const end2 = await js(`({ hold: document.querySelector('.cp-root').classList.contains('hold'), vis: getComputedStyle(document.querySelector('.cp-strip')).visibility })`, cw)
    ok('ghost:fast-clicks-not-stuck', !end2.hold && end2.vis === 'visible', end2)
    if (cw.getBounds().width !== 326) { await js(`document.querySelector('[data-testid=compact-tab]').click(); 1`, cw); await sleep(1000) }
    // movimento reduzido: também expande
    await api('/api/settings', 'PATCH', { changes: { 'ui.reduce_motion': 'on' } }); await sleep(500)
    await js(`document.querySelector('[data-testid=compact-tab]').click(); 1`, cw); await sleep(700)
    await js(`document.querySelector('[data-testid=compact-tab]').click(); 1`, cw); await sleep(700)
    ok('ghost:reduce-motion-expands', cw.getBounds().width === 326, cw.getBounds())
    await api('/api/settings', 'PATCH', { changes: { 'ui.reduce_motion': 'system' } })

    // ---------------------------------------------------------------- a tela principal continua igual
    js(`window.egt.compact.exit(); 1`, cw).catch(() => {}); await sleep(1500)
    ok('main:back', main.isVisible() && !getCompact())
    ok('main:region-button-still-opens-selector', await (async () => { await js(`document.querySelector('.region-btn .region-main')?.click(); 1`); const o = await waitSel(1); if (o) { fire(`window.egt.region.cancel(); 1`, selectors()[0]); await waitNoSel() } return o })())
    await sleep(500)
    ok('main:visible-after-selector', main.isVisible())
  } catch (e) {
    console.log('[e2e] ERRO', e && e.stack || e); ok('no-exception', false, String(e && e.message))
  }
  fs.writeFileSync(path.join(OUT, 'beta4-report.json'), JSON.stringify(rep, null, 1))
  console.log(`[e2e] pass=${rep.pass} fail=${rep.fail}`)
  setTimeout(() => app.quit(), 500)
}
