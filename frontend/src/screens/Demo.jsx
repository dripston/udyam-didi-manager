// Desktop demo for the panel: chat as a customer on the left (the WhatsApp simulator), and the
// seller's app updates live on the right.
import { useEffect, useRef, useState } from 'react'
import { useI18n } from '../i18n'
import { usePrefs } from '../lib/prefs'
import { api } from '../lib/api'
import { Face, Btn } from '../components/ui'
import { time } from '../lib/format'
import SellerApp from '../SellerApp'

const PERSONAS = [
  { name: 'Priya', phone: '+919800000105' },
  { name: 'Mohan', phone: '+919800000106' },
  { name: 'Kamla Devi', phone: '+919800000107' },
  { name: 'Arjun', phone: '+919800000104' },
]
// What a customer would type; translated into the app's language so the demo shows Didi replying in it.
const QUICK = ['demo.q1', 'demo.q2', 'demo.q3', 'demo.q4', 'demo.q5', 'demo.q6']

export default function Demo() {
  const { t } = useI18n()
  const { sid, sellers } = usePrefs()
  const [who, setWho] = useState(PERSONAS[0])
  const [msgs, setMsgs] = useState([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const box = useRef(null)
  const seller = sellers?.find((s) => s.id === sid)
  const [tg, setTg] = useState(null)
  useEffect(() => { if (sid) api.shopLinks(sid).then((l) => setTg(l.telegram)).catch(() => {}) }, [sid])

  // The customer's side of the conversation, including notices the seller's actions send.
  useEffect(() => {
    if (!sid) return
    let live = true
    const load = async () => {
      const cs = await api.customers(sid).catch(() => [])
      const c = cs.find((x) => x.phone === who.phone)
      const m = c ? await api.messages(sid, c.id).catch(() => []) : []
      if (live) setMsgs(m)
    }
    load()
    const h = setInterval(load, 3000)
    return () => { live = false; clearInterval(h) }
  }, [sid, who])
  useEffect(() => { box.current?.scrollTo(0, box.current.scrollHeight) }, [msgs, busy])

  const reset = async () => {
    if (!window.confirm(t('demo.reset_confirm'))) return
    setBusy(true)
    try { await api.demoReset(); setMsgs([]); window.location.reload() } catch { setBusy(false) }
  }

  const send = async (body) => {
    const msg = (body ?? text).trim()
    if (!msg || busy) return
    setText('')
    setBusy(true)
    setMsgs((m) => [...m, { id: 'tmp' + Date.now(), direction: 'in', text: msg, created_at: '' }])
    try {
      await api.simMessage({ seller_id: sid, phone: who.phone, text: msg, name: who.name })
    } catch { /* the poll shows what happened */ }
    const cs = await api.customers(sid).catch(() => [])
    const c = cs.find((x) => x.phone === who.phone)
    if (c) setMsgs(await api.messages(sid, c.id).catch(() => msgs))
    setBusy(false)
  }

  return (
    <div className="demo">
      <div style={{ minHeight: 0, display: 'flex', flexDirection: 'column' }}>
        <div className="row"><h1 className="grow">{t('demo.title')}</h1>
          <a className="pbtn sm" href="#/">◀ {t('demo.back')}</a>
          {sid === 'lakshmi' && <Btn sm kind="sec" onClick={reset} disabled={busy}>{t('demo.reset')}</Btn>}</div>
        <div className="muted tiny">{t('demo.sub')}</div>
        {tg && <div className="tiny" style={{ marginTop: 4 }}>📱 {t('demo.tg')} <a href={tg} target="_blank" rel="noreferrer">{tg.replace('https://', '')}</a></div>}
        <div className="row tiny" style={{ marginTop: 6 }}><b>{t('demo.as')}:</b>
          <div className="personas">
            {PERSONAS.map((p) => <button key={p.phone} className={who.phone === p.phone ? 'on' : ''} onClick={() => setWho(p)}><Face phone={p.phone} /><br />{p.name}</button>)}
          </div>
        </div>
        <div className="wa">
          <div className="head"><Face name="lakshmi" /><div><b>{seller ? seller.name : 'Udyam Didi'}</b><div className="tiny" style={{ opacity: 0.8 }}>WhatsApp · Didi</div></div></div>
          <div className="msgs" ref={box}>
            {/* customer's phone: their messages on the right, the shop's on the left */}
            {msgs.map((m) => (
              <div key={m.id} className={`bub ${m.direction === 'in' ? 'out' : 'in'} ${m.kind === 'recall' ? 'recall' : ''}`}>
                {m.text}{m.created_at && <span className="t">{time(m.created_at)}</span>}
              </div>
            ))}
            {busy && <div className="typing">{t('demo.typing')}</div>}
          </div>
          <div className="quick"><b className="tiny">{t('demo.quick')}:</b>{QUICK.map((q) => <button key={q} onClick={() => send(t(q))} disabled={busy}>{t(q)}</button>)}</div>
          <form className="compose" onSubmit={(e) => { e.preventDefault(); send() }}>
            <input value={text} onChange={(e) => setText(e.target.value)} placeholder={t('demo.type')} />
            <Btn sm type="submit" disabled={busy}>{t('demo.send')}</Btn>
          </form>
        </div>
      </div>
      <div className="phone"><SellerApp framed pollMs={2500} /></div>
    </div>
  )
}
