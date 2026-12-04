'use strict'
// E2E 4.1 beta 5: modo correção — lápis no bloco do texto capturado, edição que a captura nunca troca, "Traduzir"
// (botão e Ctrl+Enter) pelo mesmo caminho da tradução automática (+ histórico), canal duplo A/B, saídas (lápis, Esc,
// botão, Iniciar, troca de canal/região, modo compacto) e atalhos suspensos enquanto digita.
// Uso: EGT_SHOTS=<pasta> bash scripts/e2e/run.sh beta5.cjs
const fs = require('node:fs')
const path = require('node:path')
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
  const st = (expr) => js(`(() => { const s = window.__egt.getState(); return ${expr} })()`)
  const corrOn = async () => (await api('/api/state')).correction
  const waitFor = async (fn, ms = 6000) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { if (await fn()) return true; await sleep(150) } return false }
  // escreve no campo como o usuário (React percebe pelo evento input)
  const type = (ch, text) => js(`(() => { const el = document.querySelector('textarea[data-correction=${ch}]'); el.focus();
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(el, ${JSON.stringify(text)}); el.dispatchEvent(new Event('input', { bubbles: true })); return el.value })()`)
  const key = async (keyCode, modifiers = []) => { main.webContents.sendInputEvent({ type: 'keyDown', keyCode, modifiers }); main.webContents.sendInputEvent({ type: 'keyUp', keyCode, modifiers }); await sleep(250) }
  const suspendLog = () => (global.__egtHotkeySuspend || []).slice()
  try {
    main.setSize(1280, 800); main.center(); main.show(); main.focus()
    await api('/api/settings', 'PATCH', { changes: { 'ui.language': 'pt-BR' } })
    await sleep(1500)
    await js(`document.querySelector('.intro')?.click()`)
    await sleep(1600)

    // ---------------------------------------------------------------- canal único
    await api('/api/profile', 'PATCH', { mode: 'single', target: 'pt' })
    await api('/api/profile/region', 'POST', { channel: 'uni', bbox: [100, 220, 760, 300] })
    await sleep(600)
    await api('/api/pipeline/toggle', 'POST')
    ok('auto:translates', await waitFor(() => st(`s.channels.uni.translated !== ''`), 15000))
    const pencils = await js(`[...document.querySelectorAll('[data-corr-toggle]')].map(b => ({ ch: b.dataset.corrToggle, aria: b.getAttribute('aria-label'), orig: !!b.closest('.pane.original') }))`)
    ok('pencil:only-on-original', pencils.length === 1 && pencils[0].ch === 'uni' && pencils[0].orig && /correção/i.test(pencils[0].aria), pencils)
    const before = await st(`({ o: s.channels.uni.original, t: s.channels.uni.translated, orev: s.channels.uni.orev })`)
    await js(`document.querySelector('[data-corr-toggle=uni]').click()`)
    await sleep(700)
    const ui1 = await js(`({ pane: !!document.querySelector('.pane.original.correcting'), badge: document.querySelector('.corr-badge')?.textContent.trim(), val: document.querySelector('textarea[data-correction=uni]')?.value,
      border: getComputedStyle(document.querySelector('textarea[data-correction=uni]')).borderTopColor, btns: [...document.querySelectorAll('.corr-actions button')].map(b => b.textContent.trim()), focused: document.activeElement?.dataset.correction })`)
    ok('enter:editable-with-badge', ui1.pane && ui1.badge === 'Modo correção' && ui1.focused === 'uni', ui1)
    ok('enter:seeded-with-captured-text', ui1.val === before.o, { val: ui1.val, o: before.o })
    ok('enter:distinct-border', /255, 204, 77/.test(ui1.border), ui1.border)
    ok('enter:buttons', ui1.btns.includes('Traduzir') && ui1.btns.includes('Voltar ao automático'), ui1.btns)
    ok('enter:backend-on-still-running', (await corrOn()) === true && (await api('/api/state')).running === true)
    ok('hotkeys:suspended-on-focus', suspendLog().slice(-1)[0] === true, suspendLog())
    const edited = 'Careful! The bridge will not hold much longer.'
    await type('uni', 'Careful! The bridqe wil not hoId much longer.')       // digitação "com erro" e corrigida em seguida
    await type('uni', edited)
    const histBefore = (await api('/api/history?limit=5')).count
    await sleep(9000)            // a demonstração troca o texto da tela a cada 7 s: nada pode mudar
    const kept = await st(`({ v: s.corrTexts.uni, o: s.channels.uni.original, t: s.channels.uni.translated, orev: s.channels.uni.orev })`)
    ok('hold:edit-not-overwritten', kept.v === edited && (await js(`document.querySelector('textarea[data-correction=uni]').value`)) === edited, kept)
    ok('hold:no-auto-ocr-or-translation', kept.t === before.t && kept.orev === before.orev, { kept, before })
    ok('hold:no-auto-history', (await api('/api/history?limit=5')).count === histBefore)
    // atalhos do app não disparam enquanto digita (F5 = iniciar/parar)
    await js(`document.querySelector('textarea[data-correction=uni]').focus()`)
    await key('F5'); await key('F6'); await sleep(600)
    ok('hotkeys:F5-F6-ignored-while-typing', (await api('/api/state')).running === true && (await st(`s.channels.uni.translated`)) === before.t)
    await shot('b5-01-correcao-unico-antes')
    // Ctrl+Enter traduz
    await key('Enter', ['control'])
    ok('translate:ctrl-enter', await waitFor(() => st(`s.channels.uni.translated === 'Cuidado! A ponte não vai aguentar por muito mais tempo.'`)), await st(`s.channels.uni.translated`))
    ok('translate:shows-edited-original', (await st(`s.channels.uni.original`)) === edited)
    const h1 = await api('/api/history?limit=5')
    ok('translate:history', h1.count === histBefore + 1 && h1.items[0].original === edited, { count: h1.count, first: h1.items[0] && h1.items[0].original })
    ok('translate:still-in-correction', (await corrOn()) === true && (await js(`!!document.querySelector('textarea[data-correction=uni]')`)))
    await sleep(800)
    await shot('b5-02-correcao-unico-depois')
    // botão Traduzir (texto novo)
    await type('uni', 'You have found the legendary sword of dawn.')
    await js(`[...document.querySelectorAll('.corr-actions button')].find(b => b.textContent.includes('Traduzir')).click()`)
    ok('translate:button', await waitFor(() => st(`s.channels.uni.translated === 'Você encontrou a lendária espada da aurora.'`)))
    // F6 global (fora do campo) no modo correção traduz o texto corrigido em vez de reler a tela
    const r6 = await api('/api/pipeline/translate-now', 'POST')
    ok('f6:blocked-in-backend', r6 && r6.ok === false && r6.error === 'correction', r6)
    // Esc sai
    await js(`document.querySelector('textarea[data-correction=uni]').focus()`)
    await key('Escape'); await sleep(500)
    ok('exit:esc', (await corrOn()) === false && !(await js(`!!document.querySelector('.pane.correcting')`)) && !(await st('s.correction')))
    ok('hotkeys:restored-on-exit', suspendLog().slice(-1)[0] === false, suspendLog())
    const orev0 = await st('s.channels.uni.orev')
    ok('exit:auto-resumes', await waitFor(() => st(`s.channels.uni.orev > ${orev0}`), 12000))
    // botão "Voltar ao automático"
    await js(`document.querySelector('[data-corr-toggle=uni]').click()`); await sleep(500)
    await js(`[...document.querySelectorAll('.corr-actions button')].find(b => b.textContent.includes('automático')).click()`); await sleep(500)
    ok('exit:button', (await corrOn()) === false && !(await st('s.correction')))
    // lápis de novo
    await js(`document.querySelector('[data-corr-toggle=uni]').click()`); await sleep(500)
    ok('pencil:toggles-on', (await corrOn()) === true)
    await js(`document.querySelector('[data-corr-toggle=uni]').click()`); await sleep(500)
    ok('exit:pencil', (await corrOn()) === false && !(await st('s.correction')))
    // Parar mantém o modo correção (dá para corrigir com tudo parado); Iniciar volta ao automático
    await js(`document.querySelector('[data-corr-toggle=uni]').click()`); await sleep(500)
    await api('/api/pipeline/toggle', 'POST'); await sleep(800)
    ok('stop:keeps-correction', (await corrOn()) === true && (await st('s.correction')) && (await api('/api/state')).running === false)
    await type('uni', 'The king awaits you in the throne room.')
    await js(`[...document.querySelectorAll('.corr-actions button')].find(b => b.textContent.includes('Traduzir')).click()`)
    ok('stop:translate-still-works', await waitFor(() => st(`s.channels.uni.translated === 'O rei espera por você na sala do trono.'`)))
    await api('/api/pipeline/toggle', 'POST'); await sleep(800)
    ok('start:exits-correction', (await corrOn()) === false && !(await st('s.correction')) && (await api('/api/state')).running === true)
    ok('start:toast', await js(`[...document.querySelectorAll('.toast')].some(t => /automático/.test(t.textContent))`))

    // ---------------------------------------------------------------- canal duplo
    await api('/api/profile', 'PATCH', { mode: 'dual' })
    await api('/api/profile/region', 'POST', { channel: 'a', bbox: [100, 220, 760, 300] })
    await api('/api/profile/region', 'POST', { channel: 'b', bbox: [100, 340, 760, 420] })
    await waitFor(() => st(`s.channels.a.translated !== '' && s.channels.b.translated !== ''`), 15000)
    await sleep(1200)
    const p2 = await js(`[...document.querySelectorAll('[data-corr-toggle]')].map(b => b.dataset.corrToggle).join()`)
    ok('dual:pencil-per-block', p2 === 'a,b', p2)
    await js(`document.querySelector('[data-corr-toggle=b]').click()`); await sleep(700)
    const d1 = await js(`({ n: document.querySelectorAll('.pane.original.correcting').length, areas: [...document.querySelectorAll('textarea[data-correction]')].map(t => t.dataset.correction).join() })`)
    ok('dual:both-channels-editable', d1.n === 2 && d1.areas === 'a,b', d1)
    const dBefore = await st(`({ a: s.channels.a.translated, b: s.channels.b.translated })`)
    // textos diferentes do que já está traduzido na tela (senão o teste passaria por coincidência)
    const pickA = [['The king awaits you in the throne room.', 'O rei espera por você na sala do trono.'], ['Take this key. It opens the old cellar door.', 'Pegue esta chave. Ela abre a porta da velha adega.']].find((x) => x[1] !== dBefore.a)
    const pickB = [['Mira: I will bring the healing potions.', 'Mira: Eu levo as poções de cura.'], ['Dax: Meet at the north gate in ten minutes.', 'Dax: Encontro no portão norte em dez minutos.']].find((x) => x[1] !== dBefore.b)
    const [tA, trA] = pickA, [tB, trB] = pickB
    await type('a', tA); await type('b', tB)
    await sleep(8000)
    ok('dual:edits-not-overwritten', (await st(`s.corrTexts.a === ${JSON.stringify(tA)} && s.corrTexts.b === ${JSON.stringify(tB)}`)) && JSON.stringify(await st(`({ a: s.channels.a.translated, b: s.channels.b.translated })`)) === JSON.stringify(dBefore))
    await shot('b5-03-correcao-duplo-antes')
    const hb = (await api('/api/history?limit=5')).count
    await js(`document.querySelector('.channel:first-child .corr-actions button').click()`)      // o Traduzir do canal A traduz os dois
    ok('dual:translate-both-keeps-AB', await waitFor(() => st(`s.channels.a.translated === ${JSON.stringify(trA)} && s.channels.b.translated === ${JSON.stringify(trB)} && s.channels.a.original === ${JSON.stringify(tA)} && s.channels.b.original === ${JSON.stringify(tB)}`)), await st(`({ a: [s.channels.a.original, s.channels.a.translated], b: [s.channels.b.original, s.channels.b.translated] })`))
    await waitFor(async () => (await api('/api/history?limit=5')).count >= hb + 2, 4000)
    const hd = await api('/api/history?limit=5')
    const last2 = hd.items.slice(0, 2).map((x) => [x.channel, x.original]).sort()
    ok('dual:history-both', hd.count === hb + 2 && JSON.stringify(last2) === JSON.stringify([['a', tA], ['b', tB]]), { count: hd.count, hb, last2 })
    await sleep(800)
    await shot('b5-04-correcao-duplo-depois')
    // trocar a região sai do modo correção
    await api('/api/profile/region', 'POST', { channel: 'b', bbox: [100, 350, 760, 430] }); await sleep(700)
    ok('dual:region-change-exits', (await corrOn()) === false && !(await st('s.correction')))
    // trocar de canal (duplo -> único) sai do modo correção
    await js(`document.querySelector('[data-corr-toggle=a]').click()`); await sleep(500)
    await api('/api/profile', 'PATCH', { mode: 'single' }); await sleep(800)
    ok('mode-change-exits', (await corrOn()) === false && !(await st('s.correction')))

    // ---------------------------------------------------------------- modo compacto
    await js(`document.querySelector('[data-corr-toggle=uni]').click()`); await sleep(500)
    ok('compact:pre', (await corrOn()) === true)
    await js(`document.querySelector('[data-testid=compact-enter]').click()`)
    await sleep(2500)
    const cw = getCompact()
    ok('compact:opens-and-exits-correction', !!cw && !cw.isDestroyed() && (await corrOn()) === false, { cw: !!cw })
    ok('compact:hotkeys-not-suspended', suspendLog().slice(-1)[0] === false)
    await sleep(8000)
    ok('compact:auto-text', cw && (await js(`document.querySelector('.cp-root')?.textContent.length > 20`, cw)))
    if (cw) { js(`window.egt.compact.exit(); 1`, cw).catch(() => {}); await sleep(1500) }
    ok('compact:back-main-auto', main.isVisible() && !getCompact() && !(await st('s.correction')))
    await api('/api/pipeline/toggle', 'POST')
  } catch (e) {
    console.log('[e2e] ERRO', e && e.stack || e); ok('no-exception', false, String(e && e.message))
  }
  fs.writeFileSync(path.join(OUT, 'beta5-report.json'), JSON.stringify(rep, null, 1))
  console.log(`[e2e] pass=${rep.pass} fail=${rep.fail}`)
  setTimeout(() => app.quit(), 500)
}
