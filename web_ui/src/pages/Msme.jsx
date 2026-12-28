import React, { useMemo, useState } from 'react'
import { api, download, useApi } from '../api.js'
import { rs } from '../format.js'
import { Act, Btn, Card, Check, Field, FileBtn, Grid, JobBox, Load, Metric, Metrics, Msg, Page, Pick, Seg, Tabs, TGrid, useApp, useDirty } from '../ui.jsx'
import { Companies } from './Extract.jsx'

const F = { reg: 'Registered (Yes/No)', cls: 'Classification (Micro/Small/Medium)', type: 'Type (Manufacturer/Service/Trader)', agr: 'Agreement (Yes/No)', ud: 'Udyam No' }

export default function Msme() {
  const { at, rev } = useApp()
  const q = useApi('msme_page', { ...at, rev })
  const [tab, setTab] = useState('m'), [work, setWork] = useState(null)
  useDirty(!!work)
  return <Page title="43B(h) MSME" sub="Dues to micro and small enterprises unpaid beyond the limit" right={q.data && !q.data.blocked && <Act run={() => download('msme_xlsx', at)}>⬇ Working paper</Act>}>
    <Load q={q}>{(d) => d.blocked ? <Msg kind="warn">{d.blocked}</Msg> : <>
      {d.seeded && <Msg>Supplier details were brought from {d.prev}. Review them: a vendor's category can change every year.</Msg>}
      <Tabs value={tab} onChange={setTab} options={[['m', `Supplier details (${d.filled} of ${d.creditors} filled)`], ['w', 'Disallowance working']]} />
      {tab === 'm' ? <Master d={d} rows={work || d.template} dirty={!!work} setRows={setWork} reload={q.reload} /> : <Working d={d} dirty={!!work} />}
    </>}</Load></Page>
}

function Master({ d, rows, dirty, setRows, reload }) {
  const { at } = useApp()
  const [sel, setSel] = useState(new Set()), [bulk, setBulk] = useState('reg'), [bv, setBv] = useState(''), [show, setShow] = useState('All')
  const opts = { reg: d.options.yesno, cls: d.options.class, type: d.options.type, agr: ['Yes', 'No'] }
  const list = (k) => (opts[k].includes('') ? opts[k] : ['', ...opts[k]])
  const set = (names, k, v) => setRows(rows.map((r) => (names.has(r.Party) ? { ...r, [F[k]]: v } : r)))
  const S = (k) => (r) => <Pick value={r[F[k]] || ''} options={list(k)} onChange={(v) => set(new Set([r.Party]), k, v)} />
  const seen = useMemo(() => (show === 'All' ? rows : rows.filter((r) => !r[F.reg])), [rows, show])
  return <Card title="Supplier details" right={<><Act run={() => download('msme_template', at)}>⬇ Template</Act><FileBtn accept=".xlsx" onFile={async (file) => { const r = await api('msme_import', { ...at, file }); setRows(null); await reload(); return r }}>Upload filled template…</FileBtn>
    <Act kind="main-act" disabled={!dirty} run={async () => { const r = await api('msme_save', { ...at, rows }); setRows(null); await reload(); return r }}>Save details</Act></>}>
    <p className="note">Creditors with a credit balance at the year end. {dirty && <b>You have unsaved changes.</b>}</p>
    <Grid cols={[...(d.group ? [{ key: 'Branch', label: 'Branch', w: 150 }] : []), { key: 'Party', label: 'Party', w: 280 }, { key: 'Closing Balance', label: 'Closing balance', kind: 'money', w: 130 }, { key: 'GSTIN', label: 'GSTIN', w: 150 },
      { key: F.reg, label: 'Registered', w: 95, render: S('reg') }, { key: F.cls, label: 'Classification', w: 110, render: S('cls') }, { key: F.type, label: 'Type', w: 125, render: S('type') }, { key: F.agr, label: 'Agreement', w: 95, render: S('agr') },
      { key: F.ud, label: 'Udyam no.', w: 170, render: (r) => <input value={r[F.ud] || ''} onChange={(e) => set(new Set([r.Party]), 'ud', e.target.value)} /> }]}
      edit rows={seen} rowKey={(r) => r.Party} sel={sel} onSel={setSel} height={520} search="Search party or GSTIN…" tools={<><Seg value={show} options={['All', 'Not filled']} onChange={setShow} />
        <Pick value={bulk} options={[['reg', 'Registered'], ['cls', 'Classification'], ['type', 'Type'], ['agr', 'Agreement']]} onChange={(v) => { setBulk(v); setBv('') }} /><Pick value={bv} options={list(bulk).map((x) => [x, x || '(blank)'])} onChange={setBv} />
        <Btn disabled={!sel.size} onClick={() => { set(sel, bulk, bv); setSel(new Set()) }}>Apply to ticked</Btn></>} />
  </Card>
}

function Working({ d, dirty }) {
  const { at, busy, startJob } = useApp()
  const [tab, setTab] = useState('d'), [pick, setPick] = useState([]), [replace, setReplace] = useState(true), [upto, setUpto] = useState(d.upto[0])
  const s = d.summary
  return <>
    {dirty && <Msg kind="warn">Supplier details have unsaved changes; these figures use the saved ones.</Msg>}
    <Metrics><Metric label="Disallowed (43B(h))" value={rs(s.disallowed)} tone="bad" /><Metric label="Verify next year" value={rs(s.within_time)} /><Metric label="Undated opening" value={rs(s.undated)} /><Metric label="Applicable suppliers" value={s.applicable_parties} /></Metrics>
    {d.recon.length > 0 && <Msg kind="warn">Opening balance did not match last year's saved closing for {d.recon.length} supplier(s), so it is carried as undated opening: {d.recon.slice(0, 8).join(', ')}{d.recon.length > 8 ? '…' : ''}</Msg>}
    <Card><Tabs value={tab} onChange={setTab} options={[['d', `Disallowed straight (${d.disallowed.rows.length})`], ['v', `Verify with next year (${d.verify.rows.length})`], ['e', `Not covered (${d.excluded.rows.length})`]]} />
      {tab === 'd' && <TGrid t={d.disallowed} search total empty="No bills disallowed straight. Fill the supplier details if this looks wrong." />}
      {tab === 'e' && <TGrid t={d.excluded} search />}
      {tab === 'v' && <>
        <p className="note">The time limit of these bills ends after 31 March. Whether they are disallowed depends on payment in the next year.</p>
        <details className="fold" open={!d.asof && d.verify.rows.length > 0}><summary>Check next-year payments from Tally {d.asof && `(checked up to ${d.asof})`}</summary>
          <p>Open the next year's company in Tally, or this year's if its books continue. Payments to creditors are read from 1 April up to the date below{d.last_due && <>; the last bill falls due on <b>{d.last_due}</b></>}.</p>
          {d.due_ahead && <Msg kind="warn">Some bills are not due yet. They will show as not paid until you check again after their due date.</Msg>}
          <Companies grp={d.group} year="next" pick={pick} setPick={setPick} />
          {pick.length > 0 && <div className="form"><Field label="Payments up to"><input type="date" min={d.upto[1]} max={d.upto[2]} value={upto} onChange={(e) => setUpto(e.target.value)} /></Field>
            {d.group && <Check value={replace} onChange={setReplace}>Replace companies checked earlier</Check>}</div>}
          <div className="form"><Act kind="main-act" disabled={busy || !pick.length || !upto || upto < d.upto[1] || upto > d.upto[2]} run={() => startJob('msme_verify', { ...at, pick, replace, upto })}>▶ Extract and verify</Act></div>
          {d.verify_branches.length > 0 && <p>Extracted: {d.verify_branches.map((x) => x.replaceAll('_', ' ')).join('; ')}</p>}<JobBox name="msme_verify" /></details>
        <TGrid t={d.verify} search total empty="No bills to verify." /></>}
    </Card>
    <Card title="Close the year"><p>Saves the unpaid bills of {at.fy}, so next year's working starts with their dates.</p><Act run={() => api('msme_pending', at)}>Save closing pending bills</Act></Card>
  </>
}
