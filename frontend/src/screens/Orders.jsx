// Orders as a delivery board: New -> Packed -> Delivered. Each card's main button moves it on.
// Phone: the three columns swipe sideways (tabs on top jump between them). Laptop: side by side.
import { useRef, useState } from 'react'
import { useI18n } from '../i18n'
import { useStore, useLoad } from '../lib/store'
import { api } from '../lib/api'
import { Face, Btn, Money, StatusChip, Empty, Sprite } from '../components/ui'
import { OrderForm } from '../components/forms'
import { relDate } from '../lib/format'

const LANES = [
  { status: 'confirmed', icon: 'parcel', next: 'packed', btn: 'act.packed' },
  { status: 'packed', icon: 'parcel', next: 'delivered', btn: 'act.delivered' },
  { status: 'delivered', icon: 'star' },
]

function Card({ o, lane }) {
  const { t } = useI18n()
  const { sid, run } = useStore()
  const [more, setMore] = useState(false)
  const act = (a, days) => () => run(() => api.orderAction(sid, o.id, a, days))
  const canPay = (o.payment_status === 'unpaid' || o.payment_status === 'claimed') && !o.replacement_of
  const cancel = () => { if (window.confirm(t('act.confirm_cancel'))) act('cancel')() }
  return (
    <article className="bcard">
      <div className="row">
        <Face phone={o.phone} />
        <div className="grow">
          <div className="who">{o.customer || o.phone}</div>
          <div className="meta">{lane.next ? t('orders.due', { date: relDate(o.due_date, t) }) : relDate(o.updated_at, t)} · {t('q.' + o.delivery_mode)}</div>
        </div>
        <Money v={o.total} style={{ fontSize: 26 }} />
      </div>
      <div className="what">{o.items.map((i) => `${i.packs} × ${i.product} ${i.label}`).join(', ')}</div>
      <div className="row bcard-foot">
        {o.replacement_of ? <span className="chip c-neel">{t('orders.replacement')}</span> : <StatusChip kind="pay" value={o.payment_status} />}
        <span className="grow" />
        {lane.next && <button className="linkbtn" onClick={() => setMore(!more)} aria-expanded={more}>{more ? '▲' : '⋯'}</button>}
      </div>
      {(lane.next || canPay) && (
        <div className="btns">
          {lane.next && <Btn sm onClick={act(lane.next)}>{t(lane.btn)} ▶</Btn>}
          {canPay && <Btn sm kind="gold" onClick={act('payment_received')}>{t('act.paid')}</Btn>}
        </div>
      )}
      {more && (
        <div className="btns">
          <Btn sm kind="sec" onClick={act('delay', 1)}>{t('act.delay')}</Btn>
          <Btn sm kind="danger" onClick={cancel}>{t('act.cancel')}</Btn>
        </div>
      )}
    </article>
  )
}

export default function Orders() {
  const { t } = useI18n()
  const [adding, setAdding] = useState(false)
  const [lane, setLane] = useState(0)
  const board = useRef(null)
  const orders = useLoad((sid) => api.orders(sid))
  if (!orders) return <Empty icon="parcel">{t('loading')}</Empty>
  const count = (s) => orders.filter((o) => o.status === s).length
  const jump = (i) => {
    setLane(i)
    const el = board.current?.children[i]
    if (el) board.current.scrollTo({ left: el.offsetLeft - board.current.offsetLeft, behavior: 'smooth' })
  }
  const onScroll = () => {
    const b = board.current
    if (!b) return
    const i = Math.round(b.scrollLeft / (b.children[0]?.offsetWidth || 1))
    if (i !== lane) setLane(Math.min(2, i))
  }
  return (
    <div className="stack">
      <div className="row">
        <Btn icon="parcel" onClick={() => setAdding(true)}>{t('orders.add')}</Btn>
        <span className="grow" />
      </div>
      <div className="lane-tabs" role="tablist">
        {LANES.map((l, i) => (
          <button key={l.status} role="tab" aria-selected={lane === i} className={lane === i ? 'on' : ''} onClick={() => jump(i)}>
            {t('st.' + l.status)} <span className="num">{count(l.status)}</span>
          </button>
        ))}
      </div>
      <div className="board" ref={board} onScroll={onScroll}>
        {LANES.map((l) => {
          let list = orders.filter((o) => o.status === l.status)
          if (l.status === 'delivered') list = list.slice(0, 8)
          return (
            <section key={l.status} className={'lane lane-' + l.status}>
              <div className="lane-head"><Sprite name={l.icon} w={32} /><span className="grow">{t('st.' + l.status)}</span><span className="num lane-n">{count(l.status)}</span></div>
              <div className="lane-body">
                {list.length === 0 && <div className="muted tiny" style={{ padding: 8 }}>{t('orders.empty')}</div>}
                {list.map((o) => <Card key={o.id} o={o} lane={l} />)}
              </div>
            </section>
          )
        })}
      </div>
      <div className="tiny muted">{t('act.tells_customer')}</div>
      {adding && <OrderForm onClose={() => setAdding(false)} />}
    </div>
  )
}
