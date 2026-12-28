import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { amt, int, isNum, money, words } from './format.js'
import { download } from './api.js'
import { Icon } from './icons.jsx'
import { Act, useApp } from './ui.jsx'

// The one table of the app: search, sort, filter per column, drag the column edges,
// full screen, Excel of the rows shown. It draws only the rows on screen.
const NUMERIC = new Set(['money', 'money0', 'num', 'pct'])
const ROW = 28          // = td height in styles.css
export function show(kind, v) {
  if (kind === 'money') return amt(v)
  if (kind === 'money0') return isNum(v) ? money(v) : v
  if (kind === 'num') return isNum(v) ? int(v) : v
  if (kind === 'pct') return isNum(v) ? `${v.toFixed(1)}%` : ''
  return v
}
const get = (c, r) => (c.get ? c.get(r) : r[c.key])
const textOf = (c, r) => String((c.text ? c.text(r) : show(c.kind, get(c, r))) ?? '').trim()

// {columns, rows} from the server -> props for Grid
export function fromTbl(t, label = (k) => k.replace(/^\$/, '')) {
  return {
    cols: t.columns.map((c, i) => ({ key: c.key, label: label(c.key), kind: c.kind, get: (r) => r.v[i] })),
    rows: t.rows.map((v, i) => ({ i, v })), rowKey: (r) => r.i,
    rowCls: t.cls ? (r) => t.cls[r.i] : undefined,
    cellCls: t.cell_cls ? (r, c) => (t.cell_cols.includes(c.key) ? t.cell_cls[r.i] : '') : undefined,
  }
}

// ── Full screen: the same box is stretched over the window, so nothing in it is lost ──
function useFull(ref) {
  const [full, setFull] = useState(false)
  const [, redraw] = useState(0)
  useEffect(() => {
    if (!full) return
    const page = document.documentElement, was = page.style.overflow
    page.style.overflow = 'hidden'
    const key = (e) => {
      if (e.key !== 'Escape' || document.querySelector('.pick-pop')) return       // an open list closes first
      const top = [...document.querySelectorAll('.modal')].at(-1)
      if (top && !top.contains(ref.current)) return                               // so does a pop-up
      e.stopImmediatePropagation(); setFull(false)
    }
    const size = () => redraw((n) => n + 1)
    window.addEventListener('keydown', key, true); window.addEventListener('resize', size)
    return () => { page.style.overflow = was; window.removeEventListener('keydown', key, true); window.removeEventListener('resize', size) }
  }, [full])
  return [full, setFull]
}
const FullBtn = ({ full, set }) => (
  <button type="button" className="btn slim" onClick={() => set(!full)} title={full ? 'Back to the page (Esc)' : 'See this table in full screen'}>
    <Icon name={full ? 'shrink' : 'expand'} size={15} /> {full ? 'Close full screen' : 'Full screen'}</button>)

// The heading a table stands under, for full screen and the Excel file.
function titleOf(el) {
  const first = (x) => x?.childNodes[0]?.textContent.trim()
  if (el?.previousElementSibling?.tagName === 'H3') return first(el.previousElementSibling)
  const chk = el?.closest('.chk')?.querySelector('button b')
  if (chk) return chk.textContent.trim()
  const card = el?.closest('.card, .modal')
  const tab = card?.querySelector('.tabs .on')?.textContent.replace(/\s*\(\d+\)$/, '')
  return first(card?.querySelector('h2')) || tab || document.querySelector('.main h1')?.textContent || 'Table'
}

// Statement layouts (Monthly P&L and the like): full screen only, no filter.
export function Full({ children }) {
  const box = useRef()
  const [full, setFull] = useFull(box)
  return <div className={full ? 'gridfull' : ''} ref={box}>
    <div className="toolbar">{full && <h2>{titleOf(box.current)}</h2>}<span className="count" /><FullBtn full={full} set={setFull} /></div>{children}</div>
}

// ── Filters ────────────────────────────────────────────────────────────────
const ISO = /^\d{4}-\d{2}-\d{2}$/
function typeOf(c, rows) {
  let num = 0, date = 0, n = 0
  const step = Math.max(1, Math.floor(rows.length / 300))
  for (let i = 0; i < rows.length; i += step) {
    const v = get(c, rows[i])
    if (v === null || v === undefined || v === '') continue
    n++; if (isNum(v)) num++; else if (ISO.test(v)) date++
  }
  if (!n) return NUMERIC.has(c.kind) ? 'number' : 'text'
  return num > n / 2 ? 'number' : date > n / 2 ? 'date' : 'text'
}
const OPS = [['', 'All amounts'], ['gt', 'More than'], ['lt', 'Less than'], ['between', 'Between'], ['eq', 'Equal to'], ['nz', 'Hide zero and blank'], ['z', 'Only zero or blank'], ['neg', 'Only minus figures'], ['pos', 'Only plus figures']]
const toNum = (s) => { const t = String(s ?? '').replace(/[,\s₹]/g, ''); return t === '' || !Number.isFinite(+t) ? null : +t }
const day = (s) => s.split('-').reverse().join('-')

// A filter as a yes/no test, or null when it is not complete yet.
function tester(c, f) {
  if (f.vals) { if (!f.vals.length) return null; const s = new Set(f.vals); return (r) => s.has(textOf(c, r)) }
  if (f.from !== undefined) return f.from || f.to ? (r) => { const v = String(get(c, r) ?? ''); return ISO.test(v) && (!f.from || v >= f.from) && (!f.to || v <= f.to) } : null
  const zero = (v) => !isNum(v) || Math.abs(v) < 0.005
  if (f.op === 'nz') return (r) => !zero(get(c, r))
  if (f.op === 'z') return (r) => zero(get(c, r))
  if (f.op === 'neg') return (r) => !zero(get(c, r)) && get(c, r) < 0
  if (f.op === 'pos') return (r) => !zero(get(c, r)) && get(c, r) > 0
  const a = toNum(f.a), b = toNum(f.b)
  if (!f.op || a === null || (f.op === 'between' && b === null)) return null
  const lo = Math.min(a, b), hi = Math.max(a, b)
  return (r) => {
    let v = get(c, r)
    if (!isNum(v)) return false
    if (f.abs) v = Math.abs(v)
    return f.op === 'gt' ? v > a : f.op === 'lt' ? v < a : f.op === 'eq' ? Math.abs(v - a) < 0.005 : v >= lo && v <= hi
  }
}
function told(f) {
  if (f.vals) return f.vals.length === 1 ? f.vals[0] || '(blank)' : `${f.vals.length} chosen`
  if (f.from !== undefined) return [f.from && `from ${day(f.from)}`, f.to && `up to ${day(f.to)}`].filter(Boolean).join(' ')
  const n = (x) => int(toNum(x)) && new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 }).format(toNum(x))
  const w = OPS.find(([k]) => k === f.op)[1].toLowerCase()
  return ['nz', 'z', 'neg', 'pos'].includes(f.op) ? w : `${w} ${n(f.a)}${f.op === 'between' ? ` and ${n(f.b)}` : ''}${f.abs ? ' (plus or minus)' : ''}`
}

function Menu({ c, at, rows, f, put, sort, setSort, close }) {
  const pop = useRef()
  const [q, setQ] = useState(''), [pos, setPos] = useState(null)
  const type = useMemo(() => typeOf(c, rows), [])
  const all = useMemo(() => {
    if (type !== 'text') return []
    const n = new Map()
    rows.forEach((r) => { const t = textOf(c, r); n.set(t, (n.get(t) || 0) + 1) })
    return [...n].sort(([a], [b]) => (a === '') - (b === '') || a.localeCompare(b, undefined, { numeric: true }))
  }, [])
  const minus = useMemo(() => type === 'number' && rows.some((r) => get(c, r) < 0), [])
  const hits = useMemo(() => { const w = words(q); return w.length ? all.filter(([t]) => { const x = t.toLowerCase(); return w.every((y) => x.includes(y)) }) : all }, [all, q])
  useLayoutEffect(() => {
    const r = at.getBoundingClientRect(), h = pop.current.offsetHeight, w = pop.current.offsetWidth
    setPos({ left: Math.max(8, Math.min(r.right - w, window.innerWidth - w - 8)), top: Math.max(8, Math.min(r.bottom + 5, window.innerHeight - h - 8)) })
    pop.current.querySelector('input, .pick-list, button').focus({ preventScroll: true })
  }, [])
  useEffect(() => {
    const out = (e) => { if (!pop.current.contains(e.target) && !at.contains(e.target)) close() }
    const key = (e) => { if (e.key === 'Escape') { e.stopImmediatePropagation(); e.preventDefault(); close(); at.focus({ preventScroll: true }) } }
    document.addEventListener('mousedown', out); window.addEventListener('keydown', key, true); window.addEventListener('resize', close)
    return () => { document.removeEventListener('mousedown', out); window.removeEventListener('keydown', key, true); window.removeEventListener('resize', close) }
  }, [])
  const vals = f?.vals || [], on = new Set(vals)
  const num = f?.op !== undefined ? f : { op: '', a: '', b: '', abs: minus }, date = f?.from !== undefined ? f : { from: '', to: '' }
  const order = type === 'text' ? ['A to Z', 'Z to A'] : type === 'date' ? ['Oldest first', 'Newest first'] : ['Smallest first', 'Largest first']
  return createPortal(
    <div className="pick-pop filter" ref={pop} role="dialog" aria-label={`Filter ${c.label}`} style={pos || { opacity: 0, top: 0, left: 0 }} onClick={(e) => e.stopPropagation()}>
      <b>{c.label}</b>
      <div className="seg">{[1, -1].map((d, i) => <button type="button" key={d} className={sort?.key === c.key && sort.dir === d ? 'on' : ''} onClick={() => setSort({ key: c.key, dir: d })}>{order[i]}</button>)}</div>
      {type === 'number' && <>
        <div className="pick-list" role="radiogroup" aria-label="Amounts to show">{OPS.map(([k, l]) => <label key={k}><input type="radio" name="amount-filter" checked={num.op === k} onChange={() => put(k ? { ...num, op: k } : null)} />{l}</label>)}</div>
        {['gt', 'lt', 'between', 'eq'].includes(num.op) && <>
          <div className="pair"><input autoFocus inputMode="decimal" aria-label="Amount" placeholder="Amount" value={num.a} onChange={(e) => put({ ...num, a: e.target.value })} />
            {num.op === 'between' && <><span>and</span><input inputMode="decimal" aria-label="Second amount" placeholder="Amount" value={num.b} onChange={(e) => put({ ...num, b: e.target.value })} /></>}</div>
          {[num.a, num.op === 'between' ? num.b : ''].some((x) => x && toNum(x) === null) && <p className="note bad">Enter a number.</p>}
          {minus && <label className="check"><input type="checkbox" checked={num.abs} onChange={(e) => put({ ...num, abs: e.target.checked })} />Ignore the minus sign</label>}</>}</>}
      {type === 'date' && <div className="pair"><label>From<input type="date" value={date.from} onChange={(e) => put({ ...date, from: e.target.value })} /></label><label>Up to<input type="date" value={date.to} onChange={(e) => put({ ...date, to: e.target.value })} /></label></div>}
      {type === 'text' && <>
        <input className="search" placeholder={`Search ${int(all.length) || 0} values…`} aria-label="Search the values" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="multi-act">{q && hits.length > 0 && <button type="button" onClick={() => put({ vals: [...new Set([...vals, ...hits.map(([t]) => t)])] })}>Tick all {int(hits.length)} found</button>}
          {!vals.length && <span className="note">Tick what to show. Nothing ticked = all.</span>}</div>
        <div className="pick-list" tabIndex={-1}>{hits.slice(0, 200).map(([t, n]) => <label key={t} title={t}><input type="checkbox" checked={on.has(t)} onChange={() => put({ vals: on.has(t) ? vals.filter((x) => x !== t) : [...vals, t] })} /><span>{t || '(blank)'}</span><small>{int(n)}</small></label>)}
          {hits.length > 200 && <p className="note">Showing 200 of {int(hits.length)}. Type to narrow down.</p>}{!hits.length && <p className="note">Nothing found.</p>}</div></>}
      <div className="foot"><button type="button" className="btn slim" disabled={!f} onClick={() => { put(null); close() }}>Clear</button><button type="button" className="btn slim main-act" onClick={() => { close(); at.focus({ preventScroll: true }) }}>Done</button></div>
    </div>, document.body)
}

// ── Column widths: what the user dragged is remembered on this PC, page by page ──
const page = () => location.hash.slice(1) || 'overview'
const saved = () => { try { return JSON.parse(localStorage.getItem('col_widths')) || {} } catch { return {} } }
const keepWidths = (w) => { const all = saved(); if (w) all[page()] = { ...all[page()], ...w }; else delete all[page()]; localStorage.setItem('col_widths', JSON.stringify(all)) }
let pen
function wide(text, bold) {
  pen ||= document.createElement('canvas').getContext('2d')
  pen.font = `${bold ? 700 : 400} 13px ${getComputedStyle(document.body).fontFamily}`
  return pen.measureText(text).width
}
const least = (c) => (/gstin/i.test(c.label) ? 166 : /\bpan\b/i.test(c.label.replaceAll('_', ' ')) ? 118 : 0)       // always fully readable

export function Grid({ cols, rows, rowKey, sel, onSel, rowCls, cellCls, height = 460, search, total, tools, sort0, edit, empty = 'Nothing to show.' }) {
  const { at: ctx } = useApp()
  const [q, setQ] = useState('')
  const [sort, setSort] = useState(sort0 || null)
  const [filters, setFilters] = useState({})
  const [menu, setMenu] = useState(null)
  const [top, setTop] = useState(0)
  const [mine, setMine] = useState(() => saved()[page()] || {})
  const [base, setBase] = useState(null)              // widths as drawn when the first edge was dragged
  const outer = useRef(), box = useRef(), table = useRef(), last = useRef(null)
  const [full, setFull] = useFull(outer)
  const active = cols.filter((c) => filters[c.key] && tester(c, filters[c.key]))
  const pass = (skip) => {
    let out = rows
    const w = words(q)
    if (w.length) {
      const text = cols.filter((c) => !NUMERIC.has(c.kind))
      out = out.filter((r) => { const t = text.map((c) => (c.text ? c.text(r) : get(c, r))).join(' ').toLowerCase(); return w.every((x) => t.includes(x)) })
    }
    active.forEach((c) => { if (c.key !== skip) out = out.filter(tester(c, filters[c.key])) })
    return out
  }
  const list = useMemo(() => {
    // While figures are being filled in, a row must not jump or vanish: keep the rows and
    // their order until the search, filter or sort is changed.
    const was = last.current
    if (edit && was && was.q === q && was.sort === sort && was.filters === filters && was.n === rows.length) {
      const by = new Map(rows.map((r) => [rowKey(r), r]))
      if (was.all.every((k) => by.has(k))) return was.keys.map((k) => by.get(k))
    }
    let out = pass()
    if (sort) {
      const c = cols.find((x) => x.key === sort.key)
      if (c) out = [...out].sort((a, b) => {
        const x = get(c, a), y = get(c, b)
        const d = isNum(x) && isNum(y) ? x - y : isNum(x) ? 1 : isNum(y) ? -1 : String(x ?? '').localeCompare(String(y ?? ''))
        return sort.dir * d
      })
    }
    if (edit) last.current = { q, sort, filters, n: rows.length, all: rows.map(rowKey), keys: out.map(rowKey) }
    return out
  }, [rows, cols, q, sort, filters])
  const cut = list.length !== rows.length
  // Column widths from the header and a sample, so they do not jump while scrolling.
  const natural = useMemo(() => cols.map((c) => {
    if (c.w) return Math.max(c.w, least(c), c.label ? wide(c.label, true) + 40 : 0)
    let n = 0
    const step = Math.max(1, Math.floor(rows.length / 400))
    for (let i = 0; i < rows.length; i += step < 2 ? 1 : 1 + ((i * 7919) % (2 * step))) n = Math.max(n, String(show(c.kind, get(c, rows[i])) ?? '').length)
    let w = Math.max(n * 7.9 + 20, wide(c.label, true) + 44)
    if (total && (c.kind === 'money' || c.kind === 'money0')) {       // the bold total must never be cut
      w = Math.max(w, money(rows.reduce((t, r) => { const v = get(c, r); return t + (isNum(v) ? v : 0) }, 0)).length * 9 + 22)
    }
    return Math.round(Math.max(Math.min(Math.max(w, 68), 360), least(c)))
  }), [cols, rows, !!total])
  const widths = cols.map((c, i) => mine[c.key] ?? base?.[c.key] ?? natural[i])
  const moved = cols.some((c) => mine[c.key]), exact = moved || !!base
  const sum = widths.reduce((a, b) => a + b, sel ? 36 : 0)
  const named = cols.findIndex((c) => !NUMERIC.has(c.kind) && /party|ledger|name|expense|customer|supplier|head/i.test(c.label))
  const pin = named >= 0 ? named : cols.findIndex((c, i) => !NUMERIC.has(c.kind) && widths[i] >= 68)
  const pinned = pin >= 0 && widths[pin] < (box.current?.clientWidth || 900) * 0.6
  const pinCls = (i) => (pinned && i === pin ? ' pin' : '')
  const left = sel ? { left: 36 } : { left: 0 }

  useEffect(() => { if (box.current) box.current.scrollTop = 0; setTop(0) }, [q, sort, filters])
  const drag = (e, i) => {
    e.preventDefault(); e.stopPropagation()
    const handle = e.currentTarget, x0 = e.clientX, t = table.current, from = sel ? 1 : 0
    const el = [...t.querySelectorAll('colgroup col')].slice(from, from + cols.length)
    const now = [...t.querySelectorAll('thead tr:first-child th')].slice(from, from + cols.length).map((h) => Math.round(h.getBoundingClientRect().width))
    const rest = now.reduce((a, b) => a + b, sel ? 36 : 0) - now[i]
    let w = now[i], went = false
    handle.setPointerCapture(e.pointerId)
    const move = (m) => {
      if (!went && Math.abs(m.clientX - x0) < 3) return
      if (!went) { went = true; el.forEach((c, k) => { c.style.width = `${now[k]}px` }); t.style.minWidth = 0 }
      w = Math.max(44, now[i] + m.clientX - x0); el[i].style.width = `${w}px`; t.style.width = `${rest + w}px`
    }
    const up = () => {
      handle.removeEventListener('pointermove', move); handle.removeEventListener('pointerup', up); handle.removeEventListener('pointercancel', up)
      if (!went) return
      t.style.minWidth = ''
      setBase(Object.fromEntries(cols.map((c, k) => [c.key, now[k]]))); setMine((m) => ({ ...m, [cols[i].key]: w })); keepWidths({ [cols[i].key]: w })
    }
    handle.addEventListener('pointermove', move); handle.addEventListener('pointerup', up); handle.addEventListener('pointercancel', up)
  }
  const fit = (c) => {
    const t = [...new Set(rows.map((r) => textOf(c, r)))].sort((a, b) => b.length - a.length).slice(0, 30)
    const w = Math.round(Math.min(900, Math.max(44, wide(c.label, true) + 44, c.render ? c.w || 0 : 0, ...t.map((x) => wide(x) + 22), sums[c.key] !== undefined ? wide(money(sums[c.key]), true) + 24 : 0)))
    setMine((m) => ({ ...m, [c.key]: w })); keepWidths({ [c.key]: w })
  }

  // Total of the rows shown; `total` may be a function adding ratio columns.
  const sums = useMemo(() => {
    if (!total) return {}
    const o = {}
    cols.filter((c) => c.kind === 'money' || c.kind === 'money0').forEach((c) => { o[c.key] = list.reduce((s, r) => { const v = get(c, r); return s + (isNum(v) ? v : 0) }, 0) })
    return typeof total === 'function' ? { ...o, ...total(o) } : o
  }, [list, cols, total])
  const tall = full ? window.innerHeight : height
  const first = Math.max(0, Math.floor(top / ROW) - 10)
  const view = list.slice(first, first + Math.ceil(tall / ROW) + 22)
  const keys = sel && list.map(rowKey)
  const allOn = sel && keys.length > 0 && keys.every((k) => sel.has(k))
  const hidden = sel?.size && cut ? sel.size - keys.filter((k) => sel.has(k)).length : 0
  const flipAll = () => { const s = new Set(sel); keys.forEach((k) => (allOn ? s.delete(k) : s.add(k))); onSel(s) }
  const flip = (k) => { const s = new Set(sel); if (!s.delete(k)) s.add(k); onSel(s) }
  const span = cols.length + (sel ? 1 : 0) + (exact ? 1 : 0)
  const put = (k, f) => setFilters((o) => { const n = { ...o }; if (!f || (f.vals && !f.vals.length)) delete n[k]; else n[k] = f; return n })
  const excel = () => {
    const out = cols.filter((c) => c.label), title = titleOf(outer.current)
    const label = cols[pin]?.key
    return download('grid_xlsx', {
      title, company: ctx.company || '',
      columns: out.map((c) => ({ label: c.label, kind: c.kind || 'text', width: widths[cols.indexOf(c)] })),
      rows: list.map((r) => out.map((c) => { const v = get(c, r); return isNum(v) ? v : textOf(c, r) })),
      total: total && list.length ? out.map((c) => (isNum(sums[c.key]) ? Math.round(sums[c.key] * 100) / 100 : null) ?? (c.key === label ? (cut ? 'Total of rows shown' : 'Total') : '')) : null,
      about: [['Report', title], ['Company', ctx.company || ''], ['Year', ctx.fy || ''], ['Rows', cut ? `${list.length} of ${rows.length} (part of the report)` : `${rows.length} (all rows)`],
        ...(q.trim() ? [['Search', q.trim()]] : []), ...active.map((c) => [`Filter: ${c.label}`, filters[c.key].vals ? filters[c.key].vals.map((x) => x || '(blank)').join('; ') : told(filters[c.key])])],
    })
  }
  return (
    <div className={full ? 'grid-box gridfull' : 'grid-box'} ref={outer}>
      <div className="toolbar">
        {full && <h2>{titleOf(outer.current)}</h2>}
        {(search || full) && <input className="search" placeholder={typeof search === 'string' ? search : 'Search…'} aria-label="Search the table" value={q} onChange={(e) => setQ(e.target.value)} />}
        {tools}
        <span className="count">{cut ? `${int(list.length) || 0} of ${int(rows.length)} rows` : `${int(rows.length) || 0} rows`}{sel?.size ? ` · ${int(sel.size)} ticked${hidden ? ` (${int(hidden)} not shown)` : ''}` : ''}</span>
        {moved && <button type="button" className="link" onClick={() => { setMine({}); setBase(null); keepWidths(null) }}>Reset widths</button>}
        {rows.length > 0 && <Act kind="slim" title="Only the rows shown now, in this order" disabled={!list.length} run={excel}>⬇ Excel of rows shown</Act>}
        <FullBtn full={full} set={setFull} />
      </div>
      {active.length > 0 && <div className="chips">{active.map((c) => <button type="button" className="on" key={c.key} title="Remove this filter" onClick={() => put(c.key)}><span>{c.label}: {told(filters[c.key])}</span> ✕</button>)}
        <button type="button" className="link" onClick={() => setFilters({})}>Clear all filters</button></div>}
      <div className="tablewrap" style={full ? undefined : { maxHeight: height }} ref={box} onScroll={(e) => setTop(e.currentTarget.scrollTop)}>
        <table className="fixed" ref={table} style={{ width: sum }}>
          <colgroup>{sel && <col style={{ width: 36 }} />}{cols.map((c, i) => <col key={c.key} style={{ width: widths[i] }} />)}{exact && <col />}</colgroup>
          <thead>
            <tr>
              {sel && <th className={`tick${pinned ? ' pin' : ''}`}><input type="checkbox" checked={!!allOn} onChange={flipAll} title="Tick all shown" aria-label="Tick all shown" /></th>}
              {cols.map((c, i) => (
                <th key={c.key} className={(NUMERIC.has(c.kind) ? 'num' : '') + pinCls(i)} style={pinCls(i) ? left : undefined} title={c.label} aria-sort={sort?.key === c.key ? (sort.dir < 0 ? 'descending' : 'ascending') : undefined}>
                  <div className="th">
                    <span onClick={() => setSort((s) => (s?.key === c.key ? { key: c.key, dir: -s.dir } : { key: c.key, dir: NUMERIC.has(c.kind) ? -1 : 1 }))}>{c.label}</span>{sort?.key === c.key && <em>{sort.dir < 0 ? '↓' : '↑'}</em>}
                    {c.label && <button type="button" className={filters[c.key] ? 'on' : ''} aria-label={`Filter or sort ${c.label}`} title="Filter or sort" onClick={(e) => { const at = e.currentTarget; setMenu(menu?.c.key === c.key ? null : { c, at, rows: pass(c.key) }) }}><Icon name="filter" size={13} /></button>}
                  </div>
                  <i className="edge" title="Drag to change the width. Double-click to fit." onPointerDown={(e) => drag(e, i)} onDoubleClick={() => fit(c)} /></th>))}
              {exact && <th className="rest" />}
            </tr>
            {total && list.length > 0 && <tr className="total">
              {sel && <th className={pinned ? 'pin' : ''} />}
              {cols.map((c, i) => <th key={c.key} className={(NUMERIC.has(c.kind) ? 'num' : '') + pinCls(i)} style={pinCls(i) ? left : undefined}>
                {sums[c.key] !== undefined ? show(c.kind === 'money' ? 'money0' : c.kind, sums[c.key]) : i === pin ? (cut ? 'Total of rows shown' : 'Total') : ''}</th>)}
              {exact && <th className="rest" />}
            </tr>}
          </thead>
          <tbody>
            {first > 0 && <tr className="pad" style={{ height: first * ROW }}><td colSpan={span} /></tr>}
            {view.map((r) => {
              const k = rowKey ? rowKey(r) : r.key
              return (
                <tr key={k} className={`${rowCls?.(r) || ''} ${sel?.has(k) ? 'sel' : ''}`}>
                  {sel && <td className={`tick${pinned ? ' pin' : ''}`}><input type="checkbox" checked={sel.has(k)} onChange={() => flip(k)} /></td>}
                  {cols.map((c, i) => {
                    const v = get(c, r)
                    return <td key={c.key} className={`${NUMERIC.has(c.kind) ? 'num' : ''} ${cellCls?.(r, c) || ''}${pinCls(i)}`} style={pinCls(i) ? left : undefined}
                      title={c.render ? undefined : String(show(c.kind, v) ?? '')}>{c.render ? c.render(r, v) : show(c.kind, v)}</td>
                  })}
                  {exact && <td className="rest" />}
                </tr>)
            })}
            {first + view.length < list.length && <tr className="pad" style={{ height: (list.length - first - view.length) * ROW }}><td colSpan={span} /></tr>}
          </tbody>
        </table>
        {!list.length && <p className="empty">{rows.length ? 'No row matches the search or filters.' : empty}</p>}
      </div>
      {menu && <Menu key={menu.c.key} {...menu} f={filters[menu.c.key]} put={(f) => put(menu.c.key, f)} sort={sort} setSort={setSort} close={() => setMenu(null)} />}
    </div>)
}
export const TGrid = ({ t, label, ...p }) => { const g = useMemo(() => fromTbl(t, label), [t]); return <Grid {...g} {...p} /> }
