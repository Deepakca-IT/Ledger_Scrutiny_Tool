"""Company overview: where a client's year stands, read from the saved files.

No Tally, no UI. Each step reports done / when / a short detail and the page that
does it; the first step not done is the "next step". Figures shown are the same
ones the module pages compute (nothing new is decided here).
"""
from datetime import datetime

import paths
import company_info


def _when(p):
    """'01-Dec-2026 10:10 AM' from a file's modified time, or ''."""
    try:
        return datetime.fromtimestamp(p.stat().st_mtime).strftime("%d-%b-%Y %I:%M %p")
    except OSError:
        return ""


def _mtime(p):
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def scrutiny_counts(company, fy):
    """[(sheet, rows)] from the latest Ledger_Scrutiny_Report*.xlsx, report order.
    Uses openpyxl read-only row counts (fast); row 1 is the title/home row and
    row 2 the header, as in viewer_engine.load_scrutiny_report."""
    d = paths.analysis_dir(company, fy)
    files = sorted(d.glob("Ledger_Scrutiny_Report*.xlsx"), reverse=True) if d.exists() else []
    if not files:
        return []
    try:
        from openpyxl import load_workbook
        wb = load_workbook(files[0], read_only=True)
        out = []
        for ws in wb.worksheets:
            if ws.title == "Index":
                continue
            n = 0
            for i, row in enumerate(ws.iter_rows(min_row=3, values_only=True)):
                if any(v not in (None, "") for v in row):
                    n += 1
            out.append((ws.title, n))
        wb.close()
        return out
    except Exception:
        return []


def branches_joined(company, fy):
    """Group concern: is the joined data newer than every extracted branch?
    True also when nothing is extracted yet."""
    xd = paths.extracted_dir(company, fy)
    last = max((_mtime(f) for f in xd.glob("*_Transactions.csv")), default=0.0) if xd.exists() else 0.0
    cm = paths.consolidated_dir(company, fy) / "Conso_MasterData.csv"
    return not last or (cm.exists() and _mtime(cm) >= last)


def status(company, fy, is_group=False):
    """{'steps': [...], 'modules': [...], 'next': step|None}.
    step/module = {'key','label','done','when','detail','page'}."""
    steps, modules = [], []
    if not company or not fy:
        return {"steps": steps, "modules": modules, "next": None}

    xd, cd, ad = (paths.extracted_dir(company, fy), paths.consolidated_dir(company, fy),
                  paths.analysis_dir(company, fy))

    # 1. Extract
    info = company_info.get_company_info(company, fy)
    if is_group:
        txn = [f for f in xd.glob("*_Transactions.csv")] if xd.exists() else []
        steps.append({"key": "extract", "label": "Extract from Tally", "done": bool(txn),
                      "when": max((_when(f) for f in txn), default="") if txn else "",
                      "detail": (f"{len(txn)} branch(es)" if txn else "Not extracted yet"),
                      "page": "extract"})
        cm = cd / "Conso_MasterData.csv"
        fresh = cm.exists() and branches_joined(company, fy)
        steps.append({"key": "consolidate", "label": "Join branches",
                      "done": bool(fresh), "when": _when(cm) if cm.exists() else "",
                      "detail": ("Up to date" if fresh else
                                 "A branch was extracted later: join the branches again"
                                 if cm.exists() else "Not joined yet"),
                      "page": "extract"})
    else:
        t1 = cd / "Transactions_1.csv"
        steps.append({"key": "extract", "label": "Extract from Tally", "done": t1.exists(),
                      "when": _when(t1) if t1.exists() else "",
                      "detail": "Extracted" if t1.exists() else "Not extracted yet",
                      "page": "extract"})

    # 2. Analysis (TDS & expense)
    ai = company_info.get_analysis_info(company, fy) or {}
    steps.append({"key": "analysis", "label": "TDS & expense analysis",
                  "done": bool(ai.get("last_run")), "when": ai.get("last_run", ""),
                  "detail": (f"{len(ai.get('reports', []))} report(s)"
                             if ai.get("last_run") else "Not run yet"),
                  "page": "analysis"})

    # 3. TDS rules
    try:
        import tds_rules_engine
        has_rules = tds_rules_engine.rules_exist(company, fy)
    except Exception:
        has_rules = False
    steps.append({"key": "tdsrules", "label": "TDS section rules", "done": bool(has_rules),
                  "when": "", "detail": "Saved" if has_rules else "Not saved yet",
                  "page": "tdsrules"})

    # 4. Ledger scrutiny
    sc = sorted(ad.glob("Ledger_Scrutiny_Report*.xlsx"), reverse=True) if ad.exists() else []
    counts = scrutiny_counts(company, fy) if sc else []
    flagged = [c for c in counts if c[1] > 0]
    steps.append({"key": "scrutiny", "label": "Ledger scrutiny", "done": bool(sc),
                  "when": _when(sc[0]) if sc else "",
                  "detail": (f"{len(flagged)} of {len(counts)} checks have exceptions"
                             if sc else "Not run yet"),
                  "page": "scrutiny", "counts": counts})

    # Audit modules (optional; shown, never "next")
    try:
        rp = company_info.get_related_parties(company, fy)
    except Exception:
        rp = []
    modules.append({"key": "related", "label": "Related parties", "done": bool(rp), "when": "",
                    "detail": f"{len(rp)} ledger(s) marked" if rp else "None marked",
                    "page": "related"})
    modules.append(_msme_status(company, fy))
    modules.append({"key": "clause44", "label": "Clause 44 (GST)", "done": None, "when": "",
                    "detail": "Open to review the expenditure break-up", "page": "clause44"})

    nxt = next((s for s in steps if not s["done"]), None)
    return {"steps": steps, "modules": modules, "next": nxt}


def _msme_status(company, fy):
    row = {"key": "msme", "label": "43B(h) MSME", "done": None, "when": "",
           "detail": "", "page": "msme", "amount": None}
    try:
        import msme_engine
        if not msme_engine._conso_master(company, fy).exists():
            row["detail"] = "Needs consolidated data"
            return row
        if not company_info.is_full_year(company, fy):
            row["detail"] = "Full year only (data is part year)"
            return row
        master = msme_engine.load_master(company, fy) or {}
        cr = msme_engine.creditors_with_credit_balance(company, fy)
        filled = sum(1 for v in master.values() if str(v.get("registered", "")).strip())
        total = len(cr)
        if not filled:
            row.update(done=False, detail=f"MSME details not filled ({total} creditor(s))")
            return row
        # Same previous year as the MSME page ('2025-26' -> '2024-25').
        try:
            a = int(str(fy).strip()[:4])
            prev = f"{a - 1}-{str(a)[-2:]}"
        except ValueError:
            prev = ""
        res = msme_engine.compute(company, fy, prev or None)
        dis = res["summary"]["disallowed"]
        row.update(done=True, amount=dis,
                   detail=f"{filled} of {total} supplier(s) filled")
    except Exception as e:  # never break the overview
        row["detail"] = f"Could not read: {e}"
    return row
