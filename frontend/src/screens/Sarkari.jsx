// Sarkari help: the government scheme finder and the FSSAI registration path.
// The server decides eligibility and steps; these screens only ask, show and read aloud.
import { useEffect, useRef, useState } from 'react'
import { useI18n, useTr } from '../i18n'
import { useStore, useLoad } from '../lib/store'
import { api } from '../lib/api'
import { speak, stopVoice } from '../lib/voice'
import { Sprite, Btn, Num, SecTitle, Empty, Dialog, Sheet, T } from '../components/ui'
import { rupees, shortDate } from '../lib/format'

// Didi's line with a "Listen" button: the same words she says on a call.
function DidiSays({ text, children }) {
  const { t, lang } = useI18n()
  const said = useTr(text || '')
  const [voice, setVoice] = useState('idle')
  const req = useRef(0)
  useEffect(() => stopVoice, [])
  const listen = () => {
    if (voice !== 'idle') { req.current++; stopVoice(); setVoice('idle'); return }
    const mine = ++req.current
    setVoice('loading')
    speak(said, lang, { onStart: () => mine === req.current && setVoice('playing'), onEnd: () => mine === req.current && setVoice('idle') })
  }
  return (
    <Dialog actions={<>
      <Btn sm kind="voice" icon="speaker" onClick={listen}>{voice === 'idle' ? t('aaj.listen') : voice === 'loading' ? t('aaj.voice_loading') : t('aaj.stop')}</Btn>
      {children}
    </>}>{said}</Dialog>
  )
}

// ---------------------------------------------------------------- schemes

const QUICK = {
  yesno: [['yes', 'sch.yes'], ['no', 'sch.no']],
  months: [['0', 'sch.no_shg'], ['6', 'sch.m6'], ['12', 'sch.y1'], ['24', 'sch.y2'], ['60', 'sch.y5']],
  money: [['50000', '₹50,000'], ['200000', '₹2 lakh'], ['500000', '₹5 lakh'], ['1000000', '₹10 lakh']],
}
const STATES = ['Karnataka', 'Maharashtra', 'Tamil Nadu', 'Andhra Pradesh', 'Telangana', 'Kerala', 'Gujarat', 'Rajasthan',
  'Uttar Pradesh', 'Bihar', 'West Bengal', 'Odisha', 'Madhya Pradesh', 'Punjab', 'Haryana', 'Delhi', 'Assam', 'Jharkhand', 'Goa']

function Answer({ field, kind, onSave }) {
  const { t } = useI18n()
  const [v, setV] = useState('')
  const save = (x) => x !== '' && onSave(field, x)
  if (kind === 'state') {
    return (
      <div className="chips wrap">
        {STATES.map((s) => <button key={s} onClick={() => save(s)}>{s}</button>)}
      </div>
    )
  }
  return (
    <div className="stack">
      {QUICK[kind] && (
        <div className="chips wrap">
          {QUICK[kind].map(([val, label]) => <button key={val} onClick={() => save(val)}>{label.startsWith('sch.') ? t(label) : label}</button>)}
        </div>
      )}
      {kind !== 'yesno' && (
        <form className="row" onSubmit={(e) => { e.preventDefault(); save(v) }}>
          <input className="grow" inputMode="numeric" value={v} onChange={(e) => setV(e.target.value)}
            placeholder={kind === 'money' ? t('sch.amount_hint') : kind === 'months' ? t('sch.months_hint') : t('sch.number_hint')} aria-label={t('sch.answer')} />
          <Btn sm type="submit" disabled={!v}>{t('act.save')}</Btn>
        </form>
      )}
    </div>
  )
}

function SchemeCard({ r }) {
  const { t } = useI18n()
  const state = r.eligible ? 'yes' : r.failed_rules.length ? 'no' : 'maybe'
  return (
    <div className={'scheme ' + state}>
      <div className="scheme-medal"><Sprite name={state === 'yes' ? 'coin' : state === 'maybe' ? 'star' : 'shield'} w={40} /></div>
      <div className="grow">
        <div className="scheme-name">{r.name}</div>
        <div className="row" style={{ flexWrap: 'wrap', gap: 6, margin: '4px 0' }}>
          <span className={'chip ' + (state === 'yes' ? 'c-mehendi-solid' : state === 'maybe' ? 'c-haldi' : 'c-grey')}>{t('sch.st_' + state)}</span>
          {r.subsidy_pct > 0 && <span className="chip c-neel">{t('sch.subsidy', { n: r.subsidy_pct })}</span>}
          {r.collateral_free && <span className="chip c-neel">{t('sch.no_collateral')}</span>}
        </div>
        {state === 'no'
          ? <div className="tiny">✗ <T>{r.reasons[0]}</T></div>
          : <>
              <div className="tiny"><b>{t('sch.benefit')}:</b> <T>{r.benefit}</T></div>
              {state === 'yes' && <div className="tiny"><b>{t('sch.how')}:</b> <T>{r.apply}</T></div>}
            </>}
        <div className="tiny muted">{r.source}</div>
      </div>
    </div>
  )
}

const FIELD_LABEL = { age: 'sch.f_age', state: 'sch.f_state', shg_months: 'sch.f_shg', workers: 'sch.f_workers', new_unit: 'sch.f_new',
  loan_need: 'sch.f_loan', project_cost: 'sch.f_project', loan_default: 'sch.f_default', family_income: 'sch.f_income' }

function showValue(k, v, t) {
  if (typeof v === 'boolean') return t(v ? 'sch.yes' : 'sch.no')
  if (['loan_need', 'project_cost', 'family_income'].includes(k)) return rupees(v)
  if (k === 'shg_months') return v ? t('sch.months', { n: v }) : t('sch.no_shg')
  return String(v)
}

export function Schemes() {
  const { t } = useI18n()
  const { sid, run } = useStore()
  const data = useLoad(api.schemes)
  const [edit, setEdit] = useState(null)
  if (!data) return <Empty icon="coin">{t('loading')}</Empty>
  const field = edit || data.next_field
  const ask = field && data.fields[field]
  const save = (f, v) => run(async () => { await api.schemeAnswer(sid, f, v); setEdit(null); return { quiet: true } }, { quiet: true })
  const yes = data.results.filter((r) => r.eligible)
  return (
    <div className="cols">
      <div className="col">
        <div className="scheme-score">
          <Sprite name="gullak" w={64} />
          <div><Num style={{ fontSize: 40 }}>{yes.length} / 7</Num><div className="tiny">{t('sch.score')}</div></div>
        </div>
        {ask
          ? <div className="box stack">
              <DidiSays text={ask.question} />
              <Answer key={field} field={field} kind={ask.kind} onSave={save} />
              {edit && <Btn sm kind="sec" onClick={() => setEdit(null)}>{t('act.close')}</Btn>}
            </div>
          : <DidiSays text={data.say} />}
        {Object.keys(data.profile).length > 0 && <>
          <SecTitle>{t('sch.about_you').toUpperCase()}</SecTitle>
          <div className="box soft facts">
            {Object.entries(data.profile).map(([k, v]) => (
              <button key={k} className="fact" onClick={() => setEdit(k)} aria-label={t('sch.change') + ' ' + t(FIELD_LABEL[k])}>
                <span>{t(FIELD_LABEL[k])}</span><b>{showValue(k, v, t)}</b><span aria-hidden>✎</span>
              </button>
            ))}
          </div>
        </>}
        <div className="tiny muted">{t('sch.note', { v: data.rules_version })}</div>
      </div>
      <div className="col">
        <SecTitle>{t('sch.list').toUpperCase()}</SecTitle>
        <div className="cards">{data.results.map((r) => <SchemeCard key={r.scheme} r={r} />)}</div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- FSSAI

const STEP_ICON = { not_started: 'sun', collecting: 'parcel', documents_ready: 'jar', applied: 'diya', registered: 'star' }
const DOC_ICON = { photo: 'lakshmi', identity_proof: 'shield', kitchen_address_proof: 'stage1', product_list: 'jar' }

function StepPath({ steps, status }) {
  const { t } = useI18n()
  const at = steps.indexOf(status)
  return (
    <ol className="path" aria-label={t('fs.path')}>
      {steps.map((s, i) => {
        const st = i < at || status === 'registered' ? 'done' : i === at ? 'here' : 'locked'
        return (
          <li key={s} className={'stop ' + st} aria-current={st === 'here' ? 'step' : undefined}>
            <div className="stop-node">{st === 'done' ? <Num>✓</Num> : <Sprite name={STEP_ICON[s]} w={28} />}</div>
            <div className="stop-name">{t('fs.s_' + s)}</div>
          </li>
        )
      })}
    </ol>
  )
}

function FormSheet({ rows, onClose }) {
  const { t } = useI18n()
  return (
    <Sheet title={t('fs.sheet')} onClose={onClose}>
      <div className="tiny muted" style={{ marginBottom: 8 }}>{t('fs.sheet_help')}</div>
      <table className="formsheet">
        <tbody>{rows.map((r) => <tr key={r.field}><th>{r.field}</th><td>{r.value}</td></tr>)}</tbody>
      </table>
      <div className="btns"><Btn sm kind="sec" onClick={() => window.print()}>{t('fs.print')}</Btn></div>
    </Sheet>
  )
}

export function Fssai() {
  const { t } = useI18n()
  const { sid, run } = useStore()
  const a = useLoad(api.fssai)
  const [sheet, setSheet] = useState(false)
  const [num, setNum] = useState('')
  const [turn, setTurn] = useState('')
  if (!a) return <Empty icon="star">{t('loading')}</Empty>
  const step = (action, value, have) => run(async () => { await api.fssaiStep(sid, { action, value, have }); return { quiet: true } }, { quiet: true })
  const docsDone = a.document_list.filter((d) => a.documents[d]).length
  return (
    <div className="cols">
      <div className="col">
        <StepPath steps={a.steps} status={a.status} />
        <DidiSays text={a.say}>
          {a.reg_type && <Btn sm kind="sec" onClick={() => setSheet(true)}>{t('fs.sheet')}</Btn>}
        </DidiSays>
        {a.status === 'registered' && (
          <div className="licence">
            <Sprite name="star" w={56} />
            <div><div className="tiny">{t('fs.number')}</div><Num style={{ fontSize: 30 }}>{a.number}</Num></div>
          </div>
        )}
        {!a.reg_type && a.status !== 'registered' && (
          <div className="box stack">
            <div className="board-title">{t('fs.turnover_q')}</div>
            <div className="chips wrap">
              {[['100000', '₹1 lakh'], ['300000', '₹3 lakh'], ['600000', '₹6 lakh'], ['1200000', '₹12 lakh'], ['2000000', '₹20 lakh']].map(([v, l]) =>
                <button key={v} onClick={() => step('turnover', v)}>{l}</button>)}
            </div>
            <form className="row" onSubmit={(e) => { e.preventDefault(); step('turnover', turn) }}>
              <input className="grow" inputMode="numeric" value={turn} onChange={(e) => setTurn(e.target.value)} placeholder={t('sch.amount_hint')} aria-label={t('fs.turnover_q')} />
              <Btn sm type="submit" disabled={!turn}>{t('act.save')}</Btn>
            </form>
            <div className="tiny muted">{t('fs.limit_help')}</div>
          </div>
        )}
        {a.status === 'applied' && (
          <form className="box stack" onSubmit={(e) => { e.preventDefault(); step('registered', num) }}>
            <div className="board-title">{t('fs.got_number')}</div>
            <input inputMode="numeric" maxLength={20} value={num} onChange={(e) => setNum(e.target.value)} placeholder="14 digits" aria-label={t('fs.number')} />
            <Btn type="submit" disabled={num.replace(/\D/g, '').length !== 14}>{t('act.save')}</Btn>
            <div className="tiny muted">{t('fs.applied_on', { date: shortDate(a.applied_on) })}</div>
          </form>
        )}
      </div>
      <div className="col">
        {a.reg_type && a.status !== 'registered' && <>
          <SecTitle right={<Num style={{ fontSize: 20 }}>{docsDone}/{a.document_list.length}</Num>}>{t('fs.docs').toUpperCase()}</SecTitle>
          <div className="slots">
            {a.document_list.map((d) => {
              const have = !!a.documents[d]
              const locked = a.status === 'applied'
              return (
                <button key={d} className={'slot' + (have ? ' have' : '')} aria-pressed={have} disabled={locked}
                  onClick={() => step('document', d, !have)}>
                  <Sprite name={DOC_ICON[d]} w={40} off={!have} />
                  <span>{t('fs.d_' + d)}</span>
                  <b>{have ? '✓' : '+'}</b>
                </button>
              )
            })}
          </div>
          {a.status === 'documents_ready' && <Btn wide kind="gold" onClick={() => step('applied')}>{t('fs.i_applied')}</Btn>}
          <div className="box soft">
            <div className="row"><span className="grow">{t('fs.type')}</span><b>{t(a.reg_type === 'basic' ? 'fs.basic' : 'fs.state')}</b></div>
            <div className="row"><span className="grow">{t('fs.turnover')}</span><Num style={{ fontSize: 20 }}>{rupees(a.turnover)}</Num></div>
            <div className="row"><span className="grow">{t('fs.fee')}</span><Num style={{ fontSize: 20 }}>{a.reg_type === 'basic' ? `₹${a.fee} / ${t('fs.year')}` : '—'}</Num></div>
            <div className="row"><span className="grow">{t('fs.where')}</span><b>{a.portal}</b></div>
          </div>
        </>}
        {a.status === 'registered' && <div className="box soft tiny">{t('fs.unlocks')}</div>}
      </div>
      {sheet && <FormSheet rows={a.sheet} onClose={() => setSheet(false)} />}
    </div>
  )
}
