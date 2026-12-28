import React, { useState } from 'react'
import { api, download, useApi } from '../api.js'
import { money, rs } from '../format.js'
import { Act, Btn, Card, Check, Grid, Load, Metric, Metrics, Msg, Multi, Page, Pick, Tabs, TGrid, useApp, useDirty } from '../ui.jsx'

export default function Clause44() {
  const { at, rev } = useApp()
  const [scope, setScope] = useState(undefined), [tab, setTab] = useState('t'), [kw, setKw] = useState(null), [work, setWork] = useState(null)
  const q = useApi('c44_page', { ...at, rev, scope })
  useDirty(!!work)
  return <Page title="Clause 44 (GST)" sub="Form 3CD: expenditure split by GST registration of the supplier" right={q.data && !q.data.blocked && <Act run={() => download('c44_xlsx', at)}>⬇ Working paper</Act>}>
    <Load q={q}>{(d) => {
      if (d.blocked) return <Msg kind="warn">{d.blocked}</Msg>
      const s = d.summary, sc = d.scope, set = (x) => setScope({ ...sc, ...x })
      const words = kw ?? sc.exclude_keywords.join('\n')
      const rows = work || d.suppliers
      return <>
        {d.seeded && <Msg>Supplier categories were brought from {d.prev}. Please review them.</Msg>}
        <Card title="What counts as expenditure"><div className="form"><Check value={sc.include_capital} onChange={(v) => set({ include_capital: v })}>Include capital additions</Check>
          <Multi label="Leave out ledgers" options={d.heads} value={sc.exclude_ledgers} onChange={(v) => set({ exclude_ledgers: v })} placeholder="None" /></div>
          <details><summary>Exclusion keywords ({sc.exclude_keywords.length})</summary><p className="note">A ledger whose name contains one of these words is left out (employee and statutory costs are not a GST supply). One per line. Depreciation is always left out.</p>
            <textarea rows={7} style={{ width: 320 }} value={words} onChange={(e) => setKw(e.target.value)} /><div><Btn disabled={kw === null} onClick={() => { set({ exclude_keywords: words.split('\n').map((x) => x.trim()).filter(Boolean) }); setKw(null) }}>Apply keywords</Btn></div></details></Card>
        <Metrics><Metric label="Total expenditure (2)" value={rs(s.total)} /><Metric label="Registered (6)" value={rs(s.registered)} /><Metric label="Not registered (7)" value={rs(s.not_registered)} /><Metric label="Under review" value={rs(s.review || 0)} tone={s.review > 0.5 ? 'bad' : ''} /></Metrics>
        {s.review > 0.5 ? <Msg kind="warn">{rs(s.review)} is under review: registered suppliers with no GST on the voucher. Classify them under Supplier categories so that (2) = (6) + (7).</Msg> : <Msg kind="ok">✅ Reconciles: (2) = (6) + (7), and (6) = (3) + (4) + (5).</Msg>}
        <Tabs value={tab} onChange={setTab} options={[['t', 'Clause 44 table'], ['s', 'Supplier categories'], ['r', 'Reconciliation'], ['v', 'Review']]} />
        {tab === 't' && <Card title="Clause 44"><div className="tablewrap"><table className="plain"><thead><tr>{['Total (2)', 'Exempt (3)', 'Composition (4)', 'Other registered (5)', 'Total registered (6)', 'Under review', 'Not registered (7)'].map((h) => <th key={h} className="num">{h}</th>)}</tr></thead>
          <tbody><tr>{[s.total, s.exempt, s.composition, s.other, s.registered, s.review || 0, s.not_registered].map((v, i) => <td key={i} className="num">{money(v)}</td>)}</tr></tbody></table></div>
          <h3>By expenditure head</h3><TGrid t={d.by_head} search total /></Card>}
        {tab === 's' && <Card title="Supplier categories" right={<Act kind="main-act" disabled={!work} run={async () => { const r = await api('c44_suppliers_save', { ...at, rows }); setWork(null); await q.reload(); return r }}>Save categories</Act>}>
          <p className="note">Review = registered, but no GST seen on the voucher. Set each to Exempt, Other registered or Composition. Tally does not say who is under composition.</p>
          <Suppliers rows={rows} cats={d.categories} setRows={setWork} /></Card>}
        {tab === 'r' && <><Card title="Books to Clause 44"><TGrid t={d.recon} /><p>Per books: <b>{rs(s.books_total || 0)}</b> · left out: <b>{rs(s.excluded || 0)}</b> · Clause 44 (2): <b>{rs(s.total)}</b></p></Card><Card title="Left out of total expenditure"><TGrid t={d.excluded} search total empty="✅ Nothing left out." /></Card></>}
        {tab === 'v' && <><Card title="Pending review" small="registered supplier, no GST on the voucher"><TGrid t={d.review} search total empty="✅ Nothing pending review." /></Card>
          <Card title="Parties with no GSTIN" small="treated as not registered; correct the GSTIN in Tally if any is registered"><TGrid t={d.no_gstin} search total empty="✅ None." /></Card><Card title="Exempt (3)" small="suppliers you marked as exempt"><TGrid t={d.exempt} search total empty="✅ None." /></Card></>}
      </>
    }}</Load></Page>
}

function Suppliers({ rows, cats, setRows }) {
  const [sel, setSel] = useState(new Set()), [to, setTo] = useState(cats[0])
  const key = (r) => `${r.Party}|${r.GSTIN}`
  const put = (ks, v) => setRows(rows.map((r) => (ks.has(key(r)) ? { ...r, Category: v } : r)))
  return <Grid cols={[{ key: 'Party', label: 'Party', w: 360 }, { key: 'GSTIN', label: 'GSTIN', w: 170 }, { key: 'Amount', label: 'Amount', kind: 'money0', w: 150 }, { key: 'Category', label: 'Category', w: 180, render: (r) => <Pick value={r.Category} options={cats} onChange={(v) => put(new Set([key(r)]), v)} /> }]}
    edit rows={rows} rowKey={key} sel={sel} onSel={setSel} height={520} search="Search party, GSTIN or category…" tools={<><Pick value={to} options={cats} onChange={setTo} /><Btn disabled={!sel.size} onClick={() => { put(sel, to); setSel(new Set()) }}>Apply to ticked</Btn></>} />
}
