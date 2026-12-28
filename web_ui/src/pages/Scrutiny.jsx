import React, { useState } from 'react'
import { api, download, useApi } from '../api.js'
import { Act, Btn, Card, Check, Field, FileBtn, JobBox, Load, Msg, Page, Pick, Seg, TGrid, useApp } from '../ui.jsx'
import { Companies } from './Extract.jsx'

export default function Scrutiny() {
  const { at, rev, ctx, busy, startJob } = useApp()
  const q = useApi('scrutiny_page', { ...at, rev })
  const [mode, setMode] = useState('skip'), [up, setUp] = useState(false), [pick, setPick] = useState([]), [replace, setReplace] = useState(true), [file, setFile] = useState('')
  return <Page title="Ledger Scrutiny" sub="Runs every check on the extracted ledgers and vouchers">
    <Load q={q}>{(d) => { const f = d.files.includes(file) ? file : d.files[0]; return <>
      <Card title="Run">
        <p>Report period: <b>{d.period}</b> <span className="muted">(change it at the top of the page)</span></p>
        {d.mid_year ? <Msg>The opening balance check is skipped because the period starts after 1 April.</Msg> : <>
          <Field label="Compare opening balances with last year's closing"><Seg value={mode} onChange={setMode} options={[['skip', 'Skip'], ['upload', 'Upload a file'], ['tally', 'Extract from Tally']]} /></Field>
          {mode === 'upload' && <div className="form"><Act run={() => download('prev_template')}>⬇ Template</Act>
            <FileBtn accept=".xlsx,.csv" onFile={async (x) => { const r = await api('prev_upload', { ...at, file: x }); setUp(true); return r }}>Choose file…</FileBtn>{up && <span>✅ File uploaded</span>}
            <span className="muted">Debit = negative, credit = positive</span></div>}
          {mode === 'tally' && <>
            <p className="note">Reads last year's closing balances (as at 31 March). Open last year's company in Tally, or this year's if its books also hold last year.{ctx.is_group && " Branches are matched by name, ignoring the year in it."}</p>
            <Companies grp={ctx.is_group} year="prev" pick={pick} setPick={setPick} />
            {ctx.is_group && pick.length > 0 && <Check value={replace} onChange={setReplace}>Replace last year's balances extracted earlier</Check>}
            <div className="form"><Act disabled={busy || !pick.length} run={() => startJob('prev_extract', { ...at, pick, replace })}>Extract last year's balances</Act>
              {d.prev_branches.length > 1 && <Act disabled={busy} run={() => startJob('prev_consolidate', at)}>Consolidate last year (optional)</Act>}</div>
            {d.prev_branches.length > 0 && <p>Extracted: {d.prev_branches.map((x) => x.replaceAll('_', ' ')).join('; ')}</p>}
            <JobBox name="prev_extract" /><JobBox name="prev_consolidate" /></>}</>}
        <div className="form"><Act kind="main-act" disabled={busy || (mode === 'upload' && !up && !d.mid_year)} run={() => startJob('scrutiny', { ...at, ob_mode: d.mid_year ? 'skip' : mode, uploaded: up })}>▶ Run Ledger Scrutiny</Act></div>
        <JobBox name="scrutiny" />
      </Card>
      {d.ran_for && d.files.length > 0 && <Msg kind="warn">⚠️ The report below was run for {d.ran_for[0]} to {d.ran_for[1]}. The report period has changed since; run it again.</Msg>}
      {!d.files.length ? <Msg>No scrutiny report yet. Run it above.</Msg> : <>
        {d.files.length > 1 && <Field label="Report"><Pick value={f} options={d.files} onChange={setFile} /></Field>}<Report key={f + rev} p={{ ...at, file: f, rev }} /></>}
    </> }}</Load>
  </Page>
}

function Report({ p }) {
  const q = useApi('scrutiny_report', p)
  const [open, setOpen] = useState(new Set())
  const flip = (s) => { const n = new Set(open); if (!n.delete(s)) n.add(s); setOpen(n) }
  return <Load q={q}>{({ checks }) => {
    const bad = checks.filter((c) => c.rows > 0).sort((a, b) => b.rows - a.rows), ok = checks.filter((c) => !c.rows)
    return <>
      <div className="page-head"><h2>{bad.length} of {checks.length} checks have exceptions</h2>{open.size > 0 && <Btn onClick={() => setOpen(new Set())}>Minimise all</Btn>}</div>
      {!bad.length && <Msg kind="ok">✅ No exceptions in any check.</Msg>}
      <div className="checks">{bad.map((c) => <div className="chk" key={c.sheet}>
        <button type="button" aria-expanded={open.has(c.sheet)} onClick={() => flip(c.sheet)}><span>{open.has(c.sheet) ? '▾' : '▸'}</span><b>{c.no}. {c.title}</b><span className="badge">{c.rows.toLocaleString('en-IN')} rows</span></button>
        {open.has(c.sheet) && <Sheet p={p} c={c} />}</div>)}</div>
      {ok.length > 0 && <details className="fold" style={{ marginTop: 12 }}><summary>✅ Checks with no exceptions ({ok.length})</summary>{ok.map((c) => <div key={c.sheet}>✓ {c.no}. {c.title}</div>)}</details>}
    </>
  }}</Load>
}
function Sheet({ p, c }) {
  const q = useApi('scrutiny_sheet', { ...p, sheet: c.sheet })
  return <div>{c.remarks && <p><b>Remarks:</b> {c.remarks}</p>}{c.action && <p><b>Action:</b> {c.action}</p>}
    <Load q={q}>{(t) => <TGrid t={t} search tools={<Act run={() => download('scrutiny_xlsx', { ...p, sheet: c.sheet })}>⬇ Excel</Act>} />}</Load></div>
}
