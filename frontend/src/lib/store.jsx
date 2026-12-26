// One store per seller app: polls the game + overview, notices XP and level changes, and shows
// whatever the server said after an action as Didi speaking.
import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { api, RuleError } from './api'

const Ctx = createContext(null)
let toastId = 0

export function StoreProvider({ sid, pollMs = 6000, children }) {
  const [overview, setOverview] = useState(null)
  const [game, setGame] = useState(null)
  const [tick, setTick] = useState(0)
  const [toasts, setToasts] = useState([])
  const [pop, setPop] = useState(null)
  const [levelUp, setLevelUp] = useState(null)
  const [offline, setOffline] = useState(false)
  const [faces, setFaces] = useState({})
  const prev = useRef({ sid: null, xp: null, level: null })
  const retry = useRef(null)
  const refreshRef = useRef(null)
  const quietUntil = useRef(0)

  const say = useCallback((text, tone = 'ok') => {
    if (!text) return
    const id = ++toastId
    setToasts((t) => [...t.slice(-2), { id, text, tone }])
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), tone === 'warn' ? 7000 : 4500)
  }, [])

  const refresh = useCallback(async () => {
    if (!sid) return
    try {
      const [o, g, cs] = await Promise.all([api.overview(sid), api.game(sid), api.customers(sid)])
      setFaces(Object.fromEntries(cs.filter((c) => c.face).map((c) => [c.phone, c.face])))
      setOffline(false)
      const p = prev.current
      if (p.sid === sid && p.xp !== null) {
        const gained = g.xp - p.xp
        // Quiet after a complaint decision: no reward animation on complaints.
        if (gained > 0 && Date.now() > quietUntil.current) setPop({ id: Date.now(), n: gained })
        if (g.level > p.level) setLevelUp(g)
      }
      prev.current = { sid, xp: g.xp, level: g.level }
      setOverview(o)
      setGame(g)
      setTick((t) => t + 1)
    } catch {
      setOffline(true)
      // weak networks drop single requests: try again soon instead of waiting a whole poll
      clearTimeout(retry.current)
      retry.current = setTimeout(() => refreshRef.current?.(), 2000)
    }
  }, [sid])
  useEffect(() => { refreshRef.current = refresh; return () => clearTimeout(retry.current) }, [refresh])

  useEffect(() => {
    // refresh sets state only after the network answers, not synchronously
    // eslint-disable-next-line react/set-state-in-effect
    refresh()
    const h = setInterval(refresh, pollMs)
    return () => clearInterval(h)
  }, [refresh, pollMs])

  // Run a server action, show its answer as Didi, then refresh everything.
  const run = useCallback(async (fn, { quiet = false } = {}) => {
    if (quiet) quietUntil.current = Date.now() + 15000
    try {
      const r = await fn()
      const text = r?.result || r?.say || (typeof r === 'string' ? r : null)
      if (text) say(text)
      await refresh()
      return r
    } catch (e) {
      say(e instanceof RuleError ? e.message : 'err.network', 'warn')
      return null
    }
  }, [refresh, say])

  return (
    <Ctx.Provider value={{ sid, overview, game, tick, refresh, run, say, toasts, pop, levelUp, setLevelUp, offline, faces }}>
      {children}
    </Ctx.Provider>
  )
}

export const useStore = () => useContext(Ctx)

// Load screen data and reload it whenever the store refreshes.
export function useLoad(fn, deps = []) {
  const { tick, sid } = useStore()
  const [data, setData] = useState(null)
  useEffect(() => {
    let live = true
    if (!sid) return
    fn(sid).then((d) => live && setData(d)).catch(() => {})
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sid, tick, ...deps])
  return data
}
