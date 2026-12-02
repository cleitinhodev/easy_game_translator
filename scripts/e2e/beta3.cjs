'use strict'
// E2E 4.1 beta 3: OCR sem configuração (instalados primeiro, motor real), janela Sobre nova e modo compacto lateral.
// Uso: EGT_SHOTS=<pasta> bash scripts/e2e/run.sh beta3.cjs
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
  main.webContents.on('console-message', (_e, level, msg) => { if (level >= 2) console.log('[renderer]', msg) })
  const js = (code, w = main) => w.webContents.executeJavaScript(code, true)
  const shot = async (name, win = main) => { await sleep(500); const img = await win.webContents.capturePage(); fs.writeFileSync(path.join(OUT, name + '.png'), img.toPNG()); console.log('[shot]', name, img.getSize().width + 'x' + img.getSize().height) }
  const api = async (p, method = 'GET', body) => { const r = await backend.api(p, { method, body: body ? JSON.stringify(body) : undefined }); try { return await r.json() } catch { return null } }
  const closeLayer = () => js(`document.querySelector('.modal-layer .scrim, .drawer-layer .scrim')?.dispatchEvent(new MouseEvent('mousedown',{bubbles:true}))`)
  try {
    main.setSize(1280, 800); main.center()
    await api('/api/settings', 'PATCH', { changes: { 'ui.language': 'pt-BR' } })
    await js(`window.__egt.getState().setLang && window.__egt.getState().setLang('pt-BR')`).catch(() => {})
    await sleep(1500)
    await js(`document.querySelector('.intro')?.click()`)
    await sleep(1600)

    // ---------------------------------------------------------------- 1) OCR sem configuração
    const eng = await api('/api/ocr/engines')
    const prof0 = await api('/api/profile')
    const avail = eng.map((e) => e.available)
    ok('ocr:installed-first', avail.join() === [...avail].sort((a, b) => b - a).join(), eng.map((e) => `${e.id}:${e.available}`))
    ok('ocr:all-listed', eng.length >= 5, eng.length)
    const usable = eng.filter((e) => e.available).map((e) => e.id)
    ok('ocr:profile-engine-usable', usable.includes(prof0.ocr_engine), { engine: prof0.ocr_engine, usable })
    const tess = eng.find((e) => e.id === 'tesseract')
    ok('ocr:tesseract-real-check', tess && (tess.available === !!(await api('/api/ocr/tesseract')).found), tess && tess.detail)
    const met = await api('/api/state')
    ok('ocr:metrics-engine-real', met && met.metrics && met.metrics.ocr_engine === prof0.ocr_engine, met && met.metrics && met.metrics.ocr_engine)
    // tentar escolher um motor não instalado: continua o que lê
    const na = eng.find((e) => !e.available)
    if (na) { await api('/api/profile', 'PATCH', { ocr_engine: na.id }); ok('ocr:pick-not-installed-keeps', (await api('/api/profile')).ocr_engine === prof0.ocr_engine, na.id) }
    ok('ocr:script-off', (await api('/api/settings')).ocr_script.enabled === false)
    await js(`window.__egt.getState().openDrawer('ocr')`); await sleep(1100)
    const order = await js(`[...document.querySelectorAll('.engine-card')].map(c => c.dataset.engine + ':' + (c.classList.contains('na') ? 'na' : 'ok') + (c.classList.contains('sel') ? ':sel' : ''))`)
    ok('ocr-tab:order', order.length && !order[0].includes(':na') && order[0].includes(':sel'), order)
    ok('ocr-tab:hint', await js(`!!document.querySelector('[data-testid=ocr-installed-first]')`))
    await shot('b3-01-aba-ocr')
    if (na) {   // clicar num não instalado: aviso, não seleciona
      await js(`document.querySelector('.engine-card[data-engine=${na.id}]')?.click()`); await sleep(700)
      ok('ocr-tab:click-na-toast', await js(`!!document.querySelector('.toast')`))
      ok('ocr-tab:click-na-not-selected', (await api('/api/profile')).ocr_engine === prof0.ocr_engine)
      await shot('b3-02-aba-ocr-aviso-nao-instalado')
    }
    await closeLayer(); await sleep(700)

    // ---------------------------------------------------------------- 2) janela Sobre
    await js(`window.__egt.getState().setModal('help')`); await sleep(1600)
    const about = await js(`(() => { const h = document.querySelector('.about-title'); const b = document.querySelector('.rgb-btn'); const cs = b && getComputedStyle(b); const hs = h && getComputedStyle(h);
      return { title: h && h.textContent, center: hs && hs.textAlign, btnColor: cs && cs.color, btnWeight: cs && cs.fontWeight, btnFont: cs && cs.fontFamily, anim: cs && cs.animationName, frameAnim: getComputedStyle(document.querySelector('.rgb-frame')).animationName, n: document.querySelectorAll('.rgb-btn').length } })()`)
    ok('about:title', about.title === 'Easy Game Translator', about)
    ok('about:centered', about.center === 'center')
    ok('about:btn-white-bold', about.btnColor === 'rgb(255, 255, 255)' && Number(about.btnWeight) >= 700, about)
    ok('about:agency-font-stack', /Agency FB/.test(about.btnFont) && /sans-serif/.test(about.btnFont), about.btnFont)
    ok('about:rgb-anim', about.anim === 'rgb-spin' && about.frameAnim === 'rgb-spin', about)
    ok('about:six-links', about.n === 6)
    await shot('b3-03-sobre')
    await sleep(1500); await shot('b3-04-sobre-cores-mudando')
    global.__egtExternal = []
    await js(`document.querySelector('.link-btn.tut').click()`); await sleep(300)
    ok('about:link-works', global.__egtExternal.length === 1 && /^https:\/\//.test(global.__egtExternal[0]), global.__egtExternal)
    // movimento reduzido: borda estática
    await api('/api/settings', 'PATCH', { changes: { 'ui.reduce_motion': 'on' } }); await sleep(700)
    const still = await js(`getComputedStyle(document.querySelector('.rgb-btn')).animationName`)
    ok('about:reduce-motion-static', still === 'none', still)
    await api('/api/settings', 'PATCH', { changes: { 'ui.reduce_motion': 'system' } }); await sleep(400)
    await closeLayer(); await sleep(600)

    // ---------------------------------------------------------------- 3) modo compacto lateral
    await api('/api/profile', 'PATCH', { mode: 'single', target: 'pt' })
    await api('/api/profile/region', 'POST', { channel: 'uni', bbox: [100, 220, 760, 300] })
    await sleep(500)
    const r0 = await api('/api/pipeline/toggle', 'POST'); ok('compact:pipeline-started', r0 && r0.running, r0)
    await sleep(7000)
    const mainBounds = main.getBounds()
    ok('compact:eye-button', await js(`!!document.querySelector('[data-testid=compact-enter]')`))
    await js(`document.querySelector('[data-testid=compact-enter]').click()`)
    await sleep(2500)
    const cw = getCompact()
    ok('compact:window-open', !!cw && !cw.isDestroyed())
    ok('compact:main-hidden', !main.isVisible())
    const wa = screen.getDisplayMatching(cw.getBounds()).workArea
    let b = cw.getBounds()
    ok('compact:docked-right', b.x + b.width === wa.x + wa.width && b.width === 326, { b, wa })
    ok('compact:always-on-top', cw.isAlwaysOnTop())
    await sleep(6000)
    const txt = await js(`({ orig: document.querySelector('.cp-orig')?.textContent, tr: document.querySelector('.cp-tr')?.textContent })`, cw)
    ok('compact:shows-text', txt.orig && txt.tr && !/Aguardando|Nada capturado/.test(txt.tr + txt.orig), txt)
    ok('compact:capture-running', (await api('/api/state')).metrics.running === true)
    await shot('b3-05-compacto-aberto', cw)
    // recolher
    await js(`document.querySelector('[data-testid=compact-tab]').click()`, cw); await sleep(900)
    b = cw.getBounds()
    ok('compact:collapsed-tab-only', b.width === 26 && b.x + b.width === wa.x + wa.width, b)
    await shot('b3-06-compacto-recolhido', cw)
    ok('compact:still-running-collapsed', (await api('/api/state')).metrics.running === true)
    // expandir
    await js(`document.querySelector('[data-testid=compact-tab]').click()`, cw); await sleep(900)
    b = cw.getBounds()
    ok('compact:expanded-again', b.width === 326, b)
    // canal duplo: os dois empilhados
    await api('/api/profile', 'PATCH', { mode: 'dual' })
    await api('/api/profile/region', 'POST', { channel: 'a', bbox: [100, 220, 760, 300] })
    await api('/api/profile/region', 'POST', { channel: 'b', bbox: [100, 340, 760, 420] })
    await sleep(9000)
    const blocks = await js(`[...document.querySelectorAll('.cp-block')].map(x => x.dataset.ch)`, cw)
    ok('compact:dual-stacked', blocks.join() === 'a,b', blocks)
    await shot('b3-07-compacto-canal-duplo', cw)
    // trocar de lado
    await js(`window.egt.compact.swapSide()`, cw); await sleep(800)
    b = cw.getBounds()
    ok('compact:left-side', b.x === wa.x, b)
    await shot('b3-08-compacto-esquerda', cw)
    await js(`document.querySelector('[data-testid=compact-tab]').click()`, cw); await sleep(900)
    b = cw.getBounds(); ok('compact:left-collapsed', b.x === wa.x && b.width === 26, b)
    await shot('b3-09-compacto-esquerda-recolhido', cw)
    await js(`window.egt.compact.swapSide()`, cw); await sleep(500)
    // estado lembrado
    const saved = JSON.parse(fs.readFileSync(path.join(app.getPath('userData'), 'compact-state.json'), 'utf8'))
    ok('compact:state-saved', saved.side === 'right' && saved.collapsed === true, saved)
    // voltar ao normal pelo olho (expande antes para clicar no olho)
    await js(`document.querySelector('[data-testid=compact-tab]').click()`, cw); await sleep(700)
    await js(`document.querySelector('[data-testid=compact-exit]').click(); 1`, cw); await sleep(1500)
    ok('compact:closed', !getCompact())
    ok('compact:main-back', main.isVisible())
    const mb = main.getBounds()
    ok('compact:main-bounds-restored', mb.width === mainBounds.width && mb.height === mainBounds.height && mb.x === mainBounds.x && mb.y === mainBounds.y, { before: mainBounds, after: mb })
    ok('compact:capture-kept', (await api('/api/state')).metrics.running === true)
    // movimento reduzido: entra e recolhe sem animação (tempo 0)
    await api('/api/settings', 'PATCH', { changes: { 'ui.reduce_motion': 'on' } }); await sleep(500)
    await js(`document.querySelector('[data-testid=compact-enter]').click()`); await sleep(2000)
    const cw2 = getCompact()
    const ms = await js(`getComputedStyle(document.querySelector('.cp-root')).getPropertyValue('--cp-ms').trim()`, cw2)
    ok('compact:reduce-motion-0ms', ms === '0ms', ms)
    js(`window.egt.compact.exit(); 1`, cw2).catch(() => {}); await sleep(1500)   // a janela fecha: não espera a resposta
    ok('compact:exit-api', !getCompact() && main.isVisible())
    await api('/api/settings', 'PATCH', { changes: { 'ui.reduce_motion': 'system' } })
    await api('/api/pipeline/toggle', 'POST')
    await api('/api/profile', 'PATCH', { mode: 'single' })
    await sleep(800)
    await shot('b3-10-principal-com-botao-olho')
  } catch (e) {
    console.log('[e2e] ERRO', e && e.stack || e); ok('no-exception', false, String(e && e.message))
  }
  fs.writeFileSync(path.join(OUT, 'beta3-report.json'), JSON.stringify(rep, null, 1))
  console.log(`[e2e] pass=${rep.pass} fail=${rep.fail}`)
  setTimeout(() => app.quit(), 500)
}
