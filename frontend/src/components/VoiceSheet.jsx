// The mic button: tap, speak in any Indian language, Didi does it and answers out loud.
import { useEffect, useRef, useState } from 'react'
import { useI18n } from '../i18n'
import { useStore } from '../lib/store'
import { api } from '../lib/api'
import { startRecording } from '../lib/recorder'
import { speak, stopVoice } from '../lib/voice'
import { Sheet, Sprite, Btn, Dialog } from './ui'

export default function VoiceSheet({ onClose }) {
  const { t, lang } = useI18n()
  const { sid, refresh } = useStore()
  const [state, setState] = useState('idle')        // idle | rec | think
  const [heard, setHeard] = useState('')
  const [reply, setReply] = useState(null)
  const [text, setText] = useState('')
  const rec = useRef(null)
  useEffect(() => () => { rec.current?.cancel(); stopVoice() }, [])

  const answer = async (r, spokenLang) => {
    setHeard(r.heard || '')
    setReply(r.say ? { text: r.say, warn: false } : { text: t('voice.nothing'), warn: true })
    setState('idle')
    if (r.actions?.length) refresh()
    if (r.say) speak(r.say, spokenLang || lang)
  }
  const fail = () => { setReply({ text: t('voice.failed'), warn: true }); setState('idle') }

  const toggle = async () => {
    if (state === 'rec') {
      setState('think')
      try {
        const wav = await rec.current.stop()
        const r = await api.voice(sid, wav)
        await answer(r, r.language)
      } catch { fail() }
      return
    }
    setReply(null); setHeard('')
    try {
      rec.current = await startRecording()
      setState('rec')
    } catch {
      setReply({ text: t('voice.no_mic'), warn: true })
    }
  }
  const send = async (e) => {
    e.preventDefault()
    if (!text.trim()) return
    setState('think'); setReply(null)
    try { await answer(await api.command(sid, text.trim())) } catch { fail() }
    setText('')
  }

  return (
    <Sheet title={t('voice.title')} onClose={onClose}>
      <div className="voice">
        <button className={'bigmic ' + state} onClick={toggle} disabled={state === 'think'}
          aria-label={state === 'rec' ? t('voice.stop') : t('voice.start')}>
          <Sprite name="mic" w={72} />
        </button>
        <div className="voice-state">{t(state === 'rec' ? 'voice.listening' : state === 'think' ? 'voice.thinking' : 'voice.tap')}</div>
        {state === 'idle' && !reply && <div className="tiny muted voice-hint">{t('voice.examples')}</div>}
      </div>
      {heard && <div className="bub out" style={{ marginLeft: 'auto' }}>{heard}</div>}
      {reply && <div style={{ marginTop: 8 }}><Dialog tone={reply.warn ? 'warn' : ''}>{reply.text}</Dialog></div>}
      <form className="row" style={{ marginTop: 12 }} onSubmit={send}>
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder={t('voice.type')} aria-label={t('voice.type')} />
        <Btn sm type="submit" disabled={state === 'think'}>{t('demo.send')}</Btn>
      </form>
    </Sheet>
  )
}
