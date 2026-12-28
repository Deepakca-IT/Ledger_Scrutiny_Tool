import React, { useMemo, useState } from 'react'
import { api, useApi } from '../api.js'
import { Act, Btn, Card, Grid, Load, Modal, Msg, Page, Pick, Seg, Tabs, useApp, useDirty } from '../ui.jsx'

const TYPES = ['TDS', 'NON-TDS', 'slab', 'skip']
const status = (r) => (!r?.section || r.type === 'Unmapped' ? 'Unmapped' : r.type === 'NON-TDS' ? 'NON-TDS' : 'TDS')
const MARK = { TDS: '✅ TDS', 'NON-TDS': '🔴 NON-TDS', Unmapped: '⚠️ Unmapped' }

export default function Rules() {
  const { at, rev, go } = useApp()
  const q = useApi('rules_page', { ...at, rev })
  const [tab, setTab] = useState('map'), [work, setWork] = useState(null), [master, setMaster] = useState(null)
  useDirty(!!work || !!master)
  return <Page title="TDS Rules" sub="Which TDS section applies to each expense ledger">
    <Load q={q}>{(d) => <>
      <Tabs value={tab} onChange={setTab} options={[['map', 'Ledger mapping'], ['words', 'Word rules (all companies)']]} />
      {tab === 'map' ? !d.ledgers.length ? <Msg kind="warn">No expense ledgers yet. <button type="button" className="link" onClick={() => go('extract')}>Extract from Tally</button></Msg>
        : <Mapping d={d} rules={work || d.rules} dirty={!!work} setWork={setWork} reload={q.reload} />
        : <Master d={d} rows={master || d.master} dirty={!!master} setRows={setMaster} reload={q.reload} />}
    </>}</Load></Page>
}

function Mapping({ d, rules, dirty, setWork, reload }) {
  const { at, confirm, toast } = useApp()
  const [sel, setSel] = useState(new Set()), [f, setF] = useState('All'), [sec, setSec] = useState('')
  const secs = Object.keys(d.sections).sort()
  const put = (names, s) => { const out = { ...rules }; names.forEach((l) => { out[l] = s ? { section: s, rate: d.sections[s]?.default_rate ?? null, type: s === 'NON-TDS' ? 'NON-TDS' : 'TDS' } : { section: null, rate: null, type: 'Unmapped' } }); setWork(out) }
  const n = { TDS: 0, 'NON-TDS': 0, Unmapped: 0 }; d.ledgers.forEach((l) => { n[status(rules[l])]++ })
  const rows = useMemo(() => d.ledgers.map((l) => { const r = rules[l], s = status(r); return { l, s, sec: r?.section || '', rate: r?.section === '194C' ? '1% / 2%' : r?.rate ? `${+(r.rate * 100).toFixed(2)}%` : '', thr: d.sections[r?.section]?.threshold || null } })
    .filter((r) => f === 'All' || (f === 'Mapped' ? r.s !== 'Unmapped' : r.s === f)), [rules, f, d])
  const save = async () => { const r = await api('rules_save', { ...at, rules }); setWork(null); await reload(); return r }
  return <Card title="Ledger mapping" right={<><Btn kind="danger" disabled={!d.saved && !dirty} onClick={async () => { if (await confirm({ title: 'Reset mapping', text: 'Delete the saved mapping of this year and go back to the automatic one?', yes: 'Reset', danger: true })) try { toast((await api('rules_reset', at)).message); setWork(null); reload() } catch (e) { toast(e.message, true) } }}>Reset to automatic</Btn>
    <Act kind="main-act" disabled={d.saved && !dirty} run={save}>Save mapping</Act></>}>
    <Msg kind={dirty ? 'warn' : d.saved ? 'ok' : 'warn'}>{dirty ? 'You have unsaved changes.' : d.saved ? 'Saved mapping for this year.' : 'This is the automatic mapping. Review it and press Save mapping; TDS Compliance needs it saved.'}</Msg>
    <Grid cols={[{ key: 's', label: 'Status', w: 120, text: (r) => MARK[r.s], render: (r) => MARK[r.s] }, { key: 'l', label: 'Expense ledger', w: 420 }, { key: 'sec', label: 'Section', w: 170, render: (r) => <Pick value={r.sec} options={[['', '— Unmapped —'], ...secs]} onChange={(v) => put([r.l], v)} /> }, { key: 'rate', label: 'Rate', w: 90 }, { key: 'thr', label: 'Threshold', kind: 'num', w: 110 }]}
      edit rows={rows} rowKey={(r) => r.l} sel={sel} onSel={setSel} height={540} search="Search ledger…" tools={<>
        <Seg value={f} onChange={setF} options={[['All', `All ${d.ledgers.length}`], ['Unmapped', `Unmapped ${n.Unmapped}`], ['Mapped', `Mapped ${n.TDS + n['NON-TDS']}`], ['NON-TDS', `NON-TDS ${n['NON-TDS']}`]]} />
        <Pick value={sec} options={[['', 'Section…'], ...secs]} onChange={setSec} /><Btn disabled={!sel.size || !sec} onClick={() => { put([...sel], sec); setSel(new Set()) }}>Apply to ticked</Btn></>} />
  </Card>
}

function Master({ d, rows, dirty, setRows, reload }) {
  const { at, toast } = useApp()
  const [after, setAfter] = useState(false)
  const set = (i, k, v) => setRows(rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)))
  return <Card title="Word rules" small="a ledger whose name has one of the keywords gets this section" right={<><Btn onClick={() => setRows([...rows, { Keywords: '', Section: '', 'Rate_%': 0, Threshold: 0, Type: 'TDS' }])}>+ Add rule</Btn>
    <Act kind="main-act" disabled={!dirty} run={async () => { const r = await api('rules_master_save', { rows }); setRows(null); await reload(); if (d.saved) setAfter(true); return r }}>Save word rules</Act></>}>
    <p className="note">Shared by all companies. Separate keywords with commas; the first matching rule wins.</p>
    <div className="tablewrap" style={{ maxHeight: 560 }}><table className="plain"><thead><tr><th style={{ width: '48%' }}>Keywords</th><th>Section</th><th>Rate %</th><th>Threshold ₹</th><th>Type</th><th /></tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i}><td><input value={r.Keywords} title={r.Keywords} onChange={(e) => set(i, 'Keywords', e.target.value)} /></td><td><input value={r.Section} onChange={(e) => set(i, 'Section', e.target.value)} /></td>
        <td><input type="number" step="0.1" min="0" value={r['Rate_%']} onChange={(e) => set(i, 'Rate_%', e.target.value)} /></td><td><input type="number" min="0" value={r.Threshold} onChange={(e) => set(i, 'Threshold', e.target.value)} /></td>
        <td><Pick value={r.Type} options={TYPES.includes(r.Type) ? TYPES : [r.Type, ...TYPES]} onChange={(v) => set(i, 'Type', v)} /></td><td><button type="button" className="x" aria-label="Delete rule" onClick={() => setRows(rows.filter((_, j) => j !== i))}>✕</button></td></tr>)}</tbody></table></div>
    {after && <Modal title="Update this year's rates?" size="small" onClose={() => setAfter(false)} foot={<><Btn onClick={() => setAfter(false)}>Keep existing rates</Btn><Btn kind="main-act" onClick={async () => { try { toast((await api('rules_reapply', at)).message); reload() } catch (e) { toast(e.message, true) } setAfter(false) }}>Update rates</Btn></>}><p>The word rules are saved. Also update the rates in the saved mapping of {at.company}, {at.fy}? The sections stay as they are.</p></Modal>}
  </Card>
}
