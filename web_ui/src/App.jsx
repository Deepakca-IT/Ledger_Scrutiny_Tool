import React, { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { AppCtx, Btn, Modal, Msg, Pick, useApp } from './ui.jsx'
import { Icon, Logo } from './icons.jsx'
import { AutoSync, Companies, DataFolder, Profile } from './dialogs.jsx'
import Overview from './pages/Overview.jsx'
import Dashboards from './pages/Dashboards.jsx'
import Extract from './pages/Extract.jsx'
import Analysis from './pages/Analysis.jsx'
import Rules from './pages/Rules.jsx'
import Scrutiny from './pages/Scrutiny.jsx'
import Tds from './pages/Tds.jsx'
import Related from './pages/Related.jsx'
import Contra from './pages/Contra.jsx'
import Opening from './pages/Opening.jsx'
import Msme from './pages/Msme.jsx'
import Clause44 from './pages/Clause44.jsx'

const NAV = [
  ['Workflow', [['extract', 'Extract from Tally', Extract],
    ['analysis', 'Analysis', Analysis], ['tdsrules', 'TDS Rules', Rules]]],
  ['Audit modules', [['opening', 'Audited Balance Check', Opening], ['scrutiny', 'Ledger Scrutiny', Scrutiny], ['viewer', 'TDS Compliance', Tds],
    ['related', 'Related Parties', Related], ['contra', 'Contra Balances', Contra],
    ['msme', '43B(h) MSME', Msme], ['clause44', 'Clause 44 (GST)', Clause44]]],
  ['Insights', [['dashboards', 'Dashboards', Dashboards]]],
]
// Overview opens from the top bar.
const PAGES = { overview: Overview, ...Object.fromEntries(NAV.flatMap(([, ps]) => ps.map(([k, , C]) => [k, C]))) }
const hashPage = () => { const h = location.hash.slice(1); return h in PAGES ? h : 'overview' }

// A remembered choice of this PC (left panel hidden, headings folded).
const kept = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d } catch { return d } }
const keep = (k, v) => localStorage.setItem(k, JSON.stringify(v))

// One heading of the left panel; a click folds or opens its pages.
function Group({ name, has, closed, flip, children }) {
  const shut = closed.includes(name)
  return <>
    <button type="button" className={`grp ${shut ? 'shut' : ''} ${shut && has ? 'has' : ''}`} aria-expanded={!shut} onClick={() => flip(name)}><Icon name={name} size={18} /><span>{name}</span><Icon name="down" size={14} /></button>
    {!shut && children}
  </>
}

export default function App() {
  const [boot, setBoot] = useState(null)
  const [fatal, setFatal] = useState('')
  const [ctx, setCtx] = useState(null)
  const [page, setPage] = useState(hashPage)
  const [dialog, setDialog] = useState('')
  const [hidden, setHidden] = useState(() => kept('panel_hidden', false))
  const [closed, setClosed] = useState(() => kept('panel_closed', []))
  const [toasts, setToasts] = useState([])
  const [ask, setAsk] = useState(null)
  const [jobs, setJobs] = useState({})
  const [other, setOther] = useState(null)
  const [upd, setUpd] = useState(null)        // what the updater is doing or has ready
  const [rev, setRev] = useState(0)          // bump = pages reload their data
  const dirtyRef = useRef(false)
  const pageRef = useRef(page); pageRef.current = page
  const ctxRef = useRef(ctx); ctxRef.current = ctx

  const toast = useCallback((text, err) => {
    const id = Math.random()
    setToasts((t) => [...t, { id, text, err }])
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), err ? 9000 : 4500)
  }, [])
  const confirm = useCallback((o) => new Promise((ok) => setAsk({ ...o, ok })), [])
  const leave = useCallback(async () => {
    if (!dirtyRef.current) return true
    const y = await confirm({ title: 'Unsaved changes', text: 'You have changes that are not saved. Leave without saving?', yes: 'Leave without saving', danger: true })
    if (y) dirtyRef.current = false
    return y
  }, [])

  const load = useCallback(async (company, fy) => {
    if (!company) { setCtx(null); return }
    try {
      setCtx(await api('context', { company, fy }))
      localStorage.setItem('company', company)
    } catch (e) { toast(e.message, true) }
  }, [])
  const reboot = useCallback(async (company, fy) => {
    const b = await api('boot'); setBoot(b)
    const pick = company || localStorage.getItem('company')
    await load(b.companies.includes(pick) ? pick : b.companies[0], fy)
    setRev((r) => r + 1)
  }, [])
  useEffect(() => { reboot().catch((e) => setFatal(e.message)) }, [])

  const go = useCallback(async (p) => { if (p !== pageRef.current && await leave()) { setPage(p); location.hash = p; window.scrollTo(0, 0) } }, [])
  useEffect(() => {
    const back = async () => {
      const p = hashPage()
      if (p === pageRef.current) return
      if (await leave()) setPage(p); else history.replaceState(null, '', `#${pageRef.current}`)
    }
    const close = (e) => { if (dirtyRef.current) e.preventDefault() }
    window.addEventListener('hashchange', back); window.addEventListener('beforeunload', close)
    return () => { window.removeEventListener('hashchange', back); window.removeEventListener('beforeunload', close) }
  }, [])

  // Soft lock: tells this PC when a colleague has the same company open.
  const company = ctx?.company, fy = ctx?.fy
  useEffect(() => {
    setOther(null)
    if (!company) return
    let live = true
    const ping = () => api('lock', { company }).then((r) => live && setOther(r.other)).catch(() => {})
    ping(); const t = setInterval(ping, 60000)
    return () => { live = false; clearInterval(t) }
  }, [company])

  // Long work: one at a time; survives page changes and a reload of the window.
  const follow = useCallback(async (id, name, at) => {
    for (;;) {
      let s
      try { s = await api('job_status', { id }) } catch (e) { s = { state: 'failed', error: e.message } }
      setJobs((j) => ({ ...j, [name]: { ...s, at } }))
      if (s.state !== 'running') {
        sessionStorage.removeItem('job')
        if (s.state === 'failed') toast(s.error, true)
        setRev((r) => r + 1)
        const c = ctxRef.current      // the user may have moved to another company meanwhile
        if (c?.company === at.company && c?.fy === at.fy) await load(at.company, at.fy)
        return s
      }
      await new Promise((r) => setTimeout(r, 700))
    }
  }, [])
  const startJob = useCallback(async (name, params) => {
    const at = { company: params.company, fy: params.fy }
    const { id } = await api('job_start', { name, params })
    sessionStorage.setItem('job', JSON.stringify([id, name, at]))
    setJobs((j) => ({ ...j, [name]: { state: 'running', at } }))
    follow(id, name, at)
  }, [])
  useEffect(() => { try { const j = JSON.parse(sessionStorage.getItem('job')); if (j) follow(...j) } catch { /* none */ } }, [])
  const busy = Object.values(jobs).some((j) => j.state === 'running')
  const here = Object.fromEntries(Object.entries(jobs).filter(([, j]) => j.state === 'running' || (j.at?.company === company && j.at?.fy === fy)))

  const change = async (c, y) => { if (await leave()) load(c, y) }
  const app = { boot, ctx, company, fy, at: { company, fy }, page, go, toast, confirm, jobs: here, startJob, busy, dirtyRef, touch: async () => { await load(company, fy); setRev((r) => r + 1) }, reboot, rev, open: setDialog }
  const Current = PAGES[page]
  const hide = hidden && !!ctx               // the button to bring it back is in the top bar
  const togglePanel = () => { setHidden(!hidden); keep('panel_hidden', !hidden) }
  const fold = { closed, flip: (g) => setClosed((c) => { const n = c.includes(g) ? c.filter((x) => x !== g) : [...c, g]; keep('panel_closed', n); return n }) }
  const up = upd || boot?.update || {}
  useEffect(() => {                          // the check made when the app opens may still be running
    if (!boot || boot.update.dev) return
    let live = true
    const look = async () => {
      const u = await api('update_status').catch(() => null)
      if (!live || !u) return
      setUpd(u); if (u.busy) setTimeout(look, 1000)
    }
    look()
    return () => { live = false }
  }, [!!boot])

  if (fatal) return <div className="main"><Msg kind="err">{fatal}</Msg></div>
  if (!boot) return <div className="wait"><i className="spin" /> Opening Audit Lite…</div>
  return (
    <AppCtx.Provider value={app}>
      <div className={hide ? 'shell wide' : 'shell'}>
        {!hide && <nav className="side" id="panel">
          <div className="brand"><Logo /><span>Audit Lite<small>Audit workspace</small></span></div>
          <Pick aria-label="Company" value={company || ''} disabled={!boot.companies.length} options={boot.companies} onChange={(c) => change(c)} empty="No company yet" />
          {NAV.map(([g, ps]) => <Group key={g} name={g} {...fold} has={ps.some(([k]) => k === page)}>
            {ps.map(([k, l]) => <button type="button" key={k} className={k === page ? 'nav on' : 'nav'} aria-current={k === page ? 'page' : undefined} onClick={() => go(k)}><Icon name={k} />{l}</button>)}</Group>)}
          <Group name="Settings" {...fold}>
            {[['companies', 'Companies & years'], ['autosync', 'Auto-sync from Tally'], ['profile', 'Firm profile'], ['folder', 'Data folder (LAN sharing)'], ...(up.dev ? [] : [['check_update', 'Check for updates']])]
              .map(([k, l]) => <button type="button" key={k} className="nav sm" onClick={() => setDialog(k)}><Icon name={k} />{l}</button>)}
            {[['open_folder', 'Open data folder'], ['clear_cache', 'Clear cache']]
              .map(([k, l]) => <button type="button" key={k} className="nav sm" onClick={async () => {
                try { const r = await api(k); if (r.message) toast(r.message); if (k !== 'open_folder') reboot(company, fy) } catch (e) { toast(e.message, true) }
              }}><Icon name={k} />{l}</button>)}
          </Group>
          <div className="ver">v{boot.version}<br />Created by CA DSP</div>
        </nav>}
        <div className="body">
          {ctx && <TopBar change={change} hide={hide} togglePanel={togglePanel} />}
          <main className="main">
            {up.busy?.text.startsWith('Downloading') && dialog !== 'check_update' && <Msg><i className="spin" /> {up.busy.text} You can go on working.<Progress frac={up.busy.frac} /></Msg>}
            {up.staged && <Msg kind="ok">Version {up.staged} is downloaded. To install it, close the Audit Lite window and open it again.</Msg>}
            {up.installer && <Msg kind="warn">Version {up.installer} needs the full installer. <a href={up.page} target="_blank" rel="noreferrer">Download it</a></Msg>}
            {other && <Msg kind="warn">⚠️ {other.user} on {other.host} has this company open. Avoid saving the same things at the same time.</Msg>}
            {!company ? <Msg>Create your first company to begin. <button type="button" className="link" onClick={() => setDialog('companies')}>Create company</button></Msg>
              : !fy ? <Msg>Add a tax year to this company. <button type="button" className="link" onClick={() => setDialog('companies')}>Add tax year</button></Msg>
                : <Current key={`${page}|${company}|${fy}`} />}
          </main>
        </div>
      </div>
      {dialog === 'companies' && <Companies onClose={() => setDialog('')} />}
      {dialog === 'autosync' && <AutoSync onClose={() => setDialog('')} />}
      {dialog === 'profile' && <Profile onClose={() => setDialog('')} />}
      {dialog === 'check_update' && <Updates up={up} setUp={setUpd} version={boot.version} onClose={() => setDialog('')} />}
      {dialog === 'folder' && <DataFolder onClose={() => setDialog('')} />}
      {ask && <Modal title={ask.title} size="small" onClose={() => { ask.ok(false); setAsk(null) }} foot={<>
        <Btn onClick={() => { ask.ok(false); setAsk(null) }}>Cancel</Btn>
        <Btn kind={ask.danger ? 'danger' : 'main-act'} onClick={() => { ask.ok(true); setAsk(null) }}>{ask.yes || 'Yes'}</Btn></>}><p>{ask.text}</p></Modal>}
      <div className="toasts" aria-live="polite">{toasts.map((t) => <div key={t.id} className={t.err ? 'toast err' : 'toast'} onClick={() => setToasts((x) => x.filter((y) => y.id !== t.id))}>{t.text}</div>)}</div>
    </AppCtx.Provider>)
}

const Progress = ({ frac }) => (typeof frac === 'number' ? <div className="prog"><i style={{ width: `${frac * 100}%` }} /></div> : null)

function Updates({ up, setUp, version, onClose }) {
  const [res, setRes] = useState(null)       // null = still checking or downloading
  const run = async () => {
    setRes(null)
    let going = true
    const look = async () => { const u = await api('update_status').catch(() => null); if (going) { if (u) setUp(u); setTimeout(look, 400) } }
    look()
    try { const r = await api('check_update'); going = false; setUp(r.update); setRes(r) } catch (e) { going = false; setRes({ status: 'error', message: e.message }) }
  }
  useEffect(() => { run() }, [])
  const kind = { up_to_date: 'ok', staged: 'ok', installer_required: 'warn', dev: 'info' }[res?.status] || 'err'
  return <Modal title="Check for updates" size="small" onClose={onClose} foot={<>{kind === 'err' && res && <Btn onClick={run}>Try again</Btn>}<Btn kind="main-act" onClick={onClose}>Close</Btn></>}>
    <p className="note">This computer has version {version}.</p>
    <div aria-live="polite">{!res ? <Msg><i className="spin" /> {up.busy?.text || 'Checking for a new version…'} {typeof up.busy?.frac === 'number' && <span className="muted">{Math.round(up.busy.frac * 100)}%</span>}<Progress frac={up.busy?.frac} /></Msg>
      : <Msg kind={kind}>{res.message} {res.status === 'installer_required' && <a href={res.update.page} target="_blank" rel="noreferrer">Download it</a>}</Msg>}</div>
    {!res && <p className="note">You can close this and go on working; the download continues.</p>}
  </Modal>
}

function TopBar({ change, hide, togglePanel }) {
  const { ctx, company, fy, page, toast, go, touch } = useApp()
  const setP = async (from, to) => {
    try { await api('save_report_period', { company, fy, from, to: to < from ? from : to }); await touch() } catch (e) { toast(e.message, true) }
  }
  const ms = (ctx.months || []).map((m) => [m.ym, m.label])
  return (
    <div className="topbar">
      <button type="button" className="burger" aria-expanded={!hide} aria-label={hide ? 'Show the left panel' : 'Hide the left panel'} title={hide ? 'Show the left panel' : 'Hide the left panel'} onClick={togglePanel}><Icon name="menu" size={19} /></button>
      <button type="button" className={page === 'overview' ? 'home on' : 'home'} aria-current={page === 'overview' ? 'page' : undefined} onClick={() => go('overview')}><Icon name="overview" size={16} /> Overview</button>
      <div className="who"><b>{company}</b><span>{ctx.entity_type || 'Entity type not set'} · {ctx.is_group ? 'Group concern' : 'Single company'}</span></div>
      <div className="right">
        {fy && <div className="period">
          <span>Data: {ctx.data_label}{!ctx.full_year && ' (part year)'}</span>
          <span className={ctx.part_report ? 'diff' : ''} title={ctx.report_label}>Reports:</span>
          <Pick aria-label="Report from month" value={ctx.report_from} options={ms} onChange={(v) => setP(v, ctx.report_to)} /> to
          <Pick aria-label="Report to month" value={ctx.report_to} options={ms.filter(([m]) => m >= ctx.report_from)} onChange={(v) => setP(ctx.report_from, v)} />
        </div>}
        <Pick aria-label="Financial year" value={fy} options={ctx.years} onChange={(v) => change(company, v)} />
        <Btn onClick={() => go('extract')}><Icon name="autosync" size={15} /> Sync</Btn>
      </div>
    </div>)
}
