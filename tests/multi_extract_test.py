"""Offline test of the multi-company extraction (LS_V5.tdl tables) + consolidation.

Run: python\\python.exe -B tests\\multi_extract_test.py
A fake Tally ODBC returns made-up data for three loaded companies: two branches
and a group company that repeats branch A. Everything happens in a temp folder.
"""
import os, re, shutil, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="lstool_multi_"))
os.environ["LSTOOL_ROOT"] = str(TMP)
sys.path.insert(0, str(ROOT))
import pandas as pd  # noqa: E402
import paths  # noqa: E402
paths.BASE = TMP / "data"
from engines import extract_engine as ee, consolidate_engine as ce  # noqa: E402

A, B, G = "Demo Co, Branch A(2025-26)", "Demo Co, Branch B(2025-26)", "Demo Co (2025-26)"
TXN = ['$VoucherNumber', '$Supplier_VchNo', '$VoucherId', '$Date', '$VoucherTypeName',
       '$VchTypeParent', '$Particulars', '$Amount', '$Led_Parent', '$Led_Group',
       '$Led_BaseGroup', '$Party_LedName', '$Led_GSTIN', '$Led_PAN']


def txn_rows(prefix):
    return [
        ["1", "", "1", "2025-04-10", "Payment", "Payment", f"{prefix} Rent", -5000.0,
         "Indirect Expenses", "Indirect Expenses", "Indirect Expenses", f"{prefix} Bank", "", ""],
        ["1", "", "1", "2025-04-10", "Payment", "Payment", f"{prefix} Bank", 5000.0,
         "Bank Accounts", "Bank Accounts", "Bank Accounts", f"{prefix} Bank", "", ""],
        ["2", "INV9", "2", "2025-05-01", "Purchase", "Purchase", f"{prefix} Supplier", 11800.0,
         "Sundry Creditors", "Sundry Creditors", "Sundry Creditors", f"{prefix} Supplier",
         "33ABCDE1234F1Z5", ""],
        ["2", "INV9", "2", "2025-05-01", "Purchase", "Purchase", f"{prefix} Purchases", -11800.0,
         "Purchase Accounts", "Purchase Accounts", "Purchase Accounts", f"{prefix} Supplier",
         "33ABCDE1234F1Z5", ""],
    ]


def led_rows(prefix):
    return [[f"{prefix} Rent", "Indirect Expenses", "Indirect Expenses", 0.0, -5000.0, 0.0, "", ""],
            [f"{prefix} Bank", "Bank Accounts", "Bank Accounts", 20000.0, 25000.0, 20000.0, "", ""],
            [f"{prefix} Supplier", "Sundry Creditors", "Sundry Creditors", 0.0, 11800.0, 0.0,
             "33ABCDE1234F1Z5", ""],
            [f"{prefix} Purchases", "Purchase Accounts", "Purchase Accounts", 0.0, -11800.0, 0.0, "", ""],
            [f"{prefix} Closing Stock", "Stock-in-Hand", "Stock-in-Hand", -1000.0, -1000.0, 0.0, "", ""]]


def stock_rows(prefix):
    """Date-wise closing values: a stock ledger (one entry blank) and a
    non-stock ledger that extraction must drop."""
    return [[f"{prefix} Closing Stock", "Stock-in-Hand", "2025-04-30", -1500.0],
            [f"{prefix} Closing Stock", "Stock-in-Hand", "2025-05-31", None],
            [f"{prefix} Rent", "Indirect Expenses", "2025-04-30", -99.0]]


GRP = [["Indirect Expenses", 1, 0], ["Bank Accounts", 0, 0], ["Sundry Creditors", 0, 0],
       ["Purchase Accounts", 1, 1]]
DATA = {A: "A", B: "B", G: "A"}     # the group company repeats branch A
ACTIVE = A                          # what DB_Mini / Ledger / Groups return


class FakeCnxn:
    def close(self):
        pass


def fake_read_sql(sql, cnxn):
    s = " ".join(sql.split())
    if "FROM DB_Mini_Multi" in s:
        full = pd.DataFrame([[c] + r for c, p in DATA.items() for r in txn_rows(p)],
                            columns=["$CompanyName"] + TXN)
        want = [c.strip() for c in s[len("SELECT "):s.index(" FROM")].split(",")]
        return full[want]
    if "FROM Ledger_Multi" in s:
        return pd.DataFrame([[c] + r for c, p in DATA.items() for r in led_rows(p)],
                            columns=list("abcdefghi"))
    if "FROM Stock_Closing_Multi" in s:
        return pd.DataFrame([[c] + r for c, p in DATA.items() for r in stock_rows(p)],
                            columns=list("abcde"))
    if "FROM Stock_Closing" in s:
        return pd.DataFrame(stock_rows(DATA[ACTIVE]), columns=list("abcd"))
    if "FROM Groups_Multi" in s:
        return pd.DataFrame([[c] + r for c in DATA for r in GRP], columns=list("abcd"))
    if re.search(r"FROM DB_Mini\b", s):
        return pd.DataFrame(txn_rows(DATA[ACTIVE]), columns=TXN)
    if "FROM Ledger" in s:
        return pd.DataFrame(led_rows(DATA[ACTIVE]), columns=list("abcdefgh"))
    if "FROM Groups" in s:
        return pd.DataFrame(GRP, columns=list("abc"))
    raise AssertionError("unexpected SQL: " + s)


ee.pyodbc.connect = lambda *a, **k: FakeCnxn()
ee.pd.read_sql = fake_read_sql
ok = True


def check(cond, msg):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + msg)


CO, FY = "Test Group", "2025-26"
xd = paths.extracted_dir(CO, FY)
xd.mkdir(parents=True, exist_ok=True)
# Left-overs: an old one-at-a-time branch, and a previous-year master that must stay.
(xd / "Old_Branch_Transactions.csv").write_text("x\n")
(xd / "Old_Branch_MasterData.csv").write_text("x\n")
pd.DataFrame(led_rows("A"), columns=['$Name', '$_PrimaryGroup', '$Parent', '$OpeningBalance',
             '$ClosingBalance', '$_PrevYearBalance', '$_PartyGSTIN1', '$PAN']).to_csv(
    xd / f"PrevYear_{ee.branch_file_stem(A)}_MasterData.csv", index=False)

# 1. Group company ticked by mistake -> warning
r = ee.main_multi(CO, FY, [A, B, G], replace_existing=False)
check(len(r["branches"]) == 3 and any("same vouchers" in w for w in r["warnings"]),
      "group company ticked -> duplicate warning")

# 2. Proper run: two branches, old branch files replaced, previous year kept
r = ee.main_multi(CO, FY, [A, B])
check(not r["warnings"] and [b[2] for b in r["branches"]] == [4, 4], "two branches, 4 lines each")
names = sorted(p.name for p in xd.iterdir())
check("Old_Branch_Transactions.csv" not in names and "Old_Branch_MasterData.csv" not in names
      and f"PrevYear_{ee.branch_file_stem(A)}_MasterData.csv" in names,
      "old branch files removed, previous-year file kept")

# 3. Same output as today's one-branch run of the same company
stem = ee.branch_file_stem(A)
multi_t = pd.read_csv(xd / f"{stem}_Transactions.csv")
multi_m = pd.read_csv(xd / f"{stem}_MasterData.csv")
ee.main(CO, FY, "SingleRun", concern_type="Group Concern")
one_t = pd.read_csv(xd / "SingleRun_Transactions.csv")
one_m = pd.read_csv(xd / "SingleRun_MasterData.csv")
check(multi_t.equals(one_t), "transactions identical to a one-branch run")
check(multi_m.equals(one_m), "ledger master identical to a one-branch run")
check((xd / "SingleRun_Stock.csv").exists(), "one-branch run also saves month-wise stock")
for f in ("SingleRun_Transactions.csv", "SingleRun_MasterData.csv", "SingleRun_Stock.csv"):
    (xd / f).unlink()

# 4. Consolidation keeps the full branch names and ignores the previous year
ce.main(CO, FY)
cd = paths.consolidated_dir(CO, FY)
ct = pd.concat(pd.read_csv(p) for p in cd.glob("Transactions_*.csv"))
cm = pd.read_csv(cd / "Conso_MasterData.csv")
want = {A, B}
check(set(ct["Branch"]) == want, f"consolidated branches = {sorted(set(ct['Branch']))}")
check(set(cm["Branch"]) == want and len(cm) == 10, "consolidated master: 2 branches, no previous year")

# 4b. Month-wise stock: one file per branch, stock ledgers only, blank = nil
for co in (A, B):
    sf = xd / f"{ee.branch_file_stem(co)}_Stock.csv"
    s = pd.read_csv(sf) if sf.exists() else pd.DataFrame()
    check(len(s) == 2 and set(s["LedName"]) == {f"{DATA[co]} Closing Stock"}
          and s["StockAmount"].iloc[0] == -1500.0 and pd.isna(s["StockAmount"].iloc[1]),
          f"stock file for {DATA[co]} (blank amount kept blank)")
import dashboard_engine as de  # noqa: E402
stk = de.load_stock(CO, FY)
stk_a = de.load_stock(CO, FY, A)
check(stk.get("2025-04") == 3000 and stk.get("2025-05") == 3000 and stk_a.get("2025-04") == 1500,
      "dashboard stock: all branches 3000 in Apr, blank May carries Apr, branch A alone 1500")
check(ce.get_branch_name("HO_Mumbai_MasterData.csv") == "HO Mumbai", "multi-word branch name kept")

# 5. MSME next-year verification, all branches at once
import msme_engine  # noqa: E402
md = paths.msme_dir(CO, FY)
md.mkdir(parents=True, exist_ok=True)
(md / "msme_verify_Old.csv").write_text("x\n")
r = ee.extract_msme_verify_multi(CO, FY, [A, B])
check([n for _, n in r["branches"]] == [1, 1] and not r["warnings"],
      "MSME verify: 1 creditor line per branch")
check(sorted(p.name for p in md.glob("msme_verify*.csv"))
      == sorted(f"msme_verify_{ee.branch_file_stem(c)}.csv" for c in (A, B)),
      "MSME verify: one file per branch, old file removed")
vt = msme_engine.load_verify_txn(CO, FY)
check(set(vt["Branch"]) == {A, B} and len(vt) == 2, "MSME verify files read back with branch names")
r = ee.extract_msme_verify_multi(CO, FY, [A, G])
check(any("same vouchers" in w for w in r["warnings"]), "MSME verify: group company warning")

# 6. XML extraction (recommended path) against a fake Tally XML server
import re as _re  # noqa: E402
from engines import tally_xml as tx  # noqa: E402


def _tag_rows(rows):
    """Tally's reply: F01.. tags, debit amounts as '(-)1,234.00', UTF-16 text."""
    out = ["<ENVELOPE>"]
    for r in rows:
        out.append("".join(f"<F{i:02d}>{tx._x(v)}</F{i:02d}>" for i, v in enumerate(r, start=1)))
    return "".join(out) + "</ENVELOPE>"


def _amt(v):
    return f"(-){abs(v):,.2f}" if v < 0 else f"{v:,.2f}"


def fake_post(xml, timeout=0):
    co = html_unescape(_re.search(r"<SVCURRENTCOMPANY>(.*?)</SVCURRENTCOMPANY>", xml).group(1)) \
        if "<SVCURRENTCOMPANY>" in xml else None
    p = DATA.get(co)
    if 'NAME="LSXCos"' in xml:
        return _tag_rows([[c] for c in DATA])
    if 'NAME="LSXLines"' in xml:
        d_from = _re.search(r"<SVFROMDATE>(.*?)</SVFROMDATE>", xml).group(1)
        rows = []
        for r in txn_rows(p):
            d = datetime.strptime(r[3], "%Y-%m-%d")
            if d.strftime("%b-%Y") == datetime.strptime(d_from, "%d-%b-%Y").strftime("%b-%Y"):
                rows.append([r[0], r[1], r[2], f"{d.day}-{d:%b-%y}", r[4], r[5], r[6],
                             _amt(r[7])] + r[8:])
        return _tag_rows(rows)
    if 'NAME="LSXLed"' in xml:
        return _tag_rows([[r[0], r[1], r[2], _amt(r[3]), _amt(r[4]), _amt(r[5]), r[6], r[7]]
                          for r in led_rows(p)])
    if 'NAME="LSXGrp"' in xml:
        return _tag_rows([[g, "Yes" if a_ else "No", "Yes" if b_ else "No"] for g, a_, b_ in GRP])
    if 'NAME="LSXStk"' in xml:
        return _tag_rows([[r[0], r[1], f"{datetime.strptime(r[2], '%Y-%m-%d'):%d-%b-%y}",
                           "" if r[3] is None else _amt(r[3])] for r in stock_rows(p)])
    raise AssertionError("unexpected XML request")


from datetime import datetime  # noqa: E402
from html import unescape as html_unescape  # noqa: E402
tx.post = fake_post
tx.is_running = lambda timeout=5: True
check(tx.list_companies() == list(DATA), "XML: company list parsed")
CO2 = "Test Group XML"
paths.ensure_year(CO2, FY)
r = ee.main_xml(CO2, FY, [A, B], "Group Concern")
xd2 = paths.extracted_dir(CO2, FY)
xa = pd.read_csv(xd2 / f"{ee.branch_file_stem(A)}_Transactions.csv")
oa = pd.read_csv(xd / f"{ee.branch_file_stem(A)}_Transactions.csv")
check([b[2] for b in r["branches"]] == [4, 4] and not r["warnings"], "XML: two branches, 4 lines each")
check(xa.drop(columns=["$VoucherId"]).equals(oa.drop(columns=["$VoucherId"]))
      and xa["$Amount"].tolist() == oa["$Amount"].tolist(),
      "XML: branch file identical to the ODBC one (signs, dates, columns)")
xm = pd.read_csv(xd2 / f"{ee.branch_file_stem(A)}_MasterData.csv")
om = pd.read_csv(xd / f"{ee.branch_file_stem(A)}_MasterData.csv")
check(xm.equals(om), "XML: ledger master identical to the ODBC one")
xs = pd.read_csv(xd2 / f"{ee.branch_file_stem(A)}_Stock.csv")
check(xs["StockAmount"].iloc[0] == -1500.0 and pd.isna(xs["StockAmount"].iloc[1]),
      "XML: month-wise stock saved (blank amount kept blank)")
r1 = ee.main_xml("Test Single XML", FY, [B], "Single Company")
paths.ensure_year("Test Single XML", FY)
check((paths.consolidated_dir("Test Single XML", FY) / "Transactions_1.csv").exists()
      and (paths.consolidated_dir("Test Single XML", FY) / "Conso_MasterData.csv").exists(),
      "XML: single company written straight to consolidated")

# 7. Auto-sync (scheduled job) against the same fake XML Tally
import auto_sync  # noqa: E402
import company_info  # noqa: E402
from datetime import date as _date  # noqa: E402
import fs_engine  # noqa: E402
fs_engine.set_is_group(CO2, True)                               # group concern, as set in Manage
company_info.save_company_selection(CO2, FY, [A, B])            # as after a manual run
paths.ensure_year("Never Extracted", FY)
auto_sync.save_settings({"companies": [CO2, "Never Extracted"], "times": ["02:00"],
                         "rerun_scrutiny": True})
res = {s_["company"]: s_ for s_ in auto_sync.run_all(today=_date(2025, 6, 15))}
check(res[CO2]["ok"] and company_info.get_data_period(CO2, FY)[1] == _date(2025, 6, 15)
      and (paths.consolidated_dir(CO2, FY) / "Conso_MasterData.csv").exists()
      and (paths.analysis_dir(CO2, FY) / "Ledger_Scrutiny_Report.xlsx").exists(),
      "auto-sync: group synced up to today, consolidated, scrutiny re-run")
check(not res["Never Extracted"]["ok"] and "once by hand" in res["Never Extracted"]["message"],
      "auto-sync: company never extracted by hand is reported, not guessed")
check(auto_sync.last_status(CO2, FY)["ok"], "auto-sync: result saved for the Overview")
_lk = auto_sync._lock_path(); _lk.write_text("x")
check(auto_sync.run_all(today=_date(2025, 6, 15)) == [], "auto-sync: never two runs at once")
_lk.unlink()
tx.is_running = lambda timeout=5: False
res2 = auto_sync.run_all(today=_date(2025, 6, 15))
check(all(not s_["ok"] and "not answering" in s_["message"] for s_ in res2),
      "auto-sync: Tally closed is reported for every company")
tx.is_running = lambda timeout=5: True
check(any(auto_sync.log_dir().glob("auto_sync_*.log")), "auto-sync: log file written")
# Up to: end of last month / fixed date (start always 1-April)
check(auto_sync.upto_date({"mode": "last_month_end"}, _date(2025, 6, 15)) == _date(2025, 5, 31)
      and auto_sync.upto_date({"mode": "fixed", "date": "2025-04-20"}, _date(2025, 6, 15)) == _date(2025, 4, 20)
      and auto_sync.upto_date({"mode": "today"}, _date(2025, 6, 15)) == _date(2025, 6, 15),
      "auto-sync: up-to rules (today / end of last month / fixed date)")
auto_sync.save_settings({"companies": [CO2], "times": ["02:00"], "rerun_scrutiny": False,
                         "upto": {CO2: {"mode": "last_month_end"}}})
r3 = auto_sync.run_all(today=_date(2025, 6, 15))[0]
check(r3["ok"] and company_info.get_data_period(CO2, FY)[1] == _date(2025, 5, 31),
      "auto-sync: 'end of last month' syncs up to 31-May on 15-Jun")
auto_sync.save_settings({"companies": [CO2], "times": ["02:00"], "rerun_scrutiny": False,
                         "upto": {CO2: {"mode": "fixed", "date": "2026-08-31"}}})
r4 = auto_sync.run_all(today=_date(2025, 6, 15))[0]
check(r4["ok"] and company_info.get_data_period(CO2, FY)[1] == _date(2026, 3, 31)
      and "outside" in r4["message"],
      "auto-sync: fixed date outside the year is clipped to 31-Mar with a warning")

shutil.rmtree(TMP, ignore_errors=True)
print("ALL PASSED" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
