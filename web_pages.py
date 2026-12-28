"""Page logic for the React screen: shell, Overview, Dashboards, Extract, Analysis.

The rules are the ones of the Streamlit pages, moved here unchanged; the engines do
the accounting. Audit modules (rules, scrutiny, TDS, MSME...) are in web_audit.py."""
import json
import os
import re
import shutil
import threading
import traceback
from datetime import date, datetime
from pathlib import Path

import pandas as pd

import audited_opening
import auto_sync
import company_info
import dashboard_engine as de
import fs_engine
import fs_grouping
import overview_engine
import paths
import profile_engine
import tds_engine
from web_common import (Download, UserError, api, cached, clear_cache, company_of, ctx,
                        dir_sig, fy_of, fy_prev, job, list_companies, num, tbl,
                        upload_bytes, xl_bytes)

HERE = Path(__file__).resolve().parent
UPDATE = {}            # filled by the start-up check
_update_lock = threading.Lock()


def app_version():
    try:
        return (HERE / "version.txt").read_text(encoding="utf-8-sig").strip()
    except OSError:
        return "—"


# ══ Shell ════════════════════════════════════════════════════════════════════
@api("boot")
def boot(p):
    return {"version": app_version(), "companies": list_companies(),
            "fy_choices": fs_engine.available_fy_choices(),
            "entity_types": fs_grouping.ALL_ENTITY_TYPES, "update": dict(UPDATE)}


@api("context")
def context(p):
    """Everything the header needs. Choosing a year also makes it the current one."""
    c = company_of(p)
    years = paths.list_years(c)
    cur = fs_engine.get_current_fy(c)
    fy = p.get("fy") if p.get("fy") in years else (cur if cur in years else (years[0] if years else ""))
    out = {"company": c, "fy": fy, "years": years, "is_group": fs_engine.get_is_group(c),
           "entity_type": fs_engine.get_entity_type(c)}
    if fy:
        if cur != fy:
            fs_engine.set_current_fy(c, fy)
        if fs_engine.get_previous_fy(c) != fy_prev(fy):
            fs_engine.set_previous_fy(c, fy_prev(fy))
        out.update(_period(c, fy))
    return out


def _period(c, fy):
    d_from, d_to = company_info.get_data_period(c, fy)
    r_from, r_to = company_info.get_report_period(c, fy)
    return {"data_label": company_info.period_label(d_from, d_to),
            "report_label": company_info.period_label(r_from, r_to),
            "full_year": company_info.is_full_year(c, fy),
            "part_report": (r_from, r_to) != (d_from, d_to),
            "months": [{"ym": m, "label": pd.Timestamp(m + "-01").strftime("%b-%y")}
                       for m in company_info.data_months(c, fy)],
            "report_from": f"{r_from:%Y-%m}", "report_to": f"{r_to:%Y-%m}"}


@api("save_report_period")
def save_report_period(p):
    c, fy = ctx(p)
    ms = company_info.data_months(c, fy)
    a, b = p.get("from"), p.get("to")
    if a not in ms or b not in ms:
        raise UserError("Choose months inside the extracted data.")
    company_info.save_report_period(c, fy, a, max(a, b))
    return _period(c, fy)


_lock_company = {"name": ""}


@api("lock")
def lock(p):
    """Soft edit lock, refreshed by the screen about once a minute. Never blocks."""
    c = company_of(p)
    if _lock_company["name"] and _lock_company["name"] != c:
        paths.release_company_lock(_lock_company["name"])
    _lock_company["name"] = c
    _ok, other = paths.acquire_company_lock(c)
    return {"other": {k: other.get(k) for k in ("user", "host", "age_s")} if other else None}


_BAD_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


@api("company_create")
def company_create(p):
    nm, fy = (p.get("name") or "").strip(), fy_of(p)
    if not nm:
        raise UserError("Enter a company name.")
    if _BAD_NAME.search(nm) or nm.startswith((".", "_")) or nm.endswith("."):
        raise UserError('The name cannot contain \\ / : * ? " < > | or start with a dot or underscore.')
    existed = (paths.BASE / nm).is_dir()
    paths.ensure_year(nm, fy)
    fs_engine.set_current_fy(nm, fy)
    fs_engine.set_previous_fy(nm, fy_prev(fy))
    fs_engine.set_is_group(nm, bool(p.get("is_group")))
    if p.get("entity_type") in fs_grouping.ALL_ENTITY_TYPES:
        fs_engine.set_entity_type(nm, p["entity_type"])
    return {"company": nm, "fy": fy, "existed": existed,
            "message": (f"'{nm}' already existed. Added FY {fy}." if existed
                        else f"'{nm}' created with FY {fy}.")}


@api("company_type")
def company_type(p):
    c = company_of(p)
    fs_engine.set_is_group(c, bool(p.get("is_group")))
    fs_engine.set_entity_type(c, p.get("entity_type") or "")
    return {"message": f"{c} saved."}


@api("company_add_year")
def company_add_year(p):
    c, fy = company_of(p), fy_of(p)
    if fy in paths.list_years(c):
        raise UserError(f"{fy} is already there.")
    paths.ensure_year(c, fy)
    src = paths.latest_year_before(c, fy)
    if src:
        paths.seed_config_from(c, src, fy)
    fs_engine.set_current_fy(c, fy)
    fs_engine.set_previous_fy(c, fy_prev(fy))
    return {"fy": fy, "message": f"Tax year {fy} added."}


@api("company_delete")
def company_delete(p):
    c = company_of(p)
    if p.get("confirm") != c:
        raise UserError("Type the company name to confirm.")
    shutil.rmtree(paths.company_dir(c))
    clear_cache()
    return {"message": f"'{c}' deleted."}


@api("profile")
def profile(p):
    return profile_engine.load_profile()


@api("profile_save")
def profile_save(p):
    partners = [{"name": str(r.get("name") or "").strip(),
                 "membership_no": str(r.get("membership_no") or "").strip(),
                 "designation": str(r.get("designation") or "").strip() or "Partner"}
                for r in p.get("partners") or [] if str(r.get("name") or "").strip()]
    profile_engine.save_profile({k: str(p.get(k) or "").strip()
                                 for k in ("firm_name", "frn", "place")} | {"partners": partners})
    return {"message": "Firm profile saved."}


@api("data_folder")
def data_folder(p):
    cur = str(paths.get_data_root())
    return {"current": cur, "shared": paths.is_data_location_configured()}


@api("data_folder_save")
def data_folder_save(p):
    if p.get("reset"):
        f = paths.data_location_file()
        if f.exists():
            f.unlink()
        return {"message": "Reverted to single-user. Close and reopen the app to apply."}
    new = (p.get("path") or "").strip()
    if not new:
        raise UserError("Enter the shared folder path, or use 'Reset to single-user'.")
    try:
        Path(new).mkdir(parents=True, exist_ok=True)
        paths.set_data_root(new)
    except OSError as e:
        raise UserError(f"Could not use that path: {e}")
    return {"message": f"Data folder set to {new}. Close and reopen the app to apply."}


@api("open_folder")
def open_folder(p):
    """Open a folder in Explorer on this PC."""
    if p.get("what") == "analysis":
        d = paths.analysis_dir(*ctx(p))
    else:
        d = paths.get_data_root()
    if not Path(d).exists():
        raise UserError("That folder does not exist yet.")
    os.startfile(str(d))
    return {}


@api("clear_cache")
def api_clear_cache(p):
    clear_cache()
    return {"message": "Cache cleared. Reports will rebuild."}


def _run_update(force):
    """Check GitHub and download a newer version. UPDATE["busy"] tells the screen what is
    going on: {text, frac}. One at a time; a second caller waits for the first."""
    import updater
    with _update_lock:
        try:
            UPDATE["busy"] = {"text": "Checking for a new version…", "frac": None}
            res = updater.check_for_update(force=force)
            if res.get("status") == "update_available":
                new = res["latest"]
                if updater.staged_version() == new:
                    res = {"status": "staged", "latest": new}
                else:
                    def show(frac=None):
                        UPDATE["busy"] = {"text": f"Downloading version {new}…", "frac": frac}
                    show()
                    res = updater.stage_update(res, show)
                    if res.get("status") == "error":
                        UPDATE.pop("staged", None)
            if res.get("status") == "staged":
                UPDATE.update(staged=res["latest"])
            elif res.get("status") == "installer_required":
                UPDATE.update(installer=res["latest"], page=updater.RELEASES_PAGE)
            return res
        finally:
            UPDATE.pop("busy", None)


def startup_update_check():
    """When the app opens. Never stops the app."""
    try:
        import updater
        UPDATE["dev"] = updater.dev_mode()
        if updater.staged_version():
            UPDATE["staged"] = updater.staged_version()
        _run_update(False)
    except Exception:
        pass


@api("update_status")
def update_status(p):
    return dict(UPDATE)


@api("check_update")
def check_update(p):
    res = _run_update(True)
    st = res.get("status")
    msg = {"up_to_date": f"You have the latest version, v{app_version()}.",
           "staged": f"Version {res.get('latest')} is downloaded. To install it, close the Audit Lite window and open it again.",
           "installer_required": f"Version {res.get('latest')} needs the full installer.",
           "dev": "This is the development copy; it does not update itself."}
    return {"status": st, "update": dict(UPDATE),
            "message": msg.get(st, res.get("message", "Could not check for updates."))}


# ══ Auto-sync ════════════════════════════════════════════════════════════════
_TIME = re.compile(r"([01]?\d|2[0-3]):[0-5]\d")


@api("autosync")
def autosync(p):
    s = auto_sync.load_settings()
    rows, ready = [], {}
    for c in s.get("companies", []):
        fy, upto = auto_sync.target_for(c, s)
        stt = auto_sync.last_status(c, fy) if fy else None
        rows.append({"company": c, "fy": fy or "—", "upto": f"{upto:%d-%b-%Y}",
                     "last": stt["when"] if stt else "never",
                     "ok": stt["ok"] if stt else None, "message": stt["message"] if stt else ""})
    for c in list_companies():
        fy, _ = auto_sync.target_for(c, s)
        ready[c] = {"fy": fy, "ok": bool(fy and company_info._load_list(c, fy, "tally_companies.json"))}
    return {"settings": s, "modes": auto_sync.UPTO_MODES, "companies": list_companies(),
            "rows": rows, "ready": ready, "tasks": auto_sync.scheduled_tasks(),
            "log_dir": str(auto_sync.log_dir())}


@api("autosync_save")
def autosync_save(p):
    picked = [c for c in p.get("companies") or [] if c in list_companies()]
    times = [t.strip() for t in p.get("times") or [] if t.strip()]
    bad = [t for t in times if not _TIME.fullmatch(t)]
    if bad or not times:
        raise UserError("Use times like 02:00 or 13:30." + (f" Not valid: {', '.join(bad)}" if bad else ""))
    upto = {}
    for c in picked:
        r = (p.get("upto") or {}).get(c) or {}
        mode = r.get("mode") if r.get("mode") in auto_sync.UPTO_MODES else "today"
        upto[c] = {"mode": mode}
        if mode == "fixed":
            try:
                upto[c]["date"] = date.fromisoformat(r.get("date") or "").isoformat()
            except ValueError:
                raise UserError(f"Enter the fixed date for {c}.")
    auto_sync.save_settings({"companies": picked, "times": times,
                             "rerun_scrutiny": bool(p.get("rerun_scrutiny")), "upto": upto})
    if picked:
        ok, msg = auto_sync.schedule(times)
        if not ok:
            raise UserError(msg)
    else:
        auto_sync.unschedule()
        msg = "No companies chosen: schedule removed."
    return {"message": msg}


@api("autosync_run")
def autosync_run(p):
    if not auto_sync.load_settings().get("companies"):
        raise UserError("Choose companies and save first.")
    auto_sync.run_now_in_background()
    return {"message": "Started. Results appear here and on the Overview in a minute or two."}


@api("autosync_remove")
def autosync_remove(p):
    auto_sync.unschedule()
    return {"message": "Windows schedule removed (settings kept)."}


def _audited_card(c, fy, sig):
    """(module card, results) of the Audited Balance Check; the old screen has no such page."""
    m = {"key": "opening", "label": "Audited Balance Check", "done": None, "when": "", "page": "opening",
         "detail": "Black Horse file not added yet"}
    try:
        res = cached("audited", (c, fy), sig, lambda: audited_opening.overview(c, fy))
    except Exception as e:           # never break the overview
        return {**m, "detail": f"Could not read: {e}"}, []
    if res:
        m.update(done=not any(r["open"] for r in res), when=f"File added {res[0]['added']}",
                 detail=" · ".join(f"{r['kind'].capitalize()}: " + (f"{r['open']} to look at" if r["open"] else "nothing left")
                                   for r in res))
    return m, res


# ══ Overview ═════════════════════════════════════════════════════════════════
@api("overview")
def overview(p):
    from engines.ls_engine import SCRUTINY_REMARKS
    c, fy = ctx(p)
    grp = fs_engine.get_is_group(c)
    sig = dir_sig(paths.extracted_dir(c, fy), paths.consolidated_dir(c, fy),
                  paths.analysis_dir(c, fy), paths.config_dir(c, fy), paths.msme_dir(c, fy))
    ov = cached("overview", (c, fy, grp), sig, lambda: overview_engine.status(c, fy, grp))
    sc = next((s for s in ov["steps"] if s["key"] == "scrutiny"), None) or {}
    flagged = sorted([x for x in sc.get("counts") or [] if x[1] > 0], key=lambda x: -x[1])
    card, audited = _audited_card(c, fy, (sig, dir_sig(paths.year_dir(c, fy) / "audited"), date.today().isoformat()))
    msme = next((m for m in ov["modules"] if m["key"] == "msme"), None) or {}
    keep = ("key", "label", "done", "when", "detail", "page")
    sync = None
    try:
        if c in auto_sync.load_settings().get("companies", []):
            sync = auto_sync.last_status(c, fy) or {"when": None}
    except Exception:
        pass
    return {"steps": [{k: s.get(k) for k in keep} for s in ov["steps"]],
            "modules": [{k: m.get(k) for k in keep} for m in [card, *ov["modules"]]],
            "next": {k: ov["next"].get(k) for k in keep} if ov["next"] else None,
            "scrutiny_run": bool(sc.get("counts")),
            "findings": [{"title": SCRUTINY_REMARKS.get(n, {}).get("title", n.replace("_", " ")),
                          "rows": k} for n, k in flagged],
            "msme_amount": num(msme.get("amount")), "audited": audited, "sync": sync}


# ══ Dashboards ═══════════════════════════════════════════════════════════════
PERIODS = ["Full year", "Q1", "Q2", "Q3", "Q4", "YTD"]


def _dash_sig(c, fy):
    return dir_sig(paths.extracted_dir(c, fy), paths.consolidated_dir(c, fy))


def _dash_year(c, fy):
    return cached("dash", (c, fy), _dash_sig(c, fy),
                  lambda: (de.load_lines(c, fy), de.load_master(c, fy)))


def _opening_stock(master):
    if master is None or master.empty:
        return 0.0
    return float(-master[master["$_PrimaryGroup"] == "Stock-in-Hand"]["$OpeningBalance"].sum())


class _Dash:
    """The data one dashboard view works on: period, branch, this year, last year."""

    def __init__(self, p):
        self.c, self.fy = c, fy = ctx(p)
        self.py, self.py2 = de.prev_fy(fy), de.prev_fy(de.prev_fy(fy))
        self.L0, self.M0 = _dash_year(c, fy)
        self.empty = self.L0.empty
        if self.empty:
            return
        # Only the months that were extracted (part-year internal audits).
        dm = company_info.data_months(c, fy)
        self.ms = [m for m in de.fy_months(fy) if m in dm]
        self.labels = {m: de.month_label(m) for m in self.ms}
        back = {v: k for k, v in self.labels.items()}
        kind = p.get("period") or "Full year"
        upto = back.get(p.get("upto"), self.ms[-1]) if kind == "YTD" else None
        self.months = [m for m in de.period_months(fy, back.get(kind, kind), upto)
                       if m in self.ms] or self.ms
        self.branch = br = p.get("branch") or "All branches"
        self.L, self.M = de.filter_branch(self.L0, br), de.filter_branch(self.M0, br)
        # Branch names carry the year, so other years match by name without it.
        pl, pm = _dash_year(c, self.py)
        self.PL, self.PM = de.filter_branch_like(pl, br), de.filter_branch_like(pm, br)
        self.has_py = self.PL is not None and not self.PL.empty
        self.stock = de.load_stock(c, fy, br)
        self.op_stock = _opening_stock(self.M)

    def pl(self):
        return de.pl_monthly(self.L, self.fy, self.stock, self.op_stock, de.custom_groups(self.M0))

    def year_data(self, lines, master, year):
        if lines is None or lines.empty:
            return None
        br = None if self.branch == "All branches" else lines["Branch"].iloc[0]
        return de.year_data(lines, master, year, de.load_stock(self.c, year, br),
                            _opening_stock(master), company_info.data_months(self.c, year))


def _dash(p):
    d = _Dash(p)
    if d.empty:
        raise UserError("No consolidated data for this year yet. Extract from Tally first.")
    return d


@api("dash_base")
def dash_base(p):
    d = _Dash(p)
    if d.empty:
        return {"empty": True}
    return {"empty": False, "periods": PERIODS + list(d.labels.values()),
            "months": list(d.labels.values()), "branches": de.branches(d.L0),
            "py": d.py, "py2": d.py2, "has_py": d.has_py, "stock": bool(d.stock)}


def _span(months):
    if not months:
        return ""
    a, b = de.month_label(months[0]), de.month_label(months[-1])
    return a if a == b else f"{a} – {b}"


def _summary(p):
    d = _dash(p)
    want2, by = bool(p.get("cmp2")), "Group" if p.get("by") == "Group" else "Ledger"
    mapping = de.load_map(d.c, d.fy)
    cur = de.year_data(d.L, d.M, d.fy, d.stock, d.op_stock, d.months)
    prev = d.year_data(d.PL, d.PM, d.py) if d.has_py else None
    prev2 = None
    if want2:
        l2, m2 = _dash_year(d.c, d.py2)
        prev2 = d.year_data(de.filter_branch_like(l2, d.branch),
                            de.filter_branch_like(m2, d.branch), d.py2)
    rows, meta = de.summary(cur, d.months, mapping, prev, prev2)
    ex, sales = de.expense_comparison(cur, d.months, prev, prev2, by)
    ly = de.same_months_last_year(d.months)
    spans = (_span(d.months), _span(ly), _span(de.same_months_last_year(ly)))
    return d, mapping, prev, prev2, rows, meta, ex, sales, spans, by


@api("dash_summary")
def dash_summary(p):
    d, mapping, prev, prev2, rows, meta, ex, sales, (span, ly_span, l2_span), by = _summary(p)
    notes = []
    if not meta["mapped"]:
        notes.append("EBITDA equals net profit until interest / depreciation ledgers are mapped.")
    if prev and 0 < meta["ly_full_months"] < 12:
        notes.append(f"{d.py} data covers {meta['ly_full_months']} months only, so its "
                     "'full year' is part-year.")
    if not d.stock:
        notes.append("Profits are before stock adjustment (no month-wise closing stock).")
    if p.get("cmp2") and not prev2:
        notes.append(f"No data for {d.py2} in Audit Lite. Extract that year to compare.")
    pl = d.pl()
    cb = de.month_end_balances(d.L, d.M, d.fy, (de.CASH,) + de.BANKS)
    dr = de.month_end_balances(d.L, d.M, d.fy, (de.DEBTORS,))
    cr = de.month_end_balances(d.L, d.M, d.fy, (de.CREDITORS,))
    keys = ("Sales", "Gross profit", "Net profit")
    trend = [{"month": d.labels[m], **{k: num(pl.loc[k, m]) for k in keys}} for m in d.ms]
    ptrend = []
    if prev:
        ppl = prev["pl"]
        ptrend = [{k: num(ppl.loc[k, m]) if m in ppl.columns else None for k in keys}
                  for m in de.same_months_last_year(d.ms)]
    return {
        "py": d.py, "py2": d.py2, "span": span, "ly_span": ly_span, "l2_span": l2_span,
        "last": de.month_label(meta["last"]) if meta["last"] else "",
        "has_py": bool(prev), "has_py2": bool(prev2), "notes": notes,
        "mapping": {**{k: len(mapping[k]) for k in ("interest", "depreciation", "tax")},
                    "from": mapping["_from"]},
        "tiles": [{k: (v if k in ("name", "kind", "rag") else num(v)) for k, v in r.items()}
                  for r in rows],
        "trend": trend, "ptrend": ptrend,
        "balances": [{"month": d.labels[m], "Cash & bank": -cb[m], "Debtors": -dr[m],
                      "Creditors": cr[m]} for m in d.ms],
        "expenses": [{k: (v if isinstance(v, str) else num(v)) for k, v in r.items()}
                     for r in ex.to_dict("records")] if not ex.empty else [],
        "sales": {k: num(v) for k, v in sales.items()}}


@api("dash_expense_xlsx")
def dash_expense_xlsx(p):
    d, _m, _p, _p2, _r, _meta, ex, sales, (span, ly_span, l2_span), _by = _summary(p)
    if ex.empty:
        raise UserError("No expense entries in this period.")
    names = {"This period": span, "Same months last year": ly_span,
             "Last year (full)": f"{d.py} full year", "Same months 2 years back": l2_span,
             "2 years back (full)": f"{d.py2} full year"}
    tot = {"Group": "", "Expense": "Total expenses"}
    for c in [c for c in names if c in ex.columns]:
        tot[c] = ex[c].sum()
    if "Change" in ex.columns:
        tot["Change"] = tot["This period"] - tot["Same months last year"]
        tot["Change %"] = (tot["Change"] / tot["Same months last year"] * 100
                           if tot["Same months last year"] else float("nan"))
    for k, sv in sales.items():
        tot[f"% of sales: {k}"] = tot[k] / sv * 100 if sv else float("nan")
    full = pd.concat([pd.DataFrame([tot]), ex], ignore_index=True) \
        .drop(columns=["rag"], errors="ignore").rename(columns=names)
    return Download(xl_bytes(full, "Expenses"), f"Expense_comparison_{d.c}_{d.fy}.xlsx")


@api("dash_sales")
def dash_sales(p):
    d = _dash(p)
    s_cy = de.sales_by_month(d.L, d.fy)
    s_py = de.sales_by_month(d.PL, d.py) if d.has_py else None
    chart = [{"month": d.labels[m], "This year": num(s_cy[m]),
              **({"Last year": num(s_py.get(f"{int(m[:4]) - 1}{m[4:]}", 0.0))} if d.has_py else {})}
             for m in d.ms]
    pans = de.pan_map(d.M0, d.PM)
    cust = de.customer_sales(d.L, d.months, pans)
    tc = de.top_customers(cust, 10)
    out = {"chart": chart, "has_py": d.has_py, "top": tbl(tc, kinds={"Share %": "pct"}),
           "top5": num(tc["Share %"].head(5).sum())}
    if d.has_py:
        new, lost = de.new_and_lost_customers(
            cust, de.customer_sales(d.PL, de.same_months_last_year(d.months), pans))
        out["new"], out["lost"] = tbl(new), tbl(lost)
    return out


@api("dash_expenses")
def dash_expenses(p):
    d = _dash(p)
    em = de.expense_matrix(d.L, d.fy)
    ct = de.cash_trend(d.L, d.fy)
    ct = ct[ct["Month"].isin(d.ms)]
    out = {"empty": em.empty, "suppliers": tbl(de.top_suppliers(d.L, d.months, 10)),
           "cash": [{"month": d.labels[r["Month"]], "Receipts": num(r["Receipts"]),
                     "Payments": num(r["Payments"])} for r in ct.to_dict("records")]}
    if not em.empty:
        out["matrix"] = tbl(em[["Group", "Expense ledger"] + d.ms + ["Year", "% of sales"]]
                            .rename(columns=d.labels), kinds={"% of sales": "pct"})
        out["spikes"] = tbl(de.expense_spikes(em, d.fy))
        out["ledgers"] = list(em["Expense ledger"])
    return out


@api("dash_expenses_xlsx")
def dash_expenses_xlsx(p):
    d = _dash(p)
    em = de.expense_matrix(d.L, d.fy)
    return Download(xl_bytes(em.rename(columns=d.labels), "Expenses"), f"Expenses_{d.c}_{d.fy}.xlsx")


@api("dash_vouchers")
def dash_vouchers(p):
    d = _dash(p)
    return tbl(de.vouchers(d.L, d.months, ledger=p.get("ledger")))


@api("dash_pl")
def dash_pl(p):
    d = _dash(p)
    pl = d.pl()
    cols = d.ms + ["Q1", "Q2", "Q3", "Q4", "Year"]
    return {"columns": [d.labels.get(c, c) for c in cols],
            "rows": [{"line": r, "values": [num(x) for x in pl.loc[r, cols]]} for r in pl.index],
            "stock": bool(d.stock),
            "margins": [{"month": d.labels[m], "GP %": num(pl.loc["GP %", m]),
                         "NP %": num(pl.loc["NP %", m])} for m in d.ms]}


@api("dash_pl_xlsx")
def dash_pl_xlsx(p):
    d = _dash(p)
    pl = d.pl()[d.ms + ["Q1", "Q2", "Q3", "Q4", "Year"]]
    return Download(xl_bytes(pl.rename(columns=d.labels).reset_index()
                             .rename(columns={"index": "Line"}), "Monthly P&L"),
                    f"Monthly_PL_{d.c}_{d.fy}.xlsx")


@api("dash_map")
def dash_map(p):
    """The mapping pop-up: whole company, all branches."""
    c, fy = ctx(p)
    lines, master = _dash_year(c, fy)
    mp = de.load_map(c, fy)
    led = de.mapping_ledgers(lines, master)
    have = set(led["Ledger"])
    gone = [n for k in ("interest", "depreciation", "tax") for n in mp[k] if n not in have]
    g = de.mapping_groups(master)
    return {"mapping": {k: mp[k] for k in de.MAP_KEYS}, "from": mp["_from"],
            "ledgers": [[a, b, num(x)] for a, b, x in
                        zip(led["Ledger"], led["Tally group"], led["Amount"])]
            + [[n, "(not in this year)", 0.0] for n in gone],
            "groups": [[a, int(n), num(x)] for a, n, x in zip(g["Group"], g["Ledgers"], g["Closing"])],
            "balances": [[a, b, num(x)] for a, b, x in
                         de.balance_ledgers(master)[["Ledger", "Group", "Closing"]].values.tolist()]}


@api("dash_map_save")
def dash_map_save(p):
    c, fy = ctx(p)
    m = p.get("mapping") or {}
    if any(not isinstance(m.get(k), list) for k in de.MAP_KEYS):
        raise UserError("The mapping is incomplete. Open the pop-up again.")
    de.save_map(c, fy, {k: [str(x) for x in m[k]] for k in de.MAP_KEYS})
    return {"message": "Mapping saved."}


# ══ Extract & consolidate ════════════════════════════════════════════════════
@api("extract_page")
def extract_page(p):
    from engines import extract_engine
    c, fy = ctx(p)
    y = int(fy[:4])
    end = date(y + 1, 3, 31)
    return {"info": company_info.get_company_info(c, fy),
            "min": f"{y}-04-01", "max": end.isoformat(),
            "upto": max(min(date.today(), end), date(y, 4, 1)).isoformat(),
            "existing": extract_engine.list_existing_branches(c, fy),
            "join": fs_engine.get_is_group(c) and not overview_engine.branches_joined(c, fy)}


def open_companies():
    from engines import tally_xml
    try:
        return tally_xml.list_companies()
    except Exception as e:
        raise UserError("Tally is not answering on port 9400. Open Tally and check F1 > Settings > "
                        f"Connectivity (Client/Server: Both). ({e})")


@api("tally_companies")
def tally_companies(p):
    """Companies open in Tally now, with the pre-ticked ones. p.year: "prev" / "next"
    when they are wanted for last / next year's data (opening balances, 43B(h))."""
    c, fy = ctx(p)
    cos = open_companies()
    step = {"prev": -1, "next": 1}.get(p.get("year"))
    if step:
        y = int(fy[:4]) + step
        pick = company_info.default_companies_other_year(c, fy, cos, f"{y}-{(y + 1) % 100:02d}")
    else:
        pick = company_info.default_company_selection(c, fy, cos) if cos else []
    return {"companies": cos, "default": pick}


def _extract_result(r, noun):
    n = len(r["branches"])
    return {"ok": bool(n), "seconds": r["seconds"],
            "message": f"Extracted {n} {noun[0] if n == 1 else noun[1]} in {r['seconds']} seconds",
            "lines": [f"{co}: {t:,} lines, {led:,} ledgers" for co, _s, t, led in r["branches"]],
            "warnings": list(r["warnings"])}


@job("extract_xml")
def extract_xml(p, progress):
    from engines import extract_engine
    c, fy = ctx(p)
    pick = p.get("pick") or []
    if not pick:
        raise UserError("Choose at least one company.")
    grp = fs_engine.get_is_group(c)
    r = extract_engine.main_xml(c, fy, pick, concern_type="Group Concern" if grp else "Single Company",
                                replace_existing=bool(p.get("replace")) and grp,
                                upto=date.fromisoformat(p["upto"]), progress=progress)
    if r["branches"]:            # remembered for the next run and auto-sync
        company_info.save_company_selection(c, fy, pick)
    out = _extract_result(r, ("company", "companies"))
    if grp and r["branches"]:    # joined at once; if that fails, the page offers it again
        progress("Joining the branches", 1.0)
        try:
            br = _join_branches(c, fy)
            out["next"] = f"Joined {len(br)} branch{'' if len(br) == 1 else 'es'}: " + "; ".join(b.replace("_", " ") for b in br)
        except Exception as e:
            traceback.print_exc()
            out["ok"] = False
            out["warnings"].append(f"The branches were extracted but could not be joined: {e}")
    return out


def _join_branches(c, fy):
    """Consolidate every extracted branch of a group. Returns the branch names."""
    from engines import consolidate_engine
    consolidate_engine.main(c, fy)
    return sorted(f.name[:-len("_Transactions.csv")] for f in paths.extracted_dir(c, fy).glob("*_Transactions.csv"))


@job("consolidate")
def consolidate(p, progress):
    return {"ok": True, "message": f"Branches joined: {len(_join_branches(*ctx(p)))}"}


# ══ Analysis ═════════════════════════════════════════════════════════════════
REPORT_GROUPS = {"tds": ["Final_Merged_Report", "Purchase_Analysis", "Sales_Analysis"],
                 "gst": ["GST_Analysis"]}


def _csvs(c, fy):
    d = paths.consolidated_dir(c, fy)
    return sorted(str(f) for f in d.glob("Transactions_*.csv")) if d.exists() else []


def filter_options(c, fy):
    f = paths.consolidated_dir(c, fy) / "Filter_Options.json"
    if not f.exists():
        return {}
    with open(f) as fh:
        return json.load(fh)


@api("analysis_page")
def analysis_page(p):
    c, fy = ctx(p)
    opts, csvs = filter_options(c, fy), _csvs(c, fy)
    out = {"files": len(csvs), "last": company_info.get_analysis_info(c, fy) or None, "ready": bool(opts)}
    if opts:
        tds, gst, exc, new = company_info.effective_tax_selection(c, fy, opts)
        names = sorted(set(new["tds"]) | set(new["gst"]))
        out.update(tds=[len(tds), len(opts.get("tds_ledgers", []))],
                   gst=[len(gst), len(set(opts.get("gst_ledgers", [])) - set(tds))], excluded=len(exc),
                   new=[{"name": n, "left_out": n not in tds and n not in gst} for n in names])
    return out


@api("analysis_choose")
def analysis_choose(p):
    c, fy = ctx(p)
    opts, csvs = filter_options(c, fy), _csvs(c, fy)
    if not opts or not csvs:
        raise UserError("No joined data yet. Open Extract from Tally.")
    led, pt, par = cached("selection", (c, fy), tuple(os.path.getmtime(f) for f in csvs),
                          lambda: tds_engine.selection_data(csvs), keep=4)
    tds, gst, exc, new = company_info.effective_tax_selection(c, fy, opts)
    pt = pt.groupby(["Party", "Ledger"], as_index=False)["Amount"].sum()
    return {"options": {"tds": opts.get("tds_ledgers", []), "gst": opts.get("gst_ledgers", [])},
            "selected": {"tds": tds, "gst": gst}, "excluded": exc, "new": new,
            "ledgers": [[r["Ledger"], r["Tally group"], num(r["Debits"]), num(r["Credits"]),
                         int(r["Entries"])] for r in led.to_dict("records")],
            "party_tax": [[r["Party"], r["Ledger"], num(r["Amount"])] for r in pt.to_dict("records")],
            "parties": [[r["Party"], str(r["PAN"] or ""), str(r["Tally group"] or ""), int(r["Entries"])]
                        for r in par.to_dict("records")]}


@api("analysis_choose_save")
def analysis_choose_save(p):
    c, fy = ctx(p)
    opts = filter_options(c, fy)
    o = {"tds": opts.get("tds_ledgers", []), "gst": opts.get("gst_ledgers", [])}
    sel = {k: set(p.get(k) or []) for k in o}
    sel["gst"] -= sel["tds"]                              # one ledger, one report
    company_info.save_tds_selection(c, fy, sorted(sel["tds"]))
    company_info.save_gst_selection(c, fy, sorted(sel["gst"]))
    company_info.save_excluded_parties(c, fy, sorted(set(p.get("excluded") or [])))
    company_info.save_selection_seen(c, fy, o)
    return {"message": "Ledger selection saved."}


@api("winman_template")
def winman_template(p):
    return Download(tds_engine.create_winman_template(), "Winman_Manual_Template.xlsx")


@job("analysis")
def run_analysis(p, progress):
    c, fy = ctx(p)
    reports = [r for g in ("tds", "gst") if g in (p.get("reports") or []) for r in REPORT_GROUPS[g]]
    if not reports:
        raise UserError("Select at least one report.")
    csvs, opts = _csvs(c, fy), filter_options(c, fy)
    if not csvs:
        raise UserError("No data for this year yet. Extract from Tally first.")
    is_tds = "Final_Merged_Report" in reports
    needs_winman = is_tds and not p.get("no_winman")
    tds = gst = exc = None
    if opts:
        tds, gst, exc, _new = company_info.effective_tax_selection(c, fy, opts)
        for grp, used, lbl in (("tds", tds, "TDS"), ("gst", gst, "GST")):
            if grp in p["reports"] and not used:
                raise UserError(f"No {lbl} ledger is included. Open Choose ledgers and include at least one.")
    expenses = opts.get("expenses", []) if is_tds and opts else None
    if needs_winman and not p.get("winman"):
        raise UserError("Choose the Winman file, or tick Run without Winman.")
    if is_tds and not expenses:
        raise UserError("No expense ledgers found. Extract from Tally first.")
    tmp = None
    if needs_winman:
        name, data = upload_bytes(p["winman"])
        d = Path.home() / "Documents" / "LSTool" / "temp_analysis"
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / name
        tmp.write_bytes(data)
    try:
        tds_engine.main(selected_reports=reports, input_files=csvs,
                        winman_file=str(tmp) if tmp else None, company_name=c, fy=fy,
                        selected_expenses=expenses, selected_tds_ledgers=tds,
                        excluded_parties=exc, selected_gst_ledgers=gst,
                        without_winman=is_tds and not needs_winman)
    except ValueError as e:
        if "Worksheet named 'Deduction'" in str(e):
            raise UserError("The Winman file has no sheet named 'Deduction'. Use the Winman export or the template.")
        raise
    finally:
        if tmp and tmp.exists():
            tmp.unlink()
    return {"ok": True, "message": "Analysis completed successfully.",
            "pan_missing": (paths.analysis_dir(c, fy) / "PAN_Override.xlsx").exists()}
