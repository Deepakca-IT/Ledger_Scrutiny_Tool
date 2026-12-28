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


def branch_key(name):
    """Branch name without the year tag, so the same branch matches across years
    ('X, Bangalore (2025-26) -' and 'X, Bangalore (2026-27)' -> 'x, bangalore')."""
    import re
    s = re.sub(r"\(\s*\d{4}\s*-\s*\d{2,4}\s*\)", " ", str(name or ""))
    return re.sub(r"\s+", " ", s).strip(" -").strip().lower()


def filter_branch_like(df, branch):
    """filter_branch for another year: matches the branch by branch_key."""
    if df is None or df.empty or not branch or branch == "All branches":
        return df
    return df[df["Branch"].map(branch_key) == branch_key(branch)]


def branch_like(names, branch):
    """The branch name in another year's list matching `branch`, or None."""
    k = branch_key(branch)
    return next((n for n in names if branch_key(n) == k), None)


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


def _pan(col):
    """Upper-case PAN, or '' when blank / not in PAN format (AAAAA9999A)."""
    p = col.fillna("").astype(str).str.strip().str.upper()
    return p.where(p.str.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]"), "")


def pan_map(*masters):
    """{ledger name: PAN} from the masters of one or more years (first year wins), so
    a customer keeps one identity even if its PAN is recorded in one year only."""
    out = {}
    for m in masters:
        if m is None or m.empty or "$PAN" not in m.columns:
            continue
        p = _pan(m["$PAN"])
        for n, v in zip(m["$Name"].fillna("").astype(str).str.strip(), p):
            if n and v:
                out.setdefault(n, v)
    return out


def customer_sales(lines, months, pans=None):
    """Net sales per customer for the months, largest first. Index = PAN, or the
    party name when there is no PAN (maintainer's rule). Customer = the group's
    biggest-selling name, with "(+n more)" when several ledgers share the PAN."""
    s = _sales_lines(lines)
    s = s[s["Month"].isin(months)]
    if s.empty:
        return pd.DataFrame(columns=["Customer", "Sales"])
    name = s["$Party_LedName"].replace("", "(no party)")
    pan = _pan(s["$Led_PAN"]) if "$Led_PAN" in s.columns else pd.Series("", index=s.index)
    pan = pan.where(pan != "", name.map(pans or {}).fillna(""))
    g = pd.DataFrame({"key": pan.where(pan != "", name), "name": name, "Sales": s["Amount"]}) \
        .groupby(["key", "name"], as_index=False)["Sales"].sum() \
        .sort_values("Sales", ascending=False)
    grp = g.groupby("key", sort=False)
    n = grp["name"].size()
    out = pd.DataFrame({"Customer": grp["name"].first(), "Sales": grp["Sales"].sum()})
    out["Customer"] += n.map(lambda k: f"  (+{k - 1} more)" if k > 1 else "")
    return out.sort_values("Sales", ascending=False)


def top_customers(cust, n=10):
    """Customer, Sales, Share % of the largest n (cust = customer_sales())."""
    tot = float(cust["Sales"].sum())
    out = cust.head(n).reset_index(drop=True)
    out["Share %"] = out["Sales"] / tot * 100 if tot else 0.0
    return out


def new_and_lost_customers(cust, py_cust):
    """(new, lost): customers of this period not sold to in the same months last
    year, and the reverse, matched by PAN (or name). Sold to = net sales above zero,
    so a customer with only credit notes counts as not sold to (maintainer's rule)."""
    cust, py_cust = cust[cust["Sales"] > 0.005], py_cust[py_cust["Sales"] > 0.005]
    new = cust[~cust.index.isin(py_cust.index)].reset_index(drop=True)
    lost = py_cust[~py_cust.index.isin(cust.index)].reset_index(drop=True)
    return (new.rename(columns={"Sales": "Sales this year"}),
            lost.rename(columns={"Sales": "Sales last year"}))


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


# ── Executive summary (CFO view) ─────────────────────────────────────────────
# The maintainer nominates the ledgers used for EBITDA (interest, depreciation,
# income tax booked in P&L) and the groups that make up borrowings. Stored per
# year in config/dashboard_map.json; a year without its own file uses the
# newest earlier year's (ledger names carry across years).
MAP_FILE = "dashboard_map.json"
# borrowing_ledgers = extra ledgers outside the picked groups; borrowing_excluded =
# ledgers inside a picked group that are not loans.
MAP_KEYS = ("interest", "depreciation", "tax", "borrowing_groups",
            "borrowing_ledgers", "borrowing_excluded")
DEFAULT_BORROWING_GROUPS = ("Loans (Liability)", "Bank OD A/c", "Bank OD Accounts",
                            "Secured Loans", "Unsecured Loans")
CASH_BANK = (CASH, "Bank Accounts")      # overdrafts count as borrowings here


def load_map(company, fy):
    """{interest, depreciation, tax: [ledger names], borrowing_groups: [groups],
    _from: fy the mapping was saved in ('' = not mapped yet)}."""
    import json
    out = {k: [] for k in MAP_KEYS}
    out["borrowing_groups"] = list(DEFAULT_BORROWING_GROUPS)
    out["_from"] = ""
    years = [fy] + [y for y in paths.list_years(company) if y < str(fy).strip()]
    for y in years:
        p = paths.config_path(company, y, MAP_FILE)
        if p.exists():
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for k in MAP_KEYS:
                if isinstance(d.get(k), list):
                    out[k] = [str(x) for x in d[k]]
            out["_from"] = y
            break
    seen = set()                       # one ledger = one type, never added back twice
    for k in ("interest", "depreciation", "tax"):
        out[k] = [x for x in dict.fromkeys(out[k]) if x not in seen]
        seen.update(out[k])
    return out


def save_map(company, fy, mapping):
    paths.atomic_write_json(paths.config_path(company, fy, MAP_FILE),
                            {k: list(mapping.get(k, [])) for k in MAP_KEYS})


def pl_ledgers(master):
    """Names of P&L ledgers (for the interest / depreciation / tax pickers)."""
    if master is None or master.empty:
        return []
    pg = master["$_PrimaryGroup"]
    nat = master["$Nature_Led"].astype(str).str.strip() if "$Nature_Led" in master.columns \
        else pd.Series("", index=master.index)
    m = master[(nat == "PL") | pg.isin(STANDARD_PL)]
    return sorted(set(m["$Name"].dropna().astype(str).str.strip()) - {""})


def mapping_ledgers(lines, master):
    """P&L ledgers for the mapping pop-up: Ledger, Tally group, Amount (net of the
    extracted period, debit positive), by name."""
    names = pl_ledgers(master)
    if not names:
        return pd.DataFrame(columns=["Ledger", "Tally group", "Amount"])
    par = "$Parent" if "$Parent" in master.columns else "$_PrimaryGroup"
    m = master.assign(_n=master["$Name"].fillna("").astype(str).str.strip())
    grp = m.drop_duplicates("_n").set_index("_n")[par].fillna("").astype(str)
    amt = -lines.groupby("$Particulars")["Amount"].sum() if not lines.empty else pd.Series(dtype=float)
    return pd.DataFrame({"Ledger": names, "Tally group": [grp.get(n, "") for n in names],
                         "Amount": [float(amt.get(n, 0.0)) for n in names]})


def mapping_groups(master):
    """Balance-sheet groups for the borrowings picker: Group, Ledgers, Closing
    (Tally sign: credit positive)."""
    if master is None or master.empty:
        return pd.DataFrame(columns=["Group", "Ledgers", "Closing"])
    nat = master["$Nature_Led"].astype(str).str.strip() if "$Nature_Led" in master.columns \
        else pd.Series("", index=master.index)
    m = master[(nat != "PL") & ~master["$_PrimaryGroup"].isin(STANDARD_PL)
               & (master["$_PrimaryGroup"] != "")]
    g = m.groupby("$_PrimaryGroup").agg(Ledgers=("$Name", "nunique"),
                                        Closing=("$ClosingBalance", "sum"))
    return g.reset_index().rename(columns={"$_PrimaryGroup": "Group"})


def balance_ledgers(master):
    """Balance-sheet ledgers for the borrowings picker: Ledger, Group, Closing (credit
    positive; same-named ledgers of several branches added up)."""
    if master is None or master.empty:
        return pd.DataFrame(columns=["Ledger", "Group", "Closing"])
    m = master[master["$_PrimaryGroup"].isin(mapping_groups(master)["Group"])]
    m = m.assign(Ledger=m["$Name"].fillna("").astype(str).str.strip(), Group=m["$_PrimaryGroup"])
    return m.groupby(["Ledger", "Group"], as_index=False)["$ClosingBalance"].sum() \
        .rename(columns={"$ClosingBalance": "Closing"})


def is_borrowing(names, groups, mapping):
    """True per ledger: added by name, or in a picked group and not left out."""
    n = names.fillna("").astype(str).str.strip()
    return n.isin(mapping.get("borrowing_ledgers") or []) | (
        groups.isin(mapping.get("borrowing_groups") or [])
        & ~n.isin(mapping.get("borrowing_excluded") or []))


def borrowing_balances(lines, master, fy, mapping):
    """{YYYY-MM: borrowings at month end}, credit positive (see month_end_balances)."""
    ms = fy_months(fy)
    op = float(master.loc[is_borrowing(master["$Name"], master["$_PrimaryGroup"], mapping),
                          "$OpeningBalance"].sum()) if not master.empty else 0.0
    mv = lines[is_borrowing(lines["$Particulars"], lines["$Led_BaseGroup"], mapping)] \
        .groupby("Month")["Amount"].sum().reindex(ms).fillna(0.0)
    return (op + mv.cumsum()).to_dict()


def _days_in(months):
    import calendar
    return sum(calendar.monthrange(int(m[:4]), int(m[5:]))[1] for m in months)


def _ledger_spend(lines, months, names):
    """Expense booked on the named ledgers in the months (positive = expense)."""
    if not names or lines is None or lines.empty:
        return 0.0
    v = lines[lines["Month"].isin(months) & lines["$Particulars"].isin(names)]
    return float(-v["Amount"].sum())


def year_data(lines, master, fy, stock=None, opening_stock=0.0, available=None):
    """Bundle one year's data for summary(). available = months with data
    (defaults to the whole year)."""
    ok = lines is not None and not lines.empty
    return {"lines": lines, "master": master, "fy": fy, "stock": stock or {},
            "opening_stock": float(opening_stock or 0.0), "ok": ok,
            "available": list(available) if available else fy_months(fy),
            "pl": pl_monthly(lines, fy, stock, opening_stock, custom_groups(master)) if ok else None}


def measures(yd, months, mapping):
    """Executive-summary figures of one year for the given months (flows summed,
    balances at the last month's end). {} when the year has no data."""
    if not yd or not yd.get("ok"):
        return {}
    ms = [m for m in months if m in yd["available"]]
    if not ms:
        return {}
    pl, L, M, fy = yd["pl"], yd["lines"], yd["master"], yd["fy"]
    f = pl[ms]
    sales = float(f.loc["Sales"].sum())
    purch = float(f.loc["Purchases"].sum())
    gp = float(f.loc["Gross profit"].sum())
    net = float(f.loc["Net profit"].sum())
    interest = _ledger_spend(L, ms, mapping.get("interest"))
    dep = _ledger_spend(L, ms, mapping.get("depreciation"))
    tax = _ledger_spend(L, ms, mapping.get("tax"))
    ebitda = net + interest + dep + tax
    last = ms[-1]
    # A bank account the user counts as a borrowing is not cash as well.
    cash_l = L[L["$Led_BaseGroup"].isin(CASH_BANK)
               & ~is_borrowing(L["$Particulars"], L["$Led_BaseGroup"], mapping)]
    cash_m = M if M.empty else M[~is_borrowing(M["$Name"], M["$_PrimaryGroup"], mapping)]
    cb = -month_end_balances(cash_l, cash_m, fy, CASH_BANK).get(last, 0.0)
    bor = borrowing_balances(L, M, fy, mapping).get(last, 0.0)
    dr = -month_end_balances(L, M, fy, (DEBTORS,)).get(last, 0.0)
    cr = month_end_balances(L, M, fy, (CREDITORS,)).get(last, 0.0)
    days = _days_in(ms)

    def pct(a, b):
        return a / b * 100 if b else float("nan")

    return {"Sales": sales, "Gross profit": gp, "GP %": pct(gp, sales),
            "EBITDA": ebitda, "EBITDA %": pct(ebitda, sales),
            "Net profit": net, "NP %": pct(net, sales),
            "Cash & bank": cb, "Borrowings": bor,
            "Debtors": dr, "Debtor days": dr / sales * days if sales > 0 else float("nan"),
            "Creditors": cr, "Creditor days": cr / purch * days if purch > 0 else float("nan"),
            "Interest": interest, "Depreciation": dep, "Tax": tax,
            "_last": last, "_months": ms, "_complete": len(ms) == len(months)}


# Tile order and how each figure is judged (auto colours).
SUMMARY_TILES = [
    ("Sales", "amount", "up"), ("Gross profit", "amount", "up"), ("GP %", "pct", "up"),
    ("EBITDA", "amount", "up"), ("EBITDA %", "pct", "up"),
    ("Net profit", "amount", "up"), ("NP %", "pct", "up"),
    ("Cash & bank", "amount", "cash"), ("Borrowings", "amount", "down"),
    ("Debtors", "amount", None), ("Debtor days", "days", "days"),
    ("Creditors", "amount", None), ("Creditor days", "days", None),
]


def rag(name, cur, prev, judge):
    """'green' | 'amber' | 'red' | '' — automatic, against the same months last year.
    Sales and profits: up = green, down up to 10% = amber, more = red; a loss is red.
    Margins: up = green, down up to 2 points = amber, more = red.
    Cash: up = green, down up to 20% = amber. Borrowings: down = green, up to 10% = amber.
    Debtor days: fewer = green, up to 10 more days = amber, more = red."""
    import math
    if judge is None or cur is None or prev is None:
        return ""
    if any(isinstance(x, float) and math.isnan(x) for x in (cur, prev)):
        return ""
    if name in ("EBITDA", "Net profit") and cur < 0:
        return "red"
    if judge == "up":
        if name.endswith("%"):
            d = cur - prev
            return "green" if d >= 0 else "amber" if d >= -2 else "red"
        if prev <= 0:
            return "green" if cur >= prev else "red"
        ch = (cur - prev) / prev * 100
        return "green" if ch >= 0 else "amber" if ch >= -10 else "red"
    if judge == "cash":
        if prev <= 0:
            return "green" if cur >= prev else "red"
        ch = (cur - prev) / prev * 100
        return "green" if ch >= 0 else "amber" if ch >= -20 else "red"
    if judge == "down":
        if prev <= 0:
            return "green" if cur <= prev else "amber"
        ch = (cur - prev) / prev * 100
        return "green" if ch <= 0 else "amber" if ch <= 10 else "red"
    if judge == "days":
        d = cur - prev
        return "green" if d <= 0 else "amber" if d <= 10 else "red"
    return ""


def summary(cur, months, mapping, prev=None, prev2=None):
    """Rows for the executive summary: one per tile with this period, the same
    months of last year / two years back, and the full previous years.
    cur / prev / prev2 = year_data(...)."""
    ly_ms = same_months_last_year(months)
    l2_ms = same_months_last_year(ly_ms)
    c = measures(cur, months, mapping)
    lt = c["_last"] if c else None
    latest = measures(cur, [lt], mapping) if lt and len(c["_months"]) > 1 else {}
    ly = measures(prev, ly_ms, mapping)
    lyf = measures(prev, fy_months(prev["fy"]), mapping) if prev and prev.get("ok") else {}
    l2 = measures(prev2, l2_ms, mapping)
    l2f = measures(prev2, fy_months(prev2["fy"]), mapping) if prev2 and prev2.get("ok") else {}
    rows = []
    for name, kind, judge in SUMMARY_TILES:
        cv = c.get(name)
        rows.append({"name": name, "kind": kind, "cur": cv,
                     "latest": latest.get(name) if kind == "amount" and judge in ("up",) else None,
                     "ly": ly.get(name), "ly_full": lyf.get(name),
                     "ly2": l2.get(name), "ly2_full": l2f.get(name),
                     "rag": rag(name, cv, ly.get(name), judge)})
    meta = {"last": lt, "ly_complete": ly.get("_complete", False) if ly else False,
            "ly_full_months": len(lyf.get("_months", [])) if lyf else 0,
            "ly2_full_months": len(l2f.get("_months", [])) if l2f else 0,
            "mapped": bool(mapping.get("interest") or mapping.get("depreciation")
                           or mapping.get("tax"))}
    return rows, meta


def expense_comparison(cur, months, prev=None, prev2=None, by="Ledger"):
    """Direct + indirect expenses (positive = expense) for the period against the
    same months last year, last year in full and (optionally) two years back.
    by = 'Ledger' | 'Group' (the ledger's immediate parent group).
    Colour: expense growing faster than sales by more than 10 points = red,
    up to 10 points faster = amber, otherwise green."""
    ly_ms = same_months_last_year(months)
    l2_ms = same_months_last_year(ly_ms)
    key = "$Particulars" if by == "Ledger" else "$Led_Parent"

    def spend(yd, ms):
        if not yd or not yd.get("ok"):
            return None, 0.0
        ms = [m for m in ms if m in yd["available"]]
        L = yd["lines"]
        e = L[L["Month"].isin(ms) & L["$Led_BaseGroup"].isin(EXPENSE_GROUPS)]
        g = e.groupby(["$Led_BaseGroup", key])["Amount"].sum() * -1
        s = float(L[L["Month"].isin(ms) & (L["$Led_BaseGroup"] == SALES)]["Amount"].sum())
        return g, s

    c, cs = spend(cur, months)
    if c is None:
        return pd.DataFrame(), {}
    cols = {"This period": c}
    sales = {"This period": cs}
    if prev and prev.get("ok"):
        cols["Same months last year"], sales["Same months last year"] = spend(prev, ly_ms)
        cols["Last year (full)"], sales["Last year (full)"] = spend(prev, fy_months(prev["fy"]))
    if prev2 and prev2.get("ok"):
        cols["Same months 2 years back"], sales["Same months 2 years back"] = spend(prev2, l2_ms)
        cols["2 years back (full)"], sales["2 years back (full)"] = spend(prev2, fy_months(prev2["fy"]))
    df = pd.DataFrame(cols).fillna(0.0)
    df = df[(df.abs() > 0.5).any(axis=1)]
    df.index.names = ["Group", "Expense"]
    df = df.reset_index()
    df["Group"] = df["Group"].map({DIRX: "Direct", INDX: "Indirect"}).fillna(df["Group"])
    if "Same months last year" in df.columns:
        ly = df["Same months last year"]
        df["Change"] = df["This period"] - ly
        df["Change %"] = (df["Change"] / ly.where(ly != 0) * 100)
        s_ly = sales.get("Same months last year") or 0.0
        s_gr = (cs - s_ly) / s_ly * 100 if s_ly else float("nan")

        def colour(r):
            if not r["Same months last year"] or pd.isna(r["Change %"]):
                return "red" if r["This period"] > 0 and not r["Same months last year"] else ""
            gap = r["Change %"] - (0 if pd.isna(s_gr) else s_gr)
            return "green" if gap <= 0 else "amber" if gap <= 10 else "red"
        df["rag"] = df.apply(colour, axis=1)
    for k, s in sales.items():
        df[f"% of sales: {k}"] = df[k] / s * 100 if s else float("nan")
    return df.sort_values("This period", ascending=False).reset_index(drop=True), sales
