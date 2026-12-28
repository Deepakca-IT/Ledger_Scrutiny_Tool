"""Audited Opening Check on made-up data. Run: python\\python.exe -B tests\\audited_opening_test.py

Writes a small Black Horse style workbook (.xlsx and .xlsb) and Tally ledger files in a
temp folder. No real file, Tally or network is used.
"""
import base64, io, os, shutil, struct, sys, tempfile, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="lstool_open_"))
os.environ["USERPROFILE"] = str(TMP)
sys.path.insert(0, str(ROOT))
import paths  # noqa: E402
paths._LOCATION_FILE = TMP / "none.json"
paths.LSTOOL_ROOT, paths.BASE = TMP, TMP / "data"
import openpyxl  # noqa: E402
import pandas as pd  # noqa: E402
import audited_opening as ao, fs_engine, web_audit, web_common  # noqa: E402,F401
fs_engine.BASE_DATA_DIR = paths.BASE
FY, bad = "2026-27", 0


def check(ok, what):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", what)


HEAD = ["Name of Company", "System Primary Grouping", "System Parent Grouping", "Final Codes", "Name of Ledger",
        "31-March-2026", "Face Grouping_Current Year", "31-March-2025", "Face Grouping_\nPrevious Year"]


def grid(rows):
    """Heading as in the real file, a side table in row 1 and the '*' line at the end."""
    side = [None] * 11 + ["Duplicate Ledger", "Name of Ledger"]
    body = [[b, g, g, None, n, a, f, 0.0, f] for b, g, n, a, f in rows]
    return [side, [None] * 5 + [0.0], HEAD] + body + [["*"] * 9]


def xlsx(rows, sheet="T_B"):
    wb = openpyxl.Workbook()
    wb.active.title = "Master"
    wb.active["D1"] = "DEMO TRADERS PRIVATE LIMITED"
    ws = wb.create_sheet(sheet)
    for r in grid(rows):
        ws.append(r)
    out = io.BytesIO(); wb.save(out)
    return out.getvalue()


def xlsb(rows):
    """Smallest binary workbook: shared strings, plain text cells, decimal and packed numbers."""
    def rec(t, d=b""):
        n, size = len(d), b""
        while True:
            size += bytes([(n & 0x7F) | (0x80 if n > 127 else 0)]); n >>= 7
            if not n:
                break
        return (bytes([t]) if t < 128 else bytes([(t & 0x7F) | 0x80, t >> 7])) + size + d
    s = lambda x: struct.pack("<I", len(x)) + x.encode("utf-16-le")
    sst, cells = [], b""
    for i, r in enumerate(grid(rows)):
        cells += rec(0, struct.pack("<I", i) + b"\0" * 13)
        for j, v in enumerate(r):
            at = struct.pack("<II", j, 0)
            if v is None:
                continue
            if isinstance(v, str) and j % 2:
                cells += rec(6, at + s(v))
            elif isinstance(v, str):
                sst.append(v); cells += rec(7, at + struct.pack("<I", len(sst) - 1))
            elif v == int(v) and abs(v) < 2 ** 28:
                cells += rec(2, at + struct.pack("<I", (int(v) << 2 | 2) & 0xFFFFFFFF))
            else:
                cells += rec(5, at + struct.pack("<d", v))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("xl/_rels/workbook.bin.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
                   'relationships"><Relationship Id="rId1" Target="worksheets/sheet1.bin"/></Relationships>')
        z.writestr("xl/workbook.bin", rec(156, struct.pack("<II", 1, 1) + s("rId1") + s("T_B")))
        z.writestr("xl/sharedStrings.bin", b"".join(rec(19, b"\0" + s(x)) for x in sst))
        z.writestr("xl/worksheets/sheet1.bin", cells + rec(146))
    return out.getvalue()


def tally(co, stem, rows, conso=False):
    """Tally files hold credit +; the rows here are debit +."""
    d = (paths.consolidated_dir if conso else paths.extracted_dir)(co, FY)
    d.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([[n, g, g, -a, 0, 0, "", nat, "", 0] for n, g, a, nat in rows], columns=[
        "$Name", "$_PrimaryGroup", "$Parent", "$OpeningBalance", "$ClosingBalance", "$_PrevYearBalance",
        "$_PartyGSTIN1", "$Nature_Led", "$PAN", "$GP"]).to_csv(
        d / ("Conso_MasterData.csv" if conso else f"{stem}_MasterData.csv"), index=False)


call = lambda fn, co, **p: web_common.API[fn]({"company": co, "fy": FY, "kind": "opening", **p})
up = lambda data, name: {"name": name, "data": base64.b64encode(data).decode()}
get = lambda r, n, b="": next((x for x in r["rows"] if x["name"] == n and b in x["branch"]), None)

# 1. Single company
CO = "Demo Traders"
paths.ensure_year(CO, FY)
BH = [("", "Bank Accounts", "City Bank", 80150.0, "Cash and cash equivalents"),
      ("", "Capital Account", "M. Kumar -  Share Capital", -100000.0, "Share Capital"),
      ("", "Current Liabilities", "Audit Fees Payable", -150000.0, "Short term provisions"),
      ("", "Current Assets", "Preliminary Expense", 46630.0, "Other current assets"),
      ("", "Sundry Debtors", "Nil Party", 0.0, "Trade receivables"),
      ("", "Capital Account", "Reserve & Surplus", -20000.0, "Reserves and surplus"),
      ("", "Sales Accounts", "Sales 5%", -900000.0, "Revenue from operations"),
      ("", "Indirect Expenses", "Rent", 1060220.0, "Other expenses"),
      ("", "", "Current Tax", 30000.0, "Tax Expenses"),
      ("", "", "Income Tax Payable", -30000.0, "Short term provisions"),
      ("", "Provisions", "Provision for Tax", -17000.0, "Tax Expenses")]
TL = [("City Bank", "Bank Accounts", 80149.4, "BS"), ("M.Kumar - Share Capital", "Capital Account", -100000.0, "BS"),
      ("Audit Fees Payable", "Current Liabilities", -100000.0, "BS"),
      ("Preliminary Expenses", "Current Assets", 46630.0, "BS"),
      ("Reserve & Surplus", "Capital Account", -20000.0, "BS"), ("Profit & Loss A/c", "", 190220.0, ""),
      ("Sales 5%", "Sales Accounts", 0.0, "PL"), ("Rent", "Indirect Expenses", 0.0, "PL"),
      ("Provision for Tax", "Provisions", -17000.0, "BS"), ("Old Party", "Sundry Debtors", 500.0, "BS")]
tally(CO, "", TL, conso=True)
check(call("opening_page", CO)["book"] is None, "page opens before a file is added")
a, b = ao.read_workbook(xlsx(BH), "a.xlsx", FY), ao.read_workbook(xlsb(BH), "b.xlsb", FY)
check(a["rows"] == b["rows"] and len(a["rows"]) == 11, "xlsx and xlsb read the same balances")
check(a["company"] == "DEMO TRADERS PRIVATE LIMITED" and a["total"] == 0, "company name and total")
check(ao.read_workbook(xlsx(BH[:1]), "a.xlsx", "2026-27")["date"] == "2026-03-31", "column chosen by its date")


def refused(fn, word):
    try:
        fn()
    except web_common.UserError as e:
        return word in str(e)
    return False


check(refused(lambda: web_common.API["opening_upload"]({"company": CO, "fy": FY, "kind": "opening", "file": up(b"junk", "x.xlsb")}),
              "could not be opened"), "a file that is no workbook is refused")
check(refused(lambda: call("opening_upload", CO, file=up(xlsx(BH, "TB"), "x.xlsx")), "T_B"), "a workbook without T_B is refused")
paths.ensure_year(CO, "2027-28")
check(refused(lambda: web_common.API["opening_upload"]({"company": CO, "fy": "2027-28", "kind": "opening", "file": up(xlsx(BH), "x.xlsx")}),
              "31-Mar-2027"), "a file without the needed date is refused")
call("opening_upload", CO, file=up(xlsb(BH), "Demo BH.xlsb"))
r = call("opening_page", CO)
check(get(r, "City Bank")["status"] == "Matched", "rounding up to 1 rupee is ignored")
check(get(r, "M. Kumar -  Share Capital")["status"] == "Matched", "spaces and dots in a name are ignored")
x = get(r, "Audit Fees Payable")
check((x["status"], x["diff"]) == ("Difference", -50000.0), "audit entry not passed is found")
x = get(r, ao.LINE)
check(x["status"] == "Matched" and x["audited"] == 170220.0, f"profit goes to the reserves line {x['audited'], x['tally']}")
check(not any(n in [y["name"] for y in r["rows"]] for n in ("Sales 5%", "Rent", "Current Tax", "Nil Party")),
      "income / expense and nil ledgers are not listed")
check(get(r, "Provision for Tax")["status"] == "Matched", "the Tally group decides, not the statement heading")
x = get(r, "Preliminary Expense")
check(x["status"] == ao.ONLY_BH and x["suggest"] == "Preliminary Expenses", "a renamed ledger is suggested, not joined")
check(get(r, "Old Party")["status"] == ao.ONLY_TALLY and r["summary"]["open"] == 5, f"open differences {r['summary']}")
call("opening_link", CO, branch="", names=["Preliminary Expense"], tally="Preliminary Expenses")
r = call("opening_page", CO)
check(get(r, "Preliminary Expense")["status"] == "Matched" and r["summary"]["open"] == 3, "link joins the two names")

# marks
i, j = get(r, "Audit Fees Payable")["id"], get(r, "Old Party")["id"]
call("opening_mark", CO, ids=[i], mark="Entry to be passed", remark="=Provision for the year")
call("opening_mark", CO, ids=[j], mark="Accepted")
r = call("opening_page", CO)
check((r["summary"]["open"], r["summary"]["pass"], r["summary"]["closed"]) == (1, 1, 1), "marks are counted")
ws = openpyxl.load_workbook(io.BytesIO(call("opening_xlsx", CO, what="entries").data)).active
v = [[c.value for c in q] for q in ws.iter_rows()]
check(v[4][0] == "Audit Fees Payable" and v[4][4] is None and v[4][5] == 50000 and v[4][6] == "=Provision for the year"
      and ws["G5"].data_type == "s", "entries list has the credit needed, and text is never a formula")
check(openpyxl.load_workbook(io.BytesIO(call("opening_xlsx", CO, what="all").data)).active.max_row == 9, "list of all differences")
tally(CO, "", [t if t[0] != "Audit Fees Payable" else (*t[:2], -120000.0, "BS") for t in TL], conso=True)
r = call("opening_page", CO)
check(get(r, "Audit Fees Payable")["changed"] and r["summary"]["open"] == 2, "a marked difference that changes opens again")
tally(CO, "", [t if t[0] != "Audit Fees Payable" else (*t[:2], -150000.0, "BS") for t in TL], conso=True)
check(get(call("opening_page", CO), "Audit Fees Payable")["status"] == "Matched", "passed in Tally: it matches by itself")
call("opening_settings", CO, tolerance=1000)
check(get(call("opening_page", CO), "Old Party") is None, "the limit can be changed")
call("opening_settings", CO, tolerance=1)
call("opening_settings", CO, line_name="Reserve & Surplus", line_in=False)
r = call("opening_page", CO)
check(get(r, "Reserve & Surplus")["status"] == "Matched" and get(r, ao.LINE)["audited"] == 190220.0, "a ledger can leave the line")
call("opening_settings", CO, line_name="Reserve & Surplus", line_in=True)
call("opening_upload", CO, file=up(xlsx(BH), "Demo BH final.xlsx"))
r = call("opening_page", CO)
check(get(r, "Old Party")["mark"] == "Accepted" and get(r, "Preliminary Expense")["status"] == "Matched",
      "a replaced file keeps marks and links")
paths.seed_config_from(CO, FY, "2027-28")
check(ao.load(CO, "2027-28") is None, "a new year does not take last year's balances")

# 2. Group concern, branch by branch
G = "Demo Group"
paths.ensure_year(G, FY); fs_engine.set_is_group(G, True)
BG = [("Salem", "Sundry Creditors", "Ram", -500.0, ""), ("Salem", "Bank Accounts", "Bank", 500.0, ""),
      ("Chennai", "Sundry Creditors", "Ram", -700.0, ""), ("Chennai", "Bank Accounts", "Bank", 700.0, "")]
for stem, n in (("DEMO_LTD,_Salem_(2026-27)", 500.0), ("DEMO_LTD,_Salem(MSP_Godown)_(2026-27)", 0.0), ("DEMO_LTD,Chennai_(2026-27)", 600.0)):
    tally(G, stem, [("Ram", "Sundry Creditors", -n, "BS"), ("Bank", "Bank Accounts", n, "BS")])
tally(G, "PrevYear_DEMO_LTD,_Salem_(2026-27)", [("Ram", "Sundry Creditors", 9.0, "BS")])
call("opening_upload", G, file=up(xlsb(BG), "g.xlsb"))
r = call("opening_page", G)
check(dict(map(tuple, r["branches"])) == {"Salem": "DEMO_LTD,_Salem_(2026-27)", "Chennai": "DEMO_LTD,Chennai_(2026-27)"}, "branches are matched by name")
check(get(r, "Ram", "Salem")["status"] == "Matched" and get(r, "Ram", "Chennai")["diff"] == -100.0, "each branch is compared on its own")
check(any("Godown" in w for w in r["warnings"]), "a Tally branch without a partner is told")
call("opening_settings", G, branches={"Salem": "", "Chennai": "DEMO_LTD,_Salem_(2026-27)"})
r = call("opening_page", G)
check(get(r, "Ram", "Salem")["diff"] == -200.0, "the user can choose the branch")

# 3. Closing check: the same year, every ledger on its own
C, Y = "Demo Close", "2025-26"
paths.ensure_year(C, Y); paths.config_dir(C, Y).mkdir(parents=True, exist_ok=True)
CB = [("", "Bank Accounts", "Bank", 500.0, "Cash and cash equivalents"), ("", "Capital Account", "Capital", -1000.0, "Capital"),
      ("", "Capital Account", "Reserves and Surplus", -200.0, "Reserves and surplus"),
      ("", "Sales Accounts", "Sales", -3000.0, "Revenue from operations"), ("", "Purchase Accounts", "Purchase", 2500.0, "Purchases of stock in trade"),
      ("", "Fixed Assets", "Machine", 900.0, "Property Plant and Equipment"), ("", "", "Depreciation", 100.0, "Depreciation and amortization expenses"),
      ("", "Indirect Expenses", "Rent", 150.0, "Other expenses"),
      ("", "Stock-in-Hand", "Goods", 50.0, "Change in Inventories of work in progress and finished goods"),
      ("", "", "Closing Stock", 400.0, "Inventories"), ("", "", "Change in Inventories", -400.0, "Change in Inventories of work in progress and finished goods")]


def closing(stock, rent=150.0, dep=0.0, kept=True):
    """Tally with opening stock 50, profit b/f 200; its P&L A/c closing holds this year's profit."""
    year = -3000.0 + 2500 + rent + dep - (stock - 50)
    rows = [("Bank", "Bank Accounts", 0, 650.0 - rent, "BS"), ("Capital", "Capital Account", 0, -1000.0, "BS"),
            ("Machine", "Fixed Assets", 0, 1000.0 - dep, "BS"), ("Goods", "Stock-in-Hand", 50.0, stock, "BS"),
            ("Sales", "Sales Accounts", 0, -3000.0, "PL"), ("Purchase", "Purchase Accounts", 0, 2500.0, "PL"),
            ("Rent", "Indirect Expenses", 0, rent, "PL"), ("Profit & Loss A/c", "", -200.0, -200.0 + (year if kept else 0), "BS")]
    if dep:
        rows.append(("Depreciation", "Indirect Expenses", 0, dep, "PL"))
    d = paths.consolidated_dir(C, Y); d.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([[n, g, g, -o, -c, 0, "", nat, "", 0] for n, g, o, c, nat in rows], columns=[
        "$Name", "$_PrimaryGroup", "$Parent", "$OpeningBalance", "$ClosingBalance", "$_PrevYearBalance",
        "$_PartyGSTIN1", "$Nature_Led", "$PAN", "$GP"]).to_csv(d / "Conso_MasterData.csv", index=False)


cl = lambda fn, **p: web_common.API[fn]({"company": C, "fy": Y, "kind": "closing", **p})
closing(stock=0.0)
msg = cl("opening_upload", file=up(xlsb(CB), "c.xlsb"))["message"]
r = cl("opening_page")
st = {x["name"]: (x["status"], x["diff"]) for x in r["rows"]}
check(web_common.API["opening_page"]({"company": C, "fy": Y})["kind"] == "closing", "a complete year opens on the closing tab")
check(not r["warnings"] and st["Sales"] == st["Purchase"] == st["Rent"] == ("Matched", 0.0), "income and expenses ledger by ledger")
check(st["Depreciation"] == (ao.ONLY_BH, 100.0) and st["Machine"] == ("Difference", -100.0), "both sides of a missing entry are seen")
x = get(r, ao.LINE_BF)
check((x["status"], x["audited"], x["tally"]) == ("Matched", -200.0, -200.0), "this year's profit is not counted twice")
x = get(r, ao.STOCK)
check((x["audited"], x["tally"], x["diff"]) == (400.0, 0.0, 400.0) and not {"Goods", "Closing Stock", "Change in Inventories"} & set(st),
      "closing stock is one line, its other side is not a second difference")
side = {x["name"]: x["side"] for x in r["rows"]}
check(side == {"Bank": "BS", "Capital": "BS", "Machine": "BS", ao.LINE_BF: "BS", ao.STOCK: "BS",
               "Sales": "P&L", "Purchase": "P&L", "Rent": "P&L", "Depreciation": "P&L"}, f"each ledger is BS or P&L {side}")
v = openpyxl.load_workbook(io.BytesIO(cl("opening_xlsx", what="all").data)).active
got = {v.cell(i, 1).value: (v.cell(i, 2).value, v.cell(i, 6).value, v.cell(i, 7).value) for i in range(5, 8)}
check(got == {ao.STOCK: ("BS", 400, None), "Depreciation": ("P&L", 100, None), "Machine": ("BS", None, 100)}
      and v["F9"].value == "=SUM(F5:F7)" and v["G9"].value == "=SUM(G5:G7)" and v.auto_filter.ref == "A4:J7", f"Excel amounts and totals stay in their columns {got}")
closing(stock=0.0, kept=False)
check(get(cl("opening_page"), ao.LINE_BF)["status"] == "Matched", "a P&L A/c already without the profit is left as it is")
import web_pages  # noqa: E402
o = web_common.API["overview"]({"company": C, "fy": Y})
check(o["modules"][0]["detail"] == "Closing: 3 to look at" and o["modules"][0]["done"] is False
      and o["audited"] == [{"kind": "closing", "open": 3, "pass": 0, "added": o["audited"][0]["added"]}], "Overview shows what is left")
cl("opening_mark", ids=[x["id"] for x in cl("opening_page")["rows"] if x["diff"]], mark="Entry to be passed")
o = web_common.API["overview"]({"company": C, "fy": Y})
check(o["modules"][0]["done"] and o["audited"][0]["pass"] == 3, "Overview follows the marks at once")
closing(stock=400.0, dep=100.0)
r = cl("opening_page")
check(r["summary"]["diff"] == 0 and not r["warnings"], f"all entries passed: everything matches {r['summary']}")
v = openpyxl.load_workbook(io.BytesIO(cl("opening_xlsx", what="all").data)).active
check([c.value for c in v[4]][1:5] == ["BS / P&L", "Group", "Audited balance 31-Mar-2026", "Tally closing 31-Mar-2026"], "Excel has the BS / P&L column")
check("opening check uses" not in msg and ao.load(C, Y, ao.OPEN) is None, "an empty previous-year column is not used")
web_audit.company_info.save_data_period(C, Y, ao.date(2025, 4, 1), ao.date(2025, 12, 31))
r = cl("opening_page")
check(not web_common.API["overview"]({"company": C, "fy": Y})["audited"], "Overview skips the closing check of a part year")
check(r.get("part") == "31-Dec-2025" and not r["book"], "part-year data is refused")

shutil.rmtree(TMP, ignore_errors=True)
print("ALL PASSED" if not bad else f"{bad} FAILED")
sys.exit(bool(bad))
