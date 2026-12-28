import React, { useState } from 'react'
import { api, download, useApi } from '../api.js'
import { rs } from '../format.js'
import { Act, Card, Field, Load, Metric, Metrics, Msg, Multi, Page, Pick, TGrid, useApp, useDirty } from '../ui.jsx'

export default function Related() {
  const { at, rev, go } = useApp()
  const q = useApi('related_page', { ...at, rev })
  const [work, setWork] = useState(null), [file, setFile] = useState(''), [shown, setShown] = useState(null)
  useDirty(!!work)
  const r = useApi('related_report', shown)
  return <Page title="Related Parties" sub="Balances and transactions with the parties you mark">
    <Load q={q}>{(d) => { const sel = work || d.selected, f = d.files.includes(file) ? file : d.files[0]; return !d.ledgers.length ? <Msg kind="warn">No ledgers yet. <button type="button" className="link" onClick={() => go('extract')}>Extract from Tally</button></Msg> : <>
      <Card title="Parties"><div className="form"><Multi label="Related party ledgers" options={d.ledgers} value={sel} onChange={setWork} placeholder="Choose…" />
        <Act disabled={!work} run={async () => { const x = await api('related_save', { ...at, selected: sel }); setWork(null); await q.reload(); return x }}>Save selection</Act>
        {d.files.length > 0 && <Field label="Analysis run"><Pick value={f} options={d.files} onChange={setFile} /></Field>}
        <Act kind="main-act" disabled={!sel.length || !f} run={async () => setShown({ ...at, file: f, selected: sel })}>Show report</Act></div>
        {sel.length > 0 && <div className="chips">{sel.map((s) => <button type="button" key={s} title="Remove" onClick={() => setWork(sel.filter((x) => x !== s))}>{s} ✕</button>)}</div>}
        {!d.files.length && <Msg kind="warn">Run the Analysis first; the report reads it. <button type="button" className="link" onClick={() => go('analysis')}>Open Analysis</button></Msg>}</Card>
      {shown && <Load q={r}>{(x) => x.empty ? <Msg>No data for these parties.</Msg> : <Card title="Related party report" small="debit = negative, credit = positive" right={<Act run={() => download('related_xlsx', shown)}>⬇ Excel</Act>}>
        <Metrics><Metric label="Opening balance" value={rs(x.totals.$OpeningBalance)} /><Metric label="Closing balance" value={rs(x.totals.$ClosingBalance)} /><Metric label="Sales" value={rs(x.totals.Total_Sales)} /><Metric label="Purchases" value={rs(x.totals.Total_Purchases)} /></Metrics>
        <TGrid t={x.table} search total label={(k) => ({ PartyLedgerName: 'Party', $OpeningBalance: 'Opening balance', $ClosingBalance: 'Closing balance' }[k] || k.replaceAll('_', ' '))} /></Card>}</Load>}
    </> }}</Load></Page>
}
