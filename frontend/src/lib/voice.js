// "Suno" (listen): Didi's voice from Sarvam TTS (via the backend, cached on disk).
// Long text is spoken in short pieces: the first piece starts in about 2 seconds and the next one
// downloads while the current one plays. If Sarvam fails, the phone's own voice reads the rest.
// One voice at a time: every new speak() or stopVoice() cancels the previous one, including a
// piece that is still downloading.
import { api } from './api'

let current = null
let turn = 0

export function stopVoice() {
  turn++
  if (current) { current.pause(); current = null }
  if ('speechSynthesis' in window) window.speechSynthesis.cancel()
}

// sentences, packed into pieces of about 220 characters (never cutting a sentence unless it is huge)
// The first piece is kept short so the first sound comes fast.
export function pieces(text, max = 220, firstMax = 90) {
  const sentences = text.replace(/\s+/g, ' ').trim().split(/(?<=[.!?।॥])\s+/)
  const out = []
  let cur = ''
  for (const s of sentences) {
    const lim = out.length ? max : firstMax
    if (cur && (cur + ' ' + s).length > lim) { out.push(cur); cur = s } else cur = cur ? cur + ' ' + s : s
    while (cur.length > max * 2) { const sp = cur.lastIndexOf(' ', max * 1.5), cut = sp > 0 ? sp : max; out.push(cur.slice(0, cut)); cur = cur.slice(cut).trim() }
  }
  if (cur) out.push(cur)
  return out
}

function browserVoice(text, lang, mine) {
  return new Promise((resolve) => {
    if (!('speechSynthesis' in window) || mine !== turn) return resolve()
    const u = new SpeechSynthesisUtterance(text)
    u.lang = lang
    const v = window.speechSynthesis.getVoices().find((x) => x.lang?.replace('_', '-').startsWith(lang.slice(0, 2)))
    if (v) u.voice = v
    u.rate = 1.1
    u.onend = u.onerror = () => resolve()
    window.speechSynthesis.speak(u)
  })
}

function play(blob, mine) {
  return new Promise((resolve, reject) => {
    if (mine !== turn) return resolve()
    const url = URL.createObjectURL(blob)
    const a = new Audio(url)
    current = a
    const done = () => { URL.revokeObjectURL(url); if (current === a) current = null; resolve() }
    a.onended = done
    a.onpause = done                       // stopVoice() or a newer voice
    a.onerror = () => { done(); reject(new Error('audio')) }
    a.play().catch(reject)
  })
}

// onStart: first sound is playing; onEnd: finished or stopped. Returns 'sarvam' | 'browser' | 'cancelled'.
// audio: base64 MP3 of the whole text that already came with the reply (no extra download).
export async function speak(text, lang, { onStart, onEnd, audio } = {}) {
  stopVoice()
  const mine = turn
  if (audio) {
    try {
      const blob = new Blob([Uint8Array.from(atob(audio), (c) => c.charCodeAt(0))], { type: 'audio/mpeg' })
      onStart?.()
      await play(blob, mine)
      onEnd?.()
      return mine === turn ? 'sarvam' : 'cancelled'
    } catch { if (mine !== turn) { onEnd?.(); return 'cancelled' } }   // could not play: fetch it below
  }
  const parts = pieces(text)
  const fetchPart = (i) => (i < parts.length ? api.tts(parts[i], lang).catch(() => null) : null)
  let how = 'sarvam'
  let next = fetchPart(0)
  for (let i = 0; i < parts.length; i++) {
    const blob = await next
    if (mine !== turn) { onEnd?.(); return 'cancelled' }
    next = fetchPart(i + 1)                // download the next piece while this one plays
    if (i === 0) onStart?.()
    if (blob) {
      try { await play(blob, mine); continue } catch { /* fall through to the phone's voice */ }
    }
    how = 'browser'
    await browserVoice(parts[i], lang, mine)
  }
  onEnd?.()
  return mine === turn ? how : 'cancelled'
}
