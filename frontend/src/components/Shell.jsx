import { useEffect, useState } from 'react'
import { useI18n, Tr } from '../i18n'
import { useStore } from '../lib/store'
import { usePrefs } from '../lib/prefs'
import { Sprite, Face, Num, Dialog, Btn } from './ui'
import { rupees } from '../lib/format'

export function Hud() {
  const { t } = useI18n()
  const { overview, game } = useStore()
  const { avatar, setSid } = usePrefs()
  const s = overview?.seller
  const logout = () => {
    if (!window.confirm(t('hud.logout_q'))) return
    setSid(''); window.location.hash = '#/welcome'
  }
  const lit = game ? game.streak.filter((d) => d.lit).length : 0
  const pct = game ? Math.round(game.progress * 100) : 0
  return (
    <header className="top">
      <div className="row">
        <Face name={avatar} bg="var(--haldi-soft)" />
        <div className="grow">
          <div className="name">{s ? t('hud.ji', { name: s.name }) : '…'}</div>
          {game && <span className="lv">LV {game.level}</span>}
          {game && <span className="lvname">{t('lv.' + game.key)}</span>}
        </div>
        <span className="counter" title={t('hud.streak')}><Sprite name="diya" w={24} />{lit}</span>
        <span className="counter" title={t('hud.week')}><Sprite name="coin" w={24} />{overview ? rupees(overview.earned_week).slice(1) : '-'}</span>
        {!window.location.hash.startsWith('#/demo') && <>
          <a className="hudbtn" href="#/demo" title={t('hud.demo')}>🛒<span>{t('hud.demo')}</span></a>
          <button type="button" className="hudbtn" onClick={logout} title={t('hud.logout')}>⏻<span>{t('hud.logout')}</span></button>
        </>}
      </div>
      <div className="xpbar">
        <span style={{ width: pct + '%' }} />
        <small>{game ? (game.next ? `${game.xp} XP · LV ${game.next.level}` : `${game.xp} XP`) : ''}</small>
      </div>
    </header>
  )
}

const TABS = [
  { id: 'aaj', icon: 'sun' }, { id: 'orders', icon: 'parcel' }, { id: 'maal', icon: 'jar' },
  { id: 'paise', icon: 'gullak' }, { id: 'safar', icon: 'star' },
]
export function Nav({ tab, setTab }) {
  const { t } = useI18n()
  const { overview } = useStore()
  const openIssues = overview?.open_issues?.length || 0
  const claimed = overview?.pending_payments?.some((p) => p.payment_status === 'claimed')
  return (
    <nav className="nav">
      <div className="brand"><Sprite name="didi" w={40} /><span>UDYAM<br />DIDI</span></div>
      {TABS.map((x) => (
        <button key={x.id} className={tab === x.id ? 'on' : ''} onClick={() => setTab(x.id)}>
          {x.id === 'safar' && openIssues > 0 && <span className="dot" />}
          {x.id === 'paise' && claimed && <span className="dot" />}
          <Sprite name={x.icon} w={24} />{t('tab.' + x.id)}
        </button>
      ))}
    </nav>
  )
}

export function Toasts() {
  const { toasts } = useStore()
  const { t } = useI18n()
  return (
    <div className="toasts" aria-live="polite">
      {toasts.map((x) => (
        <Dialog key={x.id} tone={x.tone}>{x.text.startsWith('err.') ? t(x.text) : <Tr>{x.text}</Tr>}</Dialog>
      ))}
    </div>
  )
}

export function XpPop() {
  const { pop } = useStore()
  const [gone, setGone] = useState(null)
  useEffect(() => {
    if (!pop) return
    const h = setTimeout(() => setGone(pop.id), 1500)
    return () => clearTimeout(h)
  }, [pop])
  return pop && pop.id !== gone ? <div key={pop.id} className="xppop" role="status">+{pop.n} XP</div> : null
}

export function LevelUp() {
  const { levelUp, setLevelUp } = useStore()
  const { t } = useI18n()
  if (!levelUp) return null
  return (
    <div className="scrim" style={{ alignItems: 'center', justifyContent: 'center' }} onClick={() => setLevelUp(null)}>
      <div className="box" style={{ textAlign: 'center', background: 'var(--haldi-soft)', margin: 16 }}>
        <div className="lv" style={{ display: 'inline-block', marginBottom: 10 }}>{t('levelup').toUpperCase()}</div>
        <div className="scene" style={{ boxShadow: 'none' }}><Sprite name={'stage' + levelUp.stage} w={256} /></div>
        <div style={{ font: '800 24px var(--font-display)', marginTop: 8 }}>{t('lv.' + levelUp.key)}</div>
        <div><Num style={{ fontSize: 28 }}>LV {levelUp.level}</Num></div>
        <Btn kind="gold" icon="star" onClick={() => setLevelUp(null)}>{t('levelup.see')}</Btn>
      </div>
    </div>
  )
}

export function Offline() {
  const { offline } = useStore()
  const { t } = useI18n()
  if (!offline) return null
  return <div className="chip c-mirchi-solid" style={{ margin: '8px 12px 0', whiteSpace: 'normal' }}>{t('err.network')}</div>
}
