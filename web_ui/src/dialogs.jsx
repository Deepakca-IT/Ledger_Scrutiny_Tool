import React, { useEffect, useState } from 'react'
import { api, useApi } from './api.js'
import { Act, Btn, Check, Field, Load, Modal, Msg, Pick, Tabs, useApp } from './ui.jsx'

const KIND = [['single', 'Single company'], ['group', 'Group concern (several branches)']]

export function Companies({ onClose }) {
  const { boot, ctx, company, reboot, toast } = useApp()
  const [tab, setTab] = useState(company ? 'edit' : 'new')
  const [n, setN] = useState({ name: '', fy: boot.fy_choices[0], kind: 'single', entity_type: '' })
  const [e, setE] = useState({ kind: ctx?.is_group ? 'group' : 'single', entity_type: ctx?.entity_type || '' })
  const free = boot.fy_choices.filter((y) => !ctx?.years.includes(y))
  const [year, setYear] = useState(free[0] || '')
  const [typed, setTyped] = useState('')
  const types = [['', '— Not set —'], ...boot.entity_types]
  return (
    <Modal title="Companies & years" onClose={onClose}>
      <Tabs value={tab} onChange={setTab} options={[...(company ? [['edit', 'This company']] : []), ['new', 'New company'], ...(company ? [['del', 'Delete']] : [])]} />
      {tab === 'new' && <>
        <div className="form">
          <Field label="Company name" wide><input value={n.name} onChange={(x) => setN({ ...n, name: x.target.value })} /></Field>
          <Field label="First tax year"><Pick value={n.fy} options={boot.fy_choices} onChange={(v) => setN({ ...n, fy: v })} /></Field>
        </div>
        <div className="form">
          <Field label="Books" wide><Pick value={n.kind} options={KIND} onChange={(v) => setN({ ...n, kind: v })} /></Field>
          <Field label="Entity type" wide><Pick value={n.entity_type} options={types} onChange={(v) => setN({ ...n, entity_type: v })} /></Field>
        </div>
        <Act kind="main-act" run={async () => {
          const r = await api('company_create', { ...n, is_group: n.kind === 'group' })
          await reboot(r.company, r.fy); onClose(); return r
        }}>Create company</Act>
      </>}
      {tab === 'edit' && <>
        <h3>{company}</h3>
        <div className="form">
          <Field label="Books" wide><Pick value={e.kind} options={KIND} onChange={(v) => setE({ ...e, kind: v })} /></Field>
          <Field label="Entity type" wide><Pick value={e.entity_type} options={types} onChange={(v) => setE({ ...e, entity_type: v })} /></Field>
          <Act kind="main-act" run={async () => { const r = await api('company_type', { company, is_group: e.kind === 'group', entity_type: e.entity_type }); await reboot(company, ctx.fy); return r }}>Save</Act>
        </div>
        <h3>Tax years: {ctx.years.join(', ') || 'none'}</h3>
        <div className="form">
          <Field label="Add tax year"><Pick value={year} options={free} onChange={setYear} /></Field>
          <Act disabled={!year} run={async () => { const r = await api('company_add_year', { company, fy: year }); await reboot(company, r.fy); onClose(); return r }}>Add year</Act>
        </div>
        <p className="note">A new year carries forward the TDS rules, ledger selections and related parties of the year before.</p>
      </>}
      {tab === 'del' && <>
        <Msg kind="err">This permanently deletes <b>{company}</b> with all its years, extracted data, reports and settings. It cannot be undone. Your Tally data is not touched.</Msg>
        <div className="form">
          <Field label="Type the company name to confirm" wide><input value={typed} onChange={(x) => setTyped(x.target.value)} /></Field>
          <Act kind="danger" disabled={typed !== company} run={async () => { const r = await api('company_delete', { company, confirm: typed }); await reboot(); onClose(); return r }}>Delete company</Act>
        </div>
      </>}
    </Modal>)
}

export function Profile({ onClose }) {
  const q = useApi('profile', {})
  const [d, setD] = useState(null)
  useEffect(() => { if (q.data) setD(q.data) }, [q.data])
  const set = (k) => (e) => setD({ ...d, [k]: e.target.value })
  const row = (i, k, v) => setD({ ...d, partners: d.partners.map((p, j) => (j === i ? { ...p, [k]: v } : p)) })
  return (
    <Modal title="Firm profile" onClose={onClose} foot={d && <Act kind="main-act" run={async () => { const r = await api('profile_save', d); onClose(); return r }}>Save profile</Act>}>
      <Load q={q}>{() => d && <>
        <div className="form"><Field label="Firm name" wide><input value={d.firm_name} onChange={set('firm_name')} /></Field>
          <Field label="Firm reg. no. (FRN)"><input value={d.frn} onChange={set('frn')} /></Field><Field label="Place"><input value={d.place} onChange={set('place')} /></Field></div>
        <h3>Partners</h3>
        {d.partners.map((p, i) => <div className="form" key={i}>
          <Field label="Name" wide><input value={p.name} onChange={(e) => row(i, 'name', e.target.value)} /></Field>
          <Field label="Membership no."><input value={p.membership_no} onChange={(e) => row(i, 'membership_no', e.target.value)} /></Field>
          <Field label="Designation"><Pick value={p.designation} options={['Partner', 'Proprietor', 'Designated Partner']} onChange={(v) => row(i, 'designation', v)} /></Field>
          <Btn kind="danger" onClick={() => setD({ ...d, partners: d.partners.filter((_, j) => j !== i) })}>Remove</Btn></div>)}
        <Btn onClick={() => setD({ ...d, partners: [...d.partners, { name: '', membership_no: '', designation: 'Partner' }] })}>+ Add partner</Btn>
      </>}</Load>
    </Modal>)
}

export function DataFolder({ onClose }) {
  const q = useApi('data_folder', {})
  const [path, setPath] = useState('')
  const save = (p) => async () => { const r = await api('data_folder_save', p); q.reload(); return r }
  return (
    <Modal title="Data folder (LAN sharing)" onClose={onClose}>
      <Load q={q}>{(d) => <>
        <Msg>Now using: <b>{d.current}</b> {d.shared ? '(shared folder)' : '(this PC only)'}</Msg>
        <p>To let several PCs work on the same companies, keep the data in one shared folder. On the main PC enter its local path, for example <code>C:\LSTool</code>, then share that folder. On the other PCs enter the network path, for example <code>\\MAINPC\LSTool</code>.</p>
        <div className="form"><Field label="Shared folder path" wide><input value={path} placeholder={d.current} onChange={(e) => setPath(e.target.value)} /></Field>
          <Act kind="main-act" run={save({ path })}>Save</Act></div>
        {d.shared && <Act run={save({ reset: true })}>Reset to single-user</Act>}
        <p className="note">Takes effect after you close and reopen the app. The shared folder must allow changes both in Sharing and in Security.</p>
      </>}</Load>
    </Modal>)
}

export function AutoSync({ onClose }) {
  const { confirm } = useApp()
  const q = useApi('autosync', {})
  const [s, setS] = useState(null)
  const [times, setTimes] = useState('')
  useEffect(() => { if (q.data && !s) { setS(q.data.settings); setTimes(q.data.settings.times.join(', ')) } }, [q.data])
  const rule = (c) => s.upto[c] || { mode: 'today' }
  const setRule = (c, r) => setS({ ...s, upto: { ...s.upto, [c]: { ...rule(c), ...r } } })
  const act = (name, p) => async () => { const r = await api(name, p); await q.reload(); return r }
  return (
    <Modal title="Auto-sync from Tally" size="big" onClose={onClose} foot={s && <>
      <Act disabled={!q.data?.settings.companies.length} run={act('autosync_run')}>Run now</Act>
      <Act kind="main-act" run={act('autosync_save', { ...s, times: times.split(',') })}>Save & schedule</Act></>}>
      <Load q={q}>{(d) => s && <>
        <p>Extracts the ticked companies by itself every day. Keep the PC on and Tally open with those companies loaded. Extraction always starts from 1 April.</p>
        <table className="plain"><thead><tr><th>Company</th><th>Data up to</th><th>Date</th><th /></tr></thead>
          <tbody>{d.companies.map((c) => {
            const on = s.companies.includes(c), r = rule(c)
            return <tr key={c}><td><Check value={on} onChange={(v) => setS({ ...s, companies: v ? [...s.companies, c] : s.companies.filter((x) => x !== c) })}>{c}</Check></td>
              <td>{on && <Pick value={r.mode} options={Object.entries(d.modes)} onChange={(v) => setRule(c, { mode: v })} />}</td>
              <td>{on && r.mode === 'fixed' && <input type="date" value={r.date || ''} onChange={(e) => setRule(c, { date: e.target.value })} />}</td>
              <td className="muted">{on && !d.ready[c]?.ok && '⚠️ Extract it once by hand first'}</td></tr>
          })}</tbody></table>
        <div className="form"><Field label="Times, separated by commas (24-hour)" wide><input value={times} placeholder="02:00, 13:30" onChange={(e) => setTimes(e.target.value)} /></Field>
          <Check value={s.rerun_scrutiny} onChange={(v) => setS({ ...s, rerun_scrutiny: v })}>Also run Ledger Scrutiny again</Check></div>
        {d.tasks.length > 0 ? <Msg kind="ok">Scheduled in Windows: {d.tasks.join(', ')} <button type="button" className="link" onClick={async () => { if (await confirm({ title: 'Remove schedule', text: 'Stop the daily auto-sync on this PC? Your settings are kept.', yes: 'Remove schedule' })) { await api('autosync_remove'); q.reload() } }}>Remove schedule</button></Msg>
          : <Msg>Not scheduled on this PC yet.</Msg>}
        {d.rows.length > 0 && <><h3>Last results <button type="button" className="link" onClick={q.reload}>Refresh</button></h3>
          <table className="plain"><thead><tr><th>Company</th><th>Year</th><th>Up to</th><th>Last sync</th><th>Result</th></tr></thead>
            <tbody>{d.rows.map((r) => <tr key={r.company}><td>{r.company}</td><td>{r.fy}</td><td>{r.upto}</td><td>{r.last}</td><td title={r.message}>{r.ok === null ? '' : r.ok ? '✅' : '❌'} {r.message}</td></tr>)}</tbody></table></>}
        <p className="note">Logs: {d.log_dir}</p>
      </>}</Load>
    </Modal>)
}
