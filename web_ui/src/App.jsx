import React, { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { AppCtx, Btn, Modal, Msg, Pick, useApp } from './ui.jsx'
import { Icon } from './icons.jsx'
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
  ['Workflow', [['extract', 'Extract & Consolidate', Extract],
    ['analysis', 'Analysis', Analysis], ['tdsrules', 'TDS Rules', Rules]]],
  ['Insights', [['dashboards', 'Dashboards', Dashboards]]],
  ['Audit modules', [['opening', 'Audited Opening Check', Opening], ['scrutiny', 'Ledger Scrutiny', Scrutiny], ['viewer', 'TDS Compliance', Tds],
    ['related', 'Related Parties', Related], ['contra', 'Contra Balances', Contra],
    ['msme', '43B(h) MSME', Msme], ['clause44', 'Clause 44 (GST)', Clause44]]],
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
    <button type="button" className={`grp ${shut ? 'shut' : ''} ${shut && has ? 'has' : ''}`} aria-expanded={!shut} onClick={() => flip(name)}>{name}<Icon name="down" size={14} /></button>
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
  const up = boot?.update || {}

  if (fatal) return <div className="main"><Msg kind="err">{fatal}</Msg></div>
  if (!boot) return <div className="wait"><i className="spin" /> Opening Audit Lite…</div>
  return (
    <AppCtx.Provider value={app}>
      <div className={hide ? 'shell wide' : 'shell'}>
        {!hide && <nav className="side" id="panel">
          <div className="brand"><span className="logo">CA</span><span>Audit Lite<small>Audit workspace</small></span></div>
          <Pick aria-label="Company" value={company || ''} disabled={!boot.companies.length} options={boot.companies} onChange={(c) => change(c)} empty="No company yet" />
          {NAV.map(([g, ps]) => <Group key={g} name={g} {...fold} has={ps.some(([k]) => k === page)}>
            {ps.map(([k, l]) => <button type="button" key={k} className={k === page ? 'nav on' : 'nav'} aria-current={k === page ? 'page' : undefined} onClick={() => go(k)}><Icon name={k} />{l}</button>)}</Group>)}
          <Group name="Settings" {...fold}>
            {[['companies', 'Companies & years'], ['autosync', 'Auto-sync from Tally'], ['profile', 'Firm profile'], ['folder', 'Data folder (LAN sharing)']]
              .map(([k, l]) => <button type="button" key={k} className="nav sm" onClick={() => setDialog(k)}><Icon name={k} />{l}</button>)}
            {[['open_folder', 'Open data folder'], ['clear_cache', 'Clear cache'], ...(up.dev ? [] : [['check_update', 'Check for updates']])]
              .map(([k, l]) => <button type="button" key={k} className="nav sm" onClick={async () => {
                try { const r = await api(k); if (r.message) toast(r.message); if (k !== 'open_folder') reboot(company, fy) } catch (e) { toast(e.message, true) }
              }}><Icon name={k} />{l}</button>)}
          </Group>
          <div className="ver">v{boot.version}<br />Created by CA DSP</div>
        </nav>}
        <div className="body">
          {ctx && <TopBar change={change} hide={hide} togglePanel={togglePanel} />}
          <main className="main">
            {up.staged && <Msg kind="ok">Update v{up.staged} is ready. It installs the next time you reopen the app.</Msg>}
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
      {dialog === 'folder' && <DataFolder onClose={() => setDialog('')} />}
      {ask && <Modal title={ask.title} size="small" onClose={() => { ask.ok(false); setAsk(null) }} foot={<>
        <Btn onClick={() => { ask.ok(false); setAsk(null) }}>Cancel</Btn>
        <Btn kind={ask.danger ? 'danger' : 'main-act'} onClick={() => { ask.ok(true); setAsk(null) }}>{ask.yes || 'Yes'}</Btn></>}><p>{ask.text}</p></Modal>}
      <div className="toasts" aria-live="polite">{toasts.map((t) => <div key={t.id} className={t.err ? 'toast err' : 'toast'} onClick={() => setToasts((x) => x.filter((y) => y.id !== t.id))}>{t.text}</div>)}</div>
    </AppCtx.Provider>)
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
