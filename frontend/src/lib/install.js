// "Download the app": the Android APK when the site has one, otherwise the browser's own
// install (add to home screen). The browser only offers that after its beforeinstallprompt event.
import { useEffect, useState } from 'react'

export const APK_URL = '/app/udyam-didi.apk'
let deferred = null
const subs = new Set()
if (typeof window !== 'undefined') {
  window.addEventListener('beforeinstallprompt', (e) => { e.preventDefault(); deferred = e; subs.forEach((f) => f()) })
  window.addEventListener('appinstalled', () => { deferred = null; subs.forEach((f) => f()) })
}

export function useInstall() {
  const [, tick] = useState(0)
  const [apk, setApk] = useState(false)
  useEffect(() => {
    const f = () => tick((n) => n + 1)
    subs.add(f)
    fetch(APK_URL, { method: 'HEAD' }).then((r) => setApk(r.ok && !(r.headers.get('content-type') || '').includes('html'))).catch(() => {})
    return () => subs.delete(f)
  }, [])
  const standalone = typeof window !== 'undefined' && window.matchMedia?.('(display-mode: standalone)').matches
  return {
    apk, standalone,
    canPrompt: !!deferred,
    prompt: async () => { if (!deferred) return false; deferred.prompt(); const r = await deferred.userChoice; deferred = null; tick((n) => n + 1); return r.outcome === 'accepted' },
  }
}
