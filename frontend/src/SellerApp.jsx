// The seller's phone app: HUD on top, five tabs at the bottom, Didi speaking in toasts.
import { useEffect, useState } from 'react'
import { useI18n } from './i18n'
import { StoreProvider } from './lib/store'
import { usePrefs } from './lib/prefs'
import { Hud, Nav, Toasts, XpPop, LevelUp, Offline } from './components/Shell'
import { Sprite } from './components/ui'
import VoiceSheet from './components/VoiceSheet'
import Orders from './screens/Orders'
import Maal from './screens/Maal'
import Paise from './screens/Paise'
import Safar from './screens/Safar'
import { Shikayat, Grahak, Products, Calls, Settings } from './screens/Aur'
import { Schemes, Fssai } from './screens/Sarkari'
import Dashboard from './screens/Dashboard'
import { LayoutProvider, useWideScreen } from './lib/layout'

const SUB = { shikayat: Shikayat, grahak: Grahak, products: Products, calls: Calls, settings: Settings, schemes: Schemes, fssai: Fssai }
const TAB = { aaj: Dashboard, orders: Orders, maal: Maal, paise: Paise }

// #/orders, #/aur/shikayat ... -> which tab and sub-screen to show
function parse(hash) {
  const [x, y] = hash.replace(/^#\/?/, '').split('/')
  if (x === 'aur' && SUB[y]) return { tab: 'safar', sub: y }
  return { tab: TAB[x] || x === 'safar' ? x : 'aaj', sub: null }
}

function Screens({ framed }) {
  const { t } = useI18n()
  // The address is the source of truth (deep links, and the phone's Back button works).
  // The Demo's embedded app keeps its own state and always starts on Aaj.
  const [view, setView] = useState(() => (framed ? { tab: 'aaj', sub: null } : parse(window.location.hash)))
  useEffect(() => {
    if (framed) return
    const on = () => setView(parse(window.location.hash))
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [framed])
  const { tab, sub } = view
  const [talk, setTalk] = useState(false)
  const go = (x, s) => {
    if (framed) return setView({ tab: x, sub: s || null })
    window.location.hash = s ? `#/aur/${s}` : x === 'aaj' ? '#/' : `#/${x}`
  }
  const setTab = (x) => go(x)
  const open = (id) => (id === 'demo' ? (window.location.hash = '#/demo') : go('safar', id))
  const wideScreen = useWideScreen()
  const wide = wideScreen && !framed
  const Sub = sub && SUB[sub]
  const Tab = TAB[tab]
  return (
   <LayoutProvider value={{ wide, go }}>
    <div className={'app' + (framed ? ' framed' : '') + (wide ? ' wide' : '') + (tab === 'aaj' && !sub ? ' dashview' : '')}>
      <Hud />
      <Offline />
      <main className="main">
        {Sub ? <>
          <button className="back" onClick={() => go('safar')}>◀ {t('act.back')}</button>
          <div className="h-title">{t('aur.' + sub)}</div>
          <Sub />
        </> : tab === 'safar' ? <Safar open={open} /> : <Tab />}
      </main>
      <XpPop />
      <Toasts />
      {<button className="fab" aria-label={t('voice.title')} onClick={() => setTalk(true)}><Sprite name="mic" w={48} /></button>}
      {talk && <VoiceSheet onClose={() => setTalk(false)} />}
      <Nav tab={tab} setTab={setTab} />
      <LevelUp />
    </div>
   </LayoutProvider>
  )
}

export default function SellerApp({ framed, pollMs }) {
  const { sid } = usePrefs()
  if (!sid) return null
  return (
    <StoreProvider key={sid} sid={sid} pollMs={pollMs}>
      <Screens framed={framed} />
    </StoreProvider>
  )
}
