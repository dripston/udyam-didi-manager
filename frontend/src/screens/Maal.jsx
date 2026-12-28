import { useState } from 'react'
import { useI18n, Tr } from '../i18n'
import { useStore, useLoad } from '../lib/store'
import { api } from '../lib/api'
import { Sprite, Btn, Num, Sheet, SecTitle, StatusChip, Face, Empty } from '../components/ui'
import { BatchForm, StockForm } from '../components/forms'
import { productSprite } from '../lib/sprites'
import { qty, shortDate } from '../lib/format'

// 10 segments = days of stock left; colours follow LOW_STOCK_DAYS (5) on the server.
export function JarBar({ days }) {
  const n = days == null ? 10 : Math.max(0, Math.min(10, Math.round(days)))
  const cls = days == null ? '' : days < 5 ? 'crit' : days <= 10 ? 'low' : ''
  return <div className={'jarbar ' + cls}>{Array.from({ length: 10 }, (_, i) => <i key={i} className={i < n ? 'f' : ''} />)}</div>
}

function Trace({ code, onClose }) {
  const { t } = useI18n()
  const b = useLoad((sid) => api.batch(sid, code), [code])
  return (
    <Sheet title={t('maal.trace', { code })} onClose={onClose}>
      {!b ? t('loading') : (
        <div className="stack">
          <div className="row"><Sprite name={productSprite(b.product)} w={48} /><div className="grow"><b><Tr>{b.product}</Tr></b><br /><StatusChip kind="batch" value={b.status} /></div></div>
          <div className="tiny">{t('maal.made_on', { date: shortDate(b.made_on) })} · {t('maal.best_before', { date: shortDate(b.best_before) })}</div>
          <div><Num style={{ fontSize: 26 }}>{t('maal.left', { qty: qty(b.qty_left), unit: b.unit, made: qty(b.qty_made) })}</Num></div>
          {b.note && <div className="chip c-mirchi-out" style={{ textDecoration: 'none', whiteSpace: 'normal' }}><Tr>{b.note}</Tr></div>}
          <SecTitle>{t('maal.who_got').toUpperCase()}</SecTitle>
          {b.customers.length === 0 && <div className="muted">{t('maal.nobody')}</div>}
          {b.customers.map((c) => (
            <div key={c.order_id} className="row"><Face phone={c.phone} /><div className="grow"><b>{c.name || c.phone}</b><div className="tiny muted">{t('orders.order_no', { id: c.order_id })}</div></div></div>
          ))}
        </div>
      )}
    </Sheet>
  )
}

export default function Maal() {
  const { t } = useI18n()
  const { overview } = useStore()
  const batches = useLoad(api.batches)
  const [trace, setTrace] = useState(null)
  const [form, setForm] = useState(null)
  if (!overview || !batches) return <Empty icon="jar">{t('loading')}</Empty>
  const shelf = batches.filter((b) => (b.status === 'active' && b.qty_left > 0) || b.status === 'hold')
  const total = Math.max(8, Math.ceil(shelf.length / 4) * 4)   // full rows, at least two
  const slots = [...shelf, ...Array(total - shelf.length).fill(null)]
  const expiring = new Set(overview.expiring.map((e) => e.code))
  return (
    <div className="cols">
     <div className="col">
      <div className="btns" style={{ marginTop: 0 }}>
        <Btn icon="jar" onClick={() => setForm('batch')}>{t('maal.add_batch')}</Btn>
        <Btn kind="sec" onClick={() => setForm('count')}>{t('maal.count')}</Btn>
      </div>
      <SecTitle>{t('maal.inventory').toUpperCase()}</SecTitle>
      <div className="inv">
        {slots.map((b, i) => b ? (
          <div key={b.code} className={'slot' + (b.status === 'hold' ? ' hold' : '')} onClick={() => setTrace(b.code)} title={b.product}
            style={expiring.has(b.code) ? { outline: '3px dashed var(--haldi)', outlineOffset: -8 } : undefined}>
            <span className="code">{b.code}</span>
            <Sprite name={productSprite(b.product)} w={48} />
            {b.status !== 'hold' && b.packs != null && <span className="kg">{qty(b.qty_left)}{b.unit}</span>}
            <span className="qty">{b.status === 'hold' ? 'HOLD' : b.packs != null ? t('maal.packs_short', { n: b.packs }) : qty(b.qty_left) + b.unit}</span>
          </div>
        ) : <div key={'e' + i} className="slot empty" style={{ cursor: 'default' }} />)}
      </div>
      {overview.expiring.length > 0 && <div className="tiny"><span className="chip c-haldi">{t('maal.expiring')}</span> {overview.expiring.map((e) => e.code).join(', ')}</div>}
     </div>
     <div className="col">
      <SecTitle>{t('maal.health').toUpperCase()}</SecTitle>
      <div className="box stack">
        {overview.stock.map((p) => (
          <div key={p.product}>
            <div className="stockrow">
              <Sprite name={productSprite(p.product)} w={40} />
              <div>
                <b><Tr>{p.product}</Tr></b>
                <JarBar days={p.days_left} />
              </div>
              <Num style={{ fontSize: 24, color: p.days_left != null && p.days_left < 5 ? 'var(--mirchi)' : p.days_left != null && p.days_left <= 10 ? 'var(--amchur-text)' : undefined }}>
                {p.days_left == null ? t('maal.no_sales') : t('maal.days', { n: Math.floor(p.days_left) })}
              </Num>
            </div>
            <div className="tiny muted" style={{ marginLeft: 50 }}>
              <Num style={{ fontSize: 18 }}>{qty(p.available)} {p.unit}</Num>
              {p.packs != null && <> · <Num style={{ fontSize: 18 }}>{t('maal.packs_of', { n: p.packs, pack: p.pack_label })}</Num></>}
              {p.make_by && <> · <b style={{ color: 'var(--amchur-text)' }}>{t('maal.make_by', { date: shortDate(p.make_by) })}</b></>}
            </div>
          </div>
        ))}
      </div>
     </div>
      {trace && <Trace code={trace} onClose={() => setTrace(null)} />}
      {form === 'batch' && <BatchForm onClose={() => setForm(null)} />}
      {form === 'count' && <StockForm onClose={() => setForm(null)} />}
    </div>
  )
}
