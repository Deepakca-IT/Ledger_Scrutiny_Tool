import React, { useState } from 'react'
import { api, download, useApi } from '../api.js'
import { rs } from '../format.js'
import { Act, Btn, Card, Check, Field, FileBtn, Grid, Load, Metric, Metrics, Msg, Multi, Page, Pick, Seg, Tabs, TGrid, useApp, useDirty } from '../ui.jsx'

const Keys = () => <div className="keys"><span><i style={{ background: '#FFF6D6' }} />PAN missing</span><span><i style={{ background: '#FFE5E5' }} />TDS expected, not deducted</span><span><i style={{ background: '#FFECD1' }} />Difference between books and Winman</span><span><i style={{ background: '#E6F6E9' }} />OK</span></div>

export default function Tds() {
  const { at, rev, go, confirm, toast } = useApp()
  const q = useApi('tds_page', { ...at, rev })
  const [file, setFile] = useState(''), [tab, setTab] = useState('x')
  return <Page title="TDS Compliance" sub="Expected TDS against books and Winman, party by party">
    <Load q={q}>{(d) => {
      if (!d.rules) return <Msg kind="warn">Save the TDS Rules first. <button type="button" className="link" onClick={() => go('tdsrules')}>Open TDS Rules</button></Msg>
      if (!d.files.length) return <Msg kind="warn">No analysis yet. <button type="button" className="link" onClick={() => go('analysis')}>Run the Analysis</button></Msg>
      const f = d.files.includes(file) ? file : d.files[0]
      return <>
        <div className="form"><Field label="Analysis run"><Pick value={f} options={d.files} onChange={setFile} /></Field>
          <Btn kind="danger" onClick={async () => { if (await confirm({ title: 'Delete run file', text: `Delete ${f}? This cannot be undone.`, yes: 'Delete', danger: true })) try { toast((await api('tds_delete', { ...at, file: f })).message); q.reload() } catch (e) { toast(e.message, true) } }}>Delete this run</Btn></div>
        <Tabs value={tab} onChange={setTab} options={[['x', 'Explore'], ['r', 'Report builder']]} />
        {tab === 'x' ? <Explore key={f} p={{ ...at, file: f }} /> : <Builder key={f} p={{ ...at, file: f }} />}</>
    }}</Load></Page>
}

const NONE = { base_group: [], led_group: [], led_parent: [], expense: [], party: [] }
function Explore({ p }) {
  const o = useApi('tds_open', p)
  const [f, setF] = useState(NONE), [view, setView] = useState('head'), [pv, setPv] = useState('party'), [open, setOpen] = useState(new Set())
  const any = Object.values(f).some((x) => x.length)
  const arg = { ...p, filters: f, view, pur_view: pv }
  const q = useApi('tds_explore', any ? arg : null)
  const M = (k, l) => <Multi label={l} options={o.data[k]} value={f[k]} onChange={(v) => setF({ ...f, [k]: v })} />
  const dl = (what) => <Act run={() => download('tds_xlsx', { ...arg, what })}>⬇ Excel</Act>
  const Tot = ({ t }) => <Metrics><Metric label="Expense amount" value={rs(t['Expense Amount'])} /><Metric label="TDS in books" value={rs(t['TDS Books'])} /><Metric label="TDS in Winman" value={rs(t['TDS Winman'])} /><Metric label="Difference" value={rs(t.Difference)} /></Metrics>
  return <Load q={o}>{() => <>
    {!o.data.winman && <Msg>This analysis was run without Winman. TDS in Winman is nil, so the comparison with books does not show a real shortfall.</Msg>}
    <div className="form">{M('base_group', 'Base group')}{M('led_group', 'Ledger group')}{M('led_parent', 'Ledger parent')}{M('expense', 'Expense head')}{M('party', 'Party')}{any && <Btn onClick={() => setF(NONE)}>Clear filters</Btn>}</div>
    {!any ? <Msg>Pick a filter to see the details.</Msg> : <Load q={q}>{(d) => <>
      {!d.expense && !d.purchase && !d.sales && <Msg>Nothing matches these filters.</Msg>}
      {d.expense && <Card title="Expense & TDS" right={<><Seg value={view} options={[['head', 'By expense head'], ['party', 'By party']]} onChange={setView} />{dl('expense')}</>}>
        <Tot t={d.expense.totals} /><Keys />
        {d.expense.party ? <TGrid t={d.expense.party} search="Search party or PAN…" /> : <div className="checks">{(d.expense.heads || []).map((h) => { const on = open.has(h.head) || d.expense.heads.length === 1; return <div className="chk" key={h.head}>
          <button type="button" aria-expanded={on} onClick={() => { const n = new Set(open); if (!n.delete(h.head)) n.add(h.head); setOpen(n) }}><span>{on ? '▾' : '▸'}</span><b>{h.head}</b><span className="badge ok">{rs(h.totals['Expense Amount'])}</span></button>
          {on && <div><Tot t={h.totals} /><TGrid t={h.table} search="Search party or PAN…" /></div>}</div> })}</div>}</Card>}
      {d.purchase && <Card title="Purchases" right={<><Seg value={pv} options={[['party', 'By party'], ['pan', 'By PAN (194Q)']]} onChange={setPv} />{dl('purchase')}</>}>
        <Metrics><Metric label="Purchases" value={rs(d.purchase.total)} /><Metric label="TDS in books" value={rs(d.purchase.tds)} /></Metrics><TGrid t={d.purchase.table} search="Search party or PAN…" /></Card>}
      {d.sales && <Card title="Sales" right={dl('sales')}><Metrics><Metric label="Net sales" value={rs(d.sales.total)} /></Metrics><TGrid t={d.sales.table} search="Search party or PAN…" /></Card>}
    </>}</Load>}</>}</Load>
}

function Builder({ p }) {
  const { toast } = useApp()
  const q = useApi('rb_open', p)
  const [st, setSt] = useState(null), [dirty, setDirty] = useState(false), [sel, setSel] = useState(new Set()), [to, setTo] = useState('Standalone'), [name, setName] = useState('')
  useDirty(dirty)
  const d = st || q.data
  const apply = async (fn, params) => { const r = await api(fn, { ...p, ...params }); setSt(r); setDirty(true); return r }
  const calc = (b) => apply('rb_calc', { buckets: b }).catch((e) => toast(e.message, true))
  const move = (bucket, heads = sel) => { const a = { ...d.buckets.assignments }; heads.forEach((h) => { a[h] = bucket }); setSel(new Set()); return calc({ ...d.buckets, assignments: a }) }
  return <Load q={q}>{() => {
    const b = d.buckets, cols = [{ key: 'h', label: 'Expense head', w: 400 }, { key: 'b', label: 'Bucket', w: 260, render: (r) => <Pick value={r.b} options={d.options} onChange={(v) => move(v, [r.h])} /> }, { key: 's', label: 'Suggested group', w: 260 }]
    return <Card title="Report builder" small="each group or standalone head becomes one sheet" right={<><Act run={() => download('rb_csv', { ...p, buckets: b })}>⬇ Bucket list (CSV)</Act>
      <FileBtn accept=".csv" onFile={async (csv) => { const r = await apply('rb_upload', { csv, buckets: b }), s = r.stats; return { message: `${s.matched} heads matched, ${s.updated} changed${s.new_groups.length ? `, new groups: ${s.new_groups.join(', ')}` : ''}${s.unknown.length ? `. Not found: ${s.unknown.slice(0, 5).join(', ')}` : ''}` } }}>Upload CSV…</FileBtn>
      <Act disabled={!d.n_suggested} run={() => apply('rb_suggest', { buckets: b })}>Apply suggestions ({d.n_suggested} groups)</Act></>}>
      <Metrics><Metric label="Sheets in the report" value={d.sheets} /><Metric label="Groups used" value={d.groups_used} /><Metric label="Not for report" value={d.not_for_report} /></Metrics>
      {d.long_names.length > 0 && <Msg kind="warn">Excel sheet names stop at 31 characters. These will be cut: {d.long_names.join(', ')}</Msg>}
      <div className="form"><Field label="New group"><input value={name} onChange={(e) => setName(e.target.value)} /></Field><Btn disabled={!name.trim()} onClick={() => { calc({ ...b, groups: [...b.groups, name.trim()] }); setTo(name.trim()); setName('') }}>Add group</Btn>
        {b.groups.length > 0 && <div className="chips">{b.groups.map((g) => <button type="button" key={g} title="Remove this group" onClick={() => calc({ ...b, groups: b.groups.filter((x) => x !== g) })}>{g} ✕</button>)}</div>}</div>
      <Grid edit cols={cols} rows={d.heads.map((h) => ({ h, b: b.assignments[h], s: d.suggested[h] || '' }))} rowKey={(r) => r.h} sel={sel} onSel={setSel} search="Search head or bucket…" tools={<><Pick value={d.options.includes(to) ? to : 'Standalone'} options={d.options} onChange={setTo} /><Btn disabled={!sel.size} onClick={() => move(d.options.includes(to) ? to : 'Standalone')}>Move ticked</Btn></>} />
      <div className="form"><Act run={async () => { const r = await api('rb_save', { ...p, buckets: b }); setDirty(false); return r }}>Save allocation</Act><Act kind="main-act" disabled={!d.sheets} run={async () => { await download('rb_report', { ...p, buckets: b }); setDirty(false) }}>⬇ Generate Excel report</Act></div>
    </Card>
  }}</Load>
}
