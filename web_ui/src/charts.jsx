import React, { useState } from 'react'
import { fmtL, isNum } from './format.js'

// Checked for colour-blind readers; fixed order, never re-assigned on filtering.
export const C = { main: '#0D9488', second: '#EB5E28', third: '#2F54EB', pale: '#A7D8D2' }
const H = 240, P = { l: 62, r: 12, t: 12, b: 26 }

function scale(vals) {
  let max = Math.max(0, ...vals), min = Math.min(0, ...vals)
  if (max === min) max = min + 1
  const raw = (max - min) / 4, mag = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((x) => x * mag).find((x) => x >= raw)
  max = Math.ceil(max / step) * step; min = Math.floor(min / step) * step
  const ticks = []
  for (let t = min; t <= max + step / 2; t += step) ticks.push(t)
  return { ticks, y: (v) => P.t + ((max - v) / (max - min)) * (H - P.t - P.b) }
}

// rows = [{month, <series key>: value}], values in rupees (shown in lakhs) or %.
export function Chart({ rows, series, type = 'bar', unit = 'lakh', half }) {
  const W = half ? 560 : 1100
  const [hover, setHover] = useState(null)
  const val = (r, s) => (isNum(r[s.key]) ? (unit === 'lakh' ? r[s.key] / 1e5 : r[s.key]) : null)
  const { ticks, y } = scale(rows.flatMap((r) => series.map((s) => val(r, s))).filter(isNum))
  const bw = (W - P.l - P.r) / Math.max(rows.length, 1)
  const cx = (i) => P.l + (i + 0.5) * bw
  const fmt = (v) => (!isNum(v) ? '—' : unit === 'lakh' ? fmtL(v) : `${v.toFixed(1)}%`)
  const w = Math.min(26, (bw * 0.76) / series.length)
  const line = (s) => {
    let d = '', on = false
    rows.forEach((r, i) => { const v = val(r, s); if (v === null) { on = false; return } d += `${on ? 'L' : 'M'}${cx(i)},${y(v)}`; on = true })
    return d
  }
  const flip = hover !== null && hover > rows.length / 2
  return (
    <div className="chart-box">
      {series.length > 1 && <div className="legend">{series.map((s) => <span key={s.key}><i style={{ background: s.color }} />{s.label || s.key}</span>)}</div>}
      <div className="plot" onMouseLeave={() => setHover(null)}>
        <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img" aria-label={series.map((s) => s.label || s.key).join(', ') + ' by month'}>
          {ticks.map((t) => <g key={t}><line x1={P.l} x2={W - P.r} y1={y(t)} y2={y(t)} className={Math.abs(t) < 1e-9 ? 'zero' : 'grid'} />
            <text x={P.l - 6} y={y(t) + 4} className="axis" textAnchor="end">{t.toLocaleString('en-IN', { maximumFractionDigits: 1 })}{unit === 'pct' ? '%' : ''}</text></g>)}
          {rows.map((r, i) => <g key={r.month} onMouseEnter={() => setHover(i)}>
            <rect x={P.l + i * bw} y={P.t} width={bw} height={H - P.t - P.b} className={hover === i ? 'hov' : 'hit'} />
            {type === 'bar' && series.map((s, k) => {
              const v = val(r, s)
              return v === null ? null : <rect key={s.key} x={cx(i) + (k - series.length / 2) * w + 1} width={Math.max(w - 2, 1)}
                y={Math.min(y(v), y(0))} height={Math.abs(y(v) - y(0))} rx="2" fill={s.color} />
            })}
            <text x={cx(i)} y={H - 8} className="axis" textAnchor="middle">{r.month}</text></g>)}
          {type === 'line' && series.map((s) => <g key={s.key} pointerEvents="none"><path d={line(s)} fill="none" stroke={s.color} strokeWidth="2" />
            {rows.map((r, i) => { const v = val(r, s); return v === null ? null : <circle key={i} cx={cx(i)} cy={y(v)} r={hover === i ? 5 : 3.5} fill={s.color} stroke="#fff" strokeWidth="1.5" /> })}</g>)}
        </svg>
        {hover !== null && rows[hover] && (
          <div className="tip" style={flip ? { right: `${100 - (cx(hover) / W) * 100 + 4}%` } : { left: `${(cx(hover) / W) * 100 + 4}%` }}>
            <b>{rows[hover].month}</b>{series.map((s) => <div key={s.key}><i style={{ background: s.color }} />{s.label || s.key}: {fmt(val(rows[hover], s))}</div>)}
          </div>)}
      </div>
    </div>)
}
