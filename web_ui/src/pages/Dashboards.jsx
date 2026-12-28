import React, { useCallback, useMemo, useState } from 'react'
import { api, download, useApi } from '../api.js'
import { C, Chart } from '../charts.jsx'
import { amt, change, isNum, money, tileVal } from '../format.js'
import { Full, Act, Btn, Card, Check, Field, Grid, Load, Modal, Msg, Page, Pick, Seg, Tabs, TGrid, useApp } from '../ui.jsx'

const RAG = { green: '#16A34A', amber: '#F59E0B', red: '#DC2626', '': '#CBD5E1' }
const RAG_NAME = { green: 'Green', amber: 'Amber', red: 'Red' }

export default function Dashboards() {
  const { at, rev, go } = useApp()
  const [tab, setTab] = useState('sum')
  const [f, setF] = useState({ period: 'Full year', upto: '', branch: 'All branches' })
  const base = useApi('dash_base', { ...at, rev })
  const p = { ...at, rev, ...f }
  return (
    <Page title="Dashboards" right={base.data && !base.data.empty && <>
      <Field label="Period"><Pick value={f.period} options={base.data.periods} onChange={(v) => setF({ ...f, period: v })} /></Field>
      {f.period === 'YTD' && <Field label="Up to"><Pick value={f.upto || base.data.months.at(-1)} options={base.data.months} onChange={(v) => setF({ ...f, upto: v })} /></Field>}
      {base.data.branches.length > 0 && <Field label="Branch"><Pick value={f.branch} options={['All branches', ...base.data.branches]} onChange={(v) => setF({ ...f, branch: v })} style={{ maxWidth: 260 }} /></Field>}</>}>
      <Load q={base}>{(b) => b.empty ? <Msg kind="warn">No consolidated data for this year yet. <button type="button" className="link" onClick={() => go('extract')}>Extract from Tally</button></Msg> : <>
        {!b.has_py && <p className="note">No {b.py} data in Audit Lite, so there is no comparison with last year.</p>}
        <Tabs value={tab} onChange={setTab} options={[['sum', 'Executive summary'], ['sales', 'Sales'], ['exp', 'Expenses'], ['pl', 'Monthly P&L']]} />
        {tab === 'sum' && <Summary p={p} />}{tab === 'sales' && <Sales p={p} b={b} />}{tab === 'exp' && <Expenses p={p} />}{tab === 'pl' && <PL p={p} />}
      </>}</Load>
    </Page>)
}

// ── Executive summary ──────────────────────────────────────────────────────
function Summary({ p }) {
  const [cmp2, setCmp2] = useState(false)
  const [by, setBy] = useState('Ledger')
  const [map, setMap] = useState(false)
  const q = useApi('dash_summary', { ...p, cmp2, by })
  return <Load q={q}>{(d) => <>
    <div className="page-head"><div>
      <p className="sub"><b>{d.span}</b>{d.has_py ? <> compared with <b>{d.ly_span}</b></> : ` · no ${d.py} data, so no comparison or colours`}</p>
      <p className="note">Mapped for EBITDA: {d.mapping.interest} interest, {d.mapping.depreciation} depreciation, {d.mapping.tax} income-tax ledger(s){d.mapping.from && d.mapping.from !== p.fy ? ` (carried from ${d.mapping.from})` : ''}</p>
      {d.notes.map((n) => <p className="note" key={n}>{n}</p>)}</div>
      <div className="tools"><Check value={cmp2} onChange={setCmp2}>Also compare with {d.py2}</Check><Btn onClick={() => setMap(true)}>⚙️ Map ledgers</Btn></div></div>
    <div className="tiles">{d.tiles.map((t) => {
      const ch = d.has_py ? change(t.kind, t.cur, t.ly) : null, ch2 = d.has_py2 ? change(t.kind, t.cur, t.ly2) : null
      const Row = ({ k, v, x }) => <div className="row"><dt>{k}</dt><dd>{tileVal(t.kind, v)}{x && <b> {x}</b>}</dd></div>
      return <div key={t.name} className="tile" style={{ '--rag': RAG[t.rag || ''] }}>
        <div className="t-name">{t.rag && <i className="dot" />}{t.name}{t.rag && <span className="rag-word">{RAG_NAME[t.rag]}</span>}</div>
        <div className="t-val">{tileVal(t.kind, t.cur)}</div>
        {ch && <div className="t-chg">{ch.text} <span>vs {d.ly_span}</span></div>}
        <dl>{isNum(t.latest) && d.last && <Row k={`Latest month (${d.last})`} v={t.latest} />}
          {d.has_py && <><Row k={d.ly_span} v={t.ly} /><Row k={`${d.py} full year`} v={t.ly_full} /></>}
          {d.has_py2 && <><Row k={d.l2_span} v={t.ly2} x={ch2?.text} /><Row k={`${d.py2} full year`} v={t.ly2_full} /></>}</dl></div>
    })}</div>
    <details className="fold"><summary>How the colours are decided</summary><ul>
      <li><b>Sales, gross profit, EBITDA, net profit:</b> up = green, down up to 10% = amber, down more = red. A loss is always red.</li>
      <li><b>Margins (GP %, EBITDA %, NP %):</b> up = green, down up to 2 points = amber, more = red.</li>
      <li><b>Cash & bank:</b> up = green, down up to 20% = amber, more = red.</li>
      <li><b>Borrowings:</b> down = green, up to 10% more = amber, more = red.</li>
      <li><b>Debtor days:</b> fewer = green, up to 10 days more = amber, more = red.</li>
      <li>Debtors, creditors and creditor days are shown without a colour.</li>
      <li><b>Expenses:</b> growing faster than sales by more than 10 points = red, up to 10 points faster = amber, otherwise green; a new expense (nil last year) = red.</li></ul></details>
    <ExpenseCompare d={d} by={by} setBy={setBy} xlsx={() => download('dash_expense_xlsx', { ...p, cmp2, by })} />
    <div className="cols"><Trend d={d} fy={p.fy} />
      <Card title="Month-end balances" small="₹ lakhs"><Chart half type="line" rows={d.balances} series={[{ key: 'Cash & bank', color: C.main }, { key: 'Debtors', color: C.second }, { key: 'Creditors', color: C.third }]} /></Card></div>
    {map && <MapLedgers onClose={(saved) => { setMap(false); if (saved) q.reload() }} />}
  </>}</Load>
}

function Trend({ d, fy }) {
  const [m, setM] = useState('All')
  const rows = d.trend.map((r, i) => (m === 'All' ? r : { month: r.month, cur: r[m], prev: d.ptrend[i]?.[m] ?? null }))
  const series = m === 'All' ? [{ key: 'Sales', color: C.main }, { key: 'Gross profit', color: C.second }, { key: 'Net profit', color: C.third }]
    : [...(d.ptrend.length ? [{ key: 'prev', label: d.py, color: C.pale }] : []), { key: 'cur', label: fy, color: C.main }]
  return <Card title="Month by month" small="₹ lakhs" right={<Seg value={m} options={['All', 'Sales', 'Gross profit', 'Net profit']} onChange={setM} />}><Chart half rows={rows} series={series} /></Card>
}

function ExpenseCompare({ d, by, setBy, xlsx }) {
  const [rag, setRag] = useState('')
  const have = (c) => d.expenses.length && c in d.expenses[0]
  const chg = (v) => (isNum(v) ? <span className={v > 0 ? 'pos' : 'neg'}>{v > 0 ? '+' : ''}{v.toFixed(1)}%</span> : <span className="pos">new</span>)
  const cols = useMemo(() => [
    ...(d.has_py ? [{ key: 'rag', label: '', w: 34, render: (r) => r.rag && <i className="dot" title={RAG_NAME[r.rag]} style={{ '--rag': RAG[r.rag] }} /> }] : []),
    { key: 'Group', label: 'Group', w: 80 }, { key: 'Expense', label: by === 'Ledger' ? 'Expense' : 'Expense group', w: 290 },
    ...[['This period', d.span], ['Same months last year', d.ly_span], ['Change', 'Change'], ['Change %', 'Change %', 'pct', chg], ['Last year (full)', `${d.py} full year`],
      ['Same months 2 years back', d.l2_span], ['2 years back (full)', `${d.py2} full year`], ['% of sales: This period', `% of sales ${d.span}`, 'pct'], ['% of sales: Same months last year', `% of sales ${d.ly_span}`, 'pct']]
      .filter(([c]) => have(c)).map(([key, label, kind = 'money', r]) => ({ key, label, kind, render: r && ((_x, v) => r(v)) }))], [d, by])
  const n = { red: 0, amber: 0, green: 0 }; d.expenses.forEach((x) => { if (x.rag in n) n[x.rag]++ })
  const rows = useMemo(() => (rag ? d.expenses.filter((x) => x.rag === rag) : d.expenses), [d, rag])
  const s = d.sales, sg = s['Same months last year'] ? (s['This period'] - s['Same months last year']) / s['Same months last year'] * 100 : null
  const ratios = useCallback((t) => {
    const o = {}, ly = t['Same months last year']
    if (ly) o['Change %'] = t.Change / ly * 100
    Object.keys(d.sales).forEach((k) => { if (d.sales[k]) o[`% of sales: ${k}`] = (t[k] || 0) / d.sales[k] * 100 })
    return o
  }, [d])
  return <Card title="Expenses compared with previous years" right={<Act run={xlsx}>⬇ Excel</Act>}>
    {sg !== null && <p className="note">Sales changed {sg >= 0 ? '+' : ''}{sg.toFixed(1)}% against {d.ly_span}; an expense is coloured by whether it grew faster than that.</p>}
    <Grid cols={cols} rows={rows} rowKey={(r) => r.Group + r.Expense} search="Search expense…" total={ratios} sort0={{ key: 'This period', dir: -1 }} tools={<>
      <Seg value={by} options={[['Ledger', 'By ledger'], ['Group', 'By group']]} onChange={setBy} />
      {d.has_py && <div className="chips"><button type="button" className={rag === '' ? 'on' : ''} onClick={() => setRag('')}>All {d.expenses.length}</button>
        {Object.entries(n).map(([k, x]) => <button type="button" key={k} className={rag === k ? 'on' : ''} onClick={() => setRag(rag === k ? '' : k)}><i className="dot" style={{ '--rag': RAG[k] }} />{RAG_NAME[k]} {x}</button>)}</div>}</>} />
  </Card>
}

// ── Map ledgers ────────────────────────────────────────────────────────────
const TYPES = [['interest', 'Interest'], ['depreciation', 'Depreciation'], ['tax', 'Income tax']]
const LOAN = /loan|borrow|overdraft|\bod\b|\bcc\b|cash credit|term/i
function MapLedgers({ onClose }) {
  const { at, confirm } = useApp()
  const q = useApi('dash_map', at)
  const [m, setM] = useState(null), [dirty, setDirty] = useState(false)
  const [tab, setTab] = useState('e'), [sel, setSel] = useState(new Set()), [only, setOnly] = useState('All')
  const mp = m || q.data?.mapping
  const upd = (x) => { setM({ ...mp, ...x }); setDirty(true) }
  const close = async () => { if (!dirty || await confirm({ title: 'Unsaved mapping', text: 'Close without saving the mapping?', yes: 'Close without saving', danger: true })) onClose(false) }
  const setType = (k) => { upd(Object.fromEntries(TYPES.map(([t]) => { const rest = mp[t].filter((x) => !sel.has(x)); return [t, t === k ? [...rest, ...sel] : rest] }))); setSel(new Set()) }
  const types = useMemo(() => { const o = {}; if (mp) TYPES.forEach(([k, l]) => mp[k].forEach((x) => { o[x] = l })); return o }, [mp])
  const isB = (name, group) => mp.borrowing_ledgers.includes(name) || (mp.borrowing_groups.includes(group) && !mp.borrowing_excluded.includes(name))
  // Only the differences from the ticked groups are stored.
  const put = (on) => {
    const add = new Set(mp.borrowing_ledgers), out = new Set(mp.borrowing_excluded)
    q.data.balances.forEach(([n, g]) => { if (!sel.has(n)) return; const inG = mp.borrowing_groups.includes(g)
      if (on) { out.delete(n); if (!inG) add.add(n) } else { add.delete(n); if (inG) out.add(n) } })
    upd({ borrowing_ledgers: [...add], borrowing_excluded: [...out] }); setSel(new Set())
  }
  return <Modal title="Map ledgers" size="big" onClose={close} foot={<><Btn onClick={close}>Cancel</Btn><Act kind="main-act" disabled={!mp} run={async () => { const r = await api('dash_map_save', { ...at, mapping: mp }); onClose(true); return r }}>Save mapping</Act></>}>
    <Load q={q}>{(d) => {
      const led = d.ledgers.map(([name, group, amount]) => ({ name, group, amount, type: types[name] || '' })).filter((r) => only === 'All' || r.type)
      const groups = new Map(d.groups.map(([g, n, c]) => [g, { g, n, c }])); mp.borrowing_groups.forEach((g) => { if (!groups.has(g)) groups.set(g, { g, n: 0, c: 0, gone: true }) })
      const gl = [...groups.values()].sort((a, b) => (mp.borrowing_groups.includes(b.g) - mp.borrowing_groups.includes(a.g)) || ((LOAN.test(b.g) && b.c > 0) - (LOAN.test(a.g) && a.c > 0)) || b.c - a.c)
      const bal = d.balances.map(([name, group, c]) => ({ id: name, name, group, c, on: isB(name, group) ? 'Yes' : '' }))
      const tot = bal.reduce((s, r) => s + (r.on ? r.c : 0), 0)
      return <>
        {d.from && d.from !== at.fy && <Msg>Showing the mapping saved in {d.from}. Save to keep it for {at.fy}.</Msg>}
        <Tabs value={tab} onChange={(t) => { setTab(t); setSel(new Set()); setOnly('All') }} options={[['e', 'EBITDA ledgers'], ['b', 'Borrowings']]} />
        {tab === 'e' ? <>
          <p className="note">Tick ledgers, then choose what they are. EBITDA = net profit + interest + depreciation + income tax. One ledger has one type.</p>
          <Grid cols={[{ key: 'type', label: 'Type', w: 110 }, { key: 'name', label: 'Ledger', w: 400 }, { key: 'group', label: 'Tally group', w: 240 }, { key: 'amount', label: 'Amount', kind: 'money0', w: 150 }]} rows={led} rowKey={(r) => r.name} sel={sel} onSel={setSel} height={400} search="Search ledger or group, e.g. interest"
            tools={<><Seg value={only} options={['All', 'Mapped']} onChange={setOnly} />{TYPES.map(([k, l]) => <Btn key={k} disabled={!sel.size} onClick={() => setType(k)}>{l}</Btn>)}<Btn disabled={!sel.size} onClick={() => setType('')}>Clear type</Btn></>} />
        </> : <>
          <p className="note">Tick the groups that are loans. Then add single ledgers from other groups, or leave some out. Used for the Borrowings tile only.</p>
          <h3>Groups</h3>
          <div className="tablewrap" style={{ maxHeight: 170 }}><table className="plain"><tbody>{gl.map((x) => <tr key={x.g}><td><Check value={mp.borrowing_groups.includes(x.g)} onChange={(v) => upd({ borrowing_groups: v ? [...mp.borrowing_groups, x.g] : mp.borrowing_groups.filter((y) => y !== x.g) })}>{x.g}{x.gone && ' (not in this year)'}</Check></td><td className="num">{x.n} ledgers</td><td className="num">{money(x.c)}</td></tr>)}</tbody></table></div>
          <h3>Ledgers <small className="muted">Total borrowings {money(tot)} (credit positive)</small></h3>
          <Grid cols={[{ key: 'on', label: 'Borrowing', w: 90 }, { key: 'name', label: 'Ledger', w: 400 }, { key: 'group', label: 'Group', w: 220 }, { key: 'c', label: 'Closing', kind: 'money0', w: 150 }]} rows={only === 'All' ? bal : bal.filter((r) => r.on)} rowKey={(r) => r.id} sel={sel} onSel={setSel} height={260} search="Search ledger or group"
            tools={<><Seg value={only} options={['All', 'Borrowings']} onChange={setOnly} /><Btn disabled={!sel.size} onClick={() => put(true)}>Include</Btn><Btn disabled={!sel.size} onClick={() => put(false)}>Leave out</Btn></>} /></>}
      </>
    }}</Load></Modal>
}

// ── Sales / Expenses / Monthly P&L ─────────────────────────────────────────
function Sales({ p, b }) {
  const q = useApi('dash_sales', p)
  return <Load q={q}>{(d) => <>
    <Card title="Sales by month" small="₹ lakhs"><Chart rows={d.chart} series={[...(d.has_py ? [{ key: 'Last year', label: b.py, color: C.pale }] : []), { key: 'This year', label: p.fy, color: C.main }]} /></Card>
    <Card title="Top 10 customers" small="grouped by PAN; by name when there is no PAN">{isNum(d.top5) && <p>Top 5 customers = <b>{d.top5.toFixed(1)}%</b> of sales</p>}<TGrid t={d.top} /></Card>
    {d.new ? <div className="cols"><Card title="New customers" small="no net sales in the same months last year"><TGrid t={d.new} search height={340} empty="None." /></Card><Card title="Lost customers" small="bought in the same months last year, not now"><TGrid t={d.lost} search height={340} empty="None." /></Card></div>
      : <Msg>New and lost customers need {b.py} data. Extract that year to see them.</Msg>}
  </>}</Load>
}

function Expenses({ p }) {
  const q = useApi('dash_expenses', p)
  const [led, setLed] = useState('')
  const v = useApi('dash_vouchers', led ? { ...p, ledger: led } : null)
  return <Load q={q}>{(d) => <>
    {d.empty ? <Msg>No expense entries this year.</Msg> : <>
      <Card title="Expenses by month" right={<Act run={() => download('dash_expenses_xlsx', p)}>⬇ Excel</Act>}><TGrid t={d.matrix} search="Search expense…" total /></Card>
      <Card title="Unusual months" small="more than twice the ledger's usual month, and at least ₹10,000"><TGrid t={d.spikes} height={300} search empty="✅ No unusual months." /></Card></>}
    <div className="cols"><Card title="Top 10 suppliers" small="purchases + expenses"><TGrid t={d.suppliers} /></Card>
      <Card title="Cash receipts and payments" small="₹ lakhs"><Chart half rows={d.cash} series={[{ key: 'Receipts', color: C.main }, { key: 'Payments', color: C.second }]} /></Card></div>
    {d.ledgers && <Card title="Expense vouchers"><Field label="Expense ledger"><Pick value={led} options={[['', 'Choose a ledger…'], ...d.ledgers]} onChange={setLed} /></Field>{led && <Load q={v}>{(t) => <TGrid t={t} search total />}</Load>}</Card>}
  </>}</Load>
}

function PL({ p }) {
  const q = useApi('dash_pl', p)
  return <Load q={q}>{(d) => <>
    <Card title="Monthly profit & loss" small={d.stock ? 'with month-wise closing stock from Tally' : 'before stock adjustment (no month-wise closing stock)'} right={<Act run={() => download('dash_pl_xlsx', p)}>⬇ Excel</Act>}>
      <Full><div className="tablewrap"><table className="plain pin1"><thead><tr><th>Line</th>{d.columns.map((c) => <th key={c} className="num">{c}</th>)}</tr></thead>
        <tbody>{d.rows.map((r) => { const pct = r.line.endsWith('%'); return <tr key={r.line} className={/^(gross profit|net profit|sales)$/i.test(r.line) ? 'total' : ''}><td>{r.line}</td>{r.values.map((v, i) => <td key={i} className="num">{pct ? (isNum(v) ? `${v.toFixed(1)}%` : '') : amt(v)}</td>)}</tr> })}</tbody></table></div></Full></Card>
    <Card title="Margins by month"><Chart type="line" unit="pct" rows={d.margins} series={[{ key: 'GP %', color: C.main }, { key: 'NP %', color: C.second }]} /></Card>
  </>}</Load>
}
