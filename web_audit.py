"""Page logic for the React screen: TDS Rules, Ledger Scrutiny, TDS Compliance,
Related Parties, Contra Balances, 43B(h) MSME, Clause 44.

The rules are the ones of the Streamlit pages, moved here unchanged; the engines do
the accounting."""
import io
import json
import re
from datetime import date, datetime

import pandas as pd

import audited_opening as ao
import clause44_engine
import company_info
import contra_engine as ce
import fs_engine
import msme_engine
import paths
import tds_rules_engine
import viewer_engine as ve
from web_common import (Download, UserError, api, cached, ctx, dir_sig, fy_of, fy_prev, job,
                        num, pick_file, tbl, upload_bytes, xl_bytes)
from web_pages import filter_options


# ══ TDS Rules ════════════════════════════════════════════════════════════════
@api("rules_page")
def rules_page(p):
    c, fy = ctx(p)
    heads = filter_options(c, fy).get("expenses", [])
    return {"saved": tds_rules_engine.rules_exist(c, fy),
            "sections": tds_rules_engine.get_system_sections(),
            "master": tds_rules_engine.get_merged_rules_df().to_dict("records"),
            "ledgers": heads,
            "rules": tds_rules_engine.get_effective_rules(c, fy, heads) if heads else {}}


@api("rules_save")
def rules_save(p):
    c, fy = ctx(p)
    rules = p.get("rules")
    if not isinstance(rules, dict) or not rules:
        raise UserError("There is no mapping to save.")
    tds_rules_engine.save_rules(c, fy, rules)
    return {"message": "Ledger mapping saved."}


@api("rules_reset")
def rules_reset(p):
    tds_rules_engine.reset_rules(*ctx(p))
    return {"message": "Back to the automatic mapping."}


@api("rules_master_save")
def rules_master_save(p):
    rows = []
    for r in p.get("rows") or []:
        r = {"Keywords": str(r.get("Keywords") or "").strip(),
             "Section": str(r.get("Section") or "").strip(),
             "Rate_%": num(r.get("Rate_%")) or 0.0, "Threshold": num(r.get("Threshold")) or 0,
             "Type": str(r.get("Type") or "TDS")}
        if not r["Keywords"] and not r["Section"]:
            continue
        if not 0 <= r["Rate_%"] <= 100 or r["Threshold"] < 0:
            raise UserError(f"Check the rate and threshold of {r['Section'] or r['Keywords']}.")
        rows.append(r)
    if not rows:
        raise UserError("Keep at least one rule.")
    tds_rules_engine.save_merged_rules_df(pd.DataFrame(rows))
    return {"message": "Word rules saved."}


@api("rules_reapply")
def rules_reapply(p):
    tds_rules_engine.reapply_rates_from_word_rules(*ctx(p))
    return {"message": "Rates updated."}


# ══ Ledger Scrutiny ══════════════════════════════════════════════════════════
_SC_PLAIN = ("$VoucherNumber", "VoucherNumber", "No_of_Invoices", "Months Present", "Months Missing")


def _prev_files(c, fy):
    d = paths.extracted_dir(c, fy)
    return sorted(f.name for f in d.glob("PrevYear_*_MasterData.csv")) if d.exists() else []


@api("scrutiny_page")
def scrutiny_page(p):
    c, fy = ctx(p)
    rp = company_info.get_report_period(c, fy)
    ran = None
    sp = paths.analysis_dir(c, fy) / "scrutiny_period.json"
    if sp.exists():
        try:
            d = json.loads(sp.read_text())
            if (d.get("from"), d.get("to")) != (rp[0].isoformat(), rp[1].isoformat()):
                ran = [d["from"], d["to"]]
        except Exception:
            pass
    return {"period": company_info.period_label(*rp),
            "mid_year": rp[0] > company_info._fy_bounds(fy)[0], "ran_for": ran,
            "files": ve.get_scrutiny_files(c, fy),
            "prev_branches": sorted(f[len("PrevYear_"):-len("_MasterData.csv")]
                                    for f in _prev_files(c, fy))}


def _scrutiny(p):
    c, fy = ctx(p)
    f = pick_file(p.get("file"), ve.get_scrutiny_files(c, fy))
    sig = (paths.analysis_dir(c, fy) / f).stat().st_mtime
    return c, cached("scrutiny", (c, fy, f), sig, lambda: ve.load_scrutiny_report(c, fy, f), keep=3)


@api("scrutiny_report")
def scrutiny_report(p):
    from engines.ls_engine import SCRUTINY_REMARKS
    _c, data = _scrutiny(p)
    out = []
    for i, (name, df) in enumerate(data.items(), start=1):
        info = SCRUTINY_REMARKS.get(name, {})
        out.append({"no": i, "sheet": name, "title": info.get("title", name.replace("_", " ")),
                    "remarks": info.get("remarks", ""), "action": info.get("action", ""),
                    "rows": len(df)})
    return {"checks": out}


def _sheet(p):
    c, data = _scrutiny(p)
    if p.get("sheet") not in data:
        raise UserError("That check is not in this report.")
    return c, data[p["sheet"]]


@api("scrutiny_sheet")
def scrutiny_sheet(p):
    return tbl(_sheet(p)[1], plain=_SC_PLAIN)


@api("scrutiny_xlsx")
def scrutiny_xlsx(p):
    c, df = _sheet(p)
    return Download(xl_bytes(df, p["sheet"]), f"{p['sheet']}_{c}.xlsx")


@api("prev_template")
def prev_template(p):
    cols = ["Ledger Name", "Closing Balance"]
    note = pd.DataFrame([["Note: Debit balance = Negative, Credit balance = Positive", ""]], columns=cols)
    return Download(xl_bytes(note, "PrevYear"), "PrevYear_Template.xlsx")


@api("prev_upload")
def prev_upload(p):
    c, fy = ctx(p)
    name, data = upload_bytes(p.get("file"))
    df = pd.read_csv(io.BytesIO(data)) if name.lower().endswith(".csv") else pd.read_excel(io.BytesIO(data))
    if len(df.columns) != 2:
        raise UserError("The file must have two columns: Ledger Name and Closing Balance.")
    df.columns = ["$Name", "$ClosingBalance"]
    df["$Nature_Led"] = "BS"
    out = paths.consolidated_dir(c, fy) / "PrevYear_Conso_MasterData.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)
    return {"message": f"File uploaded: {len(df):,} rows."}


@job("prev_extract")
def prev_extract(p, progress):
    from engines import extract_engine
    c, fy = ctx(p)
    r = extract_engine.extract_prev_year(
        c, fy, p.get("pick"), "Group Concern" if fs_engine.get_is_group(c) else "Single Company",
        replace_existing=p.get("replace", True), progress=progress)
    return {"ok": bool(r["branches"]), "warnings": r["warnings"],
            "message": "Last year's closing balances read: "
            + ("; ".join(f"{a}: {n:,} ledgers" for a, n in r["branches"]) or "none")}


@job("prev_consolidate")
def prev_consolidate(p, progress):
    from engines import consolidate_engine
    return {"ok": True, "message": f"Consolidated: {consolidate_engine.consolidate_prev_year(*ctx(p))}"}


@job("scrutiny")
def run_scrutiny(p, progress):
    from engines import ls_runner
    c, fy = ctx(p)
    conso = paths.consolidated_dir(c, fy) / "PrevYear_Conso_MasterData.csv"
    prev = None
    if p.get("ob_mode") == "upload" and p.get("uploaded") and conso.exists():
        prev = str(conso)
    elif p.get("ob_mode") == "tally":
        files = _prev_files(c, fy)
        if len(files) == 1:
            prev = str(paths.extracted_dir(c, fy) / files[0])
        elif conso.exists():
            prev = str(conso)
    r = ls_runner.run_ls_for_company(c, fy, prev_year_path=prev)
    return {"ok": r["status"] != "warning", "message": r["message"]}


# ══ TDS Compliance ═══════════════════════════════════════════════════════════
def _tds(p):
    c, fy = ctx(p)
    if not tds_rules_engine.rules_exist(c, fy):
        raise UserError("Save the TDS Rules first before using TDS Compliance.")
    f = pick_file(p.get("file"), ve.get_analysis_files(c, fy))
    sig = (paths.analysis_dir(c, fy) / f).stat().st_mtime
    return c, fy, f, cached("tds", (c, fy, f), sig, lambda: ve.load_all(c, fy, f), keep=3)


@api("tds_page")
def tds_page(p):
    c, fy = ctx(p)
    return {"rules": tds_rules_engine.rules_exist(c, fy), "files": ve.get_analysis_files(c, fy)}


@api("tds_delete")
def tds_delete(p):
    c, fy = ctx(p)
    ve.delete_analysis_file(c, fy, pick_file(p.get("file"), ve.get_analysis_files(c, fy)))
    return {"message": "Run file deleted."}


def _frames(data):
    e = pd.DataFrame()
    return data.get("expense", e), data.get("purchase", e), data.get("sales", e)


def _uniq(df, col):
    return sorted(df[col].dropna().unique().tolist()) if not df.empty and col in df.columns else []


@api("tds_open")
def tds_open(p):
    c, fy, f, data = _tds(p)
    df, pur, sal = _frames(data)
    return {"winman": df.empty or ve.has_winman(c, fy, f),
            "base_group": _uniq(df, "Base Group"), "led_group": _uniq(df, "Ledger Group"),
            "led_parent": _uniq(df, "Ledger Parent"), "expense": _uniq(df, "Expense Head"),
            "party": sorted(set(_uniq(df, "Party Name") + _uniq(pur, "PartyLedgerName")
                                + _uniq(sal, "PartyLedgerName")))}


_FILTERS = {"party": "Party Name", "expense": "Expense Head", "base_group": "Base Group",
            "led_group": "Ledger Group", "led_parent": "Ledger Parent"}


def _tds_filtered(p):
    c, fy, f, data = _tds(p)
    df, pur, sal = _frames(data)
    flt = p.get("filters") or {}
    if not any(flt.get(k) for k in _FILTERS):
        raise UserError("Pick a filter first.")
    for k, col in _FILTERS.items():
        if flt.get(k) and not df.empty:
            df = df[df[col].isin(flt[k])]
    if flt.get("party"):
        if not pur.empty:
            pur = pur[pur["PartyLedgerName"].isin(flt["party"])]
        if not sal.empty:
            sal = sal[sal["PartyLedgerName"].isin(flt["party"])]
    return c, fy, f, df, pur, sal


def _expected(section, typ, rate, pan, amount, sections):
    """(TDS Section, Deduction Rate, Expected TDS) for one row."""
    if not section or typ == "Unmapped":
        return "Unmapped", "", ""
    if typ == "NON-TDS":
        return "NON-TDS", "0%", 0.0
    if section == "192":
        return "192", "Slab", ""
    if section == "194C":
        rate = 0.01 if (len(pan) >= 4 and pan[3] == "P") else 0.02
    label = f"{rate * 100:.1f}%" if rate else ""
    threshold = sections.get(section, {}).get("threshold", 0)
    if threshold and amount <= threshold:
        return section, label, "Below Threshold"
    base = max(amount - 5000000, 0) if section == "194Q" else amount
    expected = round(base * rate, 2) if rate else 0.0
    return section, label, expected if expected else ""


def _row_class(r):
    """pan = PAN missing, red = expected but not deducted, orange = difference, green = OK."""
    try:
        books, diff = float(r.get("TDS Books", 0) or 0), float(r.get("Difference", 0) or 0)
        exp = r.get("Expected TDS", "")
        if r.get("PAN Status", "") == "Missing":
            return "pan"
        if books == 0 and exp not in ("", None, "Below Threshold", "Unmapped"):
            try:
                if float(exp) > 0:
                    return "red"
            except (TypeError, ValueError):
                pass
        if books > 0 and diff != 0:
            return "orange"
        if books > 0 and diff == 0:
            return "green"
    except (TypeError, ValueError):
        pass
    return ""


_SUMS = {"Expense Amount": ("Expense Amount", "sum"), "TDS Books": ("TDS Books", "mean"),
         "TDS Winman": ("TDS Winman", "mean"), "Difference": ("Difference", "sum")}


def _by_pan(rows, with_head):
    """One row per PAN; parties without a PAN stay one row each."""
    def join(x):
        return " | ".join(sorted(set(x.dropna())))
    pan = rows["PAN"].astype(str).str.strip()
    none = rows["PAN"].isna() | (pan == "") | (pan == "Missing")
    head = {"Expense Head": ("Expense Head", join)} if with_head else {}
    a = rows[~none].groupby(["PAN", "PAN Status"], as_index=False) \
        .agg(**{"Party Name": ("Party Name", join), **head, **_SUMS})
    b = rows[none].groupby(["Party Name", "PAN", "PAN Status"], as_index=False) \
        .agg(**{**head, **_SUMS})
    return pd.concat([a, b], ignore_index=True)


_TDS_COLS = ["Party Name", "PAN", "Expense Amount", "TDS Section", "Deduction Rate",
             "Expected TDS", "TDS Books", "TDS Winman", "Difference", "PAN Status"]
_TDS_KINDS = {k: "money0" for k in ("Expense Amount", "Expected TDS", "TDS Books",
                                    "TDS Winman", "Difference")}


def _tds_table(df):
    t = tbl(df, kinds=_TDS_KINDS)
    t["cls"] = [_row_class(r) for r in df.to_dict("records")]
    return t


@api("tds_explore")
def tds_explore(p):
    c, fy, f, df, pur, sal = _tds_filtered(p)
    out = {"expense": None, "purchase": None, "sales": None}
    if not df.empty:
        rules = tds_rules_engine.load_rules(c, fy)
        sections = tds_rules_engine.get_system_sections()

        def add_rules(g, find):
            if rules:
                res = [_expected(*find(r), str(r.get("PAN", "")).strip().upper(),
                                 abs(float(r.get("Expense Amount", 0) or 0)), sections)
                       for r in g.to_dict("records")]
                for i, col in enumerate(("TDS Section", "Deduction Rate", "Expected TDS")):
                    g[col] = pd.Series([x[i] for x in res], index=g.index, dtype=object)
            return g

        e = {"totals": {k: num(df[k].sum()) for k in _SUMS}}
        if p.get("view") == "party":
            def first_rule(r):
                for h in str(r.get("Expense Head", "")).split(" | "):
                    rule = rules.get(h.strip())
                    if rule and rule.get("section"):
                        return rule["section"], rule.get("type", "TDS"), rule.get("rate")
                return None, "Unmapped", None
            g = add_rules(_by_pan(df, True), first_rule)
            g = g[[x for x in _TDS_COLS if x in g.columns]] \
                .sort_values("Expense Amount", ascending=False).reset_index(drop=True)
            e["party"] = _tds_table(g)
        else:
            e["heads"] = []
            for h in sorted(df["Expense Head"].dropna().unique()):
                rule = rules.get(h, {})
                g = add_rules(_by_pan(df[df["Expense Head"] == h], False), lambda _r: (
                    rule.get("section") or "", rule.get("type", "Unmapped"), rule.get("rate")))
                g = g[[x for x in _TDS_COLS if x in g.columns]]
                e["heads"].append({"head": h, "totals": {k: num(g[k].sum()) for k in _SUMS},
                                   "table": _tds_table(g)})
        out["expense"] = e
    if not pur.empty:
        out["purchase"] = _purchase(c, fy, f, pur, p.get("pur_view") == "pan")
    if not sal.empty:
        # Net Sales already adds the voucher columns: never count it twice.
        amt = [x for x in sal.columns if x not in ("PartyLedgerName", "$Led_PAN", "Net Sales")]
        out["sales"] = {"total": num(sal[amt].sum().sum()) if amt else 0.0, "table": tbl(sal)}
    return out


_TRI = ["Expected_TDS", "TDS_Books", "TDS_Deposited"]


def _tri_class(r):
    """Expected / booked / deposited should agree: green, else orange (₹2 or 1%)."""
    v = [num(r[k]) for k in _TRI]
    if any(x is None for x in v):
        return ""
    tol = max(2.0, 0.01 * max(abs(x) for x in v))
    ok = all(abs(a - b) <= tol for a, b in ((v[0], v[1]), (v[1], v[2]), (v[0], v[2])))
    return "green" if ok else "orange"


def _purchase(c, fy, f, pur, pan_view):
    if pan_view:
        g = ve.load_purchase_grouped(c, fy, f)
        blank = g["$Led_PAN"].astype(str).str.strip().isin(["", "nan", "None", "null", "Missing", "NaN"])
        one = g[~blank].groupby("$Led_PAN", as_index=False).agg(
            PartyNames=("PartyLedgerName", lambda x: " | ".join(sorted(set(x.dropna())))),
            PurchaseAmount=("PurchaseAmount", "sum"), TDSAmount=("TDSAmount", "sum"),
            TDS_Deposited=("TDS_Deposited", "sum"),
            TDS_Ledger=("TDS_Ledger", lambda x: " | ".join(sorted(set(
                v for v in x if v not in ["", "nan"])))))
        d = pd.concat([one, g[blank].rename(columns={"PartyLedgerName": "PartyNames"})],
                      ignore_index=True)
        d["194Q_Applicable"] = d["PurchaseAmount"].apply(lambda x: "Yes" if x > 5000000 else "No")
        d["Taxable_Amount"] = d["PurchaseAmount"].apply(
            lambda x: round(x - 5000000, 2) if x > 5000000 else 0)
        d["Expected_TDS"] = d["Taxable_Amount"].apply(lambda x: round(x * 0.001, 2))
        d["TDSAmount"] = d["TDSAmount"] * -1
        d["Variance"] = d.apply(lambda r: round(r["TDSAmount"] - r["Expected_TDS"], 2), axis=1)
        d = d.rename(columns={"TDSAmount": "TDS_Books", "Variance": "Variance-Expec vs Books"})
        order = ["$Led_PAN", "PartyNames", "PurchaseAmount", "Expected_TDS", "TDS_Books",
                 "TDS_Deposited", "TDS_Ledger", "194Q_Applicable", "Taxable_Amount",
                 "Variance-Expec vs Books"]
        d = d[[x for x in order if x in d.columns] + [x for x in d.columns if x not in order]]
    else:
        d = pur
    t = tbl(d)
    rows = d.to_dict("records")
    t["cls"] = ["red" if "|" in str(r.get("PartyLedgerName", "")) else "" for r in rows]
    if all(x in d.columns for x in _TRI):
        t["cell_cols"], t["cell_cls"] = _TRI, [_tri_class(r) for r in rows]
    tds_col = next((x for x in ("TDS_Books", "TDSAmount") if x in d.columns), None)
    return {"total": num(d["PurchaseAmount"].sum()) if "PurchaseAmount" in d.columns else 0.0,
            "tds": num(d[tds_col].sum()) if tds_col else 0.0, "table": t}


@api("tds_xlsx")
def tds_xlsx(p):
    c, _fy, _f, df, pur, sal = _tds_filtered(p)
    what = p.get("what")
    if what == "purchase":
        return Download(xl_bytes(pur, "Purchase"), f"Purchase_{c}.xlsx")
    if what == "sales":
        return Download(xl_bytes(sal, "Sales"), f"Sales_{c}.xlsx")
    cols = [x for x in ("Expense Head", "Base Group", "Ledger Group", "Ledger Parent", "Party Name",
                        "PAN", "Expense Amount", "TDS Books", "TDS Winman", "Difference",
                        "PAN Status") if x in df.columns]
    return Download(xl_bytes(df[cols], "Expense_TDS"), f"Expense_TDS_{c}.xlsx")


# ── Report Builder ───────────────────────────────────────────────────────────
def _rb(p):
    c, fy, _f, data = _tds(p)
    return c, fy, data, ve.list_expense_heads(data)


def _rb_view(heads, buckets):
    """The grid for an allocation: buckets that no longer exist fall back to Standalone."""
    groups = ve.groups_of(buckets)
    opts = ve.bucket_options(groups)
    a = buckets.get("assignments", {}) or {}
    assign = {h: a.get(h) if a.get(h) in opts else ve.STANDALONE for h in heads}
    b = {"assignments": assign, "groups": groups}
    sug = ve.suggest_groups(heads)
    units = ve.compute_report_units(heads, b)
    return {"heads": heads, "buckets": b, "options": opts, "suggested": sug,
            "n_suggested": len({g for h, g in sug.items() if assign.get(h) == ve.STANDALONE}),
            "sheets": len(units), "groups_used": sum(u["type"] == "Group" for u in units),
            "not_for_report": sum(v == ve.NOT_FOR_REPORT for v in assign.values()),
            "long_names": [g for g in groups if len(g) > 31]}


@api("rb_open")
def rb_open(p):
    c, fy, _d, heads = _rb(p)
    return _rb_view(heads, ve.load_report_buckets(c, fy))


@api("rb_calc")
def rb_calc(p):
    return _rb_view(_rb(p)[3], p.get("buckets") or {})


@api("rb_suggest")
def rb_suggest(p):
    heads = _rb(p)[3]
    b, n = ve.apply_suggestions(heads, p.get("buckets") or {})
    return {**_rb_view(heads, b), "message": f"{n} head(s) grouped from suggestions."}


@api("rb_csv")
def rb_csv(p):
    c, fy, _d, heads = _rb(p)
    return Download(ve.bucket_list_csv_bytes(heads, p.get("buckets") or {}),
                    f"Bucket_List_{c}_{fy}.csv", "text/csv")


@api("rb_upload")
def rb_upload(p):
    heads = _rb(p)[3]
    _n, data = upload_bytes(p.get("csv"))
    try:
        b, stats = ve.parse_bucket_list_csv(io.BytesIO(data), heads, p.get("buckets") or {})
    except ValueError as e:
        raise UserError(str(e))
    return {**_rb_view(heads, b), "stats": stats}


@api("rb_save")
def rb_save(p):
    c, fy, _d, heads = _rb(p)
    ve.save_report_buckets(c, fy, _rb_view(heads, p.get("buckets") or {})["buckets"])
    return {"message": "Bucket allocation saved."}


@api("rb_report")
def rb_report(p):
    c, fy, data, heads = _rb(p)
    b = _rb_view(heads, p.get("buckets") or {})["buckets"]
    try:
        out = ve.build_bucket_report_excel(c, fy, data, b)
    except ValueError as e:
        raise UserError(str(e))
    ve.save_report_buckets(c, fy, b)
    return Download(out, f"TDS_Report_{c}_{fy}.xlsx")


# ══ Related Parties ══════════════════════════════════════════════════════════
@api("related_page")
def related_page(p):
    c, fy = ctx(p)
    led = ve.get_master_ledgers(c, fy)
    have = set(led)
    return {"ledgers": led, "files": ve.get_analysis_files(c, fy),
            "selected": [x for x in company_info.get_related_parties(c, fy) if x in have]}


@api("related_save")
def related_save(p):
    c, fy = ctx(p)
    company_info.save_related_parties(c, fy, list(p.get("selected") or []))
    return {"message": "Selection saved."}


def _related(p):
    c, fy = ctx(p)
    sel = tuple(sorted(p.get("selected") or []))
    if not sel:
        raise UserError("Select at least one party.")
    f = pick_file(p.get("file"), ve.get_analysis_files(c, fy))
    sig = ((paths.analysis_dir(c, fy) / f).stat().st_mtime, dir_sig(paths.consolidated_dir(c, fy)))
    return c, cached("related", (c, fy, f, sel), sig,
                     lambda: ve.load_related_party_report(c, fy, f, sel), keep=3)


@api("related_report")
def related_report(p):
    _c, df = _related(p)
    if df.empty:
        return {"empty": True}
    return {"empty": False, "table": tbl(df),
            "totals": {k: num(df[k].sum()) for k in ("$OpeningBalance", "$ClosingBalance",
                                                     "Total_Sales", "Total_Purchases")}}


@api("related_xlsx")
def related_xlsx(p):
    c, df = _related(p)
    return Download(xl_bytes(df, "Related_Parties"), f"Related_Party_{c}.xlsx")


# ══ Audited Opening Check (Black Horse) ══════════════════════════════════════
def _ao(p):
    c, fy = ctx(p)
    kind = _ao_kind(p, c, fy)
    st = ao.load(c, fy, kind)
    if not st:
        raise UserError("Add the Black Horse file first.")
    return c, fy, st, kind


def _ao_kind(p, c, fy):
    """The tab asked for; without one, closing when the year is complete."""
    k = p.get("kind")
    if k in (ao.CLOSE, ao.OPEN):
        return k
    return ao.CLOSE if ao.year_complete(c, fy) else ao.OPEN


@api("opening_page")
def opening_page(p):
    c, fy = ctx(p)
    kind = _ao_kind(p, c, fy)
    st = ao.load(c, fy, kind)
    out = {"kind": kind, "date": f"{ao.audited_date(fy, kind):%d-%b-%Y}", "marks": ao.MARKS, "book": None,
           "ready": bool(ao.tally_branches(c, fy)
                         or (paths.consolidated_dir(c, fy) / "Conso_MasterData.csv").exists())}
    if kind == ao.CLOSE and out["ready"] and not ao.year_complete(c, fy):
        d = min(company_info.get_data_period(c, fy)[1], date.today())
        return {**out, "part": f"{d:%d-%b-%Y}"}
    if not st or not out["ready"]:
        return out
    r = ao.compare(c, fy, st, kind)
    if r is None:
        raise UserError("The branches are not joined yet. Open Extract from Tally.")
    b = st["book"]
    return {**out, **r, "summary": ao.summary(r["rows"]), "tolerance": st.get("tolerance", 1.0),
            "book": {"file": b["file"], "company": b["company"], "added": st.get("added", ""),
                     "ledgers": len(b["rows"])},
            "line": st.get("line") or {"add": [], "out": []}}


@api("opening_upload")
def opening_upload(p):
    c, fy = ctx(p)
    name, data = upload_bytes(p.get("file"))
    kind = _ao_kind(p, c, fy)
    try:
        wb = ao.read_workbook(data, name, fy, kind)
    except ao.FileProblem as e:
        raise UserError(str(e))
    ao.add_file(c, fy, wb, kind)
    other, also = (ao.OPEN if kind == ao.CLOSE else ao.CLOSE), ""
    if ao.load(c, fy, other) is None:          # one workbook usually holds both years
        try:
            ao.add_file(c, fy, ao.read_workbook(data, name, fy, other), other)
            also = f" The {other} check uses this file too."
        except ao.FileProblem:
            pass
    return {"message": f"Audited balances saved: {len(wb['rows'])} ledgers"
                       + (f" of {wb['company']}." if wb["company"] else ".") + also}


@api("opening_mark")
def opening_mark(p):
    """Mark differences and/or keep a remark. The amount is kept too, so a difference
    that changes later is shown as open again."""
    c, fy, st, kind = _ao(p)
    mark = p.get("mark")
    if mark not in (None, "", *ao.MARKS):
        raise UserError("Unknown mark.")
    rows = {r["id"]: r for r in (ao.compare(c, fy, st, kind) or {"rows": []})["rows"]}
    marks = st.setdefault("marks", {})
    for i in p.get("ids") or []:
        if i not in rows:
            continue
        m = dict(marks.get(i) or {})
        if mark is not None:
            m.update(mark=mark, diff=rows[i]["diff"])
        if p.get("remark") is not None:
            m["remark"] = str(p["remark"]).strip()
        if m.get("mark") or m.get("remark"):
            marks[i] = m
        else:
            marks.pop(i, None)
    ao.save(c, fy, st, kind)
    return {"ok": True}


@api("opening_link")
def opening_link(p):
    """Join a Black Horse ledger to a Tally ledger with another name ('' = undo)."""
    c, fy, st, kind = _ao(p)
    mine = st.setdefault("links", {}).setdefault(p.get("branch") or "", {})
    for n in p.get("names") or []:
        if p.get("tally"):
            mine[ao.exact(n)] = p["tally"]
        else:
            mine.pop(ao.exact(n), None)
    ao.save(c, fy, st, kind)
    return {"ok": True}


@api("opening_settings")
def opening_settings(p):
    c, fy, st, kind = _ao(p)
    if "tolerance" in p:
        t = num(p["tolerance"])
        if t is None or not 0 <= t <= 100000:
            raise UserError("Enter the difference to ignore, 0 or more.")
        st["tolerance"] = t
    if "branches" in p:
        ok = ao.tally_branches(c, fy)
        st["branches"] = {k: v for k, v in p["branches"].items() if v in ok or not v}
    if "line_name" in p:                       # put a ledger into the reserves line, or take it out
        k, ln = ao.loose(p["line_name"]), st.setdefault("line", {"add": [], "out": []})
        for x in ("add", "out"):
            ln[x] = [n for n in ln.get(x, []) if n != k]
        ln["add" if p.get("line_in") else "out"].append(k)
    ao.save(c, fy, st, kind)
    return {"ok": True}


@api("opening_xlsx")
def opening_xlsx(p):
    c, fy, st, kind = _ao(p)
    rows = (ao.compare(c, fy, st, kind) or {"rows": []})["rows"]
    only = p.get("what") == "entries"
    if only and not any(r["mark"] == ao.MARKS[0] for r in rows):
        raise UserError("Nothing is marked 'Entry to be passed' yet.")
    return Download(ao.excel(c, fy, st, rows, only, kind),
                    f"{'Entries_to_pass' if only else f'Audited_{kind}_check'}_{c}_{fy}.xlsx")


# ══ Contra Balances ══════════════════════════════════════════════════════════
def _m_sig(entities, fy):
    out = []
    for e in entities:
        try:
            out.append(ce._master_path(e, fy).stat().st_mtime)
        except OSError:
            out.append(0)
    return tuple(out)


def _ledgers(e, fy):
    return cached("contra_led", (e, fy), _m_sig([e], fy), lambda: ce.load_ledgers(e, fy), keep=40)


def _entities(p, fy):
    have = ce.list_master_entities(fy)
    return [e for e in p.get("entities") or [] if e in have]


@api("contra_page")
def contra_page(p):
    fy = fy_of(p)
    return {"entities": ce.list_master_entities(fy), "groups": ce.list_groups()}


@api("contra_group")
def contra_group(p):
    fy = fy_of(p)
    g = ce.load_group(pick_file(p.get("group"), ce.list_groups())) or {}
    have = ce.list_master_entities(fy)
    return {"name": g.get("name", ""), "entities": [e for e in g.get("entities", []) if e in have],
            "pairs": g.get("pairs", []), "dismissed": g.get("dismissed", {}), "extra": g.get("extra", {})}


@api("contra_map")
def contra_map(p):
    """The mapping rows of one concern (source book), and the group's pairs after them.

    picks = {source ledger: {concern, ledger}} chosen on the screen; anything not picked
    gets the saved pair, else the suggestion, else the nearest free amount."""
    fy = fy_of(p)
    ents, src = _entities(p, fy), p.get("source")
    if len(ents) < 2 or src not in ents:
        raise UserError("Pick at least two concerns.")
    others = [e for e in ents if e != src]
    pairs, show_all, picks = p.get("pairs") or [], bool(p.get("show_all")), p.get("picks") or {}
    extra, gone = p.get("extra") or [], set(p.get("dismissed") or [])
    cands = cached("contra_cand", (src, tuple(others), fy), _m_sig(ents, fy),
                   lambda: ce.source_candidates(src, others, fy), keep=20)
    led = _ledgers(src, fy)

    def blank(name):
        v = led.get(name, {})
        return {"ledger": name, "balance": v.get("balance", 0.0), "group": v.get("group", ""),
                "sugg_concern": "", "sugg_ledger": ""}

    by = {r["ledger"]: dict(r) for r in cands}
    for q in pairs:
        for e, n in ((q["A"], q["A_Ledger"]), (q["B"], q["B_Ledger"])):
            if e == src and n and n not in by:
                by[n] = blank(n)
    for n in extra:
        if n not in by:
            by[n] = blank(n)
    for n in gone:
        by.pop(n, None)
    show = sorted(by.values(), key=lambda r: (r.get("sugg_concern", "").lower(), r["ledger"].lower()))

    def find_map(name):
        for q in pairs:
            if q["A"] == src and q["A_Ledger"] == name:
                return q["B"], q["B_Ledger"]
            if q["B"] == src and q["B_Ledger"] == name:
                return q["A"], q["A_Ledger"]
        return "", ""

    rows, screen, used, opts = [], [], {}, {}
    for r in show:
        name, pick = r["ledger"], picks.get(r["ledger"]) or {}
        d_c, d_l = find_map(name)
        if not d_c:
            d_c, d_l = r.get("sugg_concern", ""), r.get("sugg_ledger", "")
        con = pick["concern"] if "concern" in pick else d_c
        if con not in others:
            con = ""
        row = {"ledger": name, "group": r.get("group", ""), "balance": ce.fmt_bal(r["balance"]),
               "concern": con, "target": "", "target_balance": "", "status": "", "diff": "", "clash": "",
               "extra_option": None}
        if con:
            if con not in opts:
                opts[con] = cached("contra_opts", (con, src, fy, show_all), _m_sig([con], fy),
                                   lambda: ce.concern_ledger_options(con, src, fy, show_all), keep=60)
            leds = opts[con]
            names = {t[0] for t in leds}
            if d_l and d_l not in names:
                v = _ledgers(con, fy).get(d_l)
                if v:
                    leds = leds + [(d_l, v["balance"], v["group"])]
                    names.add(d_l)
                    row["extra_option"] = [d_l, ce.fmt_bal(v["balance"])]
            if "ledger" in pick and (pick["ledger"] == "" or pick["ledger"] in names):
                tgt = pick["ledger"]
            else:
                # The suggested ledger, or, when a row above already uses it, the
                # nearest-amount ledger of that concern that is still free.
                tgt = d_l if (d_l in names and (con, d_l) not in used) else ""
                if not tgt:
                    tgt = next((t[0] for t in sorted(leds, key=lambda t: abs(r["balance"] + t[1]))
                                if (con, t[0]) not in used), "")
            row["target"] = tgt
            if tgt and (con, tgt) in used:
                row["clash"] = used[(con, tgt)]
            elif tgt:
                used[(con, tgt)] = name
                bal = _ledgers(con, fy).get(tgt, {}).get("balance", 0.0)
                st, df = ce.pair_status(r["balance"], bal, True)
                row.update(target_balance=ce.fmt_bal(bal), status=st,
                           diff=ce.fmt_bal(df) if st == "DIFFERENCE" else "")
                screen.append({"A": src, "A_Ledger": name, "B": con, "B_Ledger": tgt})
        rows.append(row)

    shown = {r["ledger"] for r in show}
    seen, final = set(), []
    kept = [q for q in pairs if not ((q["A"] == src and q["A_Ledger"] in shown)
                                     or (q["B"] == src and q["B_Ledger"] in shown))]
    if not show:                        # nothing to map on this book: pairs stay as they are
        kept, screen = pairs, []
    for q in kept + screen:
        k = frozenset({(q["A"], q["A_Ledger"]), (q["B"], q["B_Ledger"])})
        if k not in seen:
            seen.add(k)
            final.append(q)
    pool = [nm for nm, _b, _g in ce.all_source_ledgers(src, fy) if nm not in by and nm not in gone]
    return {"rows": rows, "options": {k: [[t[0], ce.fmt_bal(t[1])] for t in v] for k, v in opts.items()},
            "others": others, "pool": pool, "pairs": final, **_contra_result(final, ents, fy)}


_NO = {"private", "limited", "limted", "ltd", "pvt", "group", "and", "the", "co", "company", "llp"}


def _contra_result(pairs, ents, fy):
    rec, summ = ce.reconcile(pairs, fy)
    mat = ce.matrix(pairs, ents, fy)
    codes, used = {}, {}
    for e in ents:
        tk = [t for t in re.sub(r"[^A-Za-z0-9]+", " ", e).split() if t.lower() not in _NO]
        cd = ("".join(t[0] for t in tk).upper()[:5]) or e[:4].upper()
        n = used.get(cd, 0)
        used[cd] = n + 1
        codes[e] = cd if not n else f"{cd}{n + 1}"
    grid = []
    for a in ents:
        cells = []
        for b in ents:
            cell = mat.get(a, {}).get(b)
            cells.append(None if a == b else
                         {"text": ce.fmt_bal(cell["bal"]), "status": cell["status"]} if cell else {})
        grid.append(cells)
    return {"summary": summ, "matrix": {"names": ents, "codes": [codes[e] for e in ents], "cells": grid},
            "has_result": not rec.empty}


@api("contra_save")
def contra_save(p):
    fy = fy_of(p)
    name = (p.get("name") or "").strip()
    if not name:
        raise UserError("Enter a group name to save.")
    ents = _entities(p, fy)

    def per(d):
        return {e: sorted(v) for e, v in (d or {}).items() if e in ents and v}
    ce.save_group(name, ents, p.get("pairs") or [], fy, dismissed=per(p.get("dismissed")),
                  extra=per(p.get("extra")))
    return {"group": ce.group_key(name), "message": f"Saved group '{name}'."}


@api("contra_csv")
def contra_csv(p):
    fy = fy_of(p)
    r, _s = ce.reconcile(p.get("pairs") or [], fy)
    lab = {"MATCHED": "Matched", "DIFFERENCE": "Difference", "SAME_SIGN": "Same sign",
           "ONE_SIDE_ONLY": "One side only"}
    out = pd.DataFrame({
        "Entity A": r["Entity A"], "Ledger A": r["Ledger A"], "Balance A": r["Balance A"].map(ce.fmt_bal),
        "Entity B": r["Entity B"], "Ledger B": r["Ledger B"], "Balance B": r["Balance B"].map(ce.fmt_bal),
        "Difference": r["Difference"].map(ce.fmt_bal), "Status": [lab.get(s, s) for s in r["Status"]]})
    return Download(out.to_csv(index=False).encode("utf-8"),
                    f"Contra_{(p.get('name') or 'group').strip()}_{fy}.csv", "text/csv")


# ══ 43B(h) MSME ══════════════════════════════════════════════════════════════
def _year_end_ready(c, fy, master):
    if not master.exists():
        return {"blocked": "No joined data yet. Open Extract from Tally."}
    if not company_info.is_full_year(c, fy):
        d = company_info.get_data_period(c, fy)[1]
        return {"blocked": f"Full year only. The data runs only to {d:%d-%b-%Y}. This working is a "
                           "year-end one: extract data up to 31-Mar to use it."}
    return None


def _msme_group(c, fy):
    return fs_engine.get_is_group(c) or len(msme_engine.detect_branches(c, fy)) > 1


def _msme(c, fy):
    """Everything on the working tab; the verify table carries the next-year verdict."""
    group = _msme_group(c, fy)
    res = msme_engine.compute(c, fy, fy_prev(fy) or None)
    w, drop = res["working"], ["_bid"] if group else ["_bid", "Branch"]
    exc = res["excluded"] if group else res["excluded"].drop(columns=["Branch"], errors="ignore")
    dis = w[w["Status"] == "Disallowed"] if not w.empty else w
    ver = w[w["Status"].isin([msme_engine.VERIFY_LABEL, msme_engine.UNDATED_LABEL])] if not w.empty else w
    asof, show = "", ver.drop(columns=drop).copy()
    if not ver.empty:
        txn = msme_engine.load_verify_txn(c, fy)
        if not txn.empty:
            verdicts, paid, asof = msme_engine.verify_next_year(c, fy, res, txn)
            ny = ver["_bid"].map(verdicts).fillna("Pending verification")
            show["Next-Year Check"] = ny.values
            show["Paid On"] = ver["_bid"].map(paid).fillna("").values
            show["Conclusion"] = [msme_engine.verdict_conclusion(v) for v in ny]
        else:
            show["Next-Year Check"], show["Paid On"] = "Not verified yet", ""
            show["Conclusion"] = "Pending verification"
    return group, res, dis.drop(columns=drop), show, exc, asof


@api("msme_page")
def msme_page(p):
    c, fy = ctx(p)
    block = _year_end_ready(c, fy, msme_engine._conso_master(c, fy))
    if block:
        return block
    prev = fy_prev(fy)
    # Seed from last year when empty (a vendor's category can change: review).
    seed, seeded = msme_engine.seed_master_from_prev(c, fy, prev)
    seeded = seeded and not msme_engine.load_master(c, fy)
    if seeded:
        msme_engine.save_master(c, fy, seed)
    group, res, dis, ver, exc, asof = _msme(c, fy)
    t = msme_engine.build_template_df(c, fy)
    if not group:
        t = t.drop(columns=["Branch"], errors="ignore")

    def cls(df):
        out = tbl(df, plain=("Days", "Age (days)"), kinds={"Unpaid Amount": "money"})
        if "Conclusion" in df.columns:
            out["cls"] = ["green" if x.startswith("Not disallowed") else
                          "red" if x.startswith("Disallow") else "orange" for x in df["Conclusion"]]
        return out
    last = due = None
    if not ver.empty:
        d = pd.to_datetime(ver["Due Date"], format="%d-%m-%Y", errors="coerce").max()
        if pd.notna(d):
            last, due = d.strftime("%d-%m-%Y"), d.date()
    # Payments are read from 1-April of the next year up to this date (default: last due date).
    lo, hi = date(int(fy[:4]) + 1, 4, 1), date(int(fy[:4]) + 2, 3, 31)
    upto = max(lo, min(due or hi, date.today(), hi))
    return {"prev": prev, "seeded": seeded, "group": group, "creditors": len(t),
            "template": t.fillna("").to_dict("records"),
            "filled": int((t["Registered (Yes/No)"].astype(str).str.strip().replace("nan", "") != "").sum())
            if len(t) else 0,
            "options": {"yesno": msme_engine.YESNO, "class": msme_engine.CLASS_OPTS,
                        "type": msme_engine.TYPE_OPTS},
            "summary": {k: num(v) for k, v in res["summary"].items()}, "recon": list(res["recon"]),
            "disallowed": cls(dis), "verify": cls(ver), "excluded": tbl(exc),
            "last_due": last, "upto": [upto.isoformat(), lo.isoformat(), hi.isoformat()],
            "due_ahead": bool(due and due > date.today()), "asof": asof, "verify_branches": msme_engine.list_verify_branches(c, fy)}


@api("msme_save")
def msme_save(p):
    c, fy = ctx(p)
    n = msme_engine.merge_template_df(c, fy, pd.DataFrame(p.get("rows") or []))
    return {"message": f"Saved {n} supplier(s)."}


@api("msme_template")
def msme_template(p):
    c, fy = ctx(p)
    t = msme_engine.build_template_df(c, fy)
    if not _msme_group(c, fy):
        t = t.drop(columns=["Branch"], errors="ignore")
    return Download(xl_bytes(t, "MSME"), f"MSME_Master_{c}_{fy}.xlsx")


@api("msme_import")
def msme_import(p):
    c, fy = ctx(p)
    _n, data = upload_bytes(p.get("file"))
    df = pd.read_excel(io.BytesIO(data))
    if "Party" not in [str(x).strip() for x in df.columns]:
        raise UserError("This is not the MSME template: it has no Party column.")
    return {"message": f"Imported {msme_engine.merge_template_df(c, fy, df)} supplier(s)."}


@api("msme_pending")
def msme_pending(p):
    c, fy = ctx(p)
    msme_engine.save_pending(c, fy, msme_engine.compute(c, fy, fy_prev(fy) or None)["pending"])
    return {"message": f"Saved closing pending bills for {fy}."}


@api("msme_xlsx")
def msme_xlsx(p):
    c, fy = ctx(p)
    _g, _r, dis, ver, exc, _a = _msme(c, fy)
    e = pd.DataFrame()
    return Download(msme_engine.build_workpaper_excel({
        "Disallowed": dis if not dis.empty else e, "Verify_Next_Year": ver if not ver.empty else e,
        "Excluded": exc}), f"43Bh_MSME_{c}_{fy}.xlsx")


@job("msme_verify")
def msme_verify(p, progress):
    from engines import extract_engine
    c, fy = ctx(p)
    try:
        upto = datetime.strptime(str(p.get("upto")), "%Y-%m-%d").date()
    except ValueError:
        raise UserError("Choose the date to read payments up to.")
    r = extract_engine.extract_msme_verify(
        c, fy, p.get("pick"), upto, "Group Concern" if _msme_group(c, fy) else "Single Company",
        replace_existing=p.get("replace", True), progress=progress)
    return {"ok": bool(r["branches"]), "warnings": r["warnings"], "message": "Extracted and verified: "
            + ("; ".join(f"{a}: {n:,} creditor line(s)" for a, n in r["branches"]) or "nothing")}


# ══ Clause 44 ════════════════════════════════════════════════════════════════
@api("c44_page")
def c44_page(p):
    """Compute with the scope sent by the screen (saved when it changed), else the saved one."""
    c, fy = ctx(p)
    block = _year_end_ready(c, fy, clause44_engine._conso_dir(c, fy) / "Conso_MasterData.csv")
    if block:
        return block
    prev = fy_prev(fy)
    seed, seeded = clause44_engine.seed_suppliers_from_prev(c, fy, prev)
    seeded = seeded and not clause44_engine.load_suppliers(c, fy)
    if seeded:
        clause44_engine.save_suppliers(c, fy, seed)
    sup, cfg = clause44_engine.load_suppliers(c, fy), clause44_engine.load_config(c, fy)
    sc = p.get("scope")
    cap = bool(sc["include_capital"]) if sc else cfg["include_capital"]
    full = clause44_engine.compute(c, fy, sup, cap, exclude_ledgers=[], exclude_keywords=[])
    heads = full["by_head"]["Expenditure Head"].tolist() if not full["by_head"].empty else []
    led = [x for x in (sc["exclude_ledgers"] if sc else cfg["exclude_ledgers"]) if x in heads]
    kw = [x.strip() for x in (sc["exclude_keywords"] if sc else cfg.get("exclude_keywords", []))
          if x.strip()]
    if sc and (cap, sorted(led), sorted(kw)) != (cfg["include_capital"], sorted(cfg["exclude_ledgers"]),
                                                 sorted(cfg.get("exclude_keywords", []))):
        clause44_engine.save_config(c, fy, cap, led, kw)
    r = clause44_engine.compute(c, fy, sup, cap, led, kw)
    e = pd.DataFrame()
    return {"prev": prev, "seeded": seeded, "heads": heads,
            "scope": {"include_capital": cap, "exclude_ledgers": led, "exclude_keywords": kw},
            "summary": {k: num(v) for k, v in r["summary"].items()},
            "by_head": tbl(r["by_head"], plain=("S.No",)),
            "recon": tbl(r.get("recon_table", e)), "excluded": tbl(r.get("excluded_detail", e)),
            "suppliers": r["registered_suppliers"].fillna("").to_dict("records"),
            "categories": clause44_engine.CATEGORY_OPTS,
            "review": tbl(r.get("review_detail", e)), "no_gstin": tbl(r["no_gstin"]),
            "exempt": tbl(r["exempt_detail"])}


@api("c44_suppliers_save")
def c44_suppliers_save(p):
    c, fy = ctx(p)
    keep = ("Other registered", "Exempt", "Composition")
    clause44_engine.save_suppliers(c, fy, {str(r["Party"]).strip(): r["Category"]
                                           for r in p.get("rows") or [] if r.get("Category") in keep})
    return {"message": "Categories saved."}


@api("c44_xlsx")
def c44_xlsx(p):
    c, fy = ctx(p)
    cfg = clause44_engine.load_config(c, fy)
    r = clause44_engine.compute(c, fy, clause44_engine.load_suppliers(c, fy), cfg["include_capital"],
                                cfg["exclude_ledgers"], cfg.get("exclude_keywords", []))
    return Download(clause44_engine.build_excel(c, fy, r), f"Clause44_{c}_{fy}.xlsx")
