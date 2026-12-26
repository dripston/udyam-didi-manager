import { useState } from 'react'
import { useI18n } from '../i18n'
import { useStore, useLoad } from '../lib/store'
import { api } from '../lib/api'
import { Sprite, Btn, Money, Num, SecTitle, Face, Empty, T } from '../components/ui'
import { rupees, shortDate, relDate } from '../lib/format'

// 14 days, one series: no legend. Values are labelled only on the best day and today
// (tap any bar for its value); bars keep the ink outline so pale haldi still reads; a hidden
// table carries every number for screen readers.
export function Chart({ daily }) {
  const { t } = useI18n()
  const [sel, setSel] = useState(null)
  const max = Math.max(1, ...daily.map((d) => d.earned))
  const best = daily.reduce((b, d, i) => (d.earned > daily[b].earned ? i : b), 0)
  const last = daily.length - 1
  return (
    <div className="box" style={{ padding: 10 }}>
      <div className="tiny muted">{t('paise.chart')}</div>
      <div className="chart" aria-hidden="true">
        {daily.map((d, i) => {
          const show = i === sel || (sel === null && (i === last || (i === best && d.earned > 0)))
          return (
            <div key={d.date} className={'col' + (i === last ? ' today' : '')} onClick={() => setSel(i === sel ? null : i)} title={`${shortDate(d.date)}: ${rupees(d.earned)}`}>
              {show && <span className="v">{rupees(d.earned)}</span>}
              <div className="bar" style={{ height: `${(d.earned / max) * 100}%`, borderBottom: 0, ...(d.earned === 0 ? { border: 0 } : {}) }} />
            </div>
          )
        })}
      </div>
      <div className="chart-x" aria-hidden="true">
        {daily.map((d, i) => <span key={d.date}>{i === last ? '▲' : i % 2 === 1 ? new Date(d.date + 'T00:00').getDate() : ''}</span>)}
      </div>
      <div className="tiny" style={{ textAlign: 'right' }}>▲ {t('today')}{sel !== null && sel !== last ? ` · ${shortDate(daily[sel].date)}` : ''}</div>
      <table style={{ position: 'absolute', left: -9999 }}>
        <tbody>{daily.map((d) => <tr key={d.date}><td>{d.date}</td><td>{rupees(d.earned)}</td><td>{d.orders}</td></tr>)}</tbody>
      </table>
    </div>
  )
}

// The gullak fills with this week's real money; last week's amount is the scale, not a target.
function Gullak({ daily, week, month }) {
  const { t } = useI18n()
  const last = daily.slice(0, 7).reduce((a, d) => a + d.earned, 0)
  const scale = Math.max(week, last, 1)
  const coins = Math.round((week / scale) * 10)
  const mark = Math.round((last / scale) * 10)          // where last week reached, for scale
  return (
    <div className="box gullak">
      <div className="gullak-pot">
        <Sprite name="gullak" w={96} />
        <div className="coinbar" aria-hidden="true">{Array.from({ length: 10 }, (_, i) => <i key={i} className={(9 - i < coins ? 'f' : '') + (10 - i === mark ? ' m' : '')} />)}</div>
      </div>
      <div>
        <div className="tiny muted">{t('paise.week')}</div>
        <div className="big"><Money v={week} /></div>
        <div className="tiny muted">{t('paise.last_week')}: <Num style={{ fontSize: 20 }}>{rupees(last)}</Num></div>
        <div className="tiny muted">{t('paise.month')}: <Num style={{ fontSize: 20 }}>{rupees(month)}</Num></div>
      </div>
    </div>
  )
}

export default function Paise() {
  const { t } = useI18n()
  const { sid, run, overview } = useStore()
  const issues = useLoad((s) => api.issues(s, 'open'))
  if (!overview) return <Empty icon="gullak">{t('loading')}</Empty>
  const claimed = overview.pending_payments.filter((p) => p.payment_status === 'claimed')
  const unpaid = overview.pending_payments.filter((p) => p.payment_status === 'unpaid')
  const refunds = (issues || []).filter((i) => i.type === 'refund_due')
  const paid = (id) => () => run(() => api.orderAction(sid, id, 'payment_received'))
  return (
    <div className="cols">
     <div className="col">
      <Gullak daily={overview.daily} week={overview.earned_week} month={overview.earned_month} />
      <Chart daily={overview.daily} />
      <div className="tiny muted">{t('paise.only_real')}</div>
     </div>
     <div className="col">

      {claimed.length > 0 && <>
        <SecTitle>{t('paise.check_upi').toUpperCase()}</SecTitle>
        <div className="tiny muted">{t('paise.check_upi_help')}</div>
        {claimed.map((p) => (
          <div key={p.id} className="order" style={{ borderStyle: 'dashed', borderColor: 'var(--amchur)' }}>
            <Face phone={p.phone} />
            <div><div className="who">{p.customer}</div><div className="what">{t('orders.order_no', { id: p.id })} · {relDate(p.created_at, t)}</div><span className="chip c-claimed">{t('st.claimed')}</span></div>
            <div className="amt"><Money v={p.total} /></div>
            <div className="act"><Btn sm kind="gold" icon="coin" onClick={paid(p.id)}>{t('act.paid')}</Btn></div>
          </div>
        ))}
      </>}

      <SecTitle>{t('paise.dues').toUpperCase()}</SecTitle>
      {unpaid.length === 0 && <div className="muted">{t('paise.none_due')}</div>}
      {unpaid.map((p) => (
        <div key={p.id} className="order">
          <Face phone={p.phone} />
          <div><div className="who">{p.customer}</div><div className="what">{t('orders.order_no', { id: p.id })} · {relDate(p.created_at, t)}</div></div>
          <div className="amt"><Money v={p.total} /></div>
          <div className="act"><Btn sm kind="sec" icon="coin" onClick={paid(p.id)}>{t('act.paid')}</Btn></div>
        </div>
      ))}

      {refunds.length > 0 && <>
        <SecTitle>{t('paise.refunds').toUpperCase()}</SecTitle>
        {refunds.map((i) => (
          <div key={i.id} className="box">
            <T>{i.description}</T>
            <div className="btns"><Btn sm onClick={() => run(() => api.decide(sid, i.id, 'done'), { quiet: true })}>{t('paise.sent')}</Btn></div>
          </div>
        ))}
      </>}
     </div>
    </div>
  )
}
