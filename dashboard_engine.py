"""Dashboards (phase 1): figures for At a glance, Sales, Expenses and Monthly P&L.

Reads only the consolidated files of a year (and the previous year for
comparison). No Tally, no UI. Tally's sign convention is kept on input:
credit = positive, debit = negative (sales +, purchases -). Ledger master
opening + movements = closing, so month-end balances are rebuilt exactly.

Classification is by the ledger's Tally primary group ($Led_BaseGroup):
  Sales            = Sales Accounts           (agreed: sales only as revenue)
  Purchases        = Purchase Accounts
  Direct expenses / Direct incomes  -> above Gross profit (as in Tally's P&L)
  Indirect incomes / Indirect expenses -> below Gross profit
  Custom P&L groups (e.g. Goods Branch Transferred A/c.) -> one NET line each,
                     above GP when Tally marks them as affecting gross profit
  Stock            = month-end closing values of Stock-in-Hand ledgers, when
                     extracted (stock.csv); otherwise "before stock adjustment".
"""
from datetime import date

import pandas as pd

import paths

SALES, PURCH, DIRX, INDX = "Sales Accounts", "Purchase Accounts", "Direct Expenses", "Indirect Expenses"
OTHER_INC = ("Direct Income", "Indirect Income", "Direct Incomes", "Indirect Incomes")  # Tally: "...Incomes"
CASH, BANKS = "Cash-in-Hand", ("Bank Accounts", "Bank OD A/c", "Bank OD Accounts")
DEBTORS, CREDITORS = "Sundry Debtors", "Sundry Creditors"
EXPENSE_GROUPS = (DIRX, INDX)


# ── Periods ──────────────────────────────────────────────────────────────────
def fy_months(fy):
    """['2025-04', ..., '2026-03'] for '2025-26'."""
    y = int(str(fy)[:4])
    return [f"{y + (m < 4)}-{m:02d}" for m in list(range(4, 13)) + [1, 2, 3]]


def month_label(ym):
    """'2025-04' -> 'Apr-25'."""
    y, m = ym.split("-")
    return date(int(y), int(m), 1).strftime("%b-%y")


def quarter_of(ym):
    """Indian FY quarter: Apr-Jun = Q1 ... Jan-Mar = Q4."""
    m = int(ym.split("-")[1])
    return f"Q{((m - 4) % 12) // 3 + 1}"


def prev_fy(fy):
    y = int(str(fy)[:4])
    return f"{y - 1}-{str(y)[-2:]}"


def period_months(fy, kind, upto=None):
    """Months covered by a period choice. kind: 'Full year' | 'Q1'..'Q4' |
    'YTD' (Apr .. upto) | a single month 'YYYY-MM'."""
    ms = fy_months(fy)
    if kind == "Full year":
        return ms
    if kind in ("Q1", "Q2", "Q3", "Q4"):
        return [m for m in ms if quarter_of(m) == kind]
    if kind == "YTD":
        return ms[: ms.index(upto) + 1] if upto in ms else ms
    return [kind] if kind in ms else ms


def same_months_last_year(months):
    return [f"{int(m[:4]) - 1}{m[4:]}" for m in months]


# ── Loading ──────────────────────────────────────────────────────────────────
def load_lines(company, fy):
    """All voucher lines of a year with Month, Amount (float), Branch."""
    d = paths.consolidated_dir(company, fy)
    files = sorted(d.glob("Transactions_*.csv")) if d.exists() else []
    if not files:
        return pd.DataFrame()
    t = pd.concat((pd.read_csv(f, low_memory=False) for f in files), ignore_index=True)
    t.columns = [str(c).strip() for c in t.columns]
    t["Amount"] = pd.to_numeric(t.get("$Amount"), errors="coerce").fillna(0.0)
    t["Date"] = pd.to_datetime(t.get("$Date"), errors="coerce")
    t = t[t["Date"].notna()].copy()
    t["Month"] = t["Date"].dt.strftime("%Y-%m")
    for c in ("$Led_BaseGroup", "$Particulars", "$Party_LedName", "$VchTypeParent",
              "$VoucherTypeName", "$VoucherNumber", "$Led_Parent"):
        t[c] = t[c].fillna("").astype(str).str.strip() if c in t.columns else ""
    if "Branch" not in t.columns:
        t["Branch"] = ""
    t["Branch"] = t["Branch"].fillna("").astype(str)
    return t


def load_master(company, fy):
    p = paths.consolidated_dir(company, fy) / "Conso_MasterData.csv"
    if not p.exists():
        return pd.DataFrame()
    m = pd.read_csv(p, low_memory=False)
    m.columns = [str(c).strip() for c in m.columns]
    for c in ("$OpeningBalance", "$ClosingBalance"):
        m[c] = pd.to_numeric(m.get(c), errors="coerce").fillna(0.0)
    if "$_PrimaryGroup" not in m.columns:
        m["$_PrimaryGroup"] = ""
    m["$_PrimaryGroup"] = m["$_PrimaryGroup"].fillna("").astype(str).str.strip()
    if "Branch" not in m.columns:
        m["Branch"] = ""
    m["Branch"] = m["Branch"].fillna("").astype(str)
    return m


def load_stock(company, fy, branch=None):
    """Month-end closing stock {YYYY-MM: value} from the extracted
    <branch>_Stock.csv files (LedName, StockDate, StockAmount); {} when none.
    branch = a consolidated branch name to use only that branch's file.
    Tally stores a debit closing as negative, so the value shown is -amount.
    For each ledger the latest value entered on or before the month end is used
    (Tally carries the last entered closing forward the same way)."""
    d = paths.extracted_dir(company, fy)
    files = sorted(d.glob("*_Stock.csv")) if d.exists() else []
    if not files:
        return {}
    # Branches = every extracted master (a branch whose stock ledgers only have an
    # opening still holds that stock all year).
    stems = {f.name[:-len("_Stock.csv")] for f in files}
    stems |= {f.name[:-len("_MasterData.csv")] for f in d.glob("*_MasterData.csv")
              if not f.name.startswith("PrevYear_")}
    if branch and branch != "All branches":
        stems = {s_ for s_ in stems if s_.replace("_", " ") == branch}
    y = int(str(fy)[:4])
    # Until the first month-end value is entered, a stock ledger holds its OPENING
    # balance (maintainer, 2026-12: a missing April entry is not nil stock). The
    # opening is dated 31-Mar so any value entered from 1-Apr overrides it, and
    # older entries from earlier years are superseded by it.
    opening_date = pd.Timestamp(y, 3, 31)
    frames = []
    for stem in sorted(stems):
        sf, mf = d / f"{stem}_Stock.csv", d / f"{stem}_MasterData.csv"
        if mf.exists():
            m = pd.read_csv(mf, low_memory=False)
            if "$_PrimaryGroup" in m.columns:
                m = m[m["$_PrimaryGroup"].astype(str).str.strip() == "Stock-in-Hand"]
                frames.append(pd.DataFrame({
                    "Branch": stem, "LedName": m["$Name"].astype(str).str.strip(),
                    "StockDate": opening_date, "_prio": 0,
                    "StockAmount": pd.to_numeric(m["$OpeningBalance"], errors="coerce").fillna(0.0)}))
        if sf.exists():
            x = pd.read_csv(sf)
            x["Branch"] = stem
            x["LedName"] = x["LedName"].astype(str).str.strip()
            x["_prio"] = 1                      # an entered value beats the opening
            frames.append(x)
    if not frames:
        return {}
    s = pd.concat(frames, ignore_index=True)
    s["StockDate"] = pd.to_datetime(s["StockDate"], errors="coerce")
    s["StockAmount"] = pd.to_numeric(s["StockAmount"], errors="coerce")
    # A blank amount on an entered date = not entered: skip it so the previous
    # value carries forward (maintainer, 2026-12).
    s = s[s["StockDate"].notna() & s["StockAmount"].notna()]
    keys = ["Branch", "LedName"]
    out = {}
    for ym in fy_months(fy):
        end = (pd.Period(ym, "M").to_timestamp(how="end")).normalize()
        upto = s[s["StockDate"] <= end].sort_values(["StockDate", "_prio"])
        if upto.empty:
            continue
        last = upto.groupby(keys)["StockAmount"].last()
        out[ym] = float(-last.sum())
    return out


def filter_branch(df, branch):
    if df is None or df.empty or not branch or branch == "All branches":
        return df
    return df[df["Branch"] == branch]


def branches(lines):
    if lines is None or lines.empty:
        return []
    return sorted(b for b in lines["Branch"].unique() if b)


# ── Monthly P&L ──────────────────────────────────────────────────────────────
def _by_month(lines, groups, sign):
    g = lines[lines["$Led_BaseGroup"].isin(groups)]
    return (g.groupby("Month")["Amount"].sum() * sign)


DIR_INC = ("Direct Income", "Direct Incomes")
IND_INC = ("Indirect Income", "Indirect Incomes")
STANDARD_PL = {SALES, PURCH, DIRX, INDX} | set(DIR_INC) | set(IND_INC)


def custom_groups(master):
    """Primary groups a client created in Tally that Tally treats as P&L
    ($Nature_Led = PL), e.g. "Goods Branch Transferred A/c.". Returns
    {group: "trading" | "other"}: "trading" when Tally says it affects gross
    profit ($GP = 1; shown above GP like Tally), else "other" (below GP).
    Each is shown as ONE net line (credit +), as Tally shows it."""
    if master is None or master.empty or "$Nature_Led" not in master.columns:
        return {}
    m = master[master["$Nature_Led"].astype(str).str.strip() == "PL"]
    out = {}
    for g, grp in m.groupby(m["$_PrimaryGroup"].astype(str).str.strip()):
        if not g or g in STANDARD_PL:
            continue
        gp = pd.to_numeric(grp.get("$GP", 0), errors="coerce").fillna(0).max()
        out[g] = "trading" if gp == 1 else "other"
    return out


def pl_monthly(lines, fy, stock=None, opening_stock=0.0, custom=None):
    """DataFrame: rows = P&L lines, columns = months + Q1..Q4 + Year, laid out
    like Tally's P&L: trading items (sales, purchases, direct expenses, direct
    incomes, stock, custom gross-profit groups) above Gross profit; indirect
    incomes / expenses and other custom P&L groups below it.
    stock: {YYYY-MM: closing value}; without it the stock lines are omitted and
    GP / Net are before stock adjustment. custom: custom_groups(master)."""
    ms = fy_months(fy)
    custom = custom or {}

    def flow(groups, sign):
        return _by_month(lines, list(groups), sign).reindex(ms).fillna(0.0)

    df = pd.DataFrame({
        "Sales": flow([SALES], 1),
        "Purchases": flow([PURCH], -1),
        "Direct expenses": flow([DIRX], -1),
        "Direct incomes": flow(DIR_INC, 1),
    }).T[ms]
    trading = [g for g, k in custom.items() if k == "trading"]
    other = [g for g, k in custom.items() if k == "other"]
    for g in trading + other:
        df.loc[g] = flow([g], 1)                       # net, credit positive
    has_stock = bool(stock)
    gp = (df.loc["Sales"] - df.loc["Purchases"] - df.loc["Direct expenses"]
          + df.loc["Direct incomes"] + sum((df.loc[g] for g in trading), 0.0))
    if has_stock:
        op, cl = [], []
        prev = float(opening_stock)
        for m in ms:
            c = stock.get(m, prev)
            op.append(prev)
            cl.append(c)
            prev = c
        df.loc["Opening stock"] = op
        df.loc["Closing stock"] = cl
        gp = gp - df.loc["Opening stock"] + df.loc["Closing stock"]
    df.loc["Gross profit"] = gp
    df.loc["Indirect incomes"] = flow(IND_INC, 1)
    df.loc["Indirect expenses"] = flow([INDX], -1)
    df.loc["Net profit"] = (df.loc["Gross profit"] + df.loc["Indirect incomes"]
                            - df.loc["Indirect expenses"]
                            + sum((df.loc[g] for g in other), 0.0))

    # Quarter / year columns: flows add up; stock takes the first opening / last closing.
    for q in ("Q1", "Q2", "Q3", "Q4"):
        qm = [m for m in ms if quarter_of(m) == q]
        df[q] = df[qm].sum(axis=1)
        if has_stock:
            df.loc["Opening stock", q] = df.loc["Opening stock", qm[0]]
            df.loc["Closing stock", q] = df.loc["Closing stock", qm[-1]]
    df["Year"] = df[ms].sum(axis=1)
    if has_stock:
        df.loc["Opening stock", "Year"] = df.loc["Opening stock", ms[0]]
        df.loc["Closing stock", "Year"] = df.loc["Closing stock", ms[-1]]
    sales = df.loc["Sales"].where(df.loc["Sales"] != 0)
    df.loc["GP %"] = df.loc["Gross profit"] / sales * 100
    df.loc["NP %"] = df.loc["Net profit"] / sales * 100
    order = (["Opening stock"] if has_stock else []) + \
        ["Sales", "Purchases", "Direct expenses", "Direct incomes"] + trading + \
        (["Closing stock"] if has_stock else []) + \
        ["Gross profit", "GP %", "Indirect incomes", "Indirect expenses"] + other + \
        ["Net profit", "NP %"]
    return df.loc[order]


# ── Balances at month end ────────────────────────────────────────────────────
def month_end_balances(lines, master, fy, groups):
    """{YYYY-MM: balance} for ledgers in `groups`, Tally sign (Dr negative):
    opening (master) + cumulative movements up to each month end."""
    ms = fy_months(fy)
    op = float(master[master["$_PrimaryGroup"].isin(groups)]["$OpeningBalance"].sum()) \
        if not master.empty else 0.0
    mv = lines[lines["$Led_BaseGroup"].isin(groups)].groupby("Month")["Amount"].sum() \
        .reindex(ms).fillna(0.0)
    return (op + mv.cumsum()).to_dict()


# ── At a glance ──────────────────────────────────────────────────────────────
def kpis(lines, master, fy, months, stock=None, opening_stock=0.0, custom=None):
    """Figures for the chosen months: flows summed; balances at the last month end.
    Balances are shown as positive amounts (assets Dr, creditors Cr)."""
    if lines is None or lines.empty:
        return {}
    pl = pl_monthly(lines, fy, stock, opening_stock, custom)
    ms = [m for m in months if m in pl.columns]
    flows = pl[ms]
    sales = float(flows.loc["Sales"].sum())
    # Monthly GP already carries each month's stock change, and a month's opening
    # is the previous month's closing, so the sum over a span is the span's GP.
    gp = float(flows.loc["Gross profit"].sum())
    exps = float(flows.loc["Direct expenses"].sum() + flows.loc["Indirect expenses"].sum())
    net = float(flows.loc["Net profit"].sum())
    last = ms[-1] if ms else fy_months(fy)[-1]
    cb = month_end_balances(lines, master, fy, (CASH,) + BANKS).get(last, 0.0)
    dr = month_end_balances(lines, master, fy, (DEBTORS,)).get(last, 0.0)
    cr = month_end_balances(lines, master, fy, (CREDITORS,)).get(last, 0.0)
    return {"Sales": sales, "Gross profit": gp, "Expenses": exps, "Net profit": net,
            "Cash & bank": -cb, "Debtors": -dr, "Creditors": cr,
            "_stock": bool(stock)}


# ── Sales ────────────────────────────────────────────────────────────────────
def _sales_lines(lines):
    return lines[lines["$Led_BaseGroup"] == SALES]


def sales_by_month(lines, fy):
    return _sales_lines(lines).groupby("Month")["Amount"].sum().reindex(fy_months(fy)).fillna(0.0)


def top_customers(lines, months, n=10):
    """DataFrame Customer, Sales, Share % (party of the sales voucher)."""
    s = _sales_lines(lines)
    s = s[s["Month"].isin(months)]
    if s.empty:
        return pd.DataFrame(columns=["Customer", "Sales", "Share %"])
    g = s.assign(Customer=s["$Party_LedName"].replace("", "(no party)")) \
        .groupby("Customer")["Amount"].sum().sort_values(ascending=False)
    tot = g.sum()
    out = g.head(n).reset_index().rename(columns={"Amount": "Sales"})
    out["Share %"] = (out["Sales"] / tot * 100) if tot else 0.0
    return out


def concentration(lines, months, k=5):
    s = _sales_lines(lines)
    s = s[s["Month"].isin(months)]
    g = s.groupby("$Party_LedName")["Amount"].sum().sort_values(ascending=False)
    tot = g.sum()
    return float(g.head(k).sum() / tot * 100) if tot else 0.0


def new_and_lost_customers(lines, py_lines, months):
    """(new, lost) customer DataFrames vs the same months last year. None when
    there is no previous-year data."""
    if py_lines is None or py_lines.empty:
        return None, None
    cy = _sales_lines(lines)
    cy = cy[cy["Month"].isin(months)].groupby("$Party_LedName")["Amount"].sum()
    py = _sales_lines(py_lines)
    py = py[py["Month"].isin(same_months_last_year(months))].groupby("$Party_LedName")["Amount"].sum()
    new = cy[~cy.index.isin(py.index)].sort_values(ascending=False)
    lost = py[~py.index.isin(cy.index)].sort_values(ascending=False)
    return (new.reset_index().rename(columns={"$Party_LedName": "Customer", "Amount": "Sales this year"}),
            lost.reset_index().rename(columns={"$Party_LedName": "Customer", "Amount": "Sales last year"}))


def sales_by_ledger(lines, months):
    s = _sales_lines(lines)
    s = s[s["Month"].isin(months)]
    return s.groupby("$Particulars")["Amount"].sum().sort_values(ascending=False) \
        .reset_index().rename(columns={"$Particulars": "Sales ledger", "Amount": "Sales"})


# ── Expenses ─────────────────────────────────────────────────────────────────
def expense_matrix(lines, fy):
    """Ledger x month (positive = expense), Direct and Indirect expenses, with
    Group, Year total and % of sales."""
    ms = fy_months(fy)
    e = lines[lines["$Led_BaseGroup"].isin(EXPENSE_GROUPS)]
    if e.empty:
        return pd.DataFrame()
    piv = (e.pivot_table(index=["$Led_BaseGroup", "$Particulars"], columns="Month",
                         values="Amount", aggfunc="sum").reindex(columns=ms).fillna(0.0) * -1)
    piv["Year"] = piv[ms].sum(axis=1)
    sales = float(_sales_lines(lines)["Amount"].sum())
    piv["% of sales"] = piv["Year"] / sales * 100 if sales else float("nan")
    piv = piv.sort_values("Year", ascending=False).reset_index() \
        .rename(columns={"$Led_BaseGroup": "Group", "$Particulars": "Expense ledger"})
    return piv


def expense_spikes(matrix, fy, factor=2.0, min_amount=10000.0):
    """Months where an expense is over `factor` x that ledger's median month and
    at least `min_amount`. DataFrame Expense ledger, Month, Amount, Usual month."""
    ms = fy_months(fy)
    out = []
    if matrix is None or matrix.empty:
        return pd.DataFrame(columns=["Expense ledger", "Month", "Amount", "Usual month"])
    for _, r in matrix.iterrows():
        vals = r[ms].astype(float)
        nz = vals[vals > 0]
        if len(nz) < 3:
            continue
        med = float(nz.median())
        for m, v in vals.items():
            if v >= min_amount and med > 0 and v > factor * med:
                out.append({"Expense ledger": r["Expense ledger"], "Month": month_label(m),
                            "Amount": float(v), "Usual month": med})
    return pd.DataFrame(out, columns=["Expense ledger", "Month", "Amount", "Usual month"]) \
        .sort_values("Amount", ascending=False) if out else \
        pd.DataFrame(columns=["Expense ledger", "Month", "Amount", "Usual month"])


def top_suppliers(lines, months, n=10):
    """Purchases + expenses by party of the voucher (positive = spend)."""
    p = lines[lines["$Led_BaseGroup"].isin((PURCH,) + EXPENSE_GROUPS) & lines["Month"].isin(months)]
    if p.empty:
        return pd.DataFrame(columns=["Supplier", "Amount"])
    g = (p.assign(Supplier=p["$Party_LedName"].replace("", "(no party)"))
         .groupby("Supplier")["Amount"].sum() * -1).sort_values(ascending=False)
    return g.head(n).reset_index().rename(columns={"Amount": "Amount"})


def cash_trend(lines, fy):
    """Cash-in-Hand receipts and payments by month (positive amounts)."""
    ms = fy_months(fy)
    c = lines[lines["$Led_BaseGroup"] == CASH]
    rec = (-c[c["Amount"] < 0].groupby("Month")["Amount"].sum()).reindex(ms).fillna(0.0)
    pay = c[c["Amount"] > 0].groupby("Month")["Amount"].sum().reindex(ms).fillna(0.0)
    return pd.DataFrame({"Month": ms, "Receipts": rec.values, "Payments": pay.values})


# ── Drill-down ───────────────────────────────────────────────────────────────
def vouchers(lines, months=None, ledger=None, party=None, group=None):
    """Voucher lines for a drill-down, newest first."""
    v = lines
    if months:
        v = v[v["Month"].isin(months)]
    if ledger:
        v = v[v["$Particulars"] == ledger]
    if party:
        v = v[v["$Party_LedName"] == party]
    if group:
        v = v[v["$Led_BaseGroup"] == group]
    cols = [c for c in ("Branch", "Date", "$VoucherTypeName", "$VoucherNumber", "$Particulars",
                        "$Party_LedName", "Amount") if c in v.columns]
    out = v[cols].sort_values("Date", ascending=False).copy()
    out["Date"] = out["Date"].dt.strftime("%d-%m-%Y")
    return out.rename(columns={"$VoucherTypeName": "Voucher type", "$VoucherNumber": "Voucher no",
                               "$Particulars": "Ledger", "$Party_LedName": "Party"})
