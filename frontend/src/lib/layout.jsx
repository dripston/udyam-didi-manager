// Is the app on a laptop-sized screen (and not inside the Demo's phone frame)?
import { createContext, useContext, useEffect, useState } from 'react'

const Ctx = createContext({ wide: false, go: () => {} })
const Q = '(min-width: 900px)'

export function useWideScreen() {
  const [wide, setWide] = useState(() => window.matchMedia(Q).matches)
  useEffect(() => {
    const m = window.matchMedia(Q)
    const on = () => setWide(m.matches)
    m.addEventListener('change', on)
    return () => m.removeEventListener('change', on)
  }, [])
  return wide
}
export const LayoutProvider = ({ value, children }) => <Ctx.Provider value={value}>{children}</Ctx.Provider>
export const useLayout = () => useContext(Ctx)
