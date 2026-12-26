// Numbers always go out in the pixel number font; these helpers only shape the text.
export const rupees = (v) => '₹' + Math.round(Number(v) || 0).toLocaleString('en-IN')
export const qty = (v) => (Math.round((Number(v) || 0) * 10) / 10).toString()

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
export function shortDate(iso) {
  if (!iso) return ''
  const d = new Date(iso.length <= 10 ? iso + 'T00:00:00' : iso)
  return `${d.getDate()} ${MONTHS[d.getMonth()]}`
}
export function todayIso() {
  const d = new Date()
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10)
}
export function relDate(iso, t) {
  if (!iso) return ''
  const day = iso.slice(0, 10)
  const today = todayIso()
  const tm = new Date(today + 'T00:00:00'); tm.setDate(tm.getDate() + 1)
  const tomorrow = new Date(tm.getTime() - tm.getTimezoneOffset() * 60000).toISOString().slice(0, 10)
  if (day === today) return t('today')
  if (day === tomorrow) return t('tomorrow')
  return shortDate(day)
}
export const time = (iso) => (iso ? iso.slice(11, 16) : '')
