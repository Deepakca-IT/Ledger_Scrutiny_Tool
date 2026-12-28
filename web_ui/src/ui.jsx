import React, { createContext, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { amt, int, isNum, money, words } from './format.js'
import { readFile } from './api.js'
import { Icon } from './icons.jsx'

export { Pick } from './pick.jsx'

export const AppCtx = createContext(null)
export const useApp = () => useContext(AppCtx)

// ── Small pieces ───────────────────────────────────────────────────────────
export function Btn({ kind = '', busy, children, ...p }) {
  return <button type="button" {...p} disabled={p.disabled || busy} className={`btn ${kind}`}>{busy ? 'Working…' : children}</button>
}
// A button that runs an async action and shows its error or message.
export function Act({ run, ...p }) {
  const { toast } = useApp()
  const [busy, setBusy] = useState(false)
  const go = async () => {
    setBusy(true)
    try { const r = await run(); if (r?.message) toast(r.message) } catch (e) { toast(e.message, true) }
    setBusy(false)
  }
  return <Btn {...p} busy={busy} onClick={go} />
}
export function FileBtn({ accept, onFile, children, kind = '' }) {
  const { toast } = useApp()
  const ref = useRef()
  return <>
    <button type="button" className={`btn ${kind}`} onClick={() => ref.current.click()}>{children}</button>
    <input ref={ref} type="file" accept={accept} hidden onChange={async (e) => {
      const f = e.target.files[0]; e.target.value = ''
      if (!f) return
      try { const r = await onFile(await readFile(f)); if (r?.message) toast(r.message) } catch (x) { toast(x.message, true) }
    }} />
  </>
}
export const Msg = ({ kind = 'info', children }) => <div className={`msg ${kind}`}>{children}</div>
export const Card = ({ title, small, right, children, className = '' }) => (
  <section className={`card ${className}`}>
    {(title || right) && <div className="card-head"><h2>{title} {small && <small>{small}</small>}</h2><div className="tools">{right}</div></div>}
    {children}
  </section>)
export const Seg = ({ value, options, onChange }) => (
  <div className="seg">{options.map((o) => {
    const [v, l] = Array.isArray(o) ? o : [o, o]
    return <button type="button" key={v} className={v === value ? 'on' : ''} onClick={() => onChange(v)}>{l}</button>
  })}</div>)
export const Tabs = ({ value, options, onChange }) => (
  <div className="tabs" role="tablist">{options.map((o) => {
    const [v, l] = Array.isArray(o) ? o : [o, o]
    return <button type="button" role="tab" aria-selected={v === value} key={v} className={v === value ? 'on' : ''} onClick={() => onChange(v)}>{l}</button>
  })}</div>)
export const Field = ({ label, children, wide }) => <label className={wide ? 'field wide' : 'field'}><span>{label}</span>{children}</label>
export const Check = ({ value, onChange, children, disabled }) => (
  <label className="check"><input type="checkbox" checked={!!value} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />{children}</label>)
export const Metric = ({ label, value, tone = '' }) => <div className={`metric ${tone}`}><span>{label}</span><b>{value}</b></div>
export const Metrics = ({ children }) => <div className="metrics">{children}</div>
export const Page = ({ title, sub, right, children }) => (
  <>
    <div className="page-head"><div><h1>{title}</h1>{sub && <p className="sub">{sub}</p>}</div><div className="tools">{right}</div></div>
    {children}
  </>)
// Error / first-load states of a useApi result; children only once there is data.
export function Load({ q, children }) {
  if (q.error) return <Msg kind="warn">{q.error}</Msg>
  if (!q.data) return q.loading ? <div className="wait"><i className="spin" /> Loading…</div> : null
  return <div className={q.loading ? 'stale' : ''}>{q.loading && <div className="bar" />}{children(q.data)}</div>
}

export function Modal({ title, onClose, children, foot, size = '' }) {
  const ref = useRef()
  useEffect(() => {
    const before = document.activeElement
    ref.current.focus()
    const k = (e) => { if (e.key === 'Escape' && [...document.querySelectorAll('.modal')].at(-1) === ref.current) onClose() }
    window.addEventListener('keydown', k)
    return () => { window.removeEventListener('keydown', k); before?.focus?.() }
  }, [])
  return (
    <div className="shade">
      <div className={`modal ${size}`} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={ref}>
        <div className="modal-head"><h2>{title}</h2><button type="button" className="x" onClick={onClose} aria-label="Close">✕</button></div>
        <div className="modal-body">{children}</div>
        {foot && <div className="modal-foot">{foot}</div>}
      </div>
    </div>)
}

// Leaving a page with unsaved changes asks first (see App.go).
export function useDirty(dirty) {
  const { dirtyRef } = useApp()
  useEffect(() => { dirtyRef.current = dirty; return () => { dirtyRef.current = false } }, [dirty])
}

// ── Multi-select with search (thousands of options) ────────────────────────
export function Multi({ label, options, value, onChange, placeholder = 'All' }) {
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  const box = useRef()
  useEffect(() => {
    if (!open) return
    const out = (e) => { if (!box.current.contains(e.target)) setOpen(false) }
    document.addEventListener('mousedown', out)
    return () => document.removeEventListener('mousedown', out)
  }, [open])
  const sel = useMemo(() => new Set(value), [value])
  const hits = useMemo(() => {
    const w = words(q)
    return options.filter((o) => { const t = o.toLowerCase(); return w.every((x) => t.includes(x)) })
  }, [q, options])
  const flip = (o) => onChange(sel.has(o) ? value.filter((x) => x !== o) : [...value, o])
  return (
    <div className="multi" ref={box}>
      {label && <span className="lbl">{label}</span>}
      <button type="button" className={value.length ? 'multi-btn on' : 'multi-btn'} onClick={() => setOpen(!open)} title={value.join('\n')}>
        <span>{!value.length ? placeholder : value.length === 1 ? value[0] : `${value.length} selected`}</span><Icon name="down" size={14} /></button>
      {open && (
        <div className="multi-pop">
          <input autoFocus className="search" placeholder={`Search ${options.length}…`} value={q} onChange={(e) => setQ(e.target.value)} />
          <div className="multi-act">
            {q && hits.length > 0 && <button type="button" onClick={() => onChange([...new Set([...value, ...hits])])}>Tick all {hits.length} found</button>}
            {value.length > 0 && <button type="button" onClick={() => onChange([])}>Clear {value.length}</button>}
          </div>
          <div className="multi-list">
            {hits.slice(0, 200).map((o) => <label key={o}><input type="checkbox" checked={sel.has(o)} onChange={() => flip(o)} />{o}</label>)}
            {hits.length > 200 && <p className="note">Showing 200 of {hits.length}. Type to narrow down.</p>}
            {!hits.length && <p className="note">Nothing found.</p>}
          </div>
        </div>)}
    </div>)
}

// ── Table: search, sort, tick, total; draws only the rows on screen ────────
const NUMERIC = new Set(['money', 'money0', 'num', 'pct'])
const ROW = 28          // = td height in styles.css
export function show(kind, v) {
  if (kind === 'money') return amt(v)
  if (kind === 'money0') return isNum(v) ? money(v) : v
  if (kind === 'num') return isNum(v) ? int(v) : v
  if (kind === 'pct') return isNum(v) ? `${v.toFixed(1)}%` : ''
  return v
}
// {columns, rows} from the server -> props for Grid
export function fromTbl(t, label = (k) => k.replace(/^\$/, '')) {
  return {
    cols: t.columns.map((c, i) => ({ key: c.key, label: label(c.key), kind: c.kind, get: (r) => r.v[i] })),
    rows: t.rows.map((v, i) => ({ i, v })), rowKey: (r) => r.i,
    rowCls: t.cls ? (r) => t.cls[r.i] : undefined,
    cellCls: t.cell_cls ? (r, c) => (t.cell_cols.includes(c.key) ? t.cell_cls[r.i] : '') : undefined,
  }
}
export function Grid({ cols, rows, rowKey, sel, onSel, rowCls, cellCls, height = 460, search, total, tools, sort0, empty = 'Nothing to show.' }) {
  const [q, setQ] = useState('')
  const [sort, setSort] = useState(sort0 || null)
  const [top, setTop] = useState(0)
  const box = useRef()
  const get = (c, r) => (c.get ? c.get(r) : r[c.key])
  const list = useMemo(() => {
    let out = rows
    const w = words(q)
    if (w.length) {
      const text = cols.filter((c) => !NUMERIC.has(c.kind))
      out = out.filter((r) => { const t = text.map((c) => get(c, r)).join(' ').toLowerCase(); return w.every((x) => t.includes(x)) })
    }
    if (sort) {
      const c = cols.find((x) => x.key === sort.key)
      if (c) out = [...out].sort((a, b) => {
        const x = get(c, a), y = get(c, b)
        const d = isNum(x) && isNum(y) ? x - y : isNum(x) ? 1 : isNum(y) ? -1 : String(x ?? '').localeCompare(String(y ?? ''))
        return sort.dir * d
      })
    }
    return out
  }, [rows, cols, q, sort])
  // Column widths from the header and a sample, so they do not jump while scrolling.
  const widths = useMemo(() => cols.map((c) => {
    if (c.w) return c.w
    let n = c.label.length + 2
    const step = Math.max(1, Math.floor(rows.length / 200))
    for (let i = 0; i < rows.length; i += step) n = Math.max(n, String(show(c.kind, get(c, rows[i])) ?? '').length)
    let w = n * 7.9 + 20
    if (total && (c.kind === 'money' || c.kind === 'money0')) {       // the bold total must never be cut
      w = Math.max(w, money(rows.reduce((t, r) => { const v = get(c, r); return t + (isNum(v) ? v : 0) }, 0)).length * 9 + 22)
    }
    return Math.min(Math.max(w, 68), 360)
  }), [cols, rows, !!total])
  useEffect(() => { if (box.current) box.current.scrollTop = 0; setTop(0) }, [q, sort])
  // Total of the rows shown; `total` may be a function adding ratio columns.
  const sums = useMemo(() => {
    if (!total) return {}
    const o = {}
    cols.filter((c) => c.kind === 'money' || c.kind === 'money0').forEach((c) => { o[c.key] = list.reduce((s, r) => { const v = get(c, r); return s + (isNum(v) ? v : 0) }, 0) })
    return typeof total === 'function' ? { ...o, ...total(o) } : o
  }, [list, cols, total])
  const labelCol = cols.findIndex((c, i) => !NUMERIC.has(c.kind) && widths[i] >= 68)
  const first = Math.max(0, Math.floor(top / ROW) - 10)
  const view = list.slice(first, first + Math.ceil(height / ROW) + 22)
  const keys = sel && list.map(rowKey)
  const allOn = sel && keys.length > 0 && keys.every((k) => sel.has(k))
  const flipAll = () => { const s = new Set(sel); keys.forEach((k) => (allOn ? s.delete(k) : s.add(k))); onSel(s) }
  const flip = (k) => { const s = new Set(sel); if (!s.delete(k)) s.add(k); onSel(s) }
  const span = cols.length + (sel ? 1 : 0)
  return (
    <div className="grid-box">
      {(search || tools) && (
        <div className="toolbar">
          {search && <input className="search" placeholder={search === true ? 'Search…' : search} value={q} onChange={(e) => setQ(e.target.value)} />}
          {tools}
          <span className="count">{list.length === rows.length ? `${int(rows.length)} rows` : `${int(list.length)} of ${int(rows.length)}`}{sel?.size ? ` · ${int(sel.size)} ticked` : ''}</span>
        </div>)}
      <div className="tablewrap" style={{ maxHeight: height }} ref={box} onScroll={(e) => setTop(e.currentTarget.scrollTop)}>
        <table className="fixed" style={{ width: widths.reduce((a, b) => a + b, sel ? 36 : 0) }}>
          <colgroup>{sel && <col style={{ width: 36 }} />}{widths.map((w, i) => <col key={i} style={{ width: w }} />)}</colgroup>
          <thead>
            <tr>
              {sel && <th className="tick"><input type="checkbox" checked={!!allOn} onChange={flipAll} title="Tick all shown" /></th>}
              {cols.map((c) => (
                <th key={c.key} className={NUMERIC.has(c.kind) ? 'num' : ''} title={c.label}
                  onClick={() => setSort((s) => (s?.key === c.key ? { key: c.key, dir: -s.dir } : { key: c.key, dir: NUMERIC.has(c.kind) ? -1 : 1 }))}>
                  {c.label}{sort?.key === c.key ? (sort.dir < 0 ? ' ↓' : ' ↑') : ''}</th>))}
            </tr>
            {total && list.length > 0 && <tr className="total">
              {sel && <th />}
              {cols.map((c, i) => <th key={c.key} className={NUMERIC.has(c.kind) ? 'num' : ''}>
                {sums[c.key] !== undefined ? show(c.kind === 'money' ? 'money0' : c.kind, sums[c.key]) : i === labelCol ? 'Total' : ''}</th>)}
            </tr>}
          </thead>
          <tbody>
            {first > 0 && <tr className="pad" style={{ height: first * ROW }}><td colSpan={span} /></tr>}
            {view.map((r) => {
              const k = rowKey ? rowKey(r) : r.key
              return (
                <tr key={k} className={`${rowCls?.(r) || ''} ${sel?.has(k) ? 'sel' : ''}`}>
                  {sel && <td className="tick"><input type="checkbox" checked={sel.has(k)} onChange={() => flip(k)} /></td>}
                  {cols.map((c) => {
                    const v = get(c, r)
                    return <td key={c.key} className={`${NUMERIC.has(c.kind) ? 'num' : ''} ${cellCls?.(r, c) || ''}`}
                      title={c.render ? undefined : String(show(c.kind, v) ?? '')}>{c.render ? c.render(r, v) : show(c.kind, v)}</td>
                  })}
                </tr>)
            })}
            {first + view.length < list.length && <tr className="pad" style={{ height: (list.length - first - view.length) * ROW }}><td colSpan={span} /></tr>}
          </tbody>
        </table>
        {!list.length && <p className="empty">{empty}</p>}
      </div>
    </div>)
}
export const TGrid = ({ t, label, ...p }) => { const g = useMemo(() => fromTbl(t, label), [t]); return <Grid {...g} {...p} /> }

// ── Long work: progress line and result ────────────────────────────────────
export function JobBox({ name, children }) {
  const { jobs } = useApp()
  const j = jobs[name]
  if (!j) return null
  if (j.state === 'running') return (
    <Msg><i className="spin" /> {j.text || 'Working…'} <span className="muted">{j.seconds || 0}s</span>
      {isNum(j.frac) && <div className="prog"><i style={{ width: `${j.frac * 100}%` }} /></div>}</Msg>)
  if (j.state === 'failed') return <Msg kind="err">{j.error}</Msg>
  const r = j.result || {}
  return (
    <Msg kind={r.ok === false ? 'warn' : 'ok'}>
      <b>{r.message}</b>
      {r.lines?.length > 0 && <ul>{r.lines.map((x) => <li key={x}>{x}</li>)}</ul>}
      {r.warnings?.map((x) => <p key={x}>⚠️ {x}</p>)}
      {r.next && <p>{r.next}</p>}
      {children?.(r)}
    </Msg>)
}
