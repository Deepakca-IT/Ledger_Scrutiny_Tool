"""Offline smoke test using made-up data only. Run: python -B tests/smoke_test.py

All app data is redirected to a temporary folder before any engine is imported,
so real company data is never read or written. Tally is not needed.
"""
import os, sys, tempfile, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
TMP = pathlib.Path(tempfile.mkdtemp(prefix="lstool_test_"))
os.environ["USERPROFILE"] = str(TMP)
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
import paths
paths._LOCATION_FILE = TMP / "data_location.json"
paths.LSTOOL_ROOT = TMP / "LSTool"
paths.BASE = paths.LSTOOL_ROOT / "data"
paths.SYSTEM_SECTIONS = paths.BASE / "system_sections.json"
paths.WORD_RULES = paths.BASE / "word_rules.json"

import pandas as pd
CO, FY = "Sample Traders", "2025-26"
paths.ensure_year(CO, FY)
import fs_engine, streamlit
assert str(TMP) in str(fs_engine.BASE_DATA_DIR)
PAN = "AAAAA0000A"
# Extraction writes $_PartyGSTIN1; set LSTOOL_TEST_GSTIN_COL=$PartyGSTIN1 for older files.
GSTIN_COL = os.environ.get("LSTOOL_TEST_GSTIN_COL", "$_PartyGSTIN1")
pd.DataFrame([
    # name, primary group, parent, opening, closing, prev, gstin, pan, nature, gp
    ["Supplier One", "Sundry Creditors", "Sundry Creditors", 0, 59000, 0, "33AAAAA0000A1Z5", PAN, "BS", 0],
    ["Supplier Debit", "Sundry Creditors", "Sundry Creditors", 0, -5000, 0, "", "", "BS", 0],
    ["Old Deposit", "Deposits (Asset)", "Deposits (Asset)", -1000, -1000, -1000, "", "", "BS", 0],
    ["Office Rent", "Indirect Expenses", "Indirect Expenses", 0, -50000, 0, "", "", "PL", 0],
    ["Cash", "Cash-in-hand", "Cash-in-hand", -20000, -5000, -20000, "", "", "BS", 0],
], columns=["$Name", "$_PrimaryGroup", "$Parent", "$OpeningBalance", "$ClosingBalance",
            "$_PrevYearBalance", GSTIN_COL, "$PAN", "$Nature_Led", "$GP"]
).to_csv(paths.extracted_dir(CO, FY) / "HO_MasterData.csv", index=False)
cols = ["$VoucherNumber", "$Supplier_VchNo", "$VoucherId", "$Date", "$VoucherTypeName",
        "$VchTypeParent", "$Particulars", "$Amount", "$Led_Parent", "$Led_Group",
        "$Led_BaseGroup", "$Party_LedName", "$Led_GSTIN", "$Led_PAN", "$Party_Flag"]
def v(no, d, typ, led, amt, grp, party):
    return [no, "", no, d, typ, typ, led, amt, grp, grp, grp, party, "", PAN, ""]
pd.DataFrame([
    v("1", "2025-04-05", "Journal", "Office Rent", -50000, "Indirect Expenses", "Supplier One"),
    v("1", "2025-04-05", "Journal", "Supplier One", 50000, "Sundry Creditors", "Supplier One"),
    v("2", "2025-05-05", "Payment", "Supplier One", -15000, "Sundry Creditors", "Supplier One"),
    ["3", "", "3", "2025-06-01", "Payment", "Payment", None, None, None, None, None, None, None, None, ""],
    v("2", "2025-05-05", "Payment", "Cash", 15000, "Cash-in-hand", "Supplier One"),
], columns=cols).to_csv(paths.extracted_dir(CO, FY) / "HO_Transactions.csv", index=False)

from engines import consolidate_engine, ls_runner
consolidate_engine.main(CO, FY)
res = ls_runner.run_ls_for_company(CO, FY)
rep = paths.analysis_dir(CO, FY) / "Ledger_Scrutiny_Report.xlsx"
print("scrutiny:", res.get("status"))
assert rep.exists()
sheets = pd.read_excel(rep, sheet_name=None, header=None)
same = sheets["Same_Opening_Closing"].astype(str)
assert same.apply(lambda c: c.str.contains("Old Deposit")).any().any()
nogst = sheets["Suppliers_No_GST"].astype(str)
has = lambda n: bool(nogst.apply(lambda c: c.str.contains(n)).any().any())
assert has("Supplier Debit") and not has("Supplier One")
import clause44_engine, msme_engine
c44 = clause44_engine.compute(CO, FY)
assert c44["summary"]["not_registered"] == 0 and c44["summary"]["total"] == 50000
cr = msme_engine.creditors_with_credit_balance(CO, FY)
assert cr.loc[cr["Party"] == "Supplier One", "GSTIN"].iloc[0] == "33AAAAA0000A1Z5"
from master_columns import unify_gstin
mix = unify_gstin(pd.DataFrame({"$PartyGSTIN1": ["OLD", "OLD2"], "$_PartyGSTIN1": ["NEW", None]}))
assert list(mix["$PartyGSTIN1"]) == ["NEW", "OLD2"] and "$_PartyGSTIN1" not in mix
print("report sheets:", len(sheets))

# Report period (internal audits): openings move to the period start, vouchers
# are limited to it, and the opening-balance check is skipped mid-year.
from datetime import date
import company_info
from engines.ls_engine import LSEngine
_cd = paths.consolidated_dir(CO, FY)
_txn = [str(f) for f in sorted(_cd.glob("Transactions_*.csv"))]
_py = TMP / "py_master.csv"
pd.DataFrame({"$Name": ["Old Deposit"], "$_PrimaryGroup": ["Deposits (Asset)"],
              "$ClosingBalance": [-999], "$Nature_Led": ["BS"]}).to_csv(_py, index=False)


def _run(period):
    e = LSEngine(_cd / "Conso_MasterData.csv", _txn, prev_year_path=_py,
                 period=period, fy_start=date(2025, 4, 1))
    e.load_inputs()
    return e.run_scrutiny()


_full = _run(None)
_part = _run((date(2025, 5, 1), date(2025, 6, 30)))
_e = LSEngine(_cd / "Conso_MasterData.csv", _txn, period=(date(2025, 5, 1), date(2025, 6, 30)),
              fy_start=date(2025, 4, 1))
_e.load_inputs()
_d, _t = _e._apply_period(_e.master_df.assign(**{"$_PrimaryGroup": _e.master_df["$_PrimaryGroup"].str.lower()}),
                          _e.ledgerview_df)
_sup = float(_d.loc[_d["$Name"] == "Supplier One", "$OpeningBalance"].iloc[0])
_dates = pd.to_datetime(_t["$Date"], errors="coerce").dropna()
assert _sup == 50000, _sup                          # 0 opening + April's 50,000
assert _dates.min() >= pd.Timestamp("2025-05-01")   # April vouchers left out
assert "Opening_Balance_Mismatch" in _full and "Opening_Balance_Mismatch" not in _part
print("report period scrutiny: OK")

# The app's route (run_ls_engine) must pass the period and stock to the engine.
from engines import ls_engine as _lse
_seen = {}
_orig = _lse.LSEngine._apply_period
_lse.LSEngine._apply_period = lambda self, d_, t_: (_seen.setdefault("p", self.period), _orig(self, d_, t_))[1]
_lse.run_ls_engine(_cd / "Conso_MasterData.csv", _txn, period=(date(2025, 5, 1), date(2025, 6, 30)),
                   fy_start=date(2025, 4, 1))
_lse.LSEngine._apply_period = _orig
assert _seen.get("p") == (date(2025, 5, 1), date(2025, 6, 30)), _seen
print("report period reaches the engine: OK")

# Closing stock not updated: maintained ledgers only; blank amount = not updated;
# any day of the month counts; months not yet ended are not expected.
_m3 = pd.DataFrame({"$Name": ["RM", "FG", "Unused"], "$_PrimaryGroup": ["Stock-in-Hand"] * 3,
                    "$OpeningBalance": [-100.0, 0.0, 0.0]})
_s3 = pd.DataFrame({"LedName": ["RM", "RM", "RM", "FG"],
                    "StockDate": ["2025-04-15", "2025-05-31", "2025-06-30", "2025-07-31"],
                    "StockAmount": [-110.0, None, -130.0, -5.0]})
_e3 = LSEngine(_cd / "Conso_MasterData.csv", period=(date(2025, 4, 1), date(2025, 7, 20)),
               fy_start=date(2025, 4, 1), stock_df=_s3)
_e3.master_df = _m3
_r3 = _e3._stock_not_updated().set_index("Stock Ledger")
assert set(_r3.index) == {"RM", "FG"}, _r3                       # "Unused" skipped
assert _r3.loc["RM", "Months Not Updated"] == "May-25", _r3      # blank May; Apr (15th) counts
assert _r3.loc["FG", "Months Not Updated"] == "Apr-25, May-25, Jun-25"   # Jul not ended yet
assert _r3.loc["FG", "Last Updated On"] == "(opening)" and _r3.loc["FG", "Last Value"] == 0.0
print("closing stock not updated check: OK")

# Period helpers: part-year data, default report period = all extracted months.
company_info.save_data_period(CO, FY, date(2025, 4, 1), date(2025, 11, 30))
assert not company_info.is_full_year(CO, FY)
assert company_info.data_months(CO, FY)[-1] == "2025-11"
assert company_info.get_report_period(CO, FY) == (date(2025, 4, 1), date(2025, 11, 30))
company_info.save_report_period(CO, FY, "2025-08", "2025-11")
assert company_info.get_report_period(CO, FY) == (date(2025, 8, 1), date(2025, 11, 30))
company_info.save_report_period(CO, FY, "2025-04", "2025-11")
print("period helpers: OK")

# Group company starts unticked (by name); the last ticked choice is remembered.
_av = ["Grp (2025-26) Group", "Grp, East", "Grp, West"]
assert company_info.default_company_selection(CO, FY, _av) == ["Grp, East", "Grp, West"]
company_info.save_company_selection(CO, FY, ["Grp, East"])
assert company_info.default_company_selection(CO, FY, _av) == ["Grp, East"]
assert company_info.default_company_selection(CO, FY, ["Other Co"]) == ["Other Co"]
paths.config_path(CO, FY, "tally_companies.json").unlink()
print("company default selection: OK")

# Analysis without Winman = the same reports as an empty Winman template.
import io, openpyxl, shutil, time
import tds_engine, viewer_engine, web_common, web_pages  # noqa: F401
CW = "Winman Test Co"
paths.ensure_year(CW, FY)
pd.DataFrame([
    v("1", "2025-04-05", "Journal", "Audit Fees", -50000, "Indirect Expenses", "Supplier One"),
    v("1", "2025-04-05", "Journal", "TDS on Fees", 5000, "Duties & Taxes", "Supplier One"),
    v("1", "2025-04-05", "Journal", "Supplier One", 45000, "Sundry Creditors", "Supplier One"),
    v("2", "2025-05-05", "Purchase", "Purchases", -9000, "Purchase Accounts", "Supplier One"),
    v("2", "2025-05-05", "Purchase", "Supplier One", 9000, "Sundry Creditors", "Supplier One"),
], columns=cols).to_csv(paths.extracted_dir(CW, FY) / "HO_Transactions.csv", index=False)
(paths.extracted_dir(CW, FY) / "HO_MasterData.csv").write_bytes(
    (paths.extracted_dir(CO, FY) / "HO_MasterData.csv").read_bytes())
consolidate_engine.main(CW, FY)
wb = openpyxl.load_workbook(io.BytesIO(tds_engine.create_winman_template()))
wb["Deduction"].delete_rows(5)
empty = TMP / "empty_winman.xlsx"; wb.save(empty)
trans = [str(x) for x in paths.consolidated_dir(CW, FY).glob("Transactions_*.csv")]
def run_an(**kw):
    before = set(paths.analysis_dir(CW, FY).glob("TDS_*.xlsx"))
    tds_engine.main(["Final_Merged_Report", "Purchase_Analysis", "Sales_Analysis"], trans, company_name=CW, fy=FY,
                    selected_expenses=["Audit Fees"], selected_tds_ledgers=["TDS on Fees"], **kw)
    time.sleep(1.1)             # the file name carries the second
    return (set(paths.analysis_dir(CW, FY).glob("TDS_*.xlsx")) - before).pop()
a_x, b_x = run_an(winman_file=str(empty)), run_an(winman_file=None, without_winman=True)
a_s, b_s = (pd.read_excel(x, sheet_name=None, header=None) for x in (a_x, b_x))
assert list(a_s) == list(b_s)
for k in a_s:
    pd.testing.assert_frame_equal(a_s[k], b_s[k], check_dtype=False)
assert not viewer_engine.has_winman(CW, FY, b_x.name)
c_x = TMP / "one_winman.xlsx"; c_x.write_bytes(tds_engine.create_winman_template())
c_x = run_an(winman_file=str(c_x))
assert viewer_engine.has_winman(CW, FY, c_x.name)
try:
    tds_engine.main(["Final_Merged_Report"], trans, None, company_name=CW, fy=FY)
    raise SystemExit("a TDS run with no file and no choice must stop")
except ValueError:
    pass
exp = viewer_engine.load_all(CW, FY, b_x.name)["expense"]
assert len(exp) == 1 and exp["TDS Winman"].sum() == 0 and abs(exp["TDS Books"].sum()) == 5000, exp
web_pages.run_analysis({"company": CW, "fy": FY, "reports": ["tds"], "no_winman": True}, None)
try:
    web_pages.run_analysis({"company": CW, "fy": FY, "reports": ["tds"]}, None)
    raise SystemExit("the page must ask for the Winman file")
except web_common.UserError as e:
    assert "Winman" in str(e)
shutil.rmtree(paths.BASE / CW)
print("analysis without Winman: OK")

# Excel of the rows shown in a table (any screen)
import io as _io, openpyxl as _ox, datetime as _dt
_d = web_common.API["grid_xlsx"]({
    "title": "Opening: A/B [x]", "company": "Demo", "about": [["Rows", "2 of 9 (part of the report)"], ["Search", "=x"]],
    "columns": [{"label": "Party", "kind": "text", "width": 200}, {"label": "Date", "kind": "date"},
                {"label": "Amount", "kind": "money"}, {"label": "GP", "kind": "pct"}],
    "rows": [["=Equal Traders", "2025-04-05", -1234567.5, 12.5], ["B\x01", "", None, None]],
    "total": ["Total of rows shown", "", -1234567.5, ""]})
_wb = _ox.load_workbook(_io.BytesIO(_d.data))
_ws = _wb.worksheets[0]
assert [c.value for c in _ws[2]] == ["=Equal Traders", _dt.datetime(2025, 4, 5), -1234567.5, 12.5], [c.value for c in _ws[2]]
assert _ws["A2"].data_type == "s" and _ws["A3"].value == "B" and _ws["A4"].value == "Total of rows shown"
assert _ws.auto_filter.ref == "A1:D3" and _wb["About"]["B1"].value.startswith("2 of 9") and _wb["About"]["B2"].data_type == "s"
assert _d.name == "Opening_A_B_[x]_rows_shown_Demo.xlsx", _d.name
print("Excel of rows shown: OK")

from streamlit.testing.v1 import AppTest
fails = 0
at = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=120)
at.run()
assert CO in at.selectbox(key="selected_company").options
assert all(o in ("", CO) for o in at.selectbox(key="selected_company").options)
at.selectbox(key="selected_company").select(CO).run()
pages = ["overview", "dashboards", "extract", "analysis", "tdsrules", "scrutiny", "viewer", "related", "contra", "msme", "clause44"]
for p in pages:
    at.session_state["nav_page"] = p
    at.run()
    ex = [e.message for e in at.exception]
    fails += bool(ex)
    print(f"page {p}: {'OK' if not ex else ex}")
print("company shown:", at.selectbox(key="selected_company").value)
assert at.selectbox(key="selected_company").value == CO

# Overview: scrutiny counted from the report, next step suggested.
import overview_engine
ov = overview_engine.status(CO, FY, False)
sc = next(s for s in ov["steps"] if s["key"] == "scrutiny")
ov_ok = (sc["done"] and any(n == "Same_Opening_Closing" and k > 0 for n, k in sc["counts"])
         and ov["next"] is not None and ov["next"]["key"] in ("analysis", "tdsrules"))
fails += not ov_ok
print(f"overview status: {'OK' if ov_ok else ov}")

# Dashboards: month-wise stock (as entered on the stock ledger) moves gross profit.
import dashboard_engine as de
L = de.load_lines(CO, FY)
gp0 = de.pl_monthly(L, FY).loc["Gross profit", "2025-04"]
pd.DataFrame({"LedName": ["Closing Stock"] * 2, "StockDate": ["2025-04-30", "2025-05-31"],
              "StockAmount": [-1500, -1200]}).to_csv(paths.extracted_dir(CO, FY) / "HO_Stock.csv", index=False)
stk = de.load_stock(CO, FY)
pl = de.pl_monthly(L, FY, stk, opening_stock=1000)
st_ok = (stk.get("2025-04") == 1500 and stk.get("2025-06") == 1200
         and round(pl.loc["Gross profit", "2025-04"] - gp0, 2) == 500
         and pl.loc["Opening stock", "Year"] == 1000 and pl.loc["Closing stock", "Year"] == 1200)
fails += not st_ok
print(f"dashboard stock: {'OK' if st_ok else (stk, pl)}")
(paths.extracted_dir(CO, FY) / "HO_Stock.csv").unlink()

# Tally's P&L layout: Direct Incomes and custom gross-profit groups (e.g. branch
# transfers, one NET line) above GP; stock carries its opening until first entry.
_L2 = pd.DataFrame({"Month": ["2025-04"] * 4, "Amount": [1000.0, -600.0, 50.0, 25.0],
                    "$Led_BaseGroup": ["Sales Accounts", "Purchase Accounts", "Direct Incomes",
                                       "Goods Branch Transferred A/c."]})
_M2 = pd.DataFrame({"$_PrimaryGroup": ["Goods Branch Transferred A/c.", "Sales Accounts"],
                    "$Nature_Led": ["PL", "PL"], "$GP": [1, 1]})
_c2 = de.custom_groups(_M2)
_p2 = de.pl_monthly(_L2, FY, None, 0.0, _c2)
assert _c2 == {"Goods Branch Transferred A/c.": "trading"}
assert _p2.loc["Gross profit", "2025-04"] == 1000 - 600 + 50 + 25, _p2
assert list(_p2.index).index("Goods Branch Transferred A/c.") < list(_p2.index).index("Gross profit")
pd.DataFrame({"$Name": ["Closing Stock"], "$_PrimaryGroup": ["Stock-in-Hand"],
              "$OpeningBalance": [-800.0]}).to_csv(paths.extracted_dir(CO, FY) / "STK_MasterData.csv", index=False)
pd.DataFrame({"LedName": ["Closing Stock"] * 2, "StockDate": ["2025-05-31", "2025-06-30"],
              "StockAmount": [-900.0, None]}).to_csv(paths.extracted_dir(CO, FY) / "STK_Stock.csv", index=False)
_s2 = de.load_stock(CO, FY, "STK")
assert (_s2["2025-04"], _s2["2025-05"], _s2["2025-06"]) == (800.0, 900.0, 900.0), _s2
for _f in ("STK_MasterData.csv", "STK_Stock.csv"):
    (paths.extracted_dir(CO, FY) / _f).unlink()
print("dashboard P&L layout + stock carry: OK")

# The overview page must refresh after a step runs (it is cached).
import time, company_info
at.session_state["nav_page"] = "overview"
at.run()
txt = lambda: " ".join(m.value for m in at.markdown) + " ".join(i.value for i in at.info)
before = "3 report(s)" not in txt()
time.sleep(1.1)
company_info.save_analysis_info(CO, FY, ["A", "B", "C"])
at.run()
ov_fresh = before and "3 report(s)" in txt()
fails += not ov_fresh
print(f"overview refreshes after a step: {'OK' if ov_fresh else 'STALE'}")

# Entity type: blank by default (no false "Partnership Firm"), shown once chosen.
top = lambda: " ".join(m.value for m in at.markdown)
assert fs_engine.get_entity_type(CO) == "" and "Partnership Firm" not in top()
fs_engine.set_entity_type(CO, "Private Limited Company")
at.run()
et_ok = "Private Limited Company" in top() and not at.exception
fails += not et_ok
print(f"entity type label: {'OK' if et_ok else 'missing'}")

# Group concern: list the open companies; the group company starts unticked (Tally faked).
from engines import extract_engine
fs_engine.set_is_group(CO, True)
at.session_state["nav_page"] = "extract"
at.run()
from engines import tally_xml
xcalls = []
tally_xml.list_companies = lambda: ["Grp (25-26) Group", "Grp, East", "Grp, West"]
extract_engine.main_xml = lambda co, fy, picks, concern_type="", replace_existing=True, \
    progress=None, days=None, upto=None: (xcalls.append((picks, concern_type)) or {
        "seconds": 1.0, "warnings": [], "branches": [(p_, p_, 10, 5) for p_ in picks]})
at.button(key="btn_xml_list").click().run()
_xdef_ok = at.multiselect(key="xml_pick_multi").value == ["Grp, East", "Grp, West"]
at.button(key="btn_extract_xml").click().run()
ex = [e.message for e in at.exception]
ok_xml = xcalls == [(["Grp, East", "Grp, West"], "Group Concern")] and not ex and _xdef_ok
fails += not ok_xml
print(f"group concern XML extract: {'OK' if ok_xml else (xcalls, ex)}")
at.session_state["nav_page"] = "msme"
at.run()
ex = [e.message for e in at.exception]
fails += bool(ex)
print(f"group concern msme page: {'OK' if not ex else ex}")
# Auto-sync dialog opens and shows the per-company "Up to" table.
import auto_sync
auto_sync.save_settings({"companies": [CO], "times": ["02:00"], "rerun_scrutiny": False,
                         "upto": {CO: {"mode": "last_month_end"}}})
at.button(key="btn_auto_sync").click().run()
fails += bool(at.exception)
print(f"auto-sync dialog: {'OK' if not at.exception else [e.message for e in at.exception]}")
auto_sync.settings_path().unlink()

# Part-year data: Report period selector in the top bar; MSME is full-year only.
at.session_state["nav_page"] = "msme"
at.run()
_rp_ok = (any(s.key and s.key.startswith("rp_from_") for s in at.selectbox)
          and any("Full year only" in i.value for i in at.info) and not at.exception)
fails += not _rp_ok
print(f"part-year UI (report period, MSME full year only): {'OK' if _rp_ok else 'FAIL'}")
(paths.config_path(CO, FY, "data_period.json")).unlink()
sys.exit(1 if fails else 0)
