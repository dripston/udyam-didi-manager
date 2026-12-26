// UI strings: en.json is the source; the other 10 files are machine-translated once with
// Sarvam Translate (scripts/translate_ui.py). Text that comes from the server (Didi's briefing,
// product names, complaints) is translated live through /api/translate, cached on both ends.
import { createContext, useContext, useEffect, useState } from 'react'
import en from './en.json'
import { api } from '../lib/api'

export const LANGS = [
  { code: 'en-IN', name: 'English', font: null },
  { code: 'hi-IN', name: 'हिन्दी', font: null, aliases: ['hindi'] },
  { code: 'bn-IN', name: 'বাংলা', font: 'Noto Sans Bengali', aliases: ['bengali', 'bangla'] },
  { code: 'gu-IN', name: 'ગુજરાતી', font: 'Noto Sans Gujarati', aliases: ['gujarati'] },
  { code: 'kn-IN', name: 'ಕನ್ನಡ', font: 'Noto Sans Kannada', aliases: ['kannada'] },
  { code: 'ml-IN', name: 'മലയാളം', font: 'Noto Sans Malayalam', aliases: ['malayalam'] },
  { code: 'mr-IN', name: 'मराठी', font: null, aliases: ['marathi'] },
  { code: 'od-IN', name: 'ଓଡ଼ିଆ', font: 'Noto Sans Oriya', aliases: ['odia', 'oriya'] },
  { code: 'pa-IN', name: 'ਪੰਜਾਬੀ', font: 'Noto Sans Gurmukhi', aliases: ['punjabi'] },
  { code: 'ta-IN', name: 'தமிழ்', font: 'Noto Sans Tamil', aliases: ['tamil'] },
  { code: 'te-IN', name: 'తెలుగు', font: 'Noto Sans Telugu', aliases: ['telugu'] },
]
export const langFromName = (name = '') =>
  (LANGS.find((l) => l.aliases?.includes(name.toLowerCase())) || LANGS[1]).code

const files = import.meta.glob(['./*.json', '!./en.json'])

function loadFont(family) {
  if (!family) return
  const id = 'font-' + family.replace(/\s/g, '-')
  if (document.getElementById(id)) return
  const l = document.createElement('link')
  l.id = id
  l.rel = 'stylesheet'
  l.href = `https://fonts.googleapis.com/css2?family=${family.replace(/\s/g, '+')}:wght@400;600;700&display=swap`
  document.head.appendChild(l)
  document.documentElement.style.setProperty('--font-script', `"${family}"`)
}

const Ctx = createContext(null)

export function I18nProvider({ lang, children }) {
  const [loaded, setLoaded] = useState({ lang: 'en-IN', dict: en })
  const dict = lang === 'en-IN' ? en : loaded.dict
  useEffect(() => {
    const meta = LANGS.find((l) => l.code === lang)
    document.documentElement.lang = lang.slice(0, 2)
    document.documentElement.style.setProperty('--font-script', meta?.font ? `"${meta.font}"` : 'system-ui')
    loadFont(meta?.font)
    const loader = files[`./${lang}.json`]
    if (lang === 'en-IN' || !loader) return
    loader().then((m) => setLoaded({ lang, dict: { ...en, ...(m.default || m) } }))
  }, [lang])
  const t = (key, vars) => {
    let s = dict[key] ?? en[key] ?? key
    if (vars) for (const [k, v] of Object.entries(vars)) s = s.split(`{${k}}`).join(v)
    return s
  }
  return <Ctx.Provider value={{ t, lang }}>{children}</Ctx.Provider>
}

export const useI18n = () => useContext(Ctx)

// Live translation of server text, cached for the session.
const cache = new Map()
export function useTr(text) {
  const { lang } = useI18n()
  const key = lang + '|' + text
  const [got, setGot] = useState({})            // key -> translation, filled when the server answers
  const out = !text || lang === 'en-IN' ? text : got[key] || cache.get(key) || text
  useEffect(() => {
    if (!text || lang === 'en-IN' || cache.has(key)) return
    let live = true
    api.translate(text, lang).then((r) => {
      cache.set(key, r.text)
      if (live) setGot((g) => ({ ...g, [key]: r.text }))
    }).catch(() => {})
    return () => { live = false }
  }, [key, text, lang])
  return out
}
export function Tr({ children }) {
  return useTr(typeof children === 'string' ? children : String(children ?? ''))
}
