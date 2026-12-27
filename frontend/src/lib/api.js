// Thin client for the FastAPI back office. Business rules live on the server; a refusal comes
// back as HTTP 400 with a sentence that is safe to show (Didi says it on the amber frame).
export class RuleError extends Error {}

// AI answers can take a while; anything else should be quick. A dropped connection must never
// leave her staring at "working on it" forever.
const SLOW = /\/(command|voice|setup\/|translate|listing)|\/sim\//
// her voice: if it is not ready in 12 s, the phone's own voice speaks instead of making her wait
const wait = (path) => (path.endsWith('/tts') ? 12000 : SLOW.test(path) ? 75000 : 30000)
async function req(method, path, body) {
  let r
  try {
    r = await fetch(path, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
      signal: AbortSignal.timeout(wait(path)),
    })
  } catch {
    throw new Error('network')
  }
  if (r.status === 400 || r.status === 404 || r.status === 429) {
    const j = await r.json().catch(() => ({}))
    throw new RuleError(j.detail || 'Not allowed')
  }
  if (!r.ok) throw new Error(`HTTP ${r.status}`)
  const type = r.headers.get('content-type') || ''
  return type.includes('json') ? r.json() : r.blob()
}

const S = (sid) => `/api/sellers/${encodeURIComponent(sid)}`

export const api = {
  sellers: () => req('GET', '/api/sellers'),
  overview: (sid) => req('GET', `${S(sid)}/overview`),
  game: (sid) => req('GET', `${S(sid)}/game`),
  briefing: (sid) => req('GET', `${S(sid)}/briefing`),
  shopLinks: (sid) => req('GET', `${S(sid)}/shop-links`),
  callNow: (sid, kind = 'briefing') => req('POST', `${S(sid)}/call-now?kind=${kind}`),
  createSeller: (body) => req('POST', '/api/sellers', body),
  findSeller: (phone) => req('GET', `/api/sellers/find?phone=${encodeURIComponent(phone)}`),
  setupState: (sid) => req('GET', `${S(sid)}/setup`),
  setupOpening: (sid) => req('GET', `${S(sid)}/setup/opening`),
  setupTurn: (sid, history) => req('POST', `${S(sid)}/setup/turn`, { history, speak: true }),
  // her recording in; what Didi heard, her reply and her voice out: one round trip
  setupTalk: async (sid, wav, history) => {
    const fd = new FormData()
    fd.append('audio', wav, 'speech.wav')
    fd.append('history', JSON.stringify(history))
    let r
    try { r = await fetch(`${S(sid)}/setup/talk`, { method: 'POST', body: fd, signal: AbortSignal.timeout(75000) }) } catch { throw new Error('network') }
    if (r.status === 400 || r.status === 429) throw new RuleError((await r.json().catch(() => ({}))).detail || 'Not allowed')
    if (!r.ok) throw new Error(`HTTP ${r.status}`)
    return r.json()
  },
  setupVoice: async (sid, wav) => {
    const fd = new FormData()
    fd.append('audio', wav, 'speech.wav')
    const r = await fetch(`${S(sid)}/setup/voice`, { method: 'POST', body: fd })
    if (!r.ok) throw new Error(`HTTP ${r.status}`)
    return r.json()
  },
  products: (sid) => req('GET', `${S(sid)}/products`),
  batches: (sid) => req('GET', `${S(sid)}/batches`),
  batch: (sid, code) => req('GET', `${S(sid)}/batches/${encodeURIComponent(code)}`),
  addBatch: (sid, body) => req('POST', `${S(sid)}/batches`, body),
  stockCount: (sid, body) => req('POST', `${S(sid)}/stock-count`, body),
  listing: (sid, body) => req('POST', `${S(sid)}/listing`, body),
  label: (sid, product, batch) =>
    req('GET', `${S(sid)}/label?product=${encodeURIComponent(product)}${batch ? `&batch=${encodeURIComponent(batch)}` : ''}`),
  orders: (sid, status) => req('GET', `${S(sid)}/orders${status ? `?status=${status}` : ''}`),
  orderAction: (sid, oid, action, days) => req('POST', `${S(sid)}/orders/${oid}/action`, { action, days }),
  addOrder: (sid, body) => req('POST', `${S(sid)}/orders`, body),
  customers: (sid) => req('GET', `${S(sid)}/customers`),
  messages: (sid, cid) => req('GET', `${S(sid)}/messages${cid ? `?customer_id=${cid}` : ''}`),
  issues: (sid, status) => req('GET', `${S(sid)}/issues${status ? `?status=${status}` : ''}`),
  decide: (sid, iid, decision, note) => req('POST', `${S(sid)}/issues/${iid}/decide`, { decision, note }),
  calls: (sid) => req('GET', `${S(sid)}/calls`),
  events: (sid) => req('GET', `${S(sid)}/events?limit=30`),
  profile: (sid, field, value) => req('POST', `${S(sid)}/profile`, { field, value }),
  availability: (sid, action, days) => req('POST', `${S(sid)}/availability`, { action, days }),
  price: (sid, body) => req('POST', `${S(sid)}/price`, body),
  addProduct: (sid, body) => req('POST', `${S(sid)}/products`, body),
  setFace: (sid, cid, face) => req('POST', `${S(sid)}/customers/${cid}/face`, { face }),
  schemes: (sid) => req('GET', `${S(sid)}/schemes`),
  schemeAnswer: (sid, field, value) => req('POST', `${S(sid)}/schemes`, { field, value }),
  fssai: (sid) => req('GET', `${S(sid)}/fssai`),
  fssaiStep: (sid, body) => req('POST', `${S(sid)}/fssai`, body),
  command: (sid, text) => req('POST', `${S(sid)}/command`, { text }),
  voice: async (sid, wav) => {
    const fd = new FormData()
    fd.append('audio', wav, 'speech.wav')
    const r = await fetch(`${S(sid)}/voice`, { method: 'POST', body: fd })
    if (!r.ok) throw new Error(`HTTP ${r.status}`)
    return r.json()
  },
  demoReset: () => req('POST', '/api/demo/reset'),
  simMessage: (body) => req('POST', '/sim/customer-message', body),
  translate: (text, language) => req('POST', '/api/translate', { text, language }),
  tts: (text, language) => req('POST', '/api/tts', { text, language }),
}
