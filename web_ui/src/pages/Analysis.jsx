import React, { useMemo, useState } from 'react'
import { api, download, useApi } from '../api.js'
import { Act, Btn, Card, Check, FileBtn, Grid, JobBox, Load, Metric, Metrics, Modal, Msg, Page, Seg, Tabs, useApp } from '../ui.jsx'

export default function Analysis() {
  const { at, rev, go, busy, startJob } = useApp()
  const q = useApi('analysis_page', { ...at, rev })
  const [rep, setRep] = useState([]), [win, setWin] = useState(null), [noWin, setNoWin] = useState(false), [choose, setChoose] = useState(false)
  const flip = (k) => (v) => setRep(v ? [...rep, k] : rep.filter((x) => x !== k))
  const tds = rep.includes('tds')
  return <Page title="Analysis" sub="TDS, purchase, sales and GST workings from the extracted vouchers">
    <Load q={q}>{(d) => !d.files ? <Msg kind="warn">No consolidated data yet. <button type="button" className="link" onClick={() => go('extract')}>Extract & Consolidate</button></Msg> : <>
      {d.last && <Msg>Last run: <b>{d.last.last_run}</b> · {(d.last.reports || []).map((r) => r.replaceAll('_', ' ')).join(', ')}</Msg>}
      <Card title="1 · Ledgers and parties" right={<Btn onClick={() => setChoose(true)} disabled={!d.ready}>⚙️ Choose ledgers</Btn>}>
        {d.ready ? <><Metrics><Metric label="TDS ledgers included" value={`${d.tds[0]} of ${d.tds[1]}`} /><Metric label="GST ledgers included" value={`${d.gst[0]} of ${d.gst[1]}`} /><Metric label="Parties left out of TDS" value={d.excluded} /></Metrics>
          {d.new.length > 0 && <Msg kind="warn">🆕 New in Tally since you last saved: {d.new.map((n) => n.name + (n.left_out ? ' (left out)' : '')).join(', ')}. Open Choose ledgers to decide.</Msg>}</>
          : <Msg kind="warn">Run consolidation again: the ledger lists are missing.</Msg>}
      </Card>
      <Card title="2 · Reports">
        <div className="stack"><Check value={tds} onChange={flip('tds')}>Basic reports for TDS analysis <span className="muted">(expense & TDS, purchases, sales)</span></Check>
          <Check value={rep.includes('gst')} onChange={flip('gst')}>GST analysis</Check></div>
        {tds && <div className="form"><Act run={() => download('winman_template')}>⬇ Winman template</Act><FileBtn accept=".xlsx,.xls" onFile={(f) => { setWin(f); setNoWin(false) }}>Choose Winman file…</FileBtn>
          <Check value={noWin} onChange={setNoWin}>Run without Winman</Check>{noWin ? <span className="muted">TDS deposited will be nil in the reports</span> : win ? <span>✅ {win.name}</span> : <span className="muted">Choose a file, or tick Run without Winman</span>}</div>}
        <Act kind="main-act" disabled={busy || !rep.length || (tds && !win && !noWin)} run={() => startJob('analysis', { ...at, reports: rep, winman: tds && !noWin ? win : null, no_winman: tds && noWin })}>▶ Run analysis</Act>
        <JobBox name="analysis">{(r) => <>{r.pan_missing && <p>⚠️ Some parties have no PAN. Fill PAN_Override.xlsx in the analysis folder and run again.</p>}<p><button type="button" className="link" onClick={() => api('open_folder', { ...at, what: 'analysis' })}>Open the analysis folder</button></p></>}</JobBox>
      </Card>
      {choose && <Choose onClose={(saved) => { setChoose(false); if (saved) q.reload() }} />}
    </>}</Load></Page>
}

function Choose({ onClose }) {
  const { at, confirm } = useApp()
  const q = useApi('analysis_choose', at)
  const [w, setW] = useState(null), [tab, setTab] = useState('tds'), [sel, setSel] = useState(new Set()), [f, setF] = useState('All'), [pf, setPf] = useState('With TDS')
  const d = q.data
  const cur = useMemo(() => w || (d && { tds: new Set(d.selected.tds), gst: new Set(d.selected.gst), exc: new Set(d.excluded) }), [w, d])
  const led = useMemo(() => new Map((d?.ledgers || []).map((r) => [r[0], r])), [d])
  const close = async () => { if (!w || await confirm({ title: 'Unsaved selection', text: 'Close without saving the selection?', yes: 'Close without saving', danger: true })) onClose(false) }
  const put = (k, on) => { const s = new Set(cur[k]); sel.forEach((x) => (on ? s.add(x) : s.delete(x)))
    const next = { ...cur, [k]: s }
    if (k === 'tds' && on) { next.gst = new Set(cur.gst); sel.forEach((x) => next.gst.delete(x)) } // one ledger, one report
    setW(next); setSel(new Set()) }
  const pool = (k) => (k === 'gst' ? d.options.gst.filter((x) => !cur.tds.has(x)) : d.options[k])
  const n = (k) => pool(k).filter((x) => cur[k].has(x)).length
  const left = d ? d.options.tds.filter((x) => !cur.tds.has(x) && !cur.gst.has(x)).length : 0
  const save = async () => { const r = await api('analysis_choose_save', { ...at, tds: [...cur.tds], gst: [...cur.gst], excluded: [...cur.exc] }); onClose(true); return r }
  return <Modal title="Choose ledgers" size="big" onClose={close} foot={<><span className="muted">{left > 0 && `${left} ledger${left === 1 ? '' : 's'} in neither TDS nor GST`}</span><Btn onClick={close}>Cancel</Btn><Act kind="main-act" disabled={!d} run={save}>Save selection</Act></>}>
    <Load q={q}>{() => {
      const fresh = new Set(d.new[tab] || [])
      const rows = tab === 'par' ? [] : pool(tab).map((x) => { const r = led.get(x) || [x, '', 0, 0, 0]; return { name: x, on: cur[tab].has(x), st: (cur[tab].has(x) ? 'Included' : 'Left out') + (fresh.has(x) ? ' 🆕' : ''), group: r[1], dr: r[2], cr: r[3], n: r[4], fresh: fresh.has(x) } })
        .filter((r) => f === 'All' || (f === 'Included' ? r.on : f === 'Left out' ? !r.on : r.fresh))
      return <>
        <Tabs value={tab} onChange={(t) => { setTab(t); setSel(new Set()); setF('All') }} options={[['tds', `TDS ledgers (${n('tds')} of ${pool('tds').length})`], ['gst', `GST ledgers (${n('gst')} of ${pool('gst').length})`], ['par', `Parties left out (${cur.exc.size})`]]} />
        {tab === 'par' ? <Parties d={d} cur={cur} sel={sel} setSel={setSel} put={put} pf={pf} setPf={setPf} /> : <>
          <p className="note">Tick ledgers and include them or leave them out. Tick the box in the header to tick everything shown.{tab === 'gst' && ' Ledgers included for TDS are not shown here.'}</p>
          <Grid key={tab} cols={[{ key: 'st', label: 'Status', w: 110 }, { key: 'name', label: 'Ledger', w: 330 }, { key: 'group', label: 'Tally group', w: 200 }, { key: 'dr', label: 'Debits', kind: 'money', w: 140 }, { key: 'cr', label: 'Credits', kind: 'money', w: 140 }, { key: 'n', label: 'Entries', kind: 'num', w: 80 }]}
            rows={rows} rowKey={(r) => r.name} sel={sel} onSel={setSel} height={420} search="Search ledger or group…" tools={<><Seg value={f} options={['All', 'Included', 'Left out', ...(fresh.size ? ['New'] : [])]} onChange={setF} /><Btn disabled={!sel.size} onClick={() => put(tab, true)}>Include</Btn><Btn disabled={!sel.size} onClick={() => put(tab, false)}>Leave out</Btn></>} /></>}
      </>
    }}</Load></Modal>
}

function Parties({ d, cur, sel, setSel, put, pf, setPf }) {
  const rows = useMemo(() => {
    const t = {}; d.party_tax.forEach(([p, l, a]) => { if (cur.tds.has(l)) t[p] = (t[p] || 0) + a })
    return d.parties.map(([name, pan, group, n]) => ({ name, pan, group, n, tds: t[name] || 0, st: cur.exc.has(name) ? 'Left out' : '' }))
      .filter((r) => (pf === 'With TDS' ? Math.abs(r.tds) > 0.005 : pf === 'Excluded' ? r.st : true)).sort((a, b) => b.tds - a.tds || a.name.localeCompare(b.name))
  }, [d, cur, pf])
  return <><p className="note">Parties left out are not in the TDS reports. TDS = net credit to the included TDS ledgers on that party's vouchers.</p>
    <Grid cols={[{ key: 'st', label: 'Status', w: 90 }, { key: 'name', label: 'Party', w: 330 }, { key: 'pan', label: 'PAN', w: 120 }, { key: 'group', label: 'Tally group', w: 200 }, { key: 'tds', label: 'TDS', kind: 'money', w: 130 }, { key: 'n', label: 'Entries', kind: 'num', w: 80 }]}
      rows={rows} rowKey={(r) => r.name} sel={sel} onSel={setSel} height={420} search="Search party, PAN or group, e.g. salary" tools={<><Seg value={pf} options={[['With TDS', 'With TDS'], ['Excluded', 'Left out'], ['All', 'All']]} onChange={setPf} /><Btn disabled={!sel.size} onClick={() => put('exc', true)}>Leave out</Btn><Btn disabled={!sel.size} onClick={() => put('exc', false)}>Bring back</Btn></>} /></>
}
