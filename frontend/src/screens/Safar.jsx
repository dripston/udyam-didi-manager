// Mera Safar: a level path like a game map, her shop today, what the next stop needs, badges.
import { useI18n } from '../i18n'
import { useStore } from '../lib/store'
import { usePrefs } from '../lib/prefs'
import { Sprite, Num, SecTitle, Empty, Face } from '../components/ui'
import { rupees } from '../lib/format'

const BADGE_ICON = { pehla_batch: 'jar', pehla_grahak: 'parcel', rs_1000: 'coin', safety_first: 'shield', fssai: 'star', diye_30: 'diya' }
const MENU = [
  { id: 'schemes', icon: 'gullak' }, { id: 'fssai', icon: 'star' },
  { id: 'shikayat', icon: 'shield' }, { id: 'grahak', icon: 'priya' }, { id: 'products', icon: 'jar_lemon' },
  { id: 'calls', icon: 'speaker' }, { id: 'settings', icon: 'sun' }, { id: 'demo', icon: 'ramesh' },
]

export function LevelNeeds({ game }) {
  const { t } = useI18n()
  const fmt = (k, v) => (k === 'earned' ? rupees(v) : v)
  if (!game.next) return <b>{t('safar.max')}</b>
  return (
    <div className="stack">
      {game.next.needs.map((n) => (
        <div key={n.key} className="need">
          <span>{t('need.' + n.key)}</span>
          <Num style={{ fontSize: 22 }}>{n.key === 'fssai' ? (n.have ? '✓' : '✗') : `${fmt(n.key, n.have)} / ${fmt(n.key, n.need)}`}</Num>
          <div className="xpbar"><span style={{ width: `${Math.round((n.have / n.need) * 100)}%` }} /></div>
        </div>
      ))}
    </div>
  )
}

function LevelPath({ game }) {
  const { t } = useI18n()
  const { avatar } = usePrefs()
  return (
    <ol className="path" aria-label={t('safar.level', { n: game.level })}>
      {game.levels.map((lv) => {
        const state = lv.level < game.level ? 'done' : lv.level === game.level ? 'here' : 'locked'
        return (
          <li key={lv.level} className={'stop ' + state} aria-current={state === 'here' ? 'step' : undefined} title={t('lv.' + lv.key)}>
            <div className="stop-node">
              {state === 'here' ? <Face name={avatar} w={40} bg="var(--haldi)" /> : <Num>{state === 'done' ? '✓' : lv.level}</Num>}
            </div>
            <div className="stop-name">{t('lv.' + lv.key)}</div>
          </li>
        )
      })}
    </ol>
  )
}

export default function Safar({ open }) {
  const { t } = useI18n()
  const { game, overview } = useStore()
  if (!game) return <Empty icon="star">{t('loading')}</Empty>
  return (
    <div className="cols">
      <div className="col">
        <LevelPath game={game} />
        <div className="scene">
          <Sprite name={'stage' + game.stage} w={256} />
          <div style={{ font: '800 20px var(--font-display)', marginTop: 6 }}>{t('lv.' + game.key)}</div>
          <Num style={{ fontSize: 24 }}>LV {game.level} · {game.xp} XP</Num>
        </div>
        <div className="box">
          {game.next && <div style={{ font: '700 16px var(--font-display)', marginBottom: 8 }}>{t('safar.next', { level: t('lv.' + game.next.key) })}</div>}
          <LevelNeeds game={game} />
        </div>
      </div>
      <div className="col">
        <SecTitle>{t('safar.badges').toUpperCase()}</SecTitle>
        <div className="badges">
          {game.badges.map((b) => (
            <div key={b.key} className={'badge' + (b.earned ? '' : ' locked')}>
              <div className="medal"><Sprite name={BADGE_ICON[b.key]} w={48} /></div>
              <b>{t('badge.' + b.key)}</b>
              {!b.earned && b.need > 1 && <Num style={{ fontSize: 16, color: 'var(--ink-3)' }}>{b.key === 'rs_1000' ? rupees(b.have) : b.have}/{b.key === 'rs_1000' ? rupees(b.need) : b.need}</Num>}
            </div>
          ))}
        </div>
        <SecTitle>{t('safar.more').toUpperCase()}</SecTitle>
        <div className="menu">
          {MENU.map((m) => (
            <button key={m.id} onClick={() => open(m.id)}>
              {m.id === 'shikayat' && overview?.open_issues?.length > 0 && <span className="dot" />}
              <Sprite name={m.icon} w={32} />{t('aur.' + m.id)}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}
