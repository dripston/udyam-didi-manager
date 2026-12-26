import { useEffect, useState } from 'react'
import { I18nProvider } from './i18n'
import { PrefsProvider, usePrefs } from './lib/prefs'
import SellerApp from './SellerApp'
import Demo from './screens/Demo'
import Landing from './screens/Landing'
import Onboarding from './screens/Onboarding'

function useHash() {
  const [h, setH] = useState(window.location.hash)
  useEffect(() => {
    const on = () => setH(window.location.hash)
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  return h
}

// #/welcome landing · #/start onboarding · #/demo demo · anything else: her app.
// A device with no shop saved always gets the landing page.
function Routed() {
  const { lang, sid, sellers } = usePrefs()
  const hash = useHash()
  let page
  if (hash.startsWith('#/start')) page = <Onboarding />
  else if (hash.startsWith('#/demo')) page = sellers?.some((s) => s.id === 'lakshmi') ? <Demo /> : <Landing />
  else if (hash.startsWith('#/welcome') || !sid) page = <Landing />
  else page = <SellerApp />
  return <I18nProvider lang={lang}>{page}</I18nProvider>
}

export default function App() {
  return <PrefsProvider><Routed /></PrefsProvider>
}
