// The less-used screens under Mera Safar: Shikayat, Grahak, Products, Calls, Settings.
import { useState } from 'react'
import { useI18n, Tr, LANGS } from '../i18n'
import { useStore, useLoad } from '../lib/store'
import { usePrefs } from '../lib/prefs'
import { api } from '../lib/api'
import { Sprite, Btn, Money, Num, SecTitle, Face, Empty, Sheet, T } from '../components/ui'
import { IssueActions, HealthCard } from '../components/forms'
import { SELLER_FACES, productSprite } from '../lib/sprites'
import { rupees, relDate, shortDate, time, todayIso } from '../lib/format'

const DECISION = { discard_batch: 'aaj.batch_bad', release_batch: 'aaj.batch_ok', refund: 'aaj.refund', resend: 'aaj.resend',
  reject: 'aaj.reject', approve: 'act.approve', done: 'act.done' }
// "batch: discard_batch; customer: refund" or "refund: <what was said>" -> her words
function Resolution({ text }) {
  const { t } = useI18n()
  const health = text.match(/^batch: (\S+); customer: (\S+)$/)
  if (health) return <>{[health[1], health[2]].filter((d) => DECISION[d]).map((d) => t(DECISION[d])).join(' · ')}</>
  const [d, ...rest] = text.split(': ')
  return <>{DECISION[d] ? t(DECISION[d]) : d}{rest.length ? <> · <T>{rest.join(': ')}</T></> : null}</>
}

export function Shikayat() {
  const { t } = useI18n()
  const issues = useLoad((s) => api.issues(s))
  if (!issues) return <Empty icon="shield">{t('loading')}</Empty>
  if (issues.length === 0) return <Empty icon="shield">{t('shik.empty')}</Empty>
  const label = { bulk_approval: 'shik.bulk', refund_due: 'shik.refund_due', complaint: 'shik.complaint', health: 'shik.health' }
  return (
    <div className="stack">
      {issues.map((i) => i.status === 'open' && i.type === 'health' ? <HealthCard key={i.id} issue={i} /> : (
        <div key={i.id} className="box" style={i.status !== 'open' ? { opacity: 0.7, boxShadow: 'none' } : undefined}>
          <div className="row">
            <span className={'chip ' + (i.type === 'health' ? 'c-mirchi-solid' : i.status === 'open' ? 'c-amchur' : 'c-grey')}>{t(label[i.type] || 'shik.complaint')}</span>
            <span className={'chip ' + (i.status === 'open' ? 'c-neel' : 'c-grey')}>{t('st.' + i.status)}</span>
            <span className="grow" /><Num style={{ fontSize: 18, color: 'var(--ink-3)' }}>{relDate(i.created_at, t)}</Num>
          </div>
          <div style={{ marginTop: 6 }}><b>{i.customer || ''}</b> <T>{i.description}</T></div>
          {i.status === 'open' ? <IssueActions issue={i} /> : i.resolution && <div className="tiny muted">✓ <Resolution text={i.resolution} /></div>}
        </div>
      ))}
    </div>
  )
}

const CUSTOMER_FACES = ['priya', 'sunita', 'kamla', 'mohan', 'ramesh', 'hari', 'arjun']

// Faces come from the phone number until she picks the one that looks like this customer.
function FacePick({ c }) {
  const { t } = useI18n()
  const { sid, run, faces } = useStore()
  const current = faces[c.phone]
  const pick = (f) => run(async () => { await api.setFace(sid, c.id, f === current ? null : f); return { quiet: true } }, { quiet: true })
  return (
    <div style={{ marginBottom: 10 }}>
      <div className="tiny muted">{t('grahak.pick_face')}</div>
      <div className="facepick">
        {CUSTOMER_FACES.map((f) => (
          <button key={f} aria-pressed={current === f} aria-label={t('grahak.face_n', { n: CUSTOMER_FACES.indexOf(f) + 1 })} onClick={() => pick(f)}>
            <Face name={f} w={40} />
          </button>
        ))}
      </div>
    </div>
  )
}

function Thread({ c, onClose }) {
  const { t } = useI18n()
  const msgs = useLoad((s) => api.messages(s, c.id), [c.id])
  return (
    <Sheet title={c.name || c.phone} onClose={onClose}>
      <FacePick c={c} />
      {!msgs ? t('loading') : msgs.length === 0 ? <div className="muted">{t('grahak.no_msgs')}</div> : (
        <div className="chat">
          {msgs.map((m) => (
            <div key={m.id} className={`bub ${m.direction} ${m.kind === 'recall' ? 'recall' : m.kind !== 'chat' ? 'notice' : ''}`}>
              {m.text}<span className="t">{relDate(m.created_at, t)} {time(m.created_at)}</span>
            </div>
          ))}
        </div>
      )}
    </Sheet>
  )
}

export function Grahak() {
  const { t } = useI18n()
  const list = useLoad(api.customers)
  const [open, setOpen] = useState(null)
  if (!list) return <Empty icon="priya">{t('loading')}</Empty>
  return (
    <div className="cards">
      {list.map((c) => (
        <div key={c.id} className="order" style={{ cursor: 'pointer' }} onClick={() => setOpen(c)}>
          <Face phone={c.phone} />
          <div>
            <div className="who">{c.name || c.phone}</div>
            <div className="what">{t('grahak.orders', { n: c.orders })}{c.last_order && <> · {t('grahak.last', { date: relDate(c.last_order, t) })}</>}</div>
          </div>
          <div className="amt"><Money v={c.spent} /></div>
        </div>
      ))}
      {open && <Thread c={open} onClose={() => setOpen(null)} />}
    </div>
  )
}

function ListingSheet({ product, onClose }) {
  const { t } = useI18n()
  const { sid, say } = useStore()
  const [platform, setPlatform] = useState('meesho')
  const [language, setLanguage] = useState('Hindi')
  const [out, setOut] = useState(null)
  const [busy, setBusy] = useState(false)
  const make = async () => {
    setBusy(true)
    try { setOut(await api.listing(sid, { product: product.name, platform, language })) }
    catch (e) { say(e.message, 'warn') }
    setBusy(false)
  }
  return (
    <Sheet title={t('prod.listing')} onClose={onClose}>
      <label className="f">{t('prod.platform')}</label>
      <select value={platform} onChange={(e) => setPlatform(e.target.value)}>
        {[['meesho', 'Meesho'], ['esaras', 'e-Saras'], ['ondc', 'ONDC'], ['whatsapp', 'WhatsApp']].map(([v, n]) => <option key={v} value={v}>{n}</option>)}
      </select>
      <label className="f">{t('prod.language')}</label>
      <select value={language} onChange={(e) => setLanguage(e.target.value)}>
        {['English', 'Hindi', 'Bengali', 'Gujarati', 'Kannada', 'Malayalam', 'Marathi', 'Odia', 'Punjabi', 'Tamil', 'Telugu'].map((l) => <option key={l}>{l}</option>)}
      </select>
      <div className="btns"><Btn onClick={make} disabled={busy}>{busy ? t('prod.writing') : t('prod.make')}</Btn></div>
      {out && <ListingView l={out.listing} />}
    </Sheet>
  )
}

function ListingView({ l }) {
  if (!l) return null
  const list = (x) => (Array.isArray(x) ? x : x ? [x] : [])
  return (
    <div className="box" style={{ marginTop: 10 }}>
      <div style={{ font: '700 18px var(--font-display)' }}>{l.title}</div>
      <ul style={{ margin: '6px 0', paddingLeft: 20 }}>{list(l.bullets).map((b, i) => <li key={i}>{b}</li>)}</ul>
      <p style={{ margin: '6px 0' }}>{l.description}</p>
      <div className="row" style={{ flexWrap: 'wrap', gap: 4 }}>{list(l.search_keywords).map((k, i) => <span key={i} className="chip c-grey">{k}</span>)}</div>
      {list(l.photo_tips).length > 0 && <ul className="tiny muted" style={{ paddingLeft: 20 }}>{list(l.photo_tips).map((b, i) => <li key={i}>📷 {b}</li>)}</ul>}
    </div>
  )
}

// What every pack must carry, laid out like a printed label.
function PackLabel({ l }) {
  return (
    <div className="box" style={{ fontFamily: 'ui-monospace,monospace', fontSize: 14, lineHeight: 1.5 }}>
      <div style={{ font: '800 20px var(--font-display)', textAlign: 'center' }}>{l.product}</div>
      <div style={{ textAlign: 'center' }}>{l.maker} · {l.address}</div>
      <hr />
      <div><b>Ingredients:</b> {l.ingredients}</div>
      <div><b>Allergens:</b> {l.allergens || '-'}</div>
      <div><b>Batch:</b> {l.batch || '-'} · <b>Made:</b> {shortDate(l.made_on)} · <b>Best before:</b> {shortDate(l.best_before)}</div>
      <div><b>MRP:</b> {l.packs.map((k) => `${k.label} ${rupees(k.mrp)}`).join(' · ')}</div>
      <div>{l.storage}</div>
      <div><b>FSSAI Lic. No.</b> {l.fssai || '—'}</div>
    </div>
  )
}

function LabelSheet({ product, onClose }) {
  const { t } = useI18n()
  const label = useLoad((s) => api.label(s, product.name), [product.name])
  return (
    <Sheet title={t('prod.label')} onClose={onClose}>
      {!label ? t('loading') : <PackLabel l={label} />}
    </Sheet>
  )
}

export function Products() {
  const { t } = useI18n()
  const list = useLoad(api.products)
  const [sheet, setSheet] = useState(null)
  if (!list) return <Empty icon="jar">{t('loading')}</Empty>
  return (
    <div className="stack">
    <div><Btn icon="jar" onClick={() => setSheet({ kind: 'add' })}>{t('prod.add')}</Btn></div>
    <div className="cards">
      {list.map((p) => (
        <div key={p.id} className="box" style={!p.active ? { opacity: 0.6 } : undefined}>
          <div className="row"><Sprite name={productSprite(p.name)} w={48} /><div className="grow"><div className="h-title" style={{ margin: 0 }}><Tr>{p.name}</Tr></div><div className="tiny muted">{t('prod.shelf', { n: p.shelf_life_days })}</div></div></div>
          <SecTitle>{t('prod.prices').toUpperCase()}</SecTitle>
          <div className="row" style={{ flexWrap: 'wrap' }}>
            {p.skus.filter((s) => s.active).map((s) => (
              <button key={s.id} className="chip pricechip" onClick={() => setSheet({ kind: 'price', p, s })} aria-label={t('prod.change_price') + ' ' + s.label}>
                {s.label} <Num style={{ fontSize: 20 }}>{rupees(s.price)}</Num> ✎
              </button>
            ))}
          </div>
          {p.ingredients && <div className="tiny" style={{ marginTop: 6 }}><b>{t('prod.ingredients')}:</b> <T>{p.ingredients}</T></div>}
          {p.allergens && <div className="tiny"><b>{t('prod.allergens')}:</b> <T>{p.allergens}</T></div>}
          <div className="btns">
            <Btn sm onClick={() => setSheet({ kind: 'listing', p })}>{t('prod.listing')}</Btn>
            <Btn sm kind="sec" onClick={() => setSheet({ kind: 'label', p })}>{t('prod.label')}</Btn>
          </div>
        </div>
      ))}
      {sheet?.kind === 'listing' && <ListingSheet product={sheet.p} onClose={() => setSheet(null)} />}
      {sheet?.kind === 'label' && <LabelSheet product={sheet.p} onClose={() => setSheet(null)} />}
      {sheet?.kind === 'price' && <PriceSheet p={sheet.p} s={sheet.s} onClose={() => setSheet(null)} />}
      {sheet?.kind === 'add' && <AddProductSheet onClose={() => setSheet(null)} />}
    </div>
    </div>
  )
}

function PriceSheet({ p, s, onClose }) {
  const { t } = useI18n()
  const { sid, run } = useStore()
  const [price, setPrice] = useState(s.price)
  const [min, setMin] = useState(s.min_price)
  const save = (e) => {
    e.preventDefault()
    run(async () => { const r = await api.price(sid, { product: p.name, pack: s.label, price: +price, min_price: +min }); onClose(); return r })
  }
  return (
    <Sheet title={`${p.name} ${s.label}`} onClose={onClose}>
      <form className="stack" onSubmit={save}>
        <label className="f" htmlFor="pr">{t('prod.price')}</label>
        <input id="pr" type="number" inputMode="numeric" min="1" value={price} onChange={(e) => setPrice(e.target.value)} />
        <label className="f" htmlFor="mn">{t('prod.lowest')}</label>
        <input id="mn" type="number" inputMode="numeric" min="1" value={min} onChange={(e) => setMin(e.target.value)} />
        <div className="tiny muted">{t('prod.lowest_help')}</div>
        <Btn wide type="submit">{t('act.save')}</Btn>
      </form>
    </Sheet>
  )
}

function AddProductSheet({ onClose }) {
  const { t } = useI18n()
  const { sid, run } = useStore()
  const [f, setF] = useState({ product: '', pack: '500g', pack_qty: 0.5, price: '', shelf_life_days: 180 })
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  const save = (e) => {
    e.preventDefault()
    run(async () => {
      const r = await api.addProduct(sid, { ...f, pack_qty: +f.pack_qty, price: +f.price, shelf_life_days: +f.shelf_life_days })
      onClose(); return r
    })
  }
  return (
    <Sheet title={t('prod.add')} onClose={onClose}>
      <form className="stack" onSubmit={save}>
        <label className="f" htmlFor="ap">{t('prod.name')}</label>
        <input id="ap" required value={f.product} onChange={set('product')} />
        <div className="row">
          <div className="grow"><label className="f" htmlFor="pk">{t('prod.pack')}</label><input id="pk" required value={f.pack} onChange={set('pack')} /></div>
          <div className="grow"><label className="f" htmlFor="pq">{t('prod.kg')}</label><input id="pq" type="number" step="0.05" min="0.05" required value={f.pack_qty} onChange={set('pack_qty')} /></div>
        </div>
        <div className="row">
          <div className="grow"><label className="f" htmlFor="pp">{t('prod.price')}</label><input id="pp" type="number" min="1" required value={f.price} onChange={set('price')} /></div>
          <div className="grow"><label className="f" htmlFor="sl">{t('prod.shelf_days')}</label><input id="sl" type="number" min="1" required value={f.shelf_life_days} onChange={set('shelf_life_days')} /></div>
        </div>
        <div className="tiny muted">{t('prod.dry_only')}</div>
        <Btn wide type="submit">{t('act.save')}</Btn>
      </form>
    </Sheet>
  )
}

function Transcript({ raw }) {
  let lines = []
  try { lines = JSON.parse(raw || '[]') } catch { /* not JSON */ }
  if (!Array.isArray(lines) || !lines.length) return null
  return (
    <div className="transcript">
      {lines.map((l, i) => {
        const who = l.role || l.speaker || ''
        const text = l.content || l.text || l.message || ''
        return <div key={i}><b>{/agent|assistant|bot/i.test(who) ? 'Didi' : '👤'}:</b> {text}</div>
      })}
    </div>
  )
}

export function Calls() {
  const { t } = useI18n()
  const calls = useLoad(api.calls)
  const [open, setOpen] = useState(null)
  if (!calls) return <Empty icon="speaker">{t('loading')}</Empty>
  if (calls.length === 0) return <Empty icon="speaker">{t('calls.empty')}</Empty>
  return (
    <div className="stack">
      {calls.map((c) => (
        <div key={c.id} className="box" role="button" tabIndex={0} aria-expanded={open === c.id}
          onClick={() => setOpen(open === c.id ? null : c.id)} onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), setOpen(open === c.id ? null : c.id))} style={{ cursor: 'pointer' }}>
          <div className="row">
            <Sprite name={c.kind === 'urgent' ? 'warn' : 'speaker'} w={32} />
            <div className="grow"><b>{t('calls.kind.' + c.kind) || c.kind}</b><div className="tiny muted">{relDate(c.created_at, t)} {time(c.created_at)}</div></div>
            <span className="chip c-grey">{t("call.st." + c.status) === "call.st." + c.status ? c.status : t("call.st." + c.status)}</span>
            {c.duration ? <Num style={{ fontSize: 20 }}>{Math.round(c.duration)}s</Num> : null}
          </div>
          {c.summary && <div className="tiny" style={{ marginTop: 6 }}><T>{c.summary}</T></div>}
          {open === c.id && <><SecTitle>{t('calls.transcript').toUpperCase()}</SecTitle><Transcript raw={c.transcript} /></>}
        </div>
      ))}
    </div>
  )
}

function SettingRow({ label, field, value, type = 'text', placeholder }) {
  const { t } = useI18n()
  const { sid, run } = useStore()
  const [v, setV] = useState(value || '')
  const id = 'set-' + field
  const changed = v !== (value || '')
  return (
    <form className="setrow" onSubmit={(e) => { e.preventDefault(); run(() => api.profile(sid, field, v)) }}>
      <label htmlFor={id}>{label}</label>
      <input id={id} type={type} value={v} placeholder={placeholder} onChange={(e) => setV(e.target.value)} />
      <Btn sm type="submit" disabled={!changed}>{t('act.save')}</Btn>
    </form>
  )
}

function Pause({ seller }) {
  const { t } = useI18n()
  const { sid, run } = useStore()
  const paused = seller.paused_until && seller.paused_until >= todayIso()
  return (
    <div className="box">
      <div className="board-title">{t('set.orders')}</div>
      {paused
        ? <>
            <div className="tiny">{t('set.paused_until', { date: shortDate(seller.paused_until) })}</div>
            <div className="btns"><Btn sm onClick={() => run(() => api.availability(sid, 'resume'))}>{t('set.resume')}</Btn></div>
          </>
        : <>
            <div className="tiny muted">{t('set.pause_help')}</div>
            <div className="btns">
              {[1, 3, 7].map((d) => <Btn key={d} sm kind="sec" onClick={() => run(() => api.availability(sid, 'pause', d))}>{t('set.pause_n', { n: d })}</Btn>)}
            </div>
          </>}
    </div>
  )
}

// Her own Telegram shop: one link customers open to order with buttons.
function ShopLink({ sid }) {
  const { t } = useI18n()
  const links = useLoad(() => api.shopLinks(sid), [sid])
  const [copied, setCopied] = useState(false)
  const url = links?.telegram
  if (!url) return null
  const copy = async () => { try { await navigator.clipboard.writeText(url); setCopied(true); setTimeout(() => setCopied(false), 1500) } catch { /* no clipboard */ } }
  const share = () => navigator.share ? navigator.share({ title: t('set.tg_title'), text: t('set.tg_share'), url }).catch(() => {}) : copy()
  return (
    <div className="box stack">
      <div className="board-title">{t('set.tg_title')}</div>
      <div className="tiny muted">{t('set.tg_help')}</div>
      <code className="linkbox">{url}</code>
      <div className="btns">
        <Btn sm onClick={share}>{t('set.tg_share_btn')}</Btn>
        <Btn sm kind="sec" onClick={copy}>{copied ? '✓' : t('set.tg_copy')}</Btn>
        <a className="pbtn sec sm" href={url} target="_blank" rel="noreferrer">{t('set.tg_open')}</a>
      </div>
    </div>
  )
}

export function Settings() {
  const { t } = useI18n()
  const { sid, setSid, lang, setLang, avatar, setAvatar } = usePrefs()
  const { overview } = useStore()
  const s = overview?.seller
  return (
    <div className="cols">
      <div className="col">
        <label className="f">{t('set.language')}</label>
        <div className="chips" style={{ flexWrap: 'wrap' }}>
          {LANGS.map((l) => <button key={l.code} className={lang === l.code ? 'on' : ''} onClick={() => setLang(l.code)} lang={l.code.slice(0, 2)} style={l.font ? { fontFamily: `"${l.font}", var(--font-display)` } : undefined}>{l.name}</button>)}
        </div>
        <label className="f">{t('set.avatar')}</label>
        <div className="facepick">
          {SELLER_FACES.map((f, i) => <button key={f} aria-pressed={avatar === f} aria-label={t('grahak.face_n', { n: i + 1 })} onClick={() => setAvatar(f)}><Face name={f} /></button>)}
        </div>
        <div className="btns">
          <a className="pbtn sm" href="#/demo">🛒 {t('hud.demo')}</a>
          <Btn sm kind="sec" onClick={() => { setSid(''); window.location.hash = '#/welcome' }}>⏻ {t('hud.logout')}</Btn>
        </div>
        {sid && <ShopLink sid={sid} />}
        {s && <Pause seller={s} />}
      </div>
      {s && (
        <div className="col box stack" key={s.id}>
          <div className="board-title">{t('set.shop')}</div>
          <SettingRow label={t('set.call_time')} field="call_time" type="time" value={s.call_time} />
          <SettingRow label={t('set.upi')} field="upi_id" value={s.upi_id} placeholder="name@bank" />
          <SettingRow label={t('set.fssai')} field="fssai_number" value={s.fssai_number} />
          <SettingRow label={t('set.delivery')} field="delivery_note" value={s.delivery_note} />
          <div className="tiny muted">{t('set.voice_help')}</div>
        </div>
      )}
    </div>
  )
}
