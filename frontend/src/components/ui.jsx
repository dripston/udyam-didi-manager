import { useI18n, Tr } from '../i18n'
import { useStore } from '../lib/store'
import { sprite, faceFor } from '../lib/sprites'
import { rupees } from '../lib/format'

export function Sprite({ name, w, off, style, alt = '' }) {
  return (
    <span className={'sprite' + (off ? ' off' : '')} style={{ width: w, ...style }}>
      <img src={sprite(name)} alt={alt} draggable="false" />
    </span>
  )
}

export function Face({ name, phone, w = 40, bg }) {
  const picked = useStore()?.faces?.[phone]       // the seller can choose a customer's face
  return (
    <span className="portrait-box" style={bg ? { background: bg } : undefined}>
      <Sprite name={name || picked || faceFor(phone || 'x')} w={w} />
    </span>
  )
}

export const Num = ({ children, style, className = '' }) => <span className={'num ' + className} style={style}>{children}</span>
export const Money = ({ v, style }) => <Num style={style}>{rupees(v)}</Num>

export function Btn({ kind = '', sm, wide, icon, children, ...rest }) {
  return (
    <button className={`pbtn ${kind} ${sm ? 'sm' : ''} ${wide ? 'wide' : ''}`} {...rest}>
      {icon && <Sprite name={icon} w={24} />}
      {children}
    </button>
  )
}

// Didi speaking: the RPG dialog box
export function Dialog({ children, tone, actions }) {
  const { t } = useI18n()
  return (
    <div className={'dialog' + (tone === 'warn' ? ' warn' : '')}>
      <div className="portrait"><Sprite name="didi" w={48} /></div>
      <div>
        <div className="who">{t('aaj.didi_says').toUpperCase()}</div>
        <div className="txt">{children}</div>
        {actions && <div className="btns">{actions}</div>}
      </div>
    </div>
  )
}

export function Sheet({ title, onClose, children }) {
  const { t } = useI18n()
  return (
    <div className="scrim" onClick={onClose}>
      <div className="sheet" onClick={(e) => e.stopPropagation()} role="dialog" aria-label={title}>
        <div className="sheet-head">
          <div className="h-title grow">{title}</div>
          <button className="x" onClick={onClose} aria-label={t('act.close')}>X</button>
        </div>
        {children}
      </div>
    </div>
  )
}

const ORDER_CHIP = { confirmed: 'c-neel', packed: 'c-haldi', delivered: 'c-mehendi', cancelled: 'c-strike' }
const PAY_CHIP = { unpaid: 'c-outline', claimed: 'c-claimed', paid: 'c-mehendi-solid', refunded: 'c-neel' }
const BATCH_CHIP = { active: 'c-mehendi', hold: 'c-mirchi-solid', recalled: 'c-mirchi-out', expired: 'c-grey', used: 'c-grey' }
export function StatusChip({ kind, value }) {
  const { t } = useI18n()
  const map = kind === 'pay' ? PAY_CHIP : kind === 'batch' ? BATCH_CHIP : ORDER_CHIP
  return <span className={'chip ' + (map[value] || 'c-grey')}>{t('st.' + value)}</span>
}

export function Empty({ icon = 'star', children }) {
  return <div className="empty-state"><Sprite name={icon} w={72} /><div>{children}</div></div>
}

export function SecTitle({ children, right }) {
  return <div className="sec-title"><span className="grow">{children}</span>{right}</div>
}

// Server text (English) shown in her language.
export const T = Tr
