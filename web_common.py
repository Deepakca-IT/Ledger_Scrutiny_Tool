"""Shared pieces of the React screen's Python side: the list of calls the screen
can make, validation of company / year, caching on file changes, and table output.
No page logic here (see web_pages.py and web_audit.py)."""
import io
import math
import os
import re
import threading
from collections import OrderedDict

import pandas as pd

import paths

API = {}          # name -> function(params) : quick calls
JOBS = {}         # name -> function(params, progress) : long work, one at a time


class UserError(Exception):
    """A message for the user (shown as it is on the screen)."""


class Download:
    def __init__(self, data, name, mime=None):
        self.data = data.getvalue() if hasattr(data, "getvalue") else data
        self.name = name
        self.mime = mime or ("application/vnd.openxmlformats-officedocument."
                             "spreadsheetml.sheet")


def api(name):
    def deco(fn):
        API[name] = fn
        return fn
    return deco


def job(name):
    def deco(fn):
        JOBS[name] = fn
        return fn
    return deco


# ── Company / year ───────────────────────────────────────────────────────────
def list_companies():
    """Company folders (the contra groups folder is not a company)."""
    if not paths.BASE.exists():
        return []
    return sorted(d.name for d in paths.BASE.iterdir()
                  if d.is_dir() and d.name != "_contra_groups")


def company_of(p):
    c = p.get("company") or ""
    if not c:
        raise UserError("Select a company first.")
    if c not in list_companies():
        raise UserError(f"Company not found: {c}")
    return c


def ctx(p):
    """(company, fy) checked against what exists on disk."""
    c = company_of(p)
    fy = p.get("fy") or ""
    if fy not in paths.list_years(c):
        raise UserError("Select a tax year first.")
    return c, fy


def fy_of(p):
    fy = p.get("fy") or ""
    if not re.fullmatch(r"\d{4}-\d{2}", fy):
        raise UserError("Select a tax year first.")
    return fy


def pick_file(name, allowed):
    if name not in allowed:
        raise UserError("That file is no longer there. Refresh the page.")
    return name


def fy_prev(fy):
    """'2025-26' -> '2024-25'."""
    try:
        a = int(str(fy).strip()[:4])
        return f"{a - 1}-{str(a)[-2:]}"
    except ValueError:
        return ""


# ── Cache (keyed on file change times) ───────────────────────────────────────
_cache = OrderedDict()
_guard = threading.Lock()
_locks = {}


def cached(kind, key, sig, fn, keep=6):
    """fn() once per (kind, key) until sig changes; keeps the newest `keep` per kind."""
    with _guard:
        lk = _locks.setdefault(kind, threading.RLock())
    with lk:
        k = (kind, key)
        with _guard:
            hit = _cache.get(k)
            if hit and hit[0] == sig:
                _cache.move_to_end(k)
                return hit[1]
        val = fn()
        with _guard:
            _cache[k] = (sig, val)
            _cache.move_to_end(k)
            mine = [x for x in _cache if x[0] == kind]
            for old in mine[:-keep]:
                del _cache[old]
        return val


def clear_cache():
    with _guard:
        _cache.clear()


def dir_sig(*dirs):
    sig, n = 0.0, 0
    for d in dirs:
        try:
            if d.exists():
                for e in os.scandir(d):
                    sig = max(sig, e.stat().st_mtime)
                    n += 1
        except OSError:
            pass
    return (sig, n)


# ── Output ───────────────────────────────────────────────────────────────────
def num(v):
    """JSON-safe number: NaN / inf / None -> None."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def _plain_value(v):
    if v is None or (isinstance(v, float) and v != v):
        return ""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    if hasattr(v, "item"):
        v = v.item()
    return v if isinstance(v, (int, float, str)) else str(v)


def tbl(df, plain=(), kinds=None):
    """DataFrame -> {columns: [{key, kind}], rows: [[...]]}.
    kind: money (default for numbers), num (plain numbers), text, date, mixed."""
    kinds = kinds or {}
    cols, data = [], []
    for i, c in enumerate(df.columns):
        s = df.iloc[:, i]
        name = str(c)
        k = kinds.get(name)
        if pd.api.types.is_bool_dtype(s):
            k = k or "text"
            vals = ["Yes" if v else "" for v in s.fillna(False).tolist()]
        elif pd.api.types.is_numeric_dtype(s):
            k = k or ("num" if name in plain else "money")
            vals = [num(v) for v in s.tolist()]
        elif pd.api.types.is_datetime64_any_dtype(s):
            k = k or "date"
            vals = ["" if pd.isna(v) else v.strftime("%Y-%m-%d") for v in s]
        elif k in ("mixed", "money0"):
            vals = [_plain_value(v) for v in s.tolist()]
        else:
            k = k or "text"
            vals = [str(_plain_value(v)) for v in s.tolist()]
        cols.append({"key": name, "kind": k})
        data.append(vals)
    return {"columns": cols, "rows": [list(r) for r in zip(*data)] if data else []}


def xl_bytes(df, sheet="Data"):
    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as w:
        df.to_excel(w, index=False, sheet_name=sheet[:31])
    return out.getvalue()


def upload_bytes(f):
    """{'name', 'data' (base64)} sent by the screen -> (safe file name, bytes)."""
    import base64
    if not f or not f.get("data"):
        raise UserError("Choose a file first.")
    return os.path.basename(str(f.get("name") or "upload")), base64.b64decode(f["data"])
