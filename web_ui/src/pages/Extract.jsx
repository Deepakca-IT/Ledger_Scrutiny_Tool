import React, { useState } from 'react'
import { api, useApi } from '../api.js'
import { Act, Btn, Card, Check, Field, JobBox, Load, Modal, Msg, Page, useApp } from '../ui.jsx'
import { Icon } from '../icons.jsx'

export const Ticks = ({ options, value, onChange }) => <div className="stack">{options.map((o) => <Check key={o} value={value.includes(o)} onChange={(v) => onChange(v ? [...value, o] : value.filter((x) => x !== o))}>{o}</Check>)}</div>

// Lists the companies open in Tally and lets the user choose. year: 'prev' / 'next' for another year's data.
export function Companies({ grp, year, pick, setPick }) {
  const { at } = useApp()
  const [cos, setCos] = useState(null)
  const list = async () => { const r = await api('tally_companies', { ...at, year }); setCos(r.companies); setPick(grp ? r.default : r.default.length === 1 ? r.default : r.companies.length === 1 ? r.companies : []) }
  return <><Act run={list}>{cos ? 'List again' : 'List companies open in Tally'}</Act>
    {cos && (!cos.length ? <Msg kind="warn">Tally is running but no company is open. Open the company and list again.</Msg>
      : grp ? <><h3>Tick the branch companies</h3><p className="note">Leave out a group company: it repeats the vouchers of its members.</p><Ticks options={cos} value={pick} onChange={setPick} /></>
        : <div className="stack"><h3>Which Tally company?</h3>{cos.map((c) => <label className="check" key={c}><input type="radio" name={'tallyco' + (year || '')} checked={pick[0] === c} onChange={() => setPick([c])} />{c}</label>)}</div>)}</>
}

// How to set up Tally, with a test of the connection.
function TallyHelp({ onClose }) {
  const { at } = useApp()
  const [res, setRes] = useState(null)
  const test = async () => {
    setRes(null)
    try { setRes({ cos: (await api('tally_companies', at)).companies }) } catch (e) { setRes({ err: e.message }) }
  }
  return <Modal title="Tally setup help" onClose={onClose} foot={<Btn onClick={onClose}>Close</Btn>}><div className="help">
    <p className="note">Steps 1 and 2 are needed only once on each PC.</p>
    <h3>1 · Open Tally as administrator</h3>
    <p>Close Tally. Right-click the TallyPrime icon and choose <b>Run as administrator</b>. This lets Tally save the settings in step 2.</p>
    <h3>2 · Switch on the connection</h3>
    <ol><li>In Tally, press <b>F1 (Help)</b> → <b>Settings</b> → <b>Connectivity</b>.</li>
      <li>Open <b>Client/Server configuration</b> and set:
        <table className="plain"><tbody><tr><td>TallyPrime acts as</td><td><b>Both</b></td></tr><tr><td>Port</td><td><b>9400</b> (Tally's usual 9000 will not work here)</td></tr></tbody></table></li>
      <li>Save with <b>Ctrl+A</b> and let Tally restart.</li></ol>
    <p className="muted">ODBC and TDL files are not needed.</p>
    <h3>3 · Before each extraction</h3>
    <p>Keep Tally running on this PC with the company open. For a group concern, open every branch company.</p>
    <h3>4 · Test it</h3>
    <Act run={test}>Test the connection</Act>
    {res && (res.err ? <Msg kind="err">{res.err}</Msg> : !res.cos.length ? <Msg kind="warn">Tally is connected, but no company is open.</Msg>
      : <Msg kind="ok">Connected. Open in Tally: {res.cos.join('; ')}</Msg>)}
    <h3>If it still does not connect</h3>
    <ul><li><b>The port goes back to the old number:</b> Tally was not opened as administrator. Repeat step 1.</li>
      <li><b>Two Tally windows are open:</b> only one can use port 9400. Close both, then open the one with your company first.</li>
      <li><b>Tally is on another PC or on the cloud:</b> run Audit Lite on the same PC as Tally.</li>
      <li><b>Another program uses port 9400:</b> close it and restart Tally.</li></ul>
  </div></Modal>
}

export default function Extract() {
  const { at, rev, ctx, busy, startJob } = useApp()
  const q = useApi('extract_page', { ...at, rev })
  const grp = ctx.is_group
  const [help, setHelp] = useState(false)
  return <Page title="Extract & Consolidate" right={<Btn onClick={() => setHelp(true)}><Icon name="help" size={16} /> Tally setup help</Btn>} sub={`${grp ? 'Group concern' : 'Single company'} · ${at.fy}`}>
    {help && <TallyHelp onClose={() => setHelp(false)} />}
    <Load q={q}>{(d) => <>
      <Card title="What is here now">
        {!d.info.has_data ? <p className="muted">Nothing extracted for {at.fy} yet.</p> : <>
          <table className="plain"><thead><tr><th>{grp ? 'Branch' : 'Company'}</th><th>Last extracted</th></tr></thead><tbody>{d.info.branches.map((b) => <tr key={b.branch}><td title={b.branch}>{b.branch}</td><td>{b.date}</td></tr>)}</tbody></table>
          {grp && <p>Last consolidated: <b>{d.info.last_consolidate || 'never'}</b></p>}</>}
      </Card>
      <Card title="1 · Extract from Tally">
        <Pull d={d} grp={grp} />
        <JobBox name="extract_xml" />
      </Card>
      <Card title="2 · Consolidate branches">
        {!grp ? <p className="muted">Not required for a single company.</p> : <>
          <p>Joins every extracted branch into one set of data. Run it after each extraction.</p>
          <Act kind="main-act" disabled={busy || !d.info.branches.length} run={() => startJob('consolidate', at)}>▶ Run consolidation</Act>
          <JobBox name="consolidate">{(r) => <><p>{r.when} · {r.branches.length} branches</p><ul>{r.branches.map((b) => <li key={b}>{b.replaceAll('_', ' ')}</li>)}</ul></>}</JobBox></>}
      </Card>
    </>}</Load></Page>
}

function Pull({ d, grp }) {
  const { at, busy, startJob } = useApp()
  const [pick, setPick] = useState([]), [replace, setReplace] = useState(true), [upto, setUpto] = useState(d.upto)
  return <>
    <p className="note">Reads one month at a time, so large companies are safe. The company only has to be open in Tally; Tally's own period does not matter.</p>
    <Companies grp={grp} pick={pick} setPick={setPick} />
    {pick.length > 0 && <>
      <div className="form"><Field label="Data up to (from 1 April)"><input type="date" min={d.min} max={d.max} value={upto} onChange={(e) => setUpto(e.target.value)} /></Field>
        {grp && <Check value={replace} onChange={setReplace}>Replace previously extracted branches</Check>}</div>
      {grp && replace && <Replaced d={d} pick={pick} />}
      <Act kind="main-act" disabled={busy || !upto || upto < d.min || upto > d.max} run={() => startJob('extract_xml', { ...at, pick, replace, upto })}>▶ Extract{grp ? ` ${pick.length} ${pick.length === 1 ? 'company' : 'companies'}` : ''}</Act></>}
  </>
}

// Branch files left over from an earlier run that this run will remove.
const stem = (c) => c.trim().replace(/[\\/:*?"<>|]/g, '-').replaceAll(' ', '_').toLowerCase()
function Replaced({ d, pick }) {
  const keep = new Set(pick.map(stem)), gone = d.existing.filter((b) => !keep.has(b.toLowerCase()))
  return gone.length > 0 && <Msg kind="warn">These earlier branch files for this year will be removed: {gone.map((g) => g.replaceAll('_', ' ')).join('; ')}</Msg>
}
