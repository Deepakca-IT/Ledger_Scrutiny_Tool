import React, { useMemo, useState } from 'react'
import { api, download, useApi } from '../api.js'
import { money } from '../format.js'
import { Act, Btn, Card, Field, FileBtn, Grid, Load, Metric, Metrics, Modal, Msg, Page, Pick, Seg, useApp } from '../ui.jsx'

const TONE = { Difference: 'orange', 'Only in Black Horse': 'red', 'Only in Tally': 'pan' }
const COLORS = { '#FFECD1': 'Amounts differ', '#FFE5E5': 'Only in Black Horse', '#FFF6D6': 'Only in Tally', '#E6F6E9': 'Matched, or accepted' }
const isOpen = (r) => r.status !== 'Matched' && (!r.mark || r.changed)

export default function Opening() {
  const [kind, setKind] = useState('')                // '' = the server chooses: closing when the year is complete
  return <Body key={kind} kind={kind} setKind={setKind} />
}

function Body({ kind, setKind }) {
  const { at: here, rev, go, confirm, toast } = useApp()
  const q = useApi('opening_page', { ...here, kind, rev })
  const at = { ...here, kind: q.data?.kind || kind }, close = at.kind === 'closing'
  const [show, setShow] = useState('open'), [sel, setSel] = useState(new Set()), [one, setOne] = useState(''), [mark, setMark] = useState('Entry to be passed'), [tol, setTol] = useState(null), [side, setSide] = useState('')
  const set = async (fn, p) => { await api(fn, { ...at, ...p }); await q.reload() }
  const quick = (fn, p, then) => set(fn, p).then(then, (e) => toast(e.message, true))
  const upload = async (file) => { const r = await api('opening_upload', { ...at, file }); setSel(new Set()); await q.reload(); return r }
  const d = q.data
  const shown = useMemo(() => (d?.rows || []).filter((r) => (show === 'open' ? isOpen(r) : show === 'diff' ? r.status !== 'Matched' : show === 'pass' ? r.mark === 'Entry to be passed' : true)), [d, show])
  const rows = useMemo(() => (side ? shown.filter((r) => r.side === side) : shown), [shown, side])
  const count = (s) => shown.filter((r) => r.side === s).length
  const multi = d?.branches?.length > 0
  const short = Object.fromEntries((d?.branches || []).map(([n, s]) => [s.replaceAll('_', ' '), n]))
  const cols = [...(multi ? [{ key: 'branch', label: 'Branch', w: 110, get: (x) => short[x.branch] || x.branch }] : []),
    { key: 'name', label: 'Ledger', w: 280, render: (r) => <button type="button" className="link" title={r.name + (r.tally_name && r.tally_name !== r.name ? `\nIn Tally: ${r.tally_name}` : '')} onClick={() => setOne(r.id)}>{r.name}</button> },
    ...(close ? [{ key: 'side', label: 'BS / P&L', w: 100 }] : []),
    { key: 'audited', label: 'Audited', kind: 'money0', w: 118 }, { key: 'tally', label: close ? 'Tally closing' : 'Tally opening', kind: 'money', w: 118 }, { key: 'diff', label: 'Difference', kind: 'money', w: 118 },
    { key: 'status', label: 'Result', w: 145 }, { key: 'mark', label: 'Marked as', w: 150, get: (r) => (r.mark && r.changed ? `⚠️ Changed (${r.mark})` : r.mark) }, { key: 'remark', label: 'Remark', w: 220 }]
  return <Page title="Audited Balance Check" sub={!at.kind ? '' : close ? 'Audited balances in Black Horse against the closing balances of the same year in Tally' : "Last year's audited balances in Black Horse against this year's openings in Tally"}>
    <Load q={q}>{() => <><div style={{ marginBottom: 12 }}><Seg value={d.kind} onChange={setKind} options={[['closing', `Closing, 31 March ${+here.fy.slice(0, 4) + 1}`], ['opening', `Opening, 1 April ${here.fy.slice(0, 4)}`]]} /></div>
    {!d.ready ? <Msg kind="warn">No Tally data for {at.fy} yet. <button type="button" className="link" onClick={() => go('extract')}>Extract from Tally</button></Msg> : d.part ? <Msg kind="warn">The closing check needs Tally data up to {d.date}. The data here is up to {d.part}. When the year is complete, <button type="button" className="link" onClick={() => go('extract')}>extract again up to 31 March</button>.</Msg> : !d.book ? <Card title="Add the Black Horse file">
      <p className="note">Choose the final audited workbook. Its T_B sheet must have balances as at {d.date}. The file itself is only read; the balances are kept with this company and year. If it also has the other year, the other tab is filled too.</p>
      <FileBtn kind="main-act" accept=".xlsb,.xlsx,.xlsm" onFile={upload}>Choose Black Horse file…</FileBtn></Card> : <>
      <Card title={`Audited balances as at ${d.date}`} right={<FileBtn accept=".xlsb,.xlsx,.xlsm" onFile={async (f) => { if (await confirm({ title: 'Replace the audited balances', text: `Use ${f.name} in place of ${d.book.file}? Your marks, remarks and ledger links stay.`, yes: 'Replace' })) return upload(f) }}>Replace file…</FileBtn>}>
        <p className="note"><b>{d.book.company || 'Company name not found in the file'}</b> · {d.book.file} · {d.book.ledgers} ledgers · added {d.book.added}</p>
        {d.warnings.map((w) => <Msg key={w} kind="warn">⚠️ {w}</Msg>)}
        <div className="form">{d.branches.map(([n, s]) => <Field key={n} label={`${n || '(no branch name)'} in Tally`}><Pick value={s} options={[['', 'Not chosen'], ...d.stems]} onChange={(v) => quick('opening_settings', { branches: { ...Object.fromEntries(d.branches), [n]: v } })} /></Field>)}
          <Field label="Ignore differences up to ₹"><input type="number" min="0" style={{ width: 110 }} value={tol ?? d.tolerance} onChange={(e) => setTol(e.target.value)} /></Field>
          {tol !== null && Number(tol) !== d.tolerance && <Act run={async () => { await set('opening_settings', { tolerance: tol }); setTol(null) }}>Apply</Act>}</div></Card>
      <Metrics><Metric label="Matched" value={d.summary.matched} tone="good" /><Metric label="Still to look at" value={d.summary.open} tone={d.summary.open ? 'bad' : 'good'} /><Metric label="Entry to be passed" value={d.summary.pass} /><Metric label="Accepted or regrouping" value={d.summary.closed} /></Metrics>
      <Card title="Ledgers" small="debit = positive, credit = negative" right={<><Act disabled={!d.summary.pass} run={() => download('opening_xlsx', { ...at, what: 'entries' })}>⬇ Entries for management</Act><Act disabled={!d.summary.diff} run={() => download('opening_xlsx', { ...at, what: 'all' })}>⬇ All differences</Act></>}>
        <Seg value={show} onChange={(v) => { setShow(v); setSel(new Set()) }} options={[['open', `Still to look at (${d.summary.open})`], ['diff', `All differences (${d.summary.diff})`], ['pass', `To be passed (${d.summary.pass})`], ['all', `Everything (${d.rows.length})`]]} />
        <Grid key={`${show}${multi}${side}`} cols={cols} rows={rows} rowKey={(r) => r.id} sel={sel} onSel={setSel} search="Search ledger, result or remark…" rowCls={(r) => (isOpen(r) || r.mark === 'Entry to be passed' ? TONE[r.status] : 'green')}
          empty={show === 'open' ? 'Nothing left to look at.' : 'Nothing to show.'}
          tools={<>{close && <Pick aria-label="Balance sheet or P&L" value={side} options={[['', `BS and P&L (${shown.length})`], ['BS', `Balance sheet (${count('BS')})`], ['P&L', `P&L (${count('P&L')})`]]} onChange={(v) => { setSide(v); setSel(new Set()) }} />}<Pick aria-label="Mark ticked as" value={mark} options={d.marks} onChange={setMark} /><Act disabled={!sel.size} run={async () => { await set('opening_mark', { ids: [...sel], mark }); setSel(new Set()) }}>Mark ticked</Act><Act disabled={!sel.size} run={async () => { await set('opening_mark', { ids: [...sel], mark: '' }); setSel(new Set()) }}>Clear mark</Act></>} />
        <div className="keys">{Object.entries(COLORS).map(([c, l]) => <span key={c}><i style={{ background: c }} />{l}</span>)}</div>
        <p className="note">Click a ledger to see how it was compared, link it to another Tally name, or add a remark. {close ? 'Income and expenses are compared ledger by ledger. This year’s profit is left out of Tally’s Profit & Loss A/c, and closing stock is one line. After management passes the entries, extract again.' : 'Income and expense ledgers have no opening, so their net result is in the line “Reserves + profit or loss”.'}</p></Card>
      {one && d.rows.some((r) => r.id === one) && <Detail key={one} r={d.rows.find((r) => r.id === one)} d={d} set={set} quick={quick} onClose={() => setOne('')} />}
    </>}</>}</Load></Page>
}

function Detail({ r, d, set, quick, onClose }) {
  const [mark, setMark] = useState(r.mark), [remark, setRemark] = useState(r.remark), [link, setLink] = useState(r.suggest || '')
  const linked = r.tally_name && r.bh.some((n) => n.toLowerCase() !== r.tally_name.toLowerCase())
  const key = (s) => [...s.toLowerCase()].filter((c) => /[\p{L}\p{N}]/u.test(c)).join('')
  const save = async () => { await set('opening_mark', { ids: [r.id], mark: mark === r.mark && !r.changed ? null : mark, remark }); onClose() }
  return <Modal title={r.name} onClose={onClose} foot={<><Btn onClick={onClose}>Close</Btn><Act kind="main-act" run={save}>Save</Act></>}>
    <Metrics><Metric label={`Audited ${d.date}`} value={money(r.audited)} /><Metric label={d.kind === 'closing' ? 'Tally closing' : 'Tally opening'} value={money(r.tally)} /><Metric label="Difference" value={money(r.diff)} tone={r.status === 'Matched' ? 'good' : 'bad'} /></Metrics>
    <p className="note">{[r.branch, r.group, d.kind === 'closing' && r.side, r.status].filter(Boolean).join(' · ')}{r.diff !== 0 && ` · Tally needs a ${r.diff > 0 ? 'debit' : 'credit'} of ${money(Math.abs(r.diff))}`}</p>
    {r.changed && <Msg kind="warn">⚠️ The difference has changed since this was marked. Check it and mark it again.</Msg>}
    {r.line && <><table className="plain"><thead><tr><th>Made up of</th><th className="num">Audited</th><th className="num">Tally</th><th /></tr></thead><tbody>{r.parts.map(([n, a, t]) => <tr key={n}><td>{n}</td><td className="num">{a === null ? '' : money(a)}</td><td className="num">{t === null ? '' : money(t)}</td>
      <td>{r.name !== 'Closing stock' && !/^Net (loss|profit) of|income or expense ledger/.test(n) && <button type="button" className="link" title="Take it out of this line and compare it on its own" onClick={() => quick('opening_settings', { line_name: n, line_in: false })}>Take out</button>}</td></tr>)}</tbody></table></>}
    {r.name === 'Closing stock' && r.line && r.diff !== 0 && <p className="note">No journal is needed for this: in Tally, open the stock ledger and enter the closing value dated {d.date}.</p>}
    {r.status !== 'Matched' && <div className="form"><Field label="Mark as"><Pick value={mark} options={[['', 'Not marked'], ...d.marks]} onChange={setMark} /></Field></div>}
    <div className="form"><Field label="Remark" wide><input value={remark} maxLength={300} onChange={(e) => setRemark(e.target.value)} /></Field></div>
    {r.status === 'Only in Black Horse' && <div className="form"><Field label={r.suggest ? 'Same ledger in Tally (suggested)' : 'Same ledger in Tally'} wide><Pick value={link} options={[['', 'Not chosen'], ...(d.free[r.branch] || [])]} onChange={setLink} /></Field>
      <Act disabled={!link} run={async () => { await set('opening_link', { branch: r.branch, names: r.bh, tally: link }); onClose() }}>Link</Act></div>}
    {linked && <p className="note">Compared with “{r.tally_name}” in Tally. {r.bh.some((n) => key(n) !== key(r.tally_name)) && <button type="button" className="link" onClick={() => quick('opening_link', { branch: r.branch, names: r.bh, tally: '' }, onClose)}>Remove the link</button>}</p>}
    {d.kind === 'opening' && !r.line && /capital|reserve|profit/i.test(`${r.group} ${r.name}`) && <p className="note">Is the year’s profit taken to this ledger? <button type="button" className="link" onClick={() => quick('opening_settings', { line_name: r.bh[0] || r.name, line_in: true }, onClose)}>Add it to the “Reserves + profit or loss” line</button></p>}
  </Modal>
}
