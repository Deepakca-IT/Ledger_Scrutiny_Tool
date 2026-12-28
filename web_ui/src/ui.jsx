import React, { createContext, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { isNum, words } from './format.js'
import { readFile } from './api.js'
import { Icon } from './icons.jsx'

export { Pick } from './pick.jsx'
export { Full, Grid, TGrid, fromTbl } from './grid.jsx'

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
