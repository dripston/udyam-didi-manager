// Device preferences (language, picture, which seller) kept in localStorage.
import { createContext, useContext, useEffect, useState } from 'react'
import { api } from './api'
import { langFromName } from '../i18n'

const Ctx = createContext(null)
const get = (k, d) => localStorage.getItem('didi.' + k) || d

export function PrefsProvider({ children }) {
  const [sellers, setSellers] = useState(null)
  const [sid, setSidState] = useState(get('sid', ''))
  const [lang, setLangState] = useState(get('lang', ''))
  const [avatar, setAvatarState] = useState(get('avatar', 'lakshmi'))

  // Only the shop saved on this device is opened; a device without one sees the landing page.
  // A saved shop that no longer exists (the demo server was reset) is forgotten.
  useEffect(() => {
    api.sellers().then((list) => {
      setSellers(list)
      const mine = list.find((s) => s.id === sid)
      if (sid && !mine) { localStorage.removeItem('didi.sid'); setSidState('') }
      if (mine && !get('lang', '')) setLangState(langFromName(mine.language))
    }).catch(() => setSellers([]))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const save = (k, setter) => (v) => { if (v) localStorage.setItem('didi.' + k, v); else localStorage.removeItem('didi.' + k); setter(v) }
  return (
    <Ctx.Provider value={{ sellers, sid, lang: lang || 'hi-IN', avatar,
      setSid: save('sid', setSidState), setLang: save('lang', setLangState), setAvatar: save('avatar', setAvatarState) }}>
      {children}
    </Ctx.Provider>
  )
}
export const usePrefs = () => useContext(Ctx)
