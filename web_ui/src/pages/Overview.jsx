import React from 'react'
import { useApi } from '../api.js'
import { rs } from '../format.js'
import { Icon } from '../icons.jsx'
import { Btn, Card, Load, Msg, Page, useApp } from '../ui.jsx'

const Step = ({ s }) => {
  const { go } = useApp()
  const st = s.done ? 'done' : s.done === false ? 'todo' : ''
  return <div className="step"><span className={`ico ${st}`}><Icon name={s.page} size={19} /></span><b>{s.label}</b>
    {st ? <span className={`pill ${st}`}>{s.done ? 'Done' : 'To do'}</span> : <span />}
    <span className="what">{s.detail}</span><div className="foot"><span className="muted">{s.when}</span><Btn onClick={() => go(s.page)}>Open</Btn></div></div>
}
const Ring = ({ done, all }) => {
  const r = 27, len = 2 * Math.PI * r, f = all ? done / all : 0
  return <svg className="ring" width="66" height="66" viewBox="0 0 66 66" role="img" aria-label={`${done} of ${all} workflow steps done`}>
    <circle cx="33" cy="33" r={r} fill="none" stroke="rgba(255,255,255,.28)" strokeWidth="6" />
    {f > 0 && <circle cx="33" cy="33" r={r} fill="none" stroke="#fff" strokeWidth="6" strokeLinecap="round" strokeDasharray={`${len * f} ${len}`} transform="rotate(-90 33 33)" />}
    <text x="33" y="38" textAnchor="middle">{Math.round(f * 100)}%</text></svg>
}
const Num = ({ icon, n, label }) => <div className="hero-num"><Icon name={icon} size={20} /><div><b>{n}</b><span>{label}</span></div></div>

export default function Overview() {
  const { at, go, rev, ctx } = useApp()
  const q = useApi('overview', { ...at, rev, g: ctx.is_group })
  return (
    <Page title="Overview" sub={`Where ${at.fy} stands`}>
      <Load q={q}>{(d) => {
        const done = d.steps.filter((s) => s.done).length
        return <>
          {d.sync && <Msg kind={d.sync.when && !d.sync.ok ? 'warn' : 'info'}>{d.sync.when ? <>Auto-sync {d.sync.when}: {d.sync.ok ? '✅' : '❌'} {d.sync.message}</> : 'Auto-sync is on for this company; it has not run yet.'}</Msg>}
          <div className="hero">
            <Ring done={done} all={d.steps.length} />
            <div className="hero-text"><b>{d.next ? `Next step: ${d.next.label}` : 'All workflow steps are done'}</b>{done} of {d.steps.length} workflow steps done{d.next ? ` · ${d.next.detail}` : ''}</div>
            <div className="hero-nums">
              <Num icon="msme" n={d.steps.length - done} label="Steps to do" />
              {d.scrutiny_run && <Num icon="scrutiny" n={d.findings.length} label="Checks with exceptions" />}
            </div>
            {d.next && <Btn onClick={() => go(d.next.page)}>Go to {d.next.label}</Btn>}
          </div>
          <h3>Workflow</h3><div className="steps">{d.steps.map((s) => <Step key={s.key} s={s} />)}</div>
          <h3>Audit modules</h3><div className="steps">{d.modules.map((s) => <Step key={s.key} s={s} />)}</div>
          <div style={{ height: 14 }} />
          <div className="cols">
            <Card title="Scrutiny findings" right={d.findings.length > 0 && <Btn onClick={() => go('scrutiny')}>See all</Btn>}>
              {!d.scrutiny_run ? <p className="muted">Ledger Scrutiny has not been run yet.</p> : !d.findings.length ? <p>✅ No exceptions in any check.</p> : <>
                {d.findings.slice(0, 8).map((f) => <div className="find" key={f.title}><span>{f.title}</span><b className="num">{f.rows.toLocaleString('en-IN')}</b></div>)}
                {d.findings.length > 8 && <p className="note">+ {d.findings.length - 8} more checks with exceptions</p>}</>}
            </Card>
            {d.audited.length > 0 && <Card title="Audited balances" right={<Btn onClick={() => go('opening')}>Open</Btn>}>
              <table className="plain"><thead><tr><th>Check</th><th className="num">Still to look at</th><th className="num">To be passed</th></tr></thead><tbody>
                {d.audited.map((a) => <tr key={a.kind}><td>{a.kind === 'closing' ? 'Closing' : 'Opening'}</td><td className="num"><b>{a.open}</b></td><td className="num">{a.pass}</td></tr>)}</tbody></table></Card>}
            {d.msme_amount !== null && <Card title="43B(h) MSME" right={<Btn onClick={() => go('msme')}>Open</Btn>}><p>Disallowed for {at.fy}</p><div className="t-val">{rs(d.msme_amount)}</div></Card>}
          </div>
        </>
      }}</Load>
    </Page>)
}
