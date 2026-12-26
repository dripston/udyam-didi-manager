// Aaj: the game world at a glance. Her shop and level, four tiles, today's quests, Didi.
// Kept deliberately light: details live on their own tabs.
import { useState } from 'react'
import { useI18n } from '../i18n'
import { useStore } from '../lib/store'
import { useLayout } from '../lib/layout'
import { usePrefs } from '../lib/prefs'
import { Sprite, Face, Num, Empty, Dialog, Sheet, T } from '../components/ui'
import { HealthCard, BatchForm, IssueActions } from '../components/forms'
import { Quest, Briefing } from './Aaj'
import { JarBar } from './Maal'
import { productSprite } from '../lib/sprites'
import { rupees } from '../lib/format'

function World({ game, overview }) {
  const { t } = useI18n()
  const { avatar } = usePrefs()
  const lit = game.streak.filter((d) => d.lit).length
  return (
    <section className="world">
      <div className="world-scene"><Sprite name={'stage' + game.stage} w={384} /></div>
      <div className="world-info">
        <div className="row">
          <Face name={avatar} w={80} bg="var(--haldi-soft)" />
          <div className="grow">
            <div className="world-name">{t('hud.ji', { name: overview.seller.name })}</div>
            <span className="lv">LV {game.level}</span> <span className="world-lv">{t('lv.' + game.key)}</span>
          </div>
        </div>
        <div className="xpbar big-xp"><span style={{ width: Math.round(game.progress * 100) + '%' }} /><small>{game.xp} XP{game.next ? ` → LV ${game.next.level}` : ''}</small></div>
        <div className="diyas" title={t('hud.streak')}>
          {game.streak.map((d) => <Sprite key={d.date} name="diya" w={24} off={!d.lit} alt={d.lit ? '✓' : ''} />)}
          <Num className="diya-count">{lit}/7</Num>
        </div>
      </div>
    </section>
  )
}

function Tile({ icon, value, label, tone, onClick }) {
  return (
    <button className={'tile ' + (tone || '')} onClick={onClick}>
      <Sprite name={icon} w={40} />
      <span><Num className="tile-v">{value}</Num><span className="tile-l">{label}</span></span>
    </button>
  )
}

export default function Dashboard() {
  const { t } = useI18n()
  const { overview, game } = useStore()
  const { go } = useLayout()
  const [batch, setBatch] = useState(null)
  const [issue, setIssue] = useState(null)
  if (!game || !overview) return <Empty icon="sun">{t('loading')}</Empty>
  const health = overview.open_issues.filter((i) => i.type === 'health')
  const open = game.quests.filter((q) => !q.done)
  const done = game.quests.filter((q) => q.done)
  const claimed = overview.pending_payments.filter((p) => p.payment_status === 'claimed').length
  const low = overview.stock.filter((s) => s.days_left != null && s.days_left < 5).length
  const alerts = overview.open_issues.length + low
  const fullIssue = issue && overview.open_issues.find((i) => i.id === issue.id)
  const pct = game.quests.length ? Math.round((done.length / game.quests.length) * 100) : 100
  return (
    <div className="dash">
      {health.map((i) => <HealthCard key={i.id} issue={i} />)}
      <div className="dash-top">
        <World game={game} overview={overview} />
        <div className="dash-didi"><Briefing /></div>
      </div>
      <div className="tiles">
        <Tile icon="coin" value={rupees(overview.earned_week)} label={t('paise.week')} onClick={() => go('paise')} />
        <Tile icon="parcel" value={overview.to_pack.length} label={t('dash.to_pack')} onClick={() => go('orders')} />
        <Tile icon="gullak" value={claimed} label={t('dash.upi')} tone={claimed ? 'warn' : ''} onClick={() => go('paise')} />
        <Tile icon="warn" value={alerts} label={t('dash.alerts')} tone={health.length || low ? 'bad' : alerts ? 'warn' : ''}
          onClick={() => (overview.open_issues.length ? go('safar', 'shikayat') : go('maal'))} />
      </div>
      <div className="dash-main">
        <section className="board-wrap">
          <div className="board-head">
            <span className="board-title grow">{t('aaj.quests')}</span>
            <Num className="board-n">{done.length}/{game.quests.length}</Num>
          </div>
          <div className="xpbar quest-bar"><span style={{ width: pct + '%' }} /></div>
          {game.quests.length === 0 && <Empty icon="sun">{t('aaj.nothing')}</Empty>}
          {open.length === 0 && done.length > 0 && <Dialog>{t('aaj.all_done')}</Dialog>}
          <div className="qlist">
            {open.map((q, i) => <Quest key={'o' + i + q.kind + (q.id || q.product)} q={q} onBatch={setBatch} onIssue={setIssue} />)}
            {done.map((q, i) => <Quest key={'d' + i + q.kind + (q.id || q.product)} q={q} />)}
          </div>
        </section>
        <aside className="dash-side">
          <button className="box stockmini" onClick={() => go('maal')}>
            <span className="board-title">{t('maal.health')}</span>
            {overview.stock.map((p) => (
              <span key={p.product} className="row">
                <Sprite name={productSprite(p.product)} w={24} />
                <JarBar days={p.days_left} />
                <Num style={{ fontSize: 20, marginLeft: 'auto' }}>{p.days_left == null ? '–' : Math.floor(p.days_left)}</Num>
              </span>
            ))}
          </button>
        </aside>
      </div>
      {batch && <BatchForm product={batch.product} qty={batch.qty} onClose={() => setBatch(null)} />}
      {fullIssue && (
        <Sheet title={t('q.issue', { customer: fullIssue.customer || '?' })} onClose={() => setIssue(null)}>
          <p><T>{fullIssue.description}</T></p>
          <IssueActions issue={fullIssue} onDone={() => setIssue(null)} />
        </Sheet>
      )}
    </div>
  )
}
