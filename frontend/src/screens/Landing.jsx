// The front door, built like a retro game: a title screen with a menu, a live demo where Didi
// works in front of you (morning call, WhatsApp order, safety alert), and Lakshmi's level map.
// Everything is in the visitor's language; only the logo stays Latin.
import { useEffect, useRef, useState } from 'react'
import { useI18n, LANGS } from '../i18n'
import { usePrefs } from '../lib/prefs'
import { useInstall, APK_URL } from '../lib/install'
import { api } from '../lib/api'
import { speak, stopVoice } from '../lib/voice'
import { Sprite, Btn, Sheet, Num } from '../components/ui'

const reduced = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

// Reveal text word by word (safe for every Indian script: never splits a letter).
function useTyped(text, speed = 70) {
  const words = text.split(' ')
  const [n, setN] = useState(reduced() ? words.length : 0)
  useEffect(() => {
    if (reduced()) return
    let i = 0
    const h = setInterval(() => { i++; setN(i); if (i >= words.length) clearInterval(h) }, speed)
    return () => { clearInterval(h); setN(0) }
  }, [text, speed, words.length])
  return { shown: words.slice(0, n).join(' '), done: n >= words.length }
}

function OpenShop({ onClose }) {
  const { t } = useI18n()
  const { setSid } = usePrefs()
  const [phone, setPhone] = useState('')
  const [err, setErr] = useState('')
  const open = async (e) => {
    e.preventDefault()
    try {
      const s = await api.findSeller(phone)
      setSid(s.id)
      window.location.hash = '#/'
    } catch (x) { setErr(x.message === 'network' ? t('err.network') : t('land.not_found')) }
  }
  return (
    <Sheet title={t('land.have_shop')} onClose={onClose}>
      <form className="stack" onSubmit={open}>
        <label className="f" htmlFor="op">{t('ob.phone')}</label>
        <input id="op" type="tel" inputMode="numeric" autoComplete="tel" required autoFocus value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="98765 43210" />
        {err && <div className="chip c-mirchi-out" role="alert" style={{ whiteSpace: 'normal' }}>{err}</div>}
        <Btn wide type="submit">{t('land.open')}</Btn>
      </form>
    </Sheet>
  )
}

// ---------------- 1. title screen ----------------
function TitleScreen({ onContinue }) {
  const { t, lang } = useI18n()
  const { setLang, setSid } = usePrefs()
  const { apk, canPrompt, prompt, standalone } = useInstall()
  const hello = t('land.didi_hello')
  const { shown, done } = useTyped(hello)
  const [talking, setTalking] = useState(false)
  const menu = useRef(null)
  useEffect(() => () => stopVoice(), [])
  const hear = () => {
    if (talking) { stopVoice(); setTalking(false); return }
    setTalking(true)
    speak(hello, lang, { onEnd: () => setTalking(false) })
  }
  const demo = () => { setSid('lakshmi'); window.location.hash = '#/demo' }
  // arrow keys move the menu cursor, like a game
  const keys = (e) => {
    const items = [...menu.current.querySelectorAll('.lp-item')]
    const i = items.indexOf(document.activeElement)
    if (e.key === 'ArrowDown') { e.preventDefault(); items[(i + 1) % items.length].focus() }
    if (e.key === 'ArrowUp') { e.preventDefault(); items[(i - 1 + items.length) % items.length].focus() }
  }
  const showApp = !standalone && (apk || canPrompt)
  return (
    <section className="lp-title">
      <div className="lp-bg" aria-hidden="true" />
      <div className="lp-langs" role="group" aria-label={t('set.language')}>
        {LANGS.map((l) => (
          <button key={l.code} className={lang === l.code ? 'on' : ''} onClick={() => setLang(l.code)} lang={l.code.slice(0, 2)}>{l.name}</button>
        ))}
      </div>
      <div className="lp-title-grid">
        <div className="lp-left">
          <h1 className="lp-logo" aria-label="Udyam Didi">
            <span>UDYAM</span>
            <span><Sprite name="diya" w={56} /> DIDI</span>
          </h1>
          <p className="lp-tag">{t('land.tag')}</p>
          <nav className="lp-menu" ref={menu} onKeyDown={keys} aria-label="menu">
            <a className="lp-item" href="#/start" autoFocus>{t('land.m_new')}</a>
            <button className="lp-item" onClick={onContinue}>{t('land.m_continue')}</button>
            <button className="lp-item" onClick={demo}>{t('land.m_demo')}</button>
            {showApp && (apk
              ? <a className="lp-item" href={APK_URL} download>{t('land.m_app')}</a>
              : <button className="lp-item" onClick={prompt}>{t('land.m_app')}</button>)}
          </nav>
          <div className="lp-blink">★ {t('land.free')} ★</div>
        </div>
        <div className="lp-right">
          <div className="lp-didi">
            <div className="lp-didi-frame"><Sprite name="didi" w={160} /></div>
            <div className="lp-speech">
              <div className="who">DIDI</div>
              <p aria-live="polite">{shown}{!done && <span className="lp-caret">▌</span>}</p>
              <button className={'lp-hear' + (talking ? ' on' : '')} onClick={hear}>
                <Sprite name="speaker" w={24} /> {talking ? t('aaj.stop') : t('land.hear')}
              </button>
            </div>
          </div>
        </div>
      </div>
      <a className="lp-scroll" href="#lp-watch" onClick={(e) => { e.preventDefault(); document.getElementById('lp-watch')?.scrollIntoView({ behavior: 'smooth' }) }}>▼ {t('land.watch')} ▼</a>
    </section>
  )
}

// ---------------- 2. living demo ----------------
const ACTS = [
  { key: 'call', frames: 4 },
  { key: 'order', frames: 6 },
  { key: 'safety', frames: 5 },
]

function Bubble({ who, children, show, face }) {
  if (!show) return null
  return (
    <div className={'lp-bub ' + who}>
      {face && <Sprite name={face} w={28} />}
      <span className="lp-btext">{children}</span>
    </div>
  )
}

function Watch() {
  const { t } = useI18n()
  const [act, setAct] = useState(0)
  const [k, setK] = useState(reduced() ? 99 : 0)
  const [paused, setPaused] = useState(false)
  const box = useRef(null)
  const [visible, setVisible] = useState(false)
  useEffect(() => {                                   // start playing when it scrolls into view
    const io = new IntersectionObserver(([e]) => setVisible(e.isIntersecting), { threshold: 0.25 })
    if (box.current) io.observe(box.current)
    return () => io.disconnect()
  }, [])
  useEffect(() => {
    if (!visible || paused || reduced()) return
    const h = setInterval(() => {
      setK((x) => {
        if (x + 1 > ACTS[act].frames + 1) { setAct((a) => (a + 1) % ACTS.length); return 0 }
        return x + 1
      })
    }, 1700)
    return () => clearInterval(h)
  }, [visible, paused, act])
  const pick = (i) => { setAct(i); setK(reduced() ? 99 : 0) }
  const a = ACTS[act].key
  const money = a === 'order' && k >= 5 ? 2500 : 2160
  return (
    <section className="lp-watch" id="lp-watch" ref={box}>
      <h2 className="lp-h2">{t('land.watch')}</h2>
      <div className="lp-acts" role="tablist">
        {ACTS.map((x, i) => (
          <button key={x.key} role="tab" aria-selected={act === i} className={act === i ? 'on' : ''} onClick={() => pick(i)}>
            <span className="lp-actn">{i + 1}</span>{t('land.act_' + x.key)}
          </button>
        ))}
        <button className="lp-pause" onClick={() => setPaused(!paused)} aria-label={paused ? 'play' : 'pause'}>{paused ? '▶' : '❚❚'}</button>
      </div>
      <div className="lp-stage">
        {/* her phone */}
        <div className="lp-phone" aria-live="polite">
          <div className="lp-notch" />
          {a === 'call' ? (
            k === 0 ? (
              <div className="lp-ring">
                <div className="lp-ring-face"><Sprite name="didi" w={96} /></div>
                <b>{t('land.c_ringing')}</b>
                <span className="num">08:00</span>
                <div className="lp-ring-btns"><span className="lp-dec">✕</span><span className="lp-acc">✆</span></div>
              </div>
            ) : (
              <div className="lp-incall">
                <div className="lp-incall-head"><Sprite name="didi" w={40} /><div><b>Didi</b><div className="num">00:{String(k * 12).padStart(2, '0')}</div></div><span className="lp-wave" /></div>
                <Bubble who="didi" show={k >= 1}>{t('land.c_1')}</Bubble>
                <Bubble who="didi" show={k >= 2}>{t('land.c_2')}</Bubble>
                <Bubble who="didi" show={k >= 3}>{t('land.c_3')}</Bubble>
                <Bubble who="me" show={k >= 4}>{t('land.c_4')}</Bubble>
              </div>
            )
          ) : (
            <div className="lp-wa">
              <div className="lp-wa-head"><Sprite name="lakshmi" w={32} /><div><b>Lakshmi Achar</b><div>WhatsApp · Didi</div></div></div>
              {a === 'order' ? <>
                <Bubble who="cust" face="priya" show={k >= 0}>{t('land.o_1')}</Bubble>
                <Bubble who="didi" show={k >= 1}>{t('land.o_2')}</Bubble>
                <Bubble who="cust" face="priya" show={k >= 2}>{t('land.o_3')}</Bubble>
                <Bubble who="didi" show={k >= 3}>{t('land.o_4')}</Bubble>
                <Bubble who="cust" face="priya" show={k >= 5}>{t('land.o_5')}</Bubble>
              </> : <>
                <Bubble who="cust" face="kamla" show={k >= 0}>{t('land.s_1')}</Bubble>
                <Bubble who="didi" show={k >= 1}>{t('land.s_2')}</Bubble>
              </>}
            </div>
          )}
        </div>

        {/* what happens in her app at the same moment */}
        <div className="lp-app">
          <div className="lp-app-head">
            <Sprite name="lakshmi" w={40} />
            <div className="grow"><b>{t('land.app')}</b><div className="lp-xp"><span style={{ width: (a === 'order' && k >= 3 ? 62 : 55) + '%' }} /></div></div>
            <div className={'lp-gullak' + (money > 2160 ? ' bump' : '')}><Sprite name="gullak" w={32} /><Num>₹{money.toLocaleString('en-IN')}</Num></div>
          </div>
          {a === 'call' && <div className="lp-list">
            <Quest show={k >= 1} icon="parcel" text={t('land.q_pack')} xp={5} />
            <Quest show={k >= 2} icon="jar" text={t('land.q_make')} xp={15} />
            <Quest show={k >= 3} icon="coin" text={t('land.q_upi')} xp={5} gold />
            {k >= 4 && <div className="lp-stamp ok">✓ {t('land.c_done')}</div>}
          </div>}
          {a === 'order' && <div className="lp-list">
            <Quest show={k >= 3} icon="parcel" text={t('land.q_pack')} xp={5} isNew />
            {k >= 3 && <div className="lp-xppop">+10 XP</div>}
            {k >= 5 && <div className="lp-coins" aria-hidden="true">{[0, 1, 2].map((i) => <Sprite key={i} name="coin" w={24} />)}</div>}
            {k >= 5 && <div className="lp-stamp ok">₹340 {t('land.o_paid')}</div>}
            {k < 3 && <div className="lp-wait">{t('land.o_wait')}</div>}
          </div>}
          {a === 'safety' && <div className="lp-list">
            {k < 2 && <div className="lp-wait">{t('land.o_wait')}</div>}
            {k >= 2 && <div className="lp-alert"><Sprite name="shield" w={40} /><div><b>{t('land.s_frozen')}</b>{k >= 3 && <div>{t('land.s_warned')}</div>}</div></div>}
            {k >= 4 && <div className="lp-decide"><span>{t('land.s_decide')}</span><div><span className="lp-fake mirchi">{t('aaj.batch_bad')}</span><span className="lp-fake">{t('aaj.refund')}</span></div></div>}
          </div>}
        </div>
      </div>
      <p className="lp-caption">{t('land.cap_' + a)}</p>
    </section>
  )
}

function Quest({ show, icon, text, xp, gold, isNew }) {
  if (!show) return null
  return (
    <div className={'lp-quest' + (isNew ? ' new' : '')}>
      <Sprite name={icon} w={32} /><span className="grow">{text}</span><span className={'lp-qbtn' + (gold ? ' gold' : '')}>+{xp}</span>
    </div>
  )
}

// ---------------- 3. level map ----------------
function LevelMap() {
  const { t } = useI18n()
  const stops = [
    { s: 'stage1', lv: 1, name: 'lv.ghar', need: 'land.u_1' },
    { s: 'stage2', lv: 3, name: 'lv.thela', need: 'land.u_3' },
    { s: 'stage3', lv: 5, name: 'lv.brand', need: 'land.u_5' },
  ]
  return (
    <section className="lp-map">
      <h2 className="lp-h2">{t('land.map')}</h2>
      <div className="lp-path">
        {stops.map((x, i) => (
          <div key={x.s} className="lp-stop">
            <div className="lp-scene"><Sprite name={x.s} w={256} /><span className="lp-lv">LV {x.lv}</span></div>
            <b>{t(x.name)}</b>
            <span className="lp-need">{i === 0 ? '▶ START' : '🔒 ' + t(x.need)}</span>
          </div>
        ))}
        <div className="lp-walker" aria-hidden="true"><Sprite name="lakshmi" w={48} /></div>
      </div>
      <p className="lp-caption">{t('land.map_sub')}</p>
    </section>
  )
}

const HELLOS = ['नमस्ते', 'নমস্কার', 'வணக்கம்', 'నమస్కారం', 'ನಮಸ್ಕಾರ', 'നമസ്കാരം', 'નમસ્તે', 'ਸਤ ਸ੍ਰੀ ਅਕਾਲ', 'ନମସ୍କାର', 'नमस्कार', 'Hello']

export default function Landing() {
  const { t } = useI18n()
  const [opening, setOpening] = useState(false)
  return (
    <div className="lp">
      <TitleScreen onContinue={() => setOpening(true)} />
      <Watch />
      <LevelMap />
      <section className="lp-final">
        <div className="lp-marquee" aria-hidden="true"><div>{[...HELLOS, ...HELLOS].map((h, i) => <span key={i}>{h}</span>)}</div></div>
        <h2 className="lp-h2">{t('land.langs')}</h2>
        <a className="lp-start" href="#/start">▶ {t('land.m_new')}</a>
        <div className="lp-foot">{t('land.footer')}</div>
      </section>
      {opening && <OpenShop onClose={() => setOpening(false)} />}
    </div>
  )
}
