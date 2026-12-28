"""Audited Opening Check: last year's audited closing balances (the ledger sheet T_B of
the Black Horse workbook) against this year's opening balances in Tally.

Amounts here are debit +, credit - (as in Black Horse); Tally extracts are the other way
round. Saved per year in years/<fy>/audited/audited_opening.json, NOT in config/, because
config files are copied forward into a new year. No screen code here (see web_audit.py).
Rules agreed with the maintainer on 2026-12-28; see CLAUDE.md.
"""
import difflib
import io
import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta

import pandas as pd

import fs_engine
import fs_grouping
import paths

SHEET = "T_B"
MARKS = ("Entry to be passed", "Accepted", "Regrouping only")
PL_GROUPS = {"sales accounts", "purchase accounts", "direct expenses", "indirect expenses",
             "direct incomes", "indirect incomes"}
LINE = "Reserves + profit or loss"
MATCHED, DIFFERS, ONLY_BH, ONLY_TALLY = ("Matched", "Difference", "Only in Black Horse",
                                         "Only in Tally")


class FileProblem(ValueError):
    """The chosen workbook cannot be used; the text is for the user."""


def exact(s):
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def loose(s):
    """Name without spaces, dots, brackets and capitals."""
    return "".join(ch for ch in str(s or "").lower() if ch.isalnum()) or exact(s)


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0


# ── Reading the Black Horse workbook ─────────────────────────────────────────
def _as_date(v):
    """'31-March-2026', an Excel date number or a date cell -> date, else None."""
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return date(1899, 12, 30) + timedelta(days=int(v)) if 36526 <= v <= 73050 else None
    t = str(v or "").strip()
    for f in ("%d-%B-%Y", "%d-%b-%Y", "%d %B %Y", "%d %b %Y", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(t, f).date()
        except ValueError:
            pass
    return None


def _open(data, name):
    """(sheet names, function: sheet -> {row: {column: value}})"""
    if name.lower().endswith(".xlsb"):
        from engines.xlsb_reader import Xlsb
        x = Xlsb(io.BytesIO(data))
        return [s[0] for s in x.sheets], x.rows
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)

    def rows(sheet):
        return {i: {j: v for j, v in enumerate(r, 1) if v not in (None, "")}
                for i, r in enumerate(wb[sheet].iter_rows(values_only=True), 1)}
    return wb.sheetnames, rows


def audited_date(fy):
    """The 31-March just before the year starts."""
    return date(int(str(fy)[:4]), 3, 31)


def read_workbook(data, name, fy):
    """Audited balances as at 31-March before `fy`:
    {file, company, date, total, bad, rows: [{branch, name, group, parent, face, amount}]}"""
    want = audited_date(fy)
    try:
        sheets, rows_of = _open(data, name)
    except Exception as e:
        raise FileProblem("This file could not be opened. Choose the Black Horse workbook "
                          "(.xlsb, .xlsx or .xlsm), saved without a password.") from e
    sheet = next((s for s in sheets if s.strip().upper() == SHEET), None)
    if not sheet:
        raise FileProblem("This workbook has no sheet named T_B, so it is not a Black Horse file.")
    r = rows_of(sheet)
    # Row 1 also has small side tables headed 'Name of Ledger': the main one has the group too.
    head = next((k for k in sorted(r)[:12] if (h := [exact(v) for v in r[k].values()]) and "name of ledger" in h
                 and any(x.startswith("system primary") for x in h)), None)
    if head is None:
        raise FileProblem("The T_B sheet has no 'Name of Ledger' heading.")
    h = {c: exact(v) for c, v in r[head].items()}

    def col(text, after=0):
        return next((c for c in sorted(h) if c > after and h[c].startswith(text)), None)
    led = next(c for c in sorted(h) if h[c] == "name of ledger")
    dates = {c: d for c, v in r[head].items() if c > led and (d := _as_date(v))}
    amt = next((c for c in sorted(dates) if dates[c] == want), None)
    if amt is None:
        have = ", ".join(f"{d:%d-%b-%Y}" for d in sorted(set(dates.values()), reverse=True)) or "none"
        raise FileProblem(f"The openings of {fy} need balances as at {want:%d-%b-%Y}. "
                          f"This file has: {have}.")
    br, grp, par, face = (col("name of company"), col("system primary"), col("system parent"),
                          col("face grouping", amt))
    out, bad = [], []

    def text(d, c):
        v = d.get(c, "") if c else ""
        return "" if str(v).strip() in ("*", "None") else str(v).strip()
    for k in sorted(r):
        d = r[k]
        nm = text(d, led)
        if k <= head or not nm:
            continue
        v = d.get(amt)
        if isinstance(v, str) and v.strip():
            bad.append(nm)
            continue
        out.append({"branch": text(d, br), "name": nm, "group": text(d, grp),
                    "parent": text(d, par), "face": text(d, face), "amount": round(_num(v), 2)})
    if not any(x["amount"] for x in out):
        raise FileProblem(f"The {want:%d-%b-%Y} column of the T_B sheet has no balances.")
    return {"file": name, "company": _company(sheets, rows_of), "date": want.isoformat(),
            "total": round(sum(x["amount"] for x in out), 2), "bad": bad, "rows": out}


def _company(sheets, rows_of):
    """The entity name at the top of the Master sheet ('' when not found)."""
    try:
        if "Master" in sheets:
            m = rows_of("Master")
            for k in sorted(m)[:6]:
                v = m[k].get(4)
                if isinstance(v, str) and v.strip():
                    return v.strip()
    except Exception:
        pass
    return ""


# ── Saved work ───────────────────────────────────────────────────────────────
def store_path(company, fy):
    return paths.year_dir(company, fy) / "audited" / "audited_opening.json"


def load(company, fy):
    """Saved balances, links, marks and choices; None when no file was added."""
    p = store_path(company, fy)
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def save(company, fy, st):
    paths.atomic_write_json(store_path(company, fy), st)


def add_file(company, fy, wb):
    """Keep the balances of `wb`. Links, marks and choices already made stay; in a new
    year the name links and the ledgers of the reserves line come from the year before."""
    old = load(company, fy)
    if old is None:
        prev = paths.latest_year_before(company, fy)
        carry = (load(company, prev) if prev else None) or {}
        old = {k: carry[k] for k in ("links", "line", "tolerance") if k in carry}
    st = {"links": {}, "marks": {}, "line": {"add": [], "out": []}, "branches": {}, "tolerance": 1.0,
          **old, "book": wb, "added": datetime.now().strftime("%d-%b-%Y %I:%M %p")}
    save(company, fy, st)
    return st


# ── Tally side ───────────────────────────────────────────────────────────────
def _master(path):
    """{exact name: ledger}, amounts debit +; the same name twice is added up."""
    t = pd.read_csv(path, low_memory=False)
    amt = -pd.to_numeric(t["$OpeningBalance"], errors="coerce").fillna(0.0)
    out = {}

    def c(k):
        return t[k].fillna("").astype(str) if k in t.columns else pd.Series([""] * len(t))
    for n, g, p, nat, a in zip(c("$Name"), c("$_PrimaryGroup"), c("$Parent"), c("$Nature_Led"), amt):
        k = exact(n)
        if not k:
            continue
        if k in out:
            out[k]["amount"] = round(out[k]["amount"] + float(a), 2)
        else:
            out[k] = {"name": n.strip(), "group": g.strip(), "parent": p.strip(),
                      "nature": nat.strip().upper(), "amount": round(float(a), 2)}
    return out


def tally_branches(company, fy):
    """{branch: master file} of this year's extraction (without previous-year files)."""
    d = paths.extracted_dir(company, fy)
    if not d.exists():
        return {}
    return {f.name[:-len("_MasterData.csv")]: f for f in sorted(d.glob("*_MasterData.csv"))
            if not f.name.startswith("PrevYear_")}


def _tag(stem):
    s = re.sub(r"\(\s*\d{4}\s*-\s*\d{2,4}\s*\)", " ", stem.replace("_", " "))
    return re.sub(r"\s+", " ", s).strip(" -").lower()


def match_branches(names, stems):
    """Black Horse branch -> Tally branch, only where one Tally branch clearly fits."""
    tags = {s: _tag(s) for s in stems}
    out = {}
    for n in names:
        k = exact(n)
        if not k:
            continue
        end = [s for s, t in tags.items() if t == k or re.search(rf"[\s,\-]{re.escape(k)}$", t)]
        has = [s for s, t in tags.items() if loose(k) in loose(t)]
        hit = end if len(end) == 1 else has
        if len(hit) == 1:
            out[n] = hit[0]
    return out


# ── Comparison ───────────────────────────────────────────────────────────────
def _is_line(row, st, tally=None):
    """Part of the reserves line: reserves & surplus and the Profit & Loss A/c, or the
    user's own choice (e.g. capital of a proprietor who takes the profit there)."""
    k = loose(row["name"])
    line = st.get("line") or {}
    if k in line.get("add", []):
        return True
    if k in line.get("out", []):
        return False
    if k in ("profitlossac", "profitlossaccount", "profitandlossac", "profitandlossaccount"):
        return True
    groups = {loose(x) for r in (row, tally or {}) for x in (r.get("group"), r.get("parent"), r.get("face")) if x}
    if groups & {"reservessurplus", "reservesandsurplus"}:
        return True
    return bool(re.search(r"\breserves?\s*(&|and)\s*surplus\b", exact(row["name"])))


def _is_pl(b, t):
    """Income / expense ledger: it has no opening balance of its own."""
    if exact(b["group"]) in PL_GROUPS or (t and (t["nature"] == "PL" or exact(t["group"]) in PL_GROUPS)):
        return True
    return not b["group"] and not t and fs_grouping.face_section(b["face"]) in ("income", "expense")


def _pair(bh, tally, links):
    """[(Black Horse rows, Tally ledger or None)]: saved links, then the same name, then
    the same name without spaces and dots when only one ledger fits on each side."""
    by = defaultdict(list)
    left = []
    for b in bh:
        t = links.get(exact(b["name"]))
        k = exact(t) if t else exact(b["name"])
        if k in tally:
            by[k].append(b)
        else:
            left.append(b)
    free = defaultdict(list)
    for k in tally:
        if k not in by:
            free[loose(k)].append(k)
    mine = defaultdict(list)
    for b in left:
        mine[loose(b["name"])].append(b)
    out = []
    for k, bs in mine.items():
        if len(free.get(k, [])) == 1 and len({exact(b["name"]) for b in bs}) == 1:
            by[free[k][0]].extend(bs)
        else:
            same = defaultdict(list)
            for b in bs:
                same[exact(b["name"])].append(b)
            out += [(v, None) for v in same.values()]
    out += [(bs, tally[k]) for k, bs in by.items()]
    return out, [t for k, t in tally.items() if k not in by]


def _suggest(rows, tol):
    """The likely Tally ledger for each ledger found only in Black Horse: the same
    amount, or nearly the same name. Only shown; the user links."""
    here = [r for r in rows if r["status"] != MATCHED and not r["audited"] and not r["line"]]
    for r in rows:
        if r["status"] != ONLY_BH:
            continue
        same = [t for t in here if t["branch"] == r["branch"] and abs(t["tally"] - r["audited"]) <= tol]
        near = [t for t in here if t["branch"] == r["branch"]
                and difflib.SequenceMatcher(None, loose(t["tally_name"]), loose(r["name"])).ratio() >= 0.88]
        hit = same if len(same) == 1 else near
        if len(hit) == 1:
            r["suggest"] = hit[0]["tally_name"]


def _compare(branch, bh, tally, st, links):
    tol = float(st.get("tolerance", 1.0))
    pairs, rest = _pair(bh, tally, links)
    rows, parts, profit, n_pl = [], [], 0.0, 0
    a_line = t_line = 0.0

    def add(rid, name, audited, tl, **kw):
        a, t = round(audited or 0.0, 2), round(tl or 0.0, 2)
        if abs(a) <= tol and abs(t) <= tol:
            return
        diff = round(a - t, 2)
        ok = abs(diff) <= tol + 0.001
        status = MATCHED if ok else ONLY_BH if tl is None else ONLY_TALLY if audited is None else DIFFERS
        m = (st.get("marks") or {}).get(f"{branch}|{rid}") or {}
        changed = bool(m) and abs(m.get("diff", diff) - diff) > tol
        rows.append({"id": f"{branch}|{rid}", "branch": branch, "name": name, "audited": a, "tally": t,
                     "diff": 0.0 if ok else diff, "status": status, "mark": "" if ok else m.get("mark", ""),
                     "remark": m.get("remark", ""), "changed": changed and not ok, "group": "", "tally_name": "",
                     "bh": [], "suggest": "", "line": False, "parts": [], **kw})

    for bs, t in pairs:
        amount = sum(b["amount"] for b in bs)
        if any(_is_line(b, st, t) for b in bs):
            a_line += amount
            t_line += t["amount"] if t else 0.0
            parts.append([bs[0]["name"], amount, t["amount"] if t else None])
        elif any(_is_pl(b, t) for b in bs):
            profit += amount
            n_pl += 1
            if t and abs(t["amount"]) > 0.004:
                t_line += t["amount"]
                parts.append([f"{t['name']} (income or expense ledger with an opening)", None, t["amount"]])
        else:
            names = list(dict.fromkeys(b["name"] for b in bs))
            add(("T:" + exact(t["name"])) if t else ("B:" + exact(names[0])), " + ".join(names), amount,
                t["amount"] if t else None, group=bs[0]["group"] or (t["group"] if t else ""),
                tally_name=t["name"] if t else "", bh=names)
    for t in rest:
        if _is_line(t, st) or t["nature"] == "PL" or exact(t["group"]) in PL_GROUPS:
            if abs(t["amount"]) > 0.004:
                t_line += t["amount"]
                parts.append([t["name"], None, t["amount"]])
        else:
            add("T:" + exact(t["name"]), t["name"], None, t["amount"], group=t["group"], tally_name=t["name"])
    if n_pl:
        parts.append([f"Net {'loss' if profit > 0 else 'profit'} of {n_pl} income and expense ledgers",
                      round(profit, 2), None])
    add("LINE", LINE, a_line + profit, t_line, line=True,
        parts=[p for p in parts if abs(p[1] or 0) > 0.004 or abs(p[2] or 0) > 0.004])
    _suggest(rows, tol)
    return rows


def compare(company, fy, st):
    """{rows, warnings, branches (choices when branch-wise), stems, free: {branch: Tally names}}"""
    book, warn = st["book"], []
    stems = tally_branches(company, fy)
    named = sorted({r["branch"] for r in book["rows"]} - {""})
    links = st.get("links") or {}
    if fs_engine.get_is_group(company) and named and len(stems) > 1:
        saved = {k: v for k, v in (st.get("branches") or {}).items() if v in stems or not v}   # '' = left out by the user
        names = named + ([""] if any(not r["branch"] and r["amount"] for r in book["rows"]) else [])
        pick = {**match_branches(names, stems), **saved}
        rows, free = [], {}
        for s, f in stems.items():
            mine = [r for r in book["rows"] if pick.get(r["branch"]) == s]
            if not mine:
                continue
            t = _master(f)
            label = s.replace("_", " ")
            rows += _compare(label, mine, t, st, links.get(label, {}))
            free[label] = t
        lost = [n or "(no branch name)" for n in names if not pick.get(n)]
        if lost:
            warn.append("Not compared, choose the Tally branch: " + ", ".join(lost))
        none = [s.replace("_", " ") for s in stems if s not in pick.values()]
        if none:
            warn.append("Tally branches with no Black Horse branch: " + ", ".join(none))
        branches = [[n, pick.get(n, "")] for n in names]
    else:
        f = paths.consolidated_dir(company, fy) / "Conso_MasterData.csv"
        if not f.exists():
            f = next(iter(stems.values())) if len(stems) == 1 else None
        if f is None:
            return None
        t = _master(f)
        rows, free, branches = _compare("", book["rows"], t, st, links.get("", {})), {"": t}, []
    if abs(book["total"]) > 1:
        warn.append(f"The Black Horse balances do not add up to zero: difference {book['total']:,.2f}.")
    if book.get("bad"):
        warn.append("No amount could be read for: " + ", ".join(book["bad"][:8]))
    order = {ONLY_BH: 1, DIFFERS: 1, ONLY_TALLY: 1, MATCHED: 2}
    rows.sort(key=lambda r: (order[r["status"]], -abs(r["diff"]), r["name"].lower()))
    return {"rows": rows, "warnings": warn, "branches": branches,
            "stems": [[s, s.replace("_", " ")] for s in stems],
            "free": {k: sorted((x["name"] for x in v.values()), key=str.lower) for k, v in free.items()}}


def is_open(r):
    """A difference nobody has dealt with, or one that changed after it was marked."""
    return r["status"] != MATCHED and (not r["mark"] or r["changed"])


def summary(rows):
    diff = [r for r in rows if r["status"] != MATCHED]
    return {"matched": len(rows) - len(diff), "diff": len(diff), "open": sum(is_open(r) for r in rows),
            "pass": sum(r["mark"] == MARKS[0] for r in diff),
            "closed": sum(r["mark"] in MARKS[1:] and not r["changed"] for r in diff)}


# ── Excel ────────────────────────────────────────────────────────────────────
def excel(company, fy, st, rows, only_entries):
    """Differences as a list: the entry Tally needs is in the Debit / Credit columns."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from viewer_engine import _INR_FMT
    pick = [r for r in rows if r["status"] != MATCHED and (not only_entries or r["mark"] == MARKS[0])]
    many = any(r["branch"] for r in pick)
    d = date.fromisoformat(st["book"]["date"])
    head = (["Branch"] if many else []) + ["Ledger", "Group", f"Audited balance {d:%d-%b-%Y}",
            f"Tally opening {d + timedelta(days=1):%d-%b-%Y}", "Debit needed", "Credit needed"]
    head += ["Remark"] if only_entries else ["Result", "Marked as", "Remark"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Entries to pass" if only_entries else "Differences"
    ws.append([company])
    ws.append([("Entries to be passed in Tally" if only_entries else "Audited balances against Tally openings")
               + f", {fy}. Balances: debit positive, credit negative."])
    ws.append([])
    ws.append(head)
    for r in pick:
        x = r["diff"]
        line = ([r["branch"]] if many else []) + [r["name"], r["group"], r["audited"], r["tally"],
                                                   x if x > 0 else None, -x if x < 0 else None]
        ws.append(line + ([r["remark"]] if only_entries else [r["status"], r["mark"], r["remark"]]))
    n0, last, off = 5, ws.max_row, 1 if many else 0
    if pick:
        t = last + 2
        ws.cell(t, 1, "Total")
        for c in (5 + off, 6 + off):
            L = get_column_letter(c)
            ws.cell(t, c, f"=SUM({L}{n0}:{L}{last})")
        for c in range(1, len(head) + 1):
            ws.cell(t, c).font = Font(bold=True)
    side = Side(style="thin", color="D5DBE3")
    ws["A1"].font = Font(bold=True, size=13)
    for c in ws[4]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0F766E")
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for row in ws.iter_rows(min_row=n0, max_row=ws.max_row):
        for c in row:
            if isinstance(c.value, str) and c.value[:1] in "=+-@" and not c.value.startswith("=SUM("):
                c.data_type = "s"                     # a ledger name is never a formula
            if 3 + off <= c.column <= 6 + off:
                c.number_format = _INR_FMT
            if c.row <= last:
                c.border = Border(bottom=side)
    for i, w in enumerate(([34] if many else []) + [46, 24, 18, 18, 16, 16] + ([40] if only_entries else [20, 20, 40]), 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A5"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
