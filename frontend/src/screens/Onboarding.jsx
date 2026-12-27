// Setting up her shop: a few words about her, then a 5-minute talk with Didi (a phone call, or
// right here in the browser). The checklist beside the talk fills in live as Didi saves each answer.
import { useEffect, useRef, useState } from 'react'
import { useI18n, LANGS } from '../i18n'
import { usePrefs } from '../lib/prefs'
import { api } from '../lib/api'
import { startRecording } from '../lib/recorder'
import { speak, stopVoice } from '../lib/voice'
import { Sprite, Btn, Face, Num } from '../components/ui'
import { rupees } from '../lib/format'

const LANG_NAME = { 'en-IN': 'English', 'hi-IN': 'Hindi', 'bn-IN': 'Bengali', 'gu-IN': 'Gujarati', 'kn-IN': 'Kannada',
  'ml-IN': 'Malayalam', 'mr-IN': 'Marathi', 'od-IN': 'Odia', 'pa-IN': 'Punjabi', 'ta-IN': 'Tamil', 'te-IN': 'Telugu' }
const STEP_ICON = { name: 'star', village: 'sun', products: 'jar', upi_id: 'coin', delivery_note: 'parcel', call_time: 'speaker', fssai_number: 'shield' }

function AboutYou({ onDone }) {
  const { t } = useI18n()
  const { lang, setLang, setSid } = usePrefs()
  const [f, setF] = useState({ name: '', phone: '', village: '' })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  const submit = async (e) => {
    e.preventDefault()
    setBusy(true); setErr('')
    try {
      const r = await api.createSeller({ ...f, language: LANG_NAME[lang] || 'Hindi' })
      setSid(r.seller.id)
      onDone(r.seller)
    } catch (x) { setErr(x.message === 'network' ? t('err.network') : x.message) }
    setBusy(false)
  }
  return (
    <form className="ob-card stack" onSubmit={submit}>
      <Dialog2 text={t('ob.hello')} />
      <label className="f">{t('set.language')}</label>
      <div className="chips" style={{ flexWrap: 'wrap' }}>
        {LANGS.map((l) => <button type="button" key={l.code} className={lang === l.code ? 'on' : ''} onClick={() => setLang(l.code)}>{l.name}</button>)}
      </div>
      <label className="f" htmlFor="ob-name">{t('ob.name')}</label>
      <input id="ob-name" required autoComplete="name" value={f.name} onChange={set('name')} />
      <label className="f" htmlFor="ob-phone">{t('ob.phone')}</label>
      <input id="ob-phone" type="tel" inputMode="numeric" autoComplete="tel" required value={f.phone} onChange={set('phone')} placeholder="98765 43210" />
      <div className="tiny muted">{t('ob.phone_help')}</div>
      <label className="f" htmlFor="ob-village">{t('ob.village')}</label>
      <input id="ob-village" required value={f.village} onChange={set('village')} />
      {err && <div className="chip c-mirchi-out" role="alert" style={{ whiteSpace: 'normal' }}>{err}</div>}
      <Btn wide type="submit" disabled={busy}>{busy ? t('loading') : t('ob.next') + ' ▶'}</Btn>
    </form>
  )
}

function Dialog2({ text }) {
  return (
    <div className="dialog"><div className="portrait"><Sprite name="didi" w={48} /></div><div><div className="who">DIDI</div><div className="txt">{text}</div></div></div>
  )
}

// The live dashboard: what Didi has saved so far.
function Checklist({ state }) {
  const { t } = useI18n()
  if (!state) return null
  const show = (s) => {
    if (s.key === 'products') return s.value.map((p) => `${p.name} ${p.label} ${rupees(p.price)}`).join(' · ')
    return s.value
  }
  return (
    <aside className="ob-live" aria-live="polite">
      <div className="board-head"><span className="board-title grow">{t('ob.live')}</span><Num className="board-n">{Math.round(state.progress * 100)}%</Num></div>
      <div className="xpbar quest-bar"><span style={{ width: Math.round(state.progress * 100) + '%' }} /></div>
      <ul className="ob-steps">
        {state.steps.map((s) => (
          <li key={s.key} className={s.done ? 'done' : ''}>
            <Sprite name={STEP_ICON[s.key]} w={32} />
            <div className="grow">
              <b>{t('ob.s_' + s.key)}{s.optional ? ` (${t('ob.optional')})` : ''}</b>
              {s.done && <div className="tiny">{show(s)}</div>}
            </div>
            <span className={'ob-tick' + (s.done ? ' on' : '')} aria-label={s.done ? '✓' : ''}>{s.done ? '✓' : ''}</span>
          </li>
        ))}
      </ul>
    </aside>
  )
}

function Talk({ seller, setState, onReady, autoCall }) {
  const { t, lang } = useI18n()
  const [mode, setMode] = useState(null)              // null | 'call' | 'here'
  const [callNote, setCallNote] = useState('')
  const [history, setHistory] = useState([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [rec, setRec] = useState(false)
  const recorder = useRef(null)
  const box = useRef(null)
  useEffect(() => () => { recorder.current?.cancel(); stopVoice() }, [])
  useEffect(() => { box.current?.scrollTo(0, box.current.scrollHeight) }, [history])
  // the live checklist: poll while a phone call may be filling it
  useEffect(() => {
    if (mode !== 'call') return
    const h = setInterval(() => api.setupState(seller.id).then(setState).catch(() => {}), 2500)
    return () => clearInterval(h)
  }, [mode, seller.id, setState])

  const didi = (say, audio) => { setHistory((h) => [...h, { role: 'didi', text: say }]); speak(say, lang, { audio }) }
  const startHere = async () => {
    setMode('here'); setBusy(true)
    try { didi((await api.setupOpening(seller.id)).say) } catch { didi(t('ob.opening_fallback')) }
    setBusy(false)
  }
  const call = async () => {
    setMode('call'); setCallNote(t('ob.calling'))
    try {
      const r = await api.callNow(seller.id, 'setup')
      if (r.status === 'pending' || r.status === 'failed') setCallNote(t('ob.call_off'))
    } catch { setCallNote(t('ob.call_off')) }
  }
  // she just gave her number: Didi rings her at once, and the list below fills as she talks
  const rang = useRef(false)
  useEffect(() => {
    if (autoCall && !rang.current) { rang.current = true; call() }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoCall])
  const send = async (words) => {
    const said = (words ?? text).trim()
    if (!said) return
    setText(''); setBusy(true)
    const h = [...history, { role: 'seller', text: said }]
    setHistory(h)
    try {
      const r = await api.setupTurn(seller.id, h)
      setState(r.state)
      didi(r.say, r.audio)
      if (r.done) setTimeout(onReady, 3500)            // let her hear Didi's goodbye first
    } catch (x) {
      didi(x.message === 'network' ? t('err.network') : (x.message || t('voice.failed')))
      api.setupState(seller.id).then(setState).catch(() => {})   // what did get saved still shows
    }
    setBusy(false)
  }
  const mic = async () => {
    if (rec) {
      setRec(false); setBusy(true)
      try {
        const wav = await recorder.current.stop()
        const r = await api.setupTalk(seller.id, wav, history)     // hear + think + speak in one trip
        if (!r.heard) didi(t('voice.nothing'))
        else {
          setHistory((h) => [...h, { role: 'seller', text: r.heard }])
          setState(r.state)
          didi(r.say, r.audio)
          if (r.done) setTimeout(onReady, 3500)
        }
      } catch (x) {
        didi(x.message === 'network' ? t('err.network') : (x.message || t('voice.failed')))
        api.setupState(seller.id).then(setState).catch(() => {})
      }
      setBusy(false)
      return
    }
    stopVoice()
    try { recorder.current = await startRecording(); setRec(true) } catch { didi(t('voice.no_mic')) }
  }

  if (!mode) return (
    <div className="ob-card stack">
      <Dialog2 text={t('ob.talk_intro')} />
      <Btn wide icon="speaker" onClick={call}>{t('ob.call_me')}</Btn>
      <Btn wide kind="voice" icon="mic" onClick={startHere}>{t('ob.talk_here')}</Btn>
      <div className="tiny muted">{t('ob.talk_help')}</div>
    </div>
  )
  if (mode === 'call') return (
    <div className="ob-card stack">
      <div className="ob-ringing"><Face name="didi" w={80} bg="var(--neel-soft)" /><div><b>{t('ob.didi_calls')}</b><div className="tiny">{callNote}</div></div></div>
      <Btn wide kind="voice" icon="mic" onClick={startHere}>{t('ob.talk_here')}</Btn>
    </div>
  )
  return (
    <div className="ob-card ob-talk">
      <div className="chat" ref={box}>
        {history.map((m, i) => <div key={i} className={'bub ' + (m.role === 'didi' ? 'in' : 'out')}>{m.text}</div>)}
        {busy && <div className="typing">{t('voice.thinking')}</div>}
      </div>
      <div className="ob-input">
        <button type="button" className={'bigmic small ' + (rec ? 'rec' : busy ? 'think' : '')} onClick={mic} disabled={busy && !rec}
          aria-label={rec ? t('voice.stop') : t('voice.start')}><Sprite name="mic" w={40} /></button>
        <form className="row grow" onSubmit={(e) => { e.preventDefault(); send() }}>
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder={rec ? t('voice.listening') : t('voice.type')} aria-label={t('voice.type')} />
          <Btn sm type="submit" disabled={busy}>{t('demo.send')}</Btn>
        </form>
      </div>
    </div>
  )
}

function Ready({ seller }) {
  const { t } = useI18n()
  return (
    <div className="ob-card stack" style={{ textAlign: 'center', alignItems: 'center' }}>
      <Sprite name="stage1" w={256} />
      <h2 style={{ margin: 0 }}>{t('ob.ready', { name: seller.name })}</h2>
      <Dialog2 text={t('ob.ready_sub', { time: seller.call_time || '08:00' })} />
      <a className="pbtn wide" href="#/">{t('ob.open_app')} ▶</a>
    </div>
  )
}

export default function Onboarding() {
  const { t } = useI18n()
  const { sid } = usePrefs()
  const [seller, setSeller] = useState(null)
  const [state, setState] = useState(null)
  const [ready, setReady] = useState(false)
  const [fresh, setFresh] = useState(false)          // number just given on this page: ring her now
  // coming back to an unfinished setup on this device: continue where she left off
  useEffect(() => {
    if (!sid || seller) return
    api.setupState(sid).then((s) => { if (!s.ready) { setSeller(s.seller); setState(s) } }).catch(() => {})
  }, [sid, seller])
  const step = !seller ? 1 : ready ? 3 : 2
  return (
    <div className="landing onboarding">
      <header className="land-top">
        <a className="land-brand" href="#/welcome"><Sprite name="diya" w={32} /> UDYAM DIDI</a>
        <ol className="ob-progress" aria-label={t('ob.step', { n: step })}>
          {[1, 2, 3].map((n) => <li key={n} className={n < step ? 'done' : n === step ? 'here' : ''}>{n}</li>)}
        </ol>
      </header>
      <h1 className="land-h2">{t('ob.title' + step)}</h1>
      {step === 1 && <AboutYou onDone={async (s) => { setFresh(true); setSeller(s); setState(await api.setupState(s.id).catch(() => null)) }} />}
      {step === 2 && (
        <div className="ob-grid">
          <Talk seller={seller} setState={setState} onReady={() => setReady(true)} autoCall={fresh} />
          <Checklist state={state} />
        </div>
      )}
      {step === 2 && state?.ready && !ready && <div className="ob-done-bar"><Btn onClick={() => setReady(true)}>{t('ob.finish')} ▶</Btn></div>}
      {step === 3 && <Ready seller={state?.seller || seller} />}
    </div>
  )
}
