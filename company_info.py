import os
import json
import re
from datetime import datetime
from pathlib import Path

import paths


def get_company_info(company_name: str, fy: str) -> dict:
    """
    Reads the file system to get last extract and consolidate info for a year.
    Returns dict with branch wise extract dates and last consolidate date.
    """
    info = {
        "branches"         : [],
        "last_consolidate" : None,
        "has_data"         : False
    }

    if not company_name or not fy:
        return info

    base_dir = paths.year_dir(company_name, fy)
    if not base_dir.exists():
        return info

    # ── Branch wise extract dates (Group Concern) ─────────────────────────────
    extracted_dir    = paths.extracted_dir(company_name, fy)
    consolidated_dir = paths.consolidated_dir(company_name, fy)
    if extracted_dir.exists():
        txn_files = sorted(
            extracted_dir.glob("*_Transactions.csv"),
            key=lambda f: f.stat().st_mtime,
            reverse=True
        )
        for f in txn_files:
            branch = f.name.replace("_Transactions.csv", "").replace("_", " ")
            modified = datetime.fromtimestamp(f.stat().st_mtime)
            info["branches"].append({
                "branch": branch,
                "date"  : modified.strftime("%d-%b-%Y %I:%M %p")
            })

    # ── Single Company: show last extracted date ──────────────────────────────
    single_txn = consolidated_dir / "Transactions_1.csv"
    if not info["branches"] and single_txn.exists():
        modified = datetime.fromtimestamp(single_txn.stat().st_mtime)
        info["branches"].append({
            "branch": "Single Company",
            "date"  : modified.strftime("%d-%b-%Y %I:%M %p")
        })

    # ── Last consolidate date ─────────────────────────────────────────────────
    log_file = consolidated_dir / "Export_Log.txt"
    conso_master = consolidated_dir / "Conso_MasterData.csv"

    if log_file.exists():
        try:
            with open(log_file, 'r') as f:
                first_line = f.readline().strip()
                # Format: "Export Date: 2026-05-02 10:35:00"
                date_str = first_line.replace("Export Date: ", "").strip()
                conso_dt = datetime.strptime(date_str, "%Y-%m-%d %H:%M:%S.%f")
                info["last_consolidate"] = conso_dt.strftime("%d-%b-%Y %I:%M %p")
        except Exception:
            # Fallback to file modified date
            if conso_master.exists():
                modified = datetime.fromtimestamp(conso_master.stat().st_mtime)
                info["last_consolidate"] = modified.strftime("%d-%b-%Y %I:%M %p")
    elif conso_master.exists():
        modified = datetime.fromtimestamp(conso_master.stat().st_mtime)
        info["last_consolidate"] = modified.strftime("%d-%b-%Y %I:%M %p")

    info["has_data"] = bool(info["branches"]) or bool(info["last_consolidate"])
    return info


# ── Per-year config JSONs (saved under years/<fy>/config/) ────────────────────
def _cfg(company_name: str, fy: str, name: str) -> Path:
    p = paths.config_path(company_name, fy, name)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _save_list(company_name, fy, name, value):
    paths.atomic_write_json(_cfg(company_name, fy, name), value)


def _load_list(company_name, fy, name):
    p = paths.config_path(company_name, fy, name)
    if p.exists():
        try:
            content = p.read_text().strip()
            return json.loads(content) if content else []
        except Exception:
            return []
    return []


def save_gst_selection(company_name, fy, selected_ledgers):
    _save_list(company_name, fy, "gst_selection.json", selected_ledgers)

def get_gst_selection(company_name, fy):
    return _load_list(company_name, fy, "gst_selection.json")

def save_tds_selection(company_name, fy, selected_ledgers):
    _save_list(company_name, fy, "tds_selection.json", selected_ledgers)

def get_tds_selection(company_name, fy):
    return _load_list(company_name, fy, "tds_selection.json")

def save_excluded_parties(company_name, fy, excluded):
    _save_list(company_name, fy, "excluded_parties.json", excluded)

def get_excluded_parties(company_name, fy):
    return _load_list(company_name, fy, "excluded_parties.json")

def save_related_parties(company_name, fy, selected_ledgers):
    _save_list(company_name, fy, "related_parties.json", selected_ledgers)

def get_related_parties(company_name, fy):
    return _load_list(company_name, fy, "related_parties.json")


def save_analysis_info(company_name, fy, reports):
    paths.atomic_write_json(_cfg(company_name, fy, "analysis_info.json"), {
        "last_run": datetime.now().strftime("%d-%b-%Y %I:%M %p"),
        "reports" : reports,
    })

def get_analysis_info(company_name, fy):
    p = paths.config_path(company_name, fy, "analysis_info.json")
    if p.exists():
        try:
            return json.loads(p.read_text())
        except Exception:
            return {}
    return {}


# ── Data period (what was extracted) and report period (what reports cover) ──
# Internal audits extract 1-Apr .. the audit date and report on chosen months.
def _fy_bounds(fy):
    from datetime import date
    y = int(str(fy)[:4])
    return date(y, 4, 1), date(y + 1, 3, 31)


def save_data_period(company_name, fy, d_from, d_to):
    """Written by the extraction: the dates the extracted data covers."""
    paths.atomic_write_json(_cfg(company_name, fy, "data_period.json"),
                            {"from": d_from.isoformat(), "to": d_to.isoformat()})


def get_data_period(company_name, fy):
    """(from, to) dates of the extracted data; the full tax year when unknown
    (older extractions)."""
    from datetime import date
    fy_from, fy_to = _fy_bounds(fy)
    p = paths.config_path(company_name, fy, "data_period.json")
    if p.exists():
        try:
            d = json.loads(p.read_text())
            return date.fromisoformat(d["from"]), date.fromisoformat(d["to"])
        except Exception:
            pass
    return fy_from, fy_to


def is_full_year(company_name, fy):
    """True when the extracted data runs to 31-Mar (MSME / Clause 44 need it)."""
    return get_data_period(company_name, fy)[1] >= _fy_bounds(fy)[1]


def data_months(company_name, fy):
    """['2025-04', ...] months covered by the extracted data."""
    d_from, d_to = get_data_period(company_name, fy)
    out, y, m = [], d_from.year, d_from.month
    while (y, m) <= (d_to.year, d_to.month):
        out.append(f"{y}-{m:02d}")
        y, m = (y + (m == 12), m % 12 + 1)
    return out


def save_report_period(company_name, fy, from_month, to_month):
    paths.atomic_write_json(_cfg(company_name, fy, "report_period.json"),
                            {"from": from_month, "to": to_month})


def get_report_period(company_name, fy):
    """(start, end) dates reports cover. Default (option A): all extracted months.
    A saved choice is kept but clipped to the data period."""
    import calendar
    from datetime import date
    d_from, d_to = get_data_period(company_name, fy)
    months = data_months(company_name, fy)
    fm, tm = months[0], months[-1]
    p = paths.config_path(company_name, fy, "report_period.json")
    if p.exists():
        try:
            d = json.loads(p.read_text())
            if d.get("from") in months:
                fm = d["from"]
            if d.get("to") in months and d["to"] >= fm:
                tm = d["to"]
        except Exception:
            pass
    y1, m1 = int(fm[:4]), int(fm[5:])
    y2, m2 = int(tm[:4]), int(tm[5:])
    start = max(date(y1, m1, 1), d_from)
    end = min(date(y2, m2, calendar.monthrange(y2, m2)[1]), d_to)
    return start, end


def period_label(d_from, d_to):
    return f"{d_from:%d-%b-%y} to {d_to:%d-%b-%y}"


# ── Which Tally companies to tick by default (group concerns) ────────────────
def save_company_selection(company_name, fy, names):
    """Remember the Tally companies ticked for the last extraction."""
    _save_list(company_name, fy, "tally_companies.json", list(names))


def default_company_selection(company_name, fy, available):
    """Pre-ticked companies: the last extraction's choice when it still matches
    what is open in Tally; otherwise every company except those whose name has
    the word "group" (Tally exposes no safe group-company flag, and a group
    company only repeats its members' vouchers). Never empty."""
    import re
    available = list(available)
    saved = [n for n in _load_list(company_name, fy, "tally_companies.json") if n in available]
    if saved:
        return saved
    pick = [n for n in available if not re.search(r"\bgroup\b", n, re.IGNORECASE)]
    return pick or available


def default_companies_other_year(company_name, fy, available, target_fy):
    """Pre-ticked companies for last / next year (target_fy): the open ones that are
    the same companies as this year's extraction, ignoring a year tag like (2025-26)
    in the name; when both years' companies are open, the one tagged target_fy.
    Nothing is ticked when none matches, so the user chooses."""
    from engines.extract_engine import _branch_key
    want = {_branch_key(n) for n in _load_list(company_name, fy, "tally_companies.json")}
    pick = [n for n in available if _branch_key(n) in want]
    tagged = {_branch_key(n) for n in pick if target_fy in n}
    return [n for n in pick if target_fy in n or _branch_key(n) not in tagged]


# Ledger lists seen when the Analysis "Choose ledgers" pop-up was last saved, so
# ledgers added in Tally afterwards can be flagged as new.
def get_selection_seen(company_name, fy):
    v = _load_list(company_name, fy, "ledger_selection_seen.json")
    return v if isinstance(v, dict) else {}


def save_selection_seen(company_name, fy, seen):
    _save_list(company_name, fy, "ledger_selection_seen.json", seen)


# ── Analysis page: which tax ledgers feed the TDS and the GST reports ─────────
_TDS_WORD = re.compile(r"(?<![a-z])(?:tds|tcs)", re.IGNORECASE)


def default_tax_ledgers(names):
    """Starting choice for a company with no saved selection (maintainer's rule,
    2026-12-22): a ledger whose name has GST (also inside CGST / SGST / IGST) goes to
    GST, even when it also says TDS / TCS (tax deducted under GST); else one with the
    word TDS / TCS goes to TDS; every other ledger is left out for the user to check."""
    gst = [n for n in names if "gst" in str(n).lower()]
    done = set(gst)
    return [n for n in names if n not in done and _TDS_WORD.search(str(n))], gst


def effective_tax_selection(company_name, fy, opts):
    """(tds, gst, excluded parties, new ledgers) the Analysis page works with.
    A ledger included for TDS is never in GST. An empty list means none included."""
    tds_o, gst_o = opts.get("tds_ledgers", []), opts.get("gst_ledgers", [])
    seen = get_selection_seen(company_name, fy)
    saved_t = set(get_tds_selection(company_name, fy)) & set(tds_o)
    saved_g = set(get_gst_selection(company_name, fy)) & set(gst_o)
    # Older versions stored "every ledger" by themselves; that was never a choice.
    if not seen and saved_t == set(tds_o):
        saved_t = set()
    if not seen and saved_g == set(gst_o):
        saved_g = set()
    tds = ([n for n in tds_o if n in saved_t] if saved_t or "tds" in seen
           else default_tax_ledgers(tds_o)[0])
    gst = ([n for n in gst_o if n in saved_g] if saved_g or "gst" in seen
           else default_tax_ledgers(gst_o)[1])
    in_tds = set(tds)
    gst = [n for n in gst if n not in in_tds]
    out = set(get_excluded_parties(company_name, fy))
    new = {k: ([n for n in o if n not in set(seen[k])] if k in seen else [])
           for k, o in (("tds", tds_o), ("gst", gst_o))}
    return tds, gst, [n for n in opts.get("party_names", []) if n in out], new
