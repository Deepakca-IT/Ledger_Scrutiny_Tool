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

from streamlit.testing.v1 import AppTest
fails = 0
at = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=120)
at.run()
assert CO in at.selectbox(key="selected_company").options
assert all(o in ("", CO) for o in at.selectbox(key="selected_company").options)
at.selectbox(key="selected_company").select(CO).run()
pages = ["overview", "extract", "analysis", "tdsrules", "scrutiny", "viewer", "related", "contra", "msme", "clause44"]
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

# Group concern: "All branches at once" lists the open companies; untick the group one.
from engines import extract_engine
calls = []
extract_engine.main_multi = lambda co, fy, picks, replace_existing=True: (
    calls.append(picks) or {"seconds": 1.0, "warnings": [],
                            "branches": [(p, p, 10, 5) for p in picks]})
fs_engine.set_is_group(CO, True)
at.session_state["tally_connected"] = True
at.session_state["tally_info"] = {"companies": ["Grp (25-26)", "Grp, East", "Grp, West"]}
at.session_state["nav_page"] = "extract"
at.run()
at.multiselect(key="multi_companies").set_value(["Grp, East", "Grp, West"]).run()
at.button(key="btn_extract_multi").click().run()
ex = [e.message for e in at.exception]
fails += bool(ex)
ok_multi = calls == [["Grp, East", "Grp, West"]] and not ex
fails += not ok_multi
print(f"group concern multi-extract: {'OK' if ok_multi else (calls, ex)}")
at.session_state["nav_page"] = "msme"
at.run()
ex = [e.message for e in at.exception]
fails += bool(ex)
print(f"group concern msme page: {'OK' if not ex else ex}")
sys.exit(1 if fails else 0)
