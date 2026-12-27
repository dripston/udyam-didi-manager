// Pieces of the Aaj dashboard: one quest row, and Didi's briefing.
import { useEffect, useRef, useState } from 'react'
import { useI18n, useTr } from '../i18n'
import { useStore, useLoad } from '../lib/store'
import { api } from '../lib/api'
import { speak, stopVoice } from '../lib/voice'
import { Sprite, Btn, Dialog, T } from '../components/ui'
import { productSprite } from '../lib/sprites'
import { rupees, relDate } from '../lib/format'

const QUEST_ICON = { pack: 'parcel', deliver: 'parcel', payment: 'coin', issue: 'shield' }

function itemsText(items = []) {
  if (typeof items === 'string') return items.replace(/ x /g, ' × ')
  return items.map((i) => `${i.packs} × ${i.product} ${i.label}`).join(', ')
}

// One line of work: picture, what to do, and one button (its XP shown on the button).
export function Quest({ q, onBatch, onIssue }) {
  const { t } = useI18n()
  const { sid, run } = useStore()
  const act = (action) => () => run(() => api.orderAction(sid, q.id, action))
  let title, sub = '', label, onClick, kind = ''
  if (q.kind === 'pack') {
    title = t('q.pack', { customer: q.customer })
    sub = itemsText(q.items)
    label = t('act.packed'); onClick = act('packed')
  } else if (q.kind === 'deliver') {
    title = t('q.deliver', { customer: q.customer })
    sub = q.delivery_mode ? t('q.' + q.delivery_mode) : ''
    label = t('act.delivered'); onClick = act('delivered')
  } else if (q.kind === 'batch') {
    title = t('q.batch', { qty: q.qty, unit: q.unit, product: q.product })
    sub = q.make_by ? t('q.by', { date: relDate(q.make_by, t) }) : (q.code || '')
    label = t('act.made'); onClick = () => onBatch(q)
  } else if (q.kind === 'payment') {
    title = t('q.payment', { customer: q.customer })
    sub = rupees(q.total)
    label = t('act.paid'); onClick = act('payment_received'); kind = 'gold'
  } else {
    title = t(q.type === 'bulk_approval' ? 'q.bulk' : q.type === 'refund_due' ? 'q.refund' : 'q.issue', { customer: q.customer || '?' })
    sub = q.text
    label = t('act.decide'); onClick = () => onIssue(q); kind = 'sec'
  }
  const icon = q.kind === 'batch' ? productSprite(q.product) : QUEST_ICON[q.kind]
  return (
    <div className={'qrow' + (q.done ? ' done' : '')}>
      <Sprite name={icon} w={40} />
      <div className="qtext">
        <div className="q">{title}</div>
        {sub && !q.done && <div className="sub">{q.kind === 'issue' ? <T>{sub}</T> : sub}</div>}
      </div>
      {q.done
        ? <span className="check" aria-label="done">✓</span>
        : <Btn sm kind={kind} onClick={onClick}>{label} <span className="xpin">+{q.xp}</span></Btn>}
    </div>
  )
}

// Didi's morning briefing: the three most important things; everything else on 'Read more'.
export function Briefing() {
  const { t, lang } = useI18n()
  const { sid, run } = useStore()
  const b = useLoad(api.briefing)
  const full = useTr(b?.say || '')
  const short = useTr(b?.short || b?.say || '')
  const [voice, setVoice] = useState('idle')        // idle | loading | playing
  const req = useRef(0)
  const [more, setMore] = useState(false)
  useEffect(() => stopVoice, [])                 // leaving the screen stops Didi talking
  if (!b) return null
  const listen = () => {
    if (voice !== 'idle') { req.current++; stopVoice(); setVoice('idle'); return }
    const mine = ++req.current                         // a late answer from an older tap is ignored
    setVoice('loading')
    speak(more ? full : short, lang, {           // Suno reads what is on screen
      onStart: () => mine === req.current && setVoice('playing'),
      onEnd: () => mine === req.current && setVoice('idle'),
    })
  }
  const call = () => run(async () => {
    const r = await api.callNow(sid, 'inbound')     // she talks first: report a batch, ask anything
    return { result: r.status === 'failed' ? t('aaj.call_failed') : t('aaj.calling') }
  })
  return (
    <Dialog actions={<>
      <Btn sm kind="voice" icon="speaker" onClick={listen} aria-busy={voice === 'loading'} className={'pbtn voice sm' + (voice === 'loading' ? ' loading' : '')}>{voice === 'idle' ? t('aaj.listen') : voice === 'loading' ? t('aaj.voice_loading') : t('aaj.stop')}</Btn>
      <Btn sm kind="sec" onClick={call}>{t('aaj.call_me')}</Btn>
    </>}>
      <div className={more ? 'brief-full' : ''} tabIndex={more ? 0 : undefined}>{more ? full : short}</div>
      <button className="linkbtn" onClick={() => setMore(!more)}>{more ? t('aaj.less') : t('aaj.more')}</button>
    </Dialog>
  )
}
