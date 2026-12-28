"""Offline test of the Tally extraction (XML) + consolidation + auto-sync.

Run: python\\python.exe -B tests\\multi_extract_test.py
A fake Tally XML server returns made-up data for three loaded companies: two branches
and a group company that repeats branch A. Everything happens in a temp folder.
"""
import os, shutil, sys, tempfile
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
SHIFT = {}                          # company -> its vouchers are this many years later
DATA = {A: "A", B: "B", G: "A"}     # the group company repeats branch A

ok = True


def check(cond, msg):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + msg)


# Fake Tally XML server
import re as _re  # noqa: E402
from datetime import datetime  # noqa: E402
from html import unescape as html_unescape  # noqa: E402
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
            d = d.replace(year=d.year + SHIFT.get(co, 0))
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


tx.post = fake_post
tx.is_running = lambda timeout=5: True
check(tx.list_companies() == list(DATA), "company list parsed")


CO, FY = "Test Group", "2025-26"
xd = paths.extracted_dir(CO, FY)
xd.mkdir(parents=True, exist_ok=True)
# Left-overs: an old one-at-a-time branch, and a previous-year master that must stay.
(xd / "Old_Branch_Transactions.csv").write_text("x\n")
(xd / "Old_Branch_MasterData.csv").write_text("x\n")
pd.DataFrame(led_rows("A"), columns=['$Name', '$_PrimaryGroup', '$Parent', '$OpeningBalance',
             '$ClosingBalance', '$_PrevYearBalance', '$_PartyGSTIN1', '$PAN']).to_csv(
    xd / f"PrevYear_{ee.branch_file_stem(A)}_MasterData.csv", index=False)

# 0. Vouchers without a party name (journals): one party is filled in, one expense against two
# parties is split by amount, several expenses are marked for checking.
def _jv(vid, *legs):
    return [[vid, "", vid, "2025-06-01", "Journal", "Journal", n, amt, g, g, g, "", "", ""] for n, g, amt in legs]


_j = pd.DataFrame(_jv("91", ("Rent", "Indirect Expenses", -100.0), ("Ram", "Sundry Creditors", 100.0))
                  + _jv("92", ("Rent", "Indirect Expenses", -300.0), ("Ram", "Sundry Creditors", 100.0),
                        ("Raj", "Sundry Creditors", 200.0))
                  + _jv("93", ("Rent", "Indirect Expenses", -50.0), ("Fees", "Indirect Expenses", -50.0),
                        ("Ram", "Sundry Creditors", 40.0), ("Raj", "Sundry Creditors", 60.0)), columns=TXN)
_d = ee.derive_party_ledger(_j, {"Ram": {"$PAN": "ABCDE1234F"}})
_v = {k: g for k, g in _d.groupby("$VoucherId")}
check(set(_v["91"]["$Party_LedName"]) == {"Ram"} and set(_v["91"]["$Party_Flag"]) == {"DERIVED"}, "blank party: single party filled in")
_s = _v["92"][_v["92"]["$Particulars"] == "Rent"]
check(dict(zip(_s["$Party_LedName"], _s["$Amount"].abs())) == {"Ram": 100.0, "Raj": 200.0}, "blank party: expense split over two parties")
check(set(_v["93"]["$Party_Flag"]) == {"AMBIGUOUS"}, "blank party: several expenses marked for checking")

# 1. Group company ticked by mistake -> warning
r = ee.main_xml(CO, FY, [A, B, G], "Group Concern", replace_existing=False)
check(len(r["branches"]) == 3 and any("same vouchers" in w for w in r["warnings"]),
      "group company ticked -> duplicate warning")

# 2. Proper run: two branches, old branch files replaced, previous year kept
r = ee.main_xml(CO, FY, [A, B], "Group Concern")
check(not r["warnings"] and [b[2] for b in r["branches"]] == [4, 4], "two branches, 4 lines each")
names = sorted(p.name for p in xd.iterdir())
check("Old_Branch_Transactions.csv" not in names and "Old_Branch_MasterData.csv" not in names
      and f"PrevYear_{ee.branch_file_stem(A)}_MasterData.csv" in names,
      "old branch files removed, previous-year file kept")

# 3. Signs, dates and masters as saved
xa = pd.read_csv(xd / f"{ee.branch_file_stem(A)}_Transactions.csv")
xm = pd.read_csv(xd / f"{ee.branch_file_stem(A)}_MasterData.csv")
check(xa["$Amount"].tolist() == [-5000.0, 5000.0, 11800.0, -11800.0]
      and xa["$Date"].tolist() == ["2025-04-10"] * 2 + ["2025-05-01"] * 2, "signs and dates kept")
check(xm["$ClosingBalance"].tolist() == [-5000.0, 25000.0, 11800.0, -11800.0, -1000.0]
      and xm["$Nature_Led"].tolist() == ["PL", "BS", "BS", "PL", "BS"], "ledger master kept")
one = "Test Single"
paths.ensure_year(one, FY)
ee.main_xml(one, FY, [B], "Single Company")
check((paths.consolidated_dir(one, FY) / "Transactions_1.csv").exists()
      and (paths.consolidated_dir(one, FY) / "Conso_MasterData.csv").exists(),
      "single company written straight to consolidated")

# 4. Consolidation keeps the full branch names and ignores the previous year
ce.main(CO, FY)
cd = paths.consolidated_dir(CO, FY)
ct = pd.concat(pd.read_csv(p) for p in cd.glob("Transactions_*.csv"))
cm = pd.read_csv(cd / "Conso_MasterData.csv")
want = {A, B}
check(set(ct["Branch"]) == want, f"consolidated branches = {sorted(set(ct['Branch']))}")
check(set(cm["Branch"]) == want and len(cm) == 10, "consolidated master: 2 branches, no previous year")

# 4a. The extraction page joins the branches of a group by itself
import web_common, web_pages  # noqa: E402,E401
G2 = "Test Join Group"
paths.ensure_year(G2, FY)
web_pages.fs_engine.set_is_group(G2, True)
at_, say = {"company": G2, "fy": FY}, lambda *a: None
run_ = {**at_, "pick": [A, B], "replace": True, "upto": "2026-03-31"}
r = web_pages.extract_xml(run_, say)
gc = paths.consolidated_dir(G2, FY)
check(r["ok"] and "Joined 2 branches" in r["next"] and not web_pages.extract_page(at_)["join"]
      and set(pd.read_csv(gc / "Conso_MasterData.csv")["Branch"]) == {A, B}, "group: joined right after extraction")
_main, ce.main = ce.main, lambda *a: (_ for _ in ()).throw(PermissionError("file open in Excel"))
import time as _t; _t.sleep(0.05)  # noqa: E402,E702
r = web_pages.extract_xml(run_, say)
ce.main = _main
check(not r["ok"] and "could not be joined" in r["warnings"][-1] and web_pages.extract_page(at_)["join"],
      "group: a failed join is told and offered again")
check(web_pages.consolidate(at_, say)["ok"] and not web_pages.extract_page(at_)["join"], "group: joined on request")
r = web_pages.extract_xml({"company": one, "fy": FY, "pick": [B], "upto": "2026-03-31"}, say)
check(r["ok"] and not r.get("next") and not web_pages.extract_page({"company": one, "fy": FY})["join"],
      "single company: nothing to join")
shutil.rmtree(paths.BASE / G2)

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

# 5. MSME next-year verification: next year's companies, 1-Apr up to the chosen date
from datetime import date as _d  # noqa: E402
import company_info  # noqa: E402
import msme_engine  # noqa: E402
A27, B27 = A.replace("2025-26", "2026-27"), B.replace("2025-26", "2026-27")
DATA.update({A27: "A", B27: "B"}); SHIFT.update({A27: 1, B27: 1})
md = paths.msme_dir(CO, FY)
md.mkdir(parents=True, exist_ok=True)
(md / "msme_verify_Old.csv").write_text("x\n")
r = ee.extract_msme_verify(CO, FY, [A], _d(2026, 5, 15), "Group Concern")
check(not r["branches"] and r["warnings"] and (md / "msme_verify_Old.csv").exists(),
      "MSME verify: this year's company has nothing next year -> warned, old file kept")
r = ee.extract_msme_verify(CO, FY, [A27, B27], _d(2026, 5, 15), "Group Concern")
check([n for _, n in r["branches"]] == [1, 1] and not r["warnings"],
      "MSME verify: 1 creditor line per branch")
check(sorted(p.name for p in md.glob("msme_verify*.csv"))
      == sorted(f"msme_verify_{ee.branch_file_stem(c)}.csv" for c in (A27, B27)),
      "MSME verify: one file per branch, old file removed")
vt = msme_engine.load_verify_txn(CO, FY)
check(set(vt["Branch"]) == {A27, B27} and set(vt["$Date"]) == {"2026-05-01"},
      "MSME verify files read back with branch names and next-year dates")
r = ee.extract_msme_verify(one, FY, [B27], _d(2026, 4, 30), "Single Company")
check([n for _, n in r["branches"]] == [0]
      and [p.name for p in paths.msme_dir(one, FY).glob("*.csv")] == ["msme_verify.csv"],
      "MSME verify: single company, dates after the chosen date not read")

# 6. Last year's closing balances for the opening balance check
A25, B25 = A.replace("2025-26", "2024-25"), B.replace("2025-26", "2024-25")
DATA.update({A25: "A", B25: "B"}); SHIFT.update({A25: -1, B25: -1})
r = ee.extract_prev_year(CO, FY, [A25, B25], "Group Concern")
prev = sorted(p.name for p in xd.glob("PrevYear_*"))
check(not r["warnings"] and prev == sorted(f"PrevYear_{ee.branch_file_stem(c)}_MasterData.csv" for c in (A, B)),
      "last year: matched to this year's branches by name without the year")
r = ee.extract_prev_year(CO, FY, [A], "Group Concern")
check(not r["branches"] and "no vouchers in 2024-25" in r["warnings"][0]
      and len(list(xd.glob("PrevYear_*"))) == 2,
      "last year: a company starting this year is refused, earlier files kept")
r = ee.extract_prev_year(one, FY, [B25], "Single Company")
check((paths.extracted_dir(one, FY) / "PrevYear_Test_Single_MasterData.csv").exists(),
      "last year: single company saved")
from engines.ls_runner import run_ls_for_company  # noqa: E402
run_ls_for_company(CO, FY)
ob = pd.read_excel(paths.analysis_dir(CO, FY) / "Ledger_Scrutiny_Report.xlsx", sheet_name=None, header=None)
ob = next((v for k, v in ob.items() if k.startswith("Opening_Balance")), None)
check(ob is not None and ob.astype(str).apply(lambda x: x.str.contains("A Bank")).any().any(),
      "opening balance check: A Bank 25,000 closing vs 20,000 opening is reported")
company_info.save_company_selection(CO, FY, [A, B])
check(company_info.default_companies_other_year(CO, FY, list(DATA), "2026-27") == [A27, B27]
      and company_info.default_companies_other_year(CO, FY, [A, B, G], "2024-25") == [A, B],
      "last / next year: the right companies are pre-ticked")
f = ee.extract_nce_master(CO, FY, A, branch=True)
check("Branch" in pd.read_csv(f).columns and ee.consolidate_nce_master(CO, FY) == (1, 5),
      "NCE master: branch saved and consolidated")

# 6b. Analysis page: default TDS / GST ledgers
L = ["TDS Payable - 194C", "Commission-TDS5%", "TCS on Scrap", "Input CGST 9%", "GST Payable",
     "Professional Tax", "Cess"]
O = {"tds_ledgers": L, "gst_ledgers": L, "party_names": []}
F0 = "Fresh Co"
paths.ensure_year(F0, FY)
check(company_info.effective_tax_selection(F0, FY, O)[:2] == (L[:3], L[3:5]),
      "fresh company: GST word to GST, TDS / TCS words to TDS, others left out")
check(company_info.default_tax_ledgers(["Input GST TDS on CGST", "TDS on Rent"]) ==
      (["TDS on Rent"], ["Input GST TDS on CGST"]), "a ledger with both words goes to GST")
company_info.save_tds_selection(F0, FY, L)
check(company_info.effective_tax_selection(F0, FY, O)[0] == L[:3],
      "an old automatic 'every ledger' list is not taken as a choice")
company_info.save_tds_selection(F0, FY, L[:4]); company_info.save_gst_selection(F0, FY, L[3:])
company_info.save_selection_seen(F0, FY, {"tds": L, "gst": L})
check(company_info.effective_tax_selection(F0, FY, O)[:2] == (L[:4], L[4:]),
      "a ledger included for TDS is not in GST")
company_info.save_gst_selection(F0, FY, [])
check(company_info.effective_tax_selection(F0, FY, O)[1] == [], "a saved empty GST list stays empty")

CO2 = "Test Group XML"
paths.ensure_year(CO2, FY)
ee.main_xml(CO2, FY, [A, B], "Group Concern")

# 7. Auto-sync (scheduled job) against the same fake XML Tally
import auto_sync  # noqa: E402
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
