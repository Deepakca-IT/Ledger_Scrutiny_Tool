// Number formatting, Indian style (same rules as the Streamlit page).
const inr2 = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const inr0 = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 })

export const isNum = (v) => typeof v === 'number' && Number.isFinite(v)

export function amt(v, dp = 2) {
  if (!isNum(v) || Math.abs(v) < 0.005) return ''
  return (dp ? inr2 : inr0).format(v)
}

// Tile figure: amounts in ₹ lakhs, % to one decimal, days whole.
export function tileVal(kind, v) {
  if (!isNum(v)) return '—'
  if (kind === 'pct') return `${v.toFixed(1)}%`
  if (kind === 'days') return `${v.toFixed(0)} days`
  return `₹ ${inr2.format(v / 1e5)} L`
}

// Change against a comparison: % for amounts, points for margins, days.
export function change(kind, cur, prev) {
  if (!isNum(cur) || !isNum(prev)) return null
  const d = cur - prev
  if (kind === 'pct') return { text: `${d >= 0 ? '+' : ''}${d.toFixed(1)} pts`, up: d >= 0 }
  if (kind === 'days') return { text: `${d >= 0 ? '+' : ''}${d.toFixed(0)} days`, up: d >= 0 }
  if (!prev) return null
  return { text: `${d >= 0 ? '▲' : '▼'} ${Math.abs((d / Math.abs(prev)) * 100).toFixed(1)}%`, up: d >= 0 }
}

export const lakhs = (v) => (isNum(v) ? v / 1e5 : 0)
export const fmtL = (v) => `₹ ${inr2.format(v)} L`

// Amount that always shows, 0.00 included; negative with a minus sign.
export const money = (v) => (isNum(v) ? inr2.format(v) : '')
export const rs = (v) => (isNum(v) ? (v < 0 ? `₹ -${inr2.format(-v)}` : `₹ ${inr2.format(v)}`) : '—')
export const int = (v) => (isNum(v) ? inr0.format(v) : '')
export const words = (q) => q.toLowerCase().split(/\s+/).filter(Boolean)
