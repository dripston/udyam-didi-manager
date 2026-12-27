import { useEffect, useState } from 'react'
import { useI18n, Tr } from '../i18n'
import { useStore } from '../lib/store'
import { api } from '../lib/api'
import { Btn, Sheet, Sprite, Num } from './ui'
import { productSprite } from '../lib/sprites'

function useProducts() {
  const { sid } = useStore()
  const [list, setList] = useState([])
  useEffect(() => { api.products(sid).then(setList).catch(() => {}) }, [sid])
  return list.filter((p) => p.active)
}

export function BatchForm({ product, qty, onClose }) {
  const { t } = useI18n()
  const { sid, run } = useStore()
  const products = useProducts()
  const [picked, setP] = useState(product || '')
  const p = picked || products[0]?.name || ''
  const [q, setQ] = useState(qty || '')
  const [ago, setAgo] = useState(0)
  const unit = products.find((x) => x.name === p)?.unit || 'kg'
  const submit = async (e) => {
    e.preventDefault()
    const r = await run(() => api.addBatch(sid, { product: p, qty: Number(q), made_days_ago: Number(ago) }))
    if (r) onClose()
  }
  return (
    <Sheet title={t('maal.add_batch')} onClose={onClose}>
      <form onSubmit={submit}>
        <label className="f">{t('orders.product')}</label>
        <select value={p} onChange={(e) => setP(e.target.value)}>
          {products.map((x) => <option key={x.id} value={x.name}>{x.name}</option>)}
        </select>
        <label className="f">{t('maal.qty')} ({unit})</label>
        <input type="number" inputMode="decimal" step="0.5" min="0.5" required value={q} onChange={(e) => setQ(e.target.value)} />
        <label className="f">{t('maal.made_when')}</label>
        <input type="number" inputMode="numeric" min="0" max="30" value={ago} onChange={(e) => setAgo(e.target.value)} />
        <div className="btns"><Btn icon={productSprite(p)} type="submit" disabled={!p}>{p ? t('act.save') : t('loading')}</Btn></div>
      </form>
    </Sheet>
  )
}

export function StockForm({ product, onClose }) {
  const { t } = useI18n()
  const { sid, run } = useStore()
  const products = useProducts()
  const [picked, setP] = useState(product || '')
  const p = picked || products[0]?.name || ''
  const [q, setQ] = useState('')
  const submit = async (e) => {
    e.preventDefault()
    const r = await run(() => api.stockCount(sid, { product: p, qty: Number(q) }))
    if (r) onClose()
  }
  return (
    <Sheet title={t('maal.count')} onClose={onClose}>
      <form onSubmit={submit}>
        <label className="f">{t('orders.product')}</label>
        <select value={p} onChange={(e) => setP(e.target.value)}>
          {products.map((x) => <option key={x.id} value={x.name}>{x.name}</option>)}
        </select>
        <label className="f">{t('maal.counted')}</label>
        <input type="number" inputMode="decimal" step="0.1" min="0" required value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="btns"><Btn type="submit" disabled={!p}>{p ? t('act.save') : t('loading')}</Btn></div>
      </form>
    </Sheet>
  )
}

export function OrderForm({ onClose }) {
  const { t } = useI18n()
  const { sid, run } = useStore()
  const products = useProducts()
  const [f, setF] = useState({ customer_name: '', customer_phone: '', product: '', pack: '', packs: 1, delivery_mode: 'pickup' })
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  const prod = products.find((x) => x.name === f.product) || products[0]
  const skus = prod?.skus?.filter((s) => s.active) || []
  // defaults are derived, not stored: first product, first pack of it
  const product = prod?.name || ''
  const pack = skus.some((s) => s.label === f.pack) ? f.pack : skus[0]?.label || ''
  const price = skus.find((s) => s.label === pack)?.price || 0
  const submit = async (e) => {
    e.preventDefault()
    if (!pack) return                                 // products still loading
    const body = { ...f, product, pack, packs: Number(f.packs), customer_phone: f.customer_phone || null }
    const r = await run(() => api.addOrder(sid, body))
    if (r) onClose()
  }
  return (
    <Sheet title={t('orders.add')} onClose={onClose}>
      <form onSubmit={submit}>
        <label className="f">{t('orders.customer')}</label>
        <input required value={f.customer_name} onChange={set('customer_name')} />
        <label className="f">{t('orders.phone')}</label>
        <input type="tel" inputMode="tel" value={f.customer_phone} onChange={set('customer_phone')} />
        <label className="f">{t('orders.product')}</label>
        <select value={product} onChange={(e) => setF({ ...f, product: e.target.value, pack: '' })}>
          {products.map((x) => <option key={x.id} value={x.name}>{x.name}</option>)}
        </select>
        <div className="row" style={{ alignItems: 'flex-end' }}>
          <div className="grow">
            <label className="f">{t('orders.pack')}</label>
            <select value={pack} onChange={set('pack')}>
              {skus.map((s) => <option key={s.id} value={s.label}>{s.label} · ₹{s.price}</option>)}
            </select>
          </div>
          <div style={{ width: 110 }}>
            <label className="f">{t('orders.packs')}</label>
            <input type="number" inputMode="numeric" min="1" required value={f.packs} onChange={set('packs')} />
          </div>
        </div>
        <label className="f">{t('orders.mode')}</label>
        <select value={f.delivery_mode} onChange={set('delivery_mode')}>
          <option value="pickup">{t('q.pickup')}</option>
          <option value="delivery">{t('q.delivery')}</option>
        </select>
        <div className="btns" style={{ alignItems: 'center' }}>
          <Btn icon="parcel" type="submit" disabled={!pack}>{pack ? t('act.save') : t('loading')}</Btn>
          <Num style={{ fontSize: 30 }}>₹{price * (Number(f.packs) || 0)}</Num>
        </div>
      </form>
    </Sheet>
  )
}

// Buttons for an open issue that is not a health complaint.
export function IssueActions({ issue, onDone }) {
  const { t } = useI18n()
  const { sid, run } = useStore()
  const go = (d) => async () => {
    const r = await run(() => api.decide(sid, issue.id, d), { quiet: true })
    if (r) onDone?.()
  }
  if (issue.type === 'bulk_approval')
    return <div className="btns"><Btn sm onClick={go('approve')}>{t('act.approve')}</Btn><Btn sm kind="sec" onClick={go('reject')}>{t('act.decline')}</Btn></div>
  if (issue.type === 'refund_due')
    return <div className="btns"><Btn sm onClick={go('done')}>{t('paise.sent')}</Btn></div>
  if (issue.type === 'health') return <HealthChoices issue={issue} />
  return (
    <div className="btns">
      <Btn sm onClick={go('refund')}>{t('aaj.refund')}</Btn>
      <Btn sm kind="sec" onClick={go('resend')}>{t('aaj.resend')}</Btn>
      <Btn sm kind="sec" onClick={go('reject')}>{t('aaj.reject')}</Btn>
    </div>
  )
}

// A health complaint needs two decisions: the batch, and the customer. No game here.
function HealthChoices({ issue }) {
  const { t } = useI18n()
  const { sid, run } = useStore()
  const p = JSON.parse(issue.payload || '{}')
  const go = (d) => () => run(() => api.decide(sid, issue.id, d), { quiet: true })
  const held = p.held_batches || []
  return (
    <div>
      {held.length > 0 && (
        <>
          <div style={{ font: '700 15px var(--font-display)', marginTop: 8 }}>{t('aaj.decide_batch')}</div>
          {p.batch_decision
            ? <span className="chip c-grey">{t('aaj.decided')}: {t(p.batch_decision === 'discard_batch' ? 'aaj.batch_bad' : 'aaj.batch_ok')}</span>
            : <div className="btns"><Btn sm kind="danger" onClick={go('discard_batch')}>{t('aaj.batch_bad')}</Btn><Btn sm kind="sec" onClick={go('release_batch')}>{t('aaj.batch_ok')}</Btn></div>}
        </>
      )}
      <div style={{ font: '700 15px var(--font-display)', marginTop: 8 }}>{t('aaj.decide_customer')}</div>
      {p.customer_decision
        ? <span className="chip c-grey">{t('aaj.decided')}: {t({ refund: 'aaj.refund', resend: 'aaj.resend', reject: 'aaj.reject' }[p.customer_decision])}</span>
        : <div className="btns"><Btn sm onClick={go('refund')}>{t('aaj.refund')}</Btn><Btn sm kind="sec" onClick={go('resend')}>{t('aaj.resend')}</Btn><Btn sm kind="sec" onClick={go('reject')}>{t('aaj.reject')}</Btn></div>}
    </div>
  )
}

export function HealthCard({ issue }) {
  const { t } = useI18n()
  const p = JSON.parse(issue.payload || '{}')
  return (
    <div className="urgent">
      <div className="bar"><Sprite name="warn" w={24} /> {t('aaj.urgent')}</div>
      <div className="in">
        <div><b>{issue.customer || '?'}</b>: “<Tr>{issue.description}</Tr>”</div>
        {p.held_batches?.length > 0 && <div className="tiny" style={{ marginTop: 6 }}>{t('aaj.held', { codes: '' })}{p.held_batches.map((c) => <code key={c} style={{ marginRight: 4 }}>{c}</code>)}</div>}
        {p.customers_warned > 0 && <div className="tiny">{t('aaj.warned', { n: p.customers_warned })}</div>}
        <HealthChoices issue={issue} />
        <div className="tiny muted" style={{ marginTop: 8 }}>{t('aaj.no_medical')}</div>
      </div>
    </div>
  )
}
