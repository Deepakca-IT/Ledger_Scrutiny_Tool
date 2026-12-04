"""Auto-sync: extract chosen companies from Tally without opening the app.

Windows Task Scheduler runs this at the times set in Audit Lite (sidebar →
Auto-sync). Tally must be open with the companies loaded (one Tally, the one on
port 9400). For each chosen company it:
  1. extracts over Tally XML from 1-April up to today (month by month), using the
     Tally company / branches last extracted by hand for that company and year;
  2. consolidates (group concerns);
  3. optionally re-runs Ledger Scrutiny.
The result is recorded per company (config/auto_sync_status.json, shown on the
Overview) and in a log file. Read-only towards Tally.

Run by hand:  python\\pythonw.exe auto_sync.py      (or python.exe to see output)
"""
import json
import os
import sys
import time
import traceback
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.chdir(HERE)

import paths  # noqa: E402

TASK_PREFIX = "Audit Lite Auto-sync"
LOCK_STALE_SECONDS = 3 * 3600


# ── Settings (shared data folder, so every PC sees the same choice) ──────────
def settings_path():
    return paths.BASE.parent / "auto_sync.json"


UPTO_MODES = {"today": "Today", "last_month_end": "End of last month", "fixed": "Fixed date"}


def load_settings():
    # upto: {company: {"mode": "today" | "last_month_end" | "fixed", "date": "YYYY-MM-DD"}}
    d = {"companies": [], "times": ["02:00"], "rerun_scrutiny": False, "upto": {}}
    p = settings_path()
    if p.exists():
        try:
            d.update(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            pass
    return d


def save_settings(d):
    paths.atomic_write_json(settings_path(), d)


def log_dir():
    d = paths.BASE.parent / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ── Which year / which Tally companies ───────────────────────────────────────
def upto_date(rule, today=None):
    """The 'data up to' date for a company's rule (extraction always starts
    1-April): today, the last day of the previous month, or a fixed date."""
    from datetime import timedelta
    today = today or date.today()
    rule = rule or {}
    mode = rule.get("mode", "today")
    if mode == "last_month_end":
        return today.replace(day=1) - timedelta(days=1)
    if mode == "fixed" and rule.get("date"):
        return date.fromisoformat(rule["date"])
    return today


def year_for_today(company, today=None):
    """The tax year holding `today` (any date), if the company has it; else its
    latest year."""
    today = today or date.today()
    y = today.year if today.month >= 4 else today.year - 1
    fy = f"{y}-{str(y + 1)[-2:]}"
    years = paths.list_years(company)
    if fy in years:
        return fy
    return sorted(years)[-1] if years else None


def target_for(company, settings=None, today=None):
    """(tax year, up-to date) the sync uses for a company: the year holding the
    chosen up-to date, the date clipped to that year."""
    s = settings or load_settings()
    want = upto_date(s.get("upto", {}).get(company), today)
    fy = year_for_today(company, want)
    if not fy:
        return None, want
    y = int(fy[:4])
    return fy, min(max(want, date(y, 4, 1)), date(y + 1, 3, 31))


def status_path(company, fy):
    return paths.config_path(company, fy, "auto_sync_status.json")


def last_status(company, fy):
    p = status_path(company, fy)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


# ── One company ──────────────────────────────────────────────────────────────
def sync_company(company, today=None, rerun_scrutiny=False, log=print, settings=None):
    """Extract (+ consolidate, + scrutiny) one app company. Returns a status dict
    and records it for the Overview."""
    import company_info
    import fs_engine
    from engines import extract_engine, tally_xml

    today = today or date.today()
    fy, upto = target_for(company, settings, today)
    st = {"company": company, "fy": fy, "when": datetime.now().strftime("%d-%b-%Y %I:%M %p"),
          "ok": False, "message": "", "lines": 0, "seconds": 0.0}
    t0 = time.time()
    try:
        if not fy:
            raise RuntimeError("No tax year created for this company.")
        picks = [n for n in company_info._load_list(company, fy, "tally_companies.json") if n]
        if not picks:
            raise RuntimeError("Extract it once by hand with Tally XML first, so the app "
                               "knows which Tally company to use.")
        open_cos = tally_xml.list_companies()
        missing = [n for n in picks if n not in open_cos]
        if missing:
            raise RuntimeError("Not open in Tally: " + "; ".join(missing))
        group = fs_engine.get_is_group(company)
        log(f"{company} {fy}: extracting {len(picks)} Tally compan"
            f"{'y' if len(picks) == 1 else 'ies'} up to {upto:%d-%b-%Y}")
        r = extract_engine.main_xml(company, fy, picks,
                                    concern_type="Group Concern" if group else "Single Company",
                                    replace_existing=True, upto=upto)
        st["lines"] = sum(b[2] for b in r["branches"])
        warn = list(r["warnings"])
        if group:
            from engines import consolidate_engine
            consolidate_engine.main(company, fy)
        if rerun_scrutiny:
            from engines import ls_runner
            res = ls_runner.run_ls_for_company(company, fy)
            if res.get("status") != "success":
                warn.append("Scrutiny: " + str(res.get("message", ""))[:200])
        want = upto_date((settings or load_settings()).get("upto", {}).get(company), today)
        if want != upto:   # the chosen date falls outside the year that exists in the app
            warn.append(f"chosen date {want:%d-%b-%Y} is outside {fy}; synced up to {upto:%d-%b-%Y}")
        st["ok"] = True
        st["message"] = (f"{st['lines']:,} lines up to {upto:%d-%b-%Y}"
                         + (" · scrutiny re-run" if rerun_scrutiny else "")
                         + ("" if not warn else " · ⚠️ " + " | ".join(warn)))
    except Exception as e:
        st["message"] = str(e)[:500]
        log(traceback.format_exc())
    st["seconds"] = round(time.time() - t0, 1)
    if fy:
        paths.atomic_write_json(status_path(company, fy), st)
    log(f"{company}: {'OK' if st['ok'] else 'FAILED'} — {st['message']}")
    return st


# ── Whole run ────────────────────────────────────────────────────────────────
def _lock_path():
    return paths.BASE.parent / ".auto_sync.lock"


def run_all(today=None, only=None):
    """Sync every chosen company (or only `only`). Never two runs at once."""
    from engines import tally_xml
    s = load_settings()
    companies = [c for c in s.get("companies", []) if not only or c == only]
    logf = log_dir() / f"auto_sync_{datetime.now():%Y%m%d}.log"

    def log(msg):
        line = f"{datetime.now():%H:%M:%S} {msg}"
        print(line, flush=True)
        with open(logf, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    lock = _lock_path()
    if lock.exists() and time.time() - lock.stat().st_mtime < LOCK_STALE_SECONDS:
        log("Another auto-sync is still running; skipped.")
        return []
    lock.write_text(f"{os.getpid()} {datetime.now():%Y-%m-%d %H:%M:%S}", encoding="utf-8")
    try:
        log(f"Auto-sync started for {len(companies)} compan{'y' if len(companies) == 1 else 'ies'}")
        if not companies:
            return []
        if not tally_xml.is_running():
            msg = ("Tally is not answering on port 9400. Keep Tally open with the "
                   "companies loaded (the Tally whose title shows :9400).")
            log(msg)
            out = []
            for c in companies:
                fy, _u = target_for(c, s, today)
                st = {"company": c, "fy": fy, "when": datetime.now().strftime("%d-%b-%Y %I:%M %p"),
                      "ok": False, "message": msg, "lines": 0, "seconds": 0.0}
                if fy:
                    paths.atomic_write_json(status_path(c, fy), st)
                out.append(st)
            return out
        return [sync_company(c, today, s.get("rerun_scrutiny", False), log, s) for c in companies]
    finally:
        try:
            lock.unlink()
        except OSError:
            pass
        log("Auto-sync finished")


# ── Windows Task Scheduler ───────────────────────────────────────────────────
def _python_exe():
    for name in ("pythonw.exe", "python.exe"):
        p = HERE / "python" / name
        if p.exists():
            return p
    return Path(sys.executable)


def schedule(times):
    """Create one daily Windows task per time ('HH:MM'); remove old ones first.
    Returns (ok, message)."""
    import subprocess
    unschedule()
    made = []
    for t in times:
        hh, mm = t.split(":")
        name = f"{TASK_PREFIX} {hh}{mm}"
        cmd = ["schtasks", "/Create", "/F", "/SC", "DAILY", "/ST", f"{int(hh):02d}:{int(mm):02d}",
               "/TN", name, "/TR", f'"{_python_exe()}" "{HERE / "auto_sync.py"}"']
        r = subprocess.run(cmd, capture_output=True, text=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            return False, (r.stderr or r.stdout).strip()
        made.append(name)
    return True, "Scheduled: " + ", ".join(made)


def scheduled_tasks():
    """Names of this app's tasks in Windows Task Scheduler."""
    import subprocess
    r = subprocess.run(["schtasks", "/Query", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out = []
    for line in r.stdout.splitlines():
        name = line.split(",")[0].strip('"').lstrip("\\")
        if name.startswith(TASK_PREFIX):
            out.append(name)
    return sorted(set(out))


def unschedule():
    import subprocess
    for name in scheduled_tasks():
        subprocess.run(["schtasks", "/Delete", "/F", "/TN", name], capture_output=True, text=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def run_now_in_background():
    """Start a sync now without waiting (used by the app's Run now button)."""
    import subprocess
    subprocess.Popen([str(_python_exe()), str(HERE / "auto_sync.py")], cwd=str(HERE),
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                     | getattr(subprocess, "DETACHED_PROCESS", 0))


if __name__ == "__main__":
    only = sys.argv[1] if len(sys.argv) > 1 else None
    run_all(only=only)
