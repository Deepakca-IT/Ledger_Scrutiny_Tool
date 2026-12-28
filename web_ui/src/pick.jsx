import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { words } from './format.js'
import { Icon } from './icons.jsx'

const SEARCH_FROM = 8          // shorter lists open without a search box
const MAX = 200

// The one drop-down of the app. The list is drawn over the page (not inside the
// table or pop-up it sits in), so it is never cut off.
export function Pick({ value, options, onChange, disabled, style, className = '', empty = '', ...p }) {
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  const [at, setAt] = useState(0)
  const [pos, setPos] = useState(null)
  const btn = useRef(), pop = useRef(), list = useRef(), typed = useRef({ text: '', t: 0 })
  const all = useMemo(() => options.map((o) => (Array.isArray(o) ? [String(o[0]), String(o[1])] : [String(o), String(o)])), [options])
  const now = String(value ?? '')
  const label = all.find(([v]) => v === now)?.[1] ?? empty
  const search = all.length > SEARCH_FROM
  const hits = useMemo(() => { const w = words(q); return w.length ? all.filter(([, l]) => { const t = l.toLowerCase(); return w.every((x) => t.includes(x)) }) : all }, [all, q])

  const show = (text = '') => {
    if (disabled) return
    setQ(search ? text : ''); setAt(text ? 0 : Math.max(0, all.findIndex(([v]) => v === now))); setPos(null); setOpen(true)
  }
  const close = (back) => { setOpen(false); if (back) btn.current?.focus({ preventScroll: true }) }
  const take = (o) => { close(true); if (o && o[0] !== now) onChange(o[0]) }

  useLayoutEffect(() => {
    if (!open) return
    const r = btn.current.getBoundingClientRect(), h = pop.current.offsetHeight
    const w = Math.min(Math.max(r.width, pop.current.offsetWidth + (list.current.scrollHeight > list.current.clientHeight ? 18 : 2)), window.innerWidth - 16)
    const up = r.bottom + h + 8 > window.innerHeight && r.top > window.innerHeight - r.bottom
    setPos({ left: Math.max(8, Math.min(r.left, window.innerWidth - w - 8)), width: w, ...(up ? { bottom: window.innerHeight - r.top + 3 } : { top: r.bottom + 3 }) })
    pop.current.querySelector(search ? 'input' : '.pick-list').focus({ preventScroll: true })
  }, [open])
  useEffect(() => {
    if (!open) return
    const out = (e) => { if (!pop.current?.contains(e.target) && !btn.current?.contains(e.target)) close(false) }
    const gone = () => close(false)
    document.addEventListener('mousedown', out); document.addEventListener('scroll', out, true); window.addEventListener('resize', gone)
    return () => { document.removeEventListener('mousedown', out); document.removeEventListener('scroll', out, true); window.removeEventListener('resize', gone) }
  }, [open])
  useEffect(() => { if (open) list.current?.children[at]?.scrollIntoView({ block: 'nearest' }) }, [open, at, pos])

  const keys = (e) => {
    e.stopPropagation()
    const n = Math.min(hits.length, MAX)
    if (e.key === 'ArrowDown') setAt(Math.min(at + 1, n - 1))
    else if (e.key === 'ArrowUp') setAt(Math.max(at - 1, 0))
    else if (e.key === 'Home' && !search) setAt(0)
    else if (e.key === 'End' && !search) setAt(n - 1)
    else if (e.key === 'Enter' || (e.key === ' ' && !search)) { if (hits[at]) take(hits[at]) }
    else if (e.key === 'Escape') { e.nativeEvent.stopImmediatePropagation(); close(true) }
    else if (e.key === 'Tab') { close(true); return }
    else if (!search && e.key.length === 1) {                       // type to jump, as in a normal list
      const s = typed.current; s.text = Date.now() - s.t < 800 ? s.text + e.key.toLowerCase() : e.key.toLowerCase(); s.t = Date.now()
      const i = hits.findIndex(([, l]) => l.toLowerCase().startsWith(s.text)); if (i >= 0) setAt(i)
    } else return
    e.preventDefault()
  }
  const onBtnKey = (e) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); show() }
    else if (e.key.length === 1 && e.key !== ' ' && !e.ctrlKey && !e.altKey && !e.metaKey) { e.preventDefault(); show(e.key) }
  }
  return <>
    <button type="button" {...p} ref={btn} style={style} disabled={disabled} className={`pick ${open ? 'open' : ''} ${className}`} title={label}
      aria-haspopup="listbox" aria-expanded={open} aria-label={p['aria-label'] ? `${p['aria-label']}: ${label}` : undefined}
      onClick={() => (open ? close(true) : show())} onKeyDown={onBtnKey}><span>{label || '\u00a0'}</span><Icon name="down" size={14} /></button>
    {open && createPortal(
      <div className="pick-pop" ref={pop} style={pos || { opacity: 0, top: 0, left: 0 }} onKeyDown={keys} onClick={(e) => e.stopPropagation()}>
        {search && <input className="search" placeholder={`Search ${all.length}…`} aria-label="Search the list" value={q} onChange={(e) => { setQ(e.target.value); setAt(0) }} />}
        <div className="pick-list" role="listbox" tabIndex={-1} ref={list}>
          {hits.slice(0, MAX).map((o, i) => <div key={o[0]} role="option" aria-selected={o[0] === now} className={`${i === at ? 'at' : ''} ${o[0] === now ? 'on' : ''}`}
            title={o[1]} onMouseMove={() => i !== at && setAt(i)} onClick={() => take(o)}>{o[1] || '(blank)'}</div>)}
        </div>
        {hits.length > MAX && <p className="note">Showing {MAX} of {hits.length}. Type to narrow down.</p>}
        {!hits.length && <p className="note">Nothing found.</p>}
      </div>, document.body)}
  </>
}
