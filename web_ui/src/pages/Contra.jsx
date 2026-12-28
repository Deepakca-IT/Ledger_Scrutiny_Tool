import React, { useEffect, useRef, useState } from 'react'
import { api, download, useApi } from '../api.js'
import { Full, Act, Btn, Card, Check, Field, Load, Metric, Metrics, Msg, Multi, Page, Pick, useApp, useDirty } from '../ui.jsx'

const ST = { MATCHED: ['✅ Matched', 'green'], DIFFERENCE: ['Difference', 'orange'], SAME_SIGN: ['Same sign', 'red'], ONE_SIDE_ONLY: ['One side only', 'pan'] }
const EMPTY = { name: '', entities: [], pairs: [], dismissed: {}, extra: {}, picks: {} }

export default function Contra() {
  const { fy, toast, confirm } = useApp()
  const q = useApi('contra_page', { fy })
  const [g, setG] = useState(EMPTY), [grp, setGrp] = useState(''), [src, setSrc] = useState(''), [all, setAll] = useState(false)
  const [m, setM] = useState(null), [wait, setWait] = useState(false), [dirty, setDirty] = useState(false), [add, setAdd] = useState('')
  const pairs = useRef([]), seq = useRef(0)
  useDirty(dirty)
  const source = g.entities.includes(src) ? src : g.entities[0]
  const per = (k) => g[k][source] || (k === 'picks' ? {} : [])
  const upd = (x) => { setG({ ...g, ...x }); setDirty(true) }
  const one = (k, v) => upd({ [k]: { ...g[k], [source]: v } })
  useEffect(() => {
    if (g.entities.length < 2) { setM(null); return }
    const id = ++seq.current; setWait(true)
    api('contra_map', { fy, entities: g.entities, source, pairs: pairs.current, picks: per('picks'), extra: per('extra'), dismissed: per('dismissed'), show_all: all })
      .then((r) => { if (id !== seq.current) return; pairs.current = r.pairs; setM({ ...r, source }) })
      .catch((e) => id === seq.current && toast(e.message, true)).finally(() => id === seq.current && setWait(false))
  }, [g, source, all, fy])
  const openGroup = async (k) => {
    if (dirty && !await confirm({ title: 'Unsaved changes', text: 'Open another group without saving this one?', yes: 'Open without saving', danger: true })) return
    seq.current++; setGrp(k); setM(null); setDirty(false); setSrc('')
    try { const r = k ? await api('contra_group', { fy, group: k }) : EMPTY; pairs.current = r.pairs; setG({ ...EMPTY, ...r }) } catch (e) { toast(e.message, true) }
  }
  const pick = (led, v) => one('picks', { ...per('picks'), [led]: v })
  const reset = async () => { if (await confirm({ title: 'Reset this book', text: `Forget the mapping of ${source} and start again from the suggestions?`, yes: 'Reset', danger: true })) {
    pairs.current = pairs.current.filter((x) => x.A !== source && x.B !== source)
    upd({ picks: { ...g.picks, [source]: {} }, extra: { ...g.extra, [source]: [] }, dismissed: { ...g.dismissed, [source]: [] } }) } }
  const remove = (led) => {
    pairs.current = pairs.current.filter((x) => !((x.A === source && x.A_Ledger === led) || (x.B === source && x.B_Ledger === led)))
    const pk = { ...per('picks') }; delete pk[led]
    upd({ picks: { ...g.picks, [source]: pk }, extra: { ...g.extra, [source]: per('extra').filter((x) => x !== led) }, dismissed: { ...g.dismissed, [source]: [...new Set([...per('dismissed'), led])] } })
  }
  return <Page title="Contra Balances" sub="Do two concerns of the same group show the same balance for each other?">
    <Load q={q}>{(d) => d.entities.length < 2 ? <Msg kind="warn">This needs at least two companies extracted for {fy}.</Msg> : <>
      <Card title="Group"><div className="form">
        <Field label="Saved group"><Pick value={grp} options={[['', 'New group'], ...d.groups]} onChange={openGroup} /></Field>
        <Multi label="Concerns" options={d.entities} value={g.entities} onChange={(v) => { pairs.current = pairs.current.filter((x) => v.includes(x.A) && v.includes(x.B)); upd({ entities: v }) }} placeholder="Choose two or more…" />
        <Field label="Group name"><input value={g.name} onChange={(e) => upd({ name: e.target.value })} /></Field>
        <Act kind="main-act" disabled={!g.name.trim() || g.entities.length < 2 || wait} run={async () => { const r = await api('contra_save', { fy, ...g, pairs: pairs.current }); setDirty(false); setGrp(r.group); await q.reload(); return r }}>Save group</Act></div></Card>
      {g.entities.length < 2 ? <Msg>Choose at least two concerns.</Msg> : !m ? <div className="wait"><i className="spin" /> Matching ledgers…</div> : <div className={wait ? 'stale' : ''}>
        <Metrics><Metric label="Pairs" value={m.summary.total} /><Metric label="Matched" value={m.summary.matched} tone="good" /><Metric label="Difference" value={m.summary.difference} tone={m.summary.difference ? 'bad' : ''} /><Metric label="Same sign" value={m.summary.same_sign} tone={m.summary.same_sign ? 'bad' : ''} /><Metric label="One side only" value={m.summary.one_side} /></Metrics>
        <Card title="Match ledgers" right={<><Field label="Books of"><Pick value={source} options={g.entities} onChange={(v) => { setSrc(v); setAdd('') }} /></Field><Check value={all} onChange={setAll}>Show all ledgers</Check><Btn onClick={reset}>Reset this book</Btn></>}>
          <Full><div className="tablewrap" style={{ maxHeight: 480 }}><table className="plain"><thead><tr><th>Ledger in {m.source}</th><th className="num">Balance</th><th>Other concern</th><th>Ledger in its books</th><th className="num">Balance</th><th>Result</th><th /></tr></thead>
            <tbody>{m.rows.map((r) => { const o = [...(m.options[r.concern] || []), ...(r.extra_option ? [r.extra_option] : [])]; return <tr key={r.ledger} className={ST[r.status]?.[1] || ''}>
              <td title={r.group}>{r.ledger}</td><td className="num">{r.balance}</td>
              <td><Pick value={r.concern} options={[['', '— none —'], ...m.others]} onChange={(v) => pick(r.ledger, { concern: v })} /></td>
              <td>{r.concern && <Pick value={r.target} style={{ maxWidth: 380 }} options={[['', '— none —'], ...o.map(([n, b]) => [n, `${n}  ·  ${b}`])]} onChange={(v) => pick(r.ledger, { concern: r.concern, ledger: v })} />}</td>
              <td className="num">{r.target_balance}</td><td>{r.clash ? `⚠️ Already matched with ${r.clash}` : r.status ? `${ST[r.status][0]} ${r.diff}` : ''}</td>
              <td><button type="button" className="x" title="Remove this row" onClick={() => remove(r.ledger)}>✕</button></td></tr> })}</tbody></table>{!m.rows.length && <p className="empty">No ledger of this book looks like another concern. Add one below.</p>}</div></Full>
          <div className="form"><Field label="Add a ledger of this book" wide><input list="contra-pool" value={add} onChange={(e) => setAdd(e.target.value)} /></Field><datalist id="contra-pool">{m.pool.map((x) => <option key={x} value={x} />)}</datalist>
            <Btn disabled={!m.pool.includes(add)} onClick={() => { one('extra', [...per('extra'), add]); setAdd('') }}>Add</Btn>
            {per('dismissed').length > 0 && <Btn onClick={() => one('dismissed', [])}>Bring back {per('dismissed').length} removed</Btn>}</div></Card>
        {m.has_result && <Card title="Balances between concerns" small="each row = that concern's own books" right={<Act run={() => download('contra_csv', { fy, name: g.name, pairs: pairs.current })}>⬇ CSV</Act>}>
          <Full><div className="tablewrap"><table className="plain pin1"><thead><tr><th>Books of</th>{m.matrix.codes.map((c, i) => <th key={c} className="num" title={m.matrix.names[i]}>{c}</th>)}</tr></thead>
            <tbody>{m.matrix.cells.map((row, i) => <tr key={i}><td><b>{m.matrix.codes[i]}</b> {m.matrix.names[i]}</td>{row.map((c, j) => <td key={j} className={`num ${c?.status ? ST[c.status][1] : ''}`} title={c?.status && ST[c.status][0]}>{c === null ? '—' : c.text || ''}</td>)}</tr>)}</tbody></table></div></Full>
          <div className="keys">{Object.entries({ green: '#E6F6E9', orange: '#FFECD1', red: '#FFE5E5', pan: '#FFF6D6' }).map(([k, c]) => <span key={k}><i style={{ background: c }} />{Object.values(ST).find((x) => x[1] === k)[0].replace('✅ ', '')}</span>)}</div></Card>}
      </div>}
    </>}</Load></Page>
}
