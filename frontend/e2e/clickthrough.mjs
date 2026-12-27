// Click through every main button of the seller app, at phone and laptop sizes, on a server you
// can reset (it calls POST /api/demo/reset first). Uses the installed Microsoft Edge.
//   node e2e/clickthrough.mjs http://localhost:8001 [shots-dir]
// Steps marked (AI) make one Sarvam LLM call each.
import { chromium } from 'playwright-core'
import fs from 'node:fs'

const BASE = process.argv[2] || 'http://localhost:8001'
const SHOTS = process.argv[3] || 'e2e-shots'
fs.mkdirSync(SHOTS, { recursive: true })
const results = []
const errors = []

const current = { page: null }
const refusals = []
async function step(name, fn) {
  try { await fn(); results.push(['PASS', name]) } catch (e) {
    results.push(['FAIL', name, String(e.message || e).split('\n')[0]])
    const pg = current.page
    if (pg) await pg.screenshot({ path: `${SHOTS}/FAIL_${name.replace(/[^a-z0-9]+/gi, '_').slice(0, 40)}.png` }).catch(() => {})
  }
}
const expect = (cond, msg) => { if (!cond) throw new Error(msg) }

async function overflow(page) {
  return page.evaluate(() => {
    const w = document.documentElement.clientWidth
    const bad = [...document.querySelectorAll('.main *')].filter((el) => {
      const r = el.getBoundingClientRect()
      if (!r.width) return false
      let p = el.parentElement                     // things inside a sideways scroller are fine
      while (p) { if (['auto', 'scroll'].includes(getComputedStyle(p).overflowX)) return false; p = p.parentElement }
      return r.right > w + 1
    })
    return bad.slice(0, 3).map((el) => el.className || el.tagName)
  })
}
// Didi answers every action in a toast; wait for a new one (old toasts may still be on screen).
let lastToasts = ''
async function toastSeen(page) {
  const h = await page.waitForFunction((old) => {
    const now = document.querySelector('.toasts')?.innerText || ''
    return now && now !== old ? now : false
  }, lastToasts, { timeout: 20000 })
  lastToasts = await h.jsonValue()
}
const tab = (page, name) => page.locator('.nav button', { hasText: name }).click()

const browser = await chromium.launch({ channel: 'msedge', headless: true })
await fetch(BASE + '/api/demo/reset', { method: 'POST' })

// ---------------- phone, 360 px (the smallest common Android width) ----------------
{
  const ctx = await browser.newContext({ viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true })
  await ctx.addInitScript(() => { localStorage.setItem('didi.lang', 'en-IN'); localStorage.setItem('didi.sid', 'lakshmi') })
  const page = await ctx.newPage(); current.page = page
  page.on('response', async (r) => { if (r.status() === 400 && r.request().method() === 'POST') refusals.push(r.url().split('/api/')[1] + ' -> ' + (await r.text().catch(() => ''))) })
  page.on('pageerror', (e) => errors.push('page: ' + e.message))
  page.on('console', (m) => m.type() === 'error' && !/favicon|503|status of 400/.test(m.text()) && errors.push('console: ' + m.text()))
  await page.goto(BASE + '/app/')
  await page.waitForSelector('.qrow')

  for (const t of ['Today', 'Orders', 'Stock', 'Money', 'Journey']) {
    await step(`phone 360: ${t} fits the screen`, async () => {
      await tab(page, t); await page.waitForTimeout(700)
      const bad = await overflow(page)
      await page.screenshot({ path: `${SHOTS}/p360_${t}.png`, fullPage: true })
      expect(bad.length === 0, 'wider than the screen: ' + bad.join(', '))
    })
  }
  await tab(page, 'Today')

  await step('quest: Packed moves the order on', async () => {
    const before = await page.locator('.qrow:not(.done)').count()
    await page.locator('.qrow:not(.done) button', { hasText: 'Packed' }).first().click()
    await toastSeen(page)
    await page.waitForFunction((n) => document.querySelectorAll('.qrow:not(.done)').length !== n, before, { timeout: 10000 }).catch(() => {})
    expect(await page.locator('.qrow.done').count() > 0, 'no quest marked done')
  })
  await step('Didi briefing: read more / less', async () => {
    await page.getByRole('button', { name: 'Read more' }).click()
    await page.getByRole('button', { name: 'Show less' }).click()
  })
  await step('tile: To pack opens Orders', async () => {
    await page.locator('.tile', { hasText: 'To pack' }).click()
    await page.waitForSelector('.lane-tabs')
  })
  await step('orders: swipe tabs + Delivered button', async () => {
    await page.locator('.lane-tabs button', { hasText: 'Packed' }).click()
    await page.waitForTimeout(600)
    const btn = page.locator('.lane-packed .bcard button', { hasText: 'Delivered' }).first()
    await btn.click()
    await toastSeen(page)
  })
  await step('orders: write an order by hand', async () => {
    await page.getByRole('button', { name: 'Write an order' }).click()
    await page.locator('.sheet input').first().fill('Test Customer')
    await page.locator('.sheet button[type=submit]').click()
    await toastSeen(page)
    const closed = await page.locator('.sheet').waitFor({ state: 'detached', timeout: 8000 }).then(() => true).catch(() => false)
    expect(closed, 'order refused: ' + refusals.filter((x) => x.includes('/orders')).join(' ; '))
  })
  await step('stock: record a batch', async () => {
    await tab(page, 'Stock')
    await page.getByRole('button', { name: 'Record a new batch' }).click()
    await page.locator('.sheet input[type=number]').first().fill('3')
    await page.locator('.sheet button[type=submit]').click()
    await toastSeen(page)
  })
  await step('money: mark a payment received', async () => {
    await tab(page, 'Money')
    const b = page.getByRole('button', { name: 'Money received' }).first()
    await b.click()
    await toastSeen(page)
  })
  await step('journey: level path shows 5 stops', async () => {
    await tab(page, 'Journey')
    expect(await page.locator('.path .stop').count() === 5, 'path stops missing')
    expect(await page.locator('.stop.here').count() === 1, 'current stop missing')
  })
  await step('settings: pause 1 day, then open again', async () => {
    await page.locator('.menu button', { hasText: 'Settings' }).click()
    await page.getByRole('button', { name: 'Stop for 1 days' }).click()
    await page.getByRole('button', { name: 'Open orders again' }).waitFor({ timeout: 10000 })
    await page.getByRole('button', { name: 'Open orders again' }).click()
    await page.getByRole('button', { name: 'Stop for 1 days' }).waitFor({ timeout: 10000 })
    await page.screenshot({ path: `${SHOTS}/p360_settings.png`, fullPage: true })
  })
  await step('settings: morning call time saves; a bad UPI id is refused', async () => {
    await page.locator('#set-call_time').fill('07:30')
    await page.locator('form:has(#set-call_time) button').click()
    await toastSeen(page)
    await page.locator('#set-upi_id').fill('no-at-sign')
    await page.locator('form:has(#set-upi_id) button').click()
    await page.waitForSelector('.toasts .dialog:has-text("name@bank")', { timeout: 10000 })
  })
  await step('products: change a price', async () => {
    await page.goto(BASE + '/app/#/aur/products'); await page.waitForSelector('.pricechip')
    await page.locator('.pricechip').first().click()
    await page.locator('#pr').fill('999')
    await page.locator('.sheet button[type=submit]').click()
    await toastSeen(page)
    await page.waitForSelector('.pricechip:has-text("999")', { timeout: 10000 })
  })
  await step('products: perishable product is refused', async () => {
    await page.getByRole('button', { name: 'Add a product' }).click()
    await page.locator('#ap').fill('Fresh Kheer'); await page.locator('#pp').fill('80'); await page.locator('#sl').fill('2')
    await page.locator('.sheet button[type=submit]').click()
    await page.waitForSelector('.toasts .dialog:has-text("perishable")', { timeout: 10000 })
    await page.locator('.sheet .x').click()
  })
  await step('customers: pick a face', async () => {
    await page.goto(BASE + '/app/#/aur/grahak'); await page.waitForSelector('.cards .box, .cards button, .cards > *')
    await page.locator('.cards > *').first().click()
    await page.locator('.facepick button').nth(2).click()
    await page.waitForSelector('.facepick button[aria-pressed=true]', { timeout: 10000 })
    await page.screenshot({ path: `${SHOTS}/p360_face.png` })
  })
  await step('(AI) mic sheet: typed command answers', async () => {
    await page.goto(BASE + '/app/'); await page.waitForSelector('.qrow')
    await page.locator('.fab').click()
    await page.locator('.sheet input').fill('How much did I earn this week?')
    await page.locator('.sheet button[type=submit]').click()
    await page.waitForSelector('.sheet .dialog', { timeout: 90000 })
    await page.screenshot({ path: `${SHOTS}/p360_voice.png` })
    await page.locator('.sheet .x').click()
  })
  await step('(AI) health complaint: urgent card and both decisions', async () => {
    await fetch(BASE + '/sim/customer-message', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ seller_id: 'lakshmi', phone: '+919800000001', name: 'Meena', text: 'My son is vomiting after eating the pickle from my last order' }) })
    await page.reload(); await page.waitForSelector('.qrow')
    await page.waitForSelector('text=Return their money', { timeout: 20000 })
    await page.screenshot({ path: `${SHOTS}/p360_health.png`, fullPage: true })
    const batch = page.getByRole('button', { name: 'Throw the batch away' }).first()
    if (await batch.isVisible()) { await batch.click(); await toastSeen(page) }
    else results.push(['NOTE', 'health: no batch linked to this order, so no batch decision shown'])
    await page.getByRole('button', { name: 'Return their money' }).first().click()
    await toastSeen(page)
  })
  await ctx.close()
}

// ---------------- laptop, 1440 px ----------------
{
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  await ctx.addInitScript(() => { localStorage.setItem('didi.lang', 'en-IN'); localStorage.setItem('didi.sid', 'lakshmi') })
  const page = await ctx.newPage(); current.page = page
  page.on('response', async (r) => { if (r.status() === 400 && r.request().method() === 'POST') refusals.push(r.url().split('/api/')[1] + ' -> ' + (await r.text().catch(() => ''))) })
  page.on('pageerror', (e) => errors.push('page: ' + e.message))
  await page.goto(BASE + '/app/'); await page.waitForSelector('.qrow')
  await step('laptop: dashboard with stock panel', async () => {
    expect(await page.locator('.stockmini').isVisible(), 'stock panel hidden')
    await page.screenshot({ path: `${SHOTS}/l1440_today.png` })
  })
  await step('laptop: orders board shows 3 columns', async () => {
    await tab(page, 'Orders'); await page.waitForSelector('.lane')
    const xs = await page.locator('.lane').evaluateAll((ls) => ls.map((l) => Math.round(l.getBoundingClientRect().x)))
    expect(new Set(xs).size === 3, 'columns not side by side: ' + xs)
    await page.screenshot({ path: `${SHOTS}/l1440_orders.png` })
  })
  await step('laptop: Hindi', async () => {
    await page.evaluate(() => localStorage.setItem('didi.lang', 'hi-IN')); await page.goto(BASE + '/app/#/'); await page.reload(); await page.waitForSelector('.qrow')
    await page.waitForTimeout(1500)
    await page.screenshot({ path: `${SHOTS}/l1440_hindi.png` })
  })
  await step('demo page: reset button and phone frame', async () => {
    await page.goto(BASE + '/app/#/demo'); await page.waitForSelector('.phone .qrow', { timeout: 15000 })
    expect(await page.getByRole('button', { name: /Reset demo|डेमो रीसेट/ }).isVisible(), 'reset button missing')
    await page.screenshot({ path: `${SHOTS}/l1440_demo.png` })
  })
  await step('pwa: manifest and service worker', async () => {
    const r = await page.request.get(BASE + '/app/manifest.webmanifest'); expect(r.ok(), 'manifest missing')
    await page.goto(BASE + '/app/'); await page.waitForTimeout(1500)
    const sw = await page.evaluate(async () => !!(await navigator.serviceWorker.getRegistration('/app/')))
    expect(sw, 'service worker not registered')
  })
  await ctx.close()
}
// ---------------- a new seller: landing -> sign up -> setup talk -> her app ----------------
{
  const ctx = await browser.newContext({ viewport: { width: 400, height: 860 }, deviceScaleFactor: 2 })
  await ctx.addInitScript(() => { if (!localStorage.getItem('didi.lang')) localStorage.setItem('didi.lang', 'en-IN') })
  const page = await ctx.newPage(); current.page = page
  page.on('response', async (r) => { if (r.status() === 400 && r.request().method() === 'POST') refusals.push(r.url().split('/api/')[1] + ' -> ' + (await r.text().catch(() => ''))) })
  page.on('pageerror', (e) => errors.push('page: ' + e.message))
  const phone = '9' + String(Date.now()).slice(-9)
  await step('landing: shown to a device with no shop', async () => {
    await page.goto(BASE + '/app/'); await page.waitForSelector('.lp-title')
    expect(await overflow(page).then((b) => b.length === 0), 'landing wider than the screen')
    await page.screenshot({ path: `${SHOTS}/new_landing.png`, fullPage: true })
  })
  await step('onboarding: about you', async () => {
    await page.getByRole('link', { name: /Start my shop/ }).first().click()
    await page.locator('#ob-name').fill('Sita Test'); await page.locator('#ob-phone').fill(phone); await page.locator('#ob-village').fill('Melur')
    await page.locator('form button[type=submit]').click()
    await page.getByRole('button', { name: 'Talk here instead' }).waitFor()
  })
  await step('onboarding: "call me" says calls are off on this server', async () => {
    await page.getByRole('button', { name: 'Didi, call me' }).click()
    await page.waitForSelector('text=not switched on', { timeout: 15000 })
  })
  await step('(AI) onboarding: talk fills the live checklist', async () => {
    await page.getByRole('button', { name: 'Talk here instead' }).click()
    await page.waitForSelector('.ob-talk .bub.in', { timeout: 30000 })
    const say = async (text) => {
      const n = await page.locator('.ob-talk .bub.in').count()
      await page.locator('.ob-input input').fill(text); await page.locator('.ob-input button[type=submit]').click()
      await page.waitForFunction((k) => document.querySelectorAll('.ob-talk .bub.in').length > k, n, { timeout: 90000 })
    }
    await say('I make lemon pickle. 250 gram pack for 90 rupees, lowest 80 rupees. It stays good for 180 days. Ingredients lemon, salt, mustard oil. No allergy items.')
    await say('My UPI id is sitatest@upi')
    await say('Customers pick up from my home only.')
    await say('Call me at 7 in the morning.')
    await say('I do not have an FSSAI number yet.')
    await page.screenshot({ path: `${SHOTS}/new_onboarding.png`, fullPage: true })
    const done = await page.locator('.ob-steps li.done').count()
    expect(done >= 6, `only ${done} of 7 checklist items saved`)
  })
  await step('onboarding: finish opens her own app', async () => {
    const finish = page.getByRole('button', { name: /Everything is saved/ })
    if (await finish.isVisible().catch(() => false)) await finish.click()
    await page.getByRole('link', { name: 'Open my shop' }).click({ timeout: 20000 })
    await page.waitForSelector('.world', { timeout: 15000 })
    expect((await page.locator('.world-name').innerText()).includes('Sita'), 'not her shop')
    await page.screenshot({ path: `${SHOTS}/new_dashboard.png`, fullPage: true })
  })
  await ctx.close()
}
await browser.close()
await fetch(BASE + '/api/demo/reset', { method: 'POST' })

for (const r of results) console.log(r.join('  '))
if (errors.length) { console.log('\nBrowser errors:'); for (const e of [...new Set(errors)]) console.log('  ' + e) }
const failed = results.filter((r) => r[0] === 'FAIL').length
console.log(`\n${results.length - failed}/${results.length} passed`)
process.exit(failed || errors.length ? 1 : 0)
