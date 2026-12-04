"""Read data from Tally over XML/HTTP (same port as ODBC, 9400), in small batches.

Why: ODBC makes Tally build a whole table in memory before sending a row, which
runs out of memory on large companies. Here every request names the company and
a date range (one month), so Tally only ever prepares one batch, and the TDL
travels inside the request: no TDL file has to be loaded in Tally, and Tally's
own period setting does not matter.

Every function returns a DataFrame with the SAME column names the ODBC path
produces, so extract_engine processes both identically. Read-only.
Verified 01-12-2026 against ODBC DB_Mini: identical in all 14 columns; a
53,100-line company-year in 32 s in 12 monthly batches.
"""
import html
import re
import urllib.request
from datetime import date, timedelta

import pandas as pd

URL = "http://localhost:9400"
TIMEOUT = 900


# ── Transport ────────────────────────────────────────────────────────────────
def _x(s):
    return html.escape(str(s), quote=False)


def post(xml, timeout=TIMEOUT):
    """POST a request (UTF-16, as Tally expects) and return the decoded reply."""
    data = b"\xff\xfe" + xml.encode("utf-16-le")
    req = urllib.request.Request(URL, data=data,
                                 headers={"Content-Type": "text/xml;charset=utf-16"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    if len(raw) > 1 and raw[1:2] == b"\x00":       # UTF-16LE without a BOM
        return raw.decode("utf-16-le", errors="replace")
    return raw.decode("utf-8", errors="replace")


def is_running(timeout=5):
    try:
        with urllib.request.urlopen(URL, timeout=timeout) as r:
            return b"Running" in r.read()
    except Exception:
        return False


def _envelope(tdl, company=None, d_from=None, d_to=None):
    sv = "<SVEXPORTFORMAT>XML (Data Interchange)</SVEXPORTFORMAT>"
    if d_from:
        sv += f"<SVFROMDATE>{d_from:%d-%b-%Y}</SVFROMDATE><SVTODATE>{d_to:%d-%b-%Y}</SVTODATE>"
    if company:
        sv += f"<SVCURRENTCOMPANY>{_x(company)}</SVCURRENTCOMPANY>"
    return ("<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST>"
            "<TYPE>Data</TYPE><ID>LSXReport</ID></HEADER><BODY><DESC>"
            f"<STATICVARIABLES>{sv}</STATICVARIABLES>"
            f"<TDL><TDLMESSAGE>{tdl}</TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>")


def _report(fields, coll, collections_xml):
    """One line repeated over `coll`; field i is written as tag F{i:02d}."""
    names = [f"LSXF{i:02d}" for i in range(1, len(fields) + 1)]
    fx = "".join(f'<FIELD NAME="{n}"><SET>{_x(e)}</SET><XMLTAG>F{i:02d}</XMLTAG></FIELD>'
                 for i, (n, e) in enumerate(zip(names, fields), start=1))
    return ('<REPORT NAME="LSXReport"><FORMS>LSXForm</FORMS></REPORT>'
            '<FORM NAME="LSXForm"><PARTS>LSXPart</PARTS></FORM>'
            f'<PART NAME="LSXPart"><LINES>LSXLine</LINES><REPEAT>LSXLine : {coll}</REPEAT>'
            '<SCROLLED>Vertical</SCROLLED></PART>'
            f'<LINE NAME="LSXLine"><FIELDS>{",".join(names)}</FIELDS></LINE>' + fx + collections_xml)


def _computes(lst):
    return "".join(f"<COMPUTE>{_x(c)}</COMPUTE>" for c in lst)


_TAG_RE = re.compile(r"<F(\d\d)>(.*?)</F\1>|<F(\d\d)\s*/>", re.S)
_CTRL_RE = re.compile(r"&#(?:[0-8]|1[0-9]|2[0-9]|3[01]);")


def _rows(text, n):
    if "<LINEERROR>" in text:
        raise RuntimeError("Tally reported an error: " + re.sub(r"<[^>]+>", " ", text)[:300])
    text = _CTRL_RE.sub("", text)
    rows, cur = [], None
    for m in _TAG_RE.finditer(text):
        i = int(m.group(1) or m.group(3))
        v = html.unescape(m.group(2) or "").strip()
        if i == 1:
            if cur is not None:
                rows.append(cur)
            cur = [""] * n
        if cur is not None and 1 <= i <= n:
            cur[i - 1] = v
    if cur is not None:
        rows.append(cur)
    return rows


def _query(fields, coll, collections_xml, cols, company=None, d_from=None, d_to=None):
    text = post(_envelope(_report(fields, coll, collections_xml), company, d_from, d_to))
    return pd.DataFrame(_rows(text, len(fields)), columns=cols)


# ── Value helpers ────────────────────────────────────────────────────────────
def num(s):
    """'(-)77945' / '1,500.00' / '' -> float."""
    s = str(s or "").replace(",", "").strip()
    if s.startswith("(-)"):
        s = "-" + s[3:].strip()
    try:
        return float(s) if s else 0.0
    except ValueError:
        return 0.0


def iso_date(s):
    from datetime import datetime
    for f in ("%d-%b-%y", "%d-%b-%Y"):
        try:
            return datetime.strptime(str(s).strip(), f).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return ""


# Signed amount: debit negative, credit positive (as ODBC). The IsDebit / NumValue
# functions only work on a COMPUTED copy of the amount (tested on live Tally).
def _signed(m):
    return f"if $$IsDebit:{m} then -$$NumValue:{m} else $$NumValue:{m}"


def months(d_from, d_to, days=None):
    """Calendar-month (or fixed-day) batches covering d_from..d_to."""
    cur = d_from
    while cur <= d_to:
        if days:
            end = min(cur + timedelta(days=days - 1), d_to)
        else:
            nxt = date(cur.year + (cur.month == 12), cur.month % 12 + 1, 1)
            end = min(nxt - timedelta(days=1), d_to)
        yield cur, end
        cur = end + timedelta(days=1)


def fy_dates(fy):
    y = int(str(fy)[:4])
    return date(y, 4, 1), date(y + 1, 3, 31)


# ── Companies ────────────────────────────────────────────────────────────────
def list_companies():
    colls = '<COLLECTION NAME="LSXCos"><TYPE>Company</TYPE><FETCH>Name</FETCH></COLLECTION>'
    df = _query(["$Name"], "LSXCos", colls, ["Name"])
    return [n for n in df["Name"] if n]


# ── Voucher lines (same rules and columns as DB_Mini) ────────────────────────
TXN_COLS = ['$VoucherNumber', '$Supplier_VchNo', '$VoucherId', '$Date', '$VoucherTypeName',
            '$VchTypeParent', '$Particulars', '$Amount', '$Led_Parent', '$Led_Group',
            '$Led_BaseGroup', '$Party_LedName', '$Led_GSTIN', '$Led_PAN']

_TXN_COMPUTES = [
    "VchDate : $().Date",
    "LineAmt : $Amount",
    "VoucherID : $().MasterID",
    "VoucherNumber : $().VoucherNumber",
    "Supplier_VchNo : $().Reference",
    "VoucherTypeName : $().VoucherTypeName",
    "VchTypeParent : $Parent:VoucherType:$().VoucherTypeName",
    "Particulars : if $LedgerName = $().PartyLedgerName then $().PartyLedgerName else $LedgerName",
    "Led_Parent : $Parent:Ledger:$LedgerName",
    'Led_Group : if $Parent:Group:$Parent:Ledger:$LedgerName = " Primary " then '
    "$Parent:Ledger:$LedgerName else $Parent:Group:$Parent:Ledger:$LedgerName",
    "Party_LedName : $().PartyLedgerName",
    "Led_GSTIN : $PartyGSTIN:Ledger:$().PartyLedgerName",
    "Led_PAN : $IncomeTaxNumber:Ledger:$().PartyLedgerName",
    "Led_BaseGroup : $_PrimaryGroup:Ledger:$LedgerName",
]
_TXN_FIELDS = ["$VoucherNumber", "$Supplier_VchNo", "$VoucherID", "$VchDate",
               "$VoucherTypeName", "$VchTypeParent", "$Particulars", _signed("$LineAmt"),
               "$Led_Parent", "$Led_Group", "$Led_BaseGroup", "$Party_LedName",
               "$Led_GSTIN", "$Led_PAN"]
_TXN_COLLS = ('<COLLECTION NAME="LSXVch"><TYPE>Voucher</TYPE><BELONGSTO>Yes</BELONGSTO>'
              '<FETCH>MasterID, IsOptional, IsCancelled, Date, VoucherTypeName, VoucherNumber, '
              'PartyLedgerName, Reference, AllLedgerEntries</FETCH>'
              '<FILTER>LSXNotOpt,LSXAccVch</FILTER></COLLECTION>'
              '<COLLECTION NAME="LSXLines"><SOURCECOLLECTION>LSXVch</SOURCECOLLECTION>'
              f'<WALK>AllLedgerEntries</WALK>{_computes(_TXN_COMPUTES)}</COLLECTION>'
              '<SYSTEM TYPE="Formulae" NAME="LSXNotOpt">NOT $IsOptional AND NOT $IsCancelled</SYSTEM>'
              '<SYSTEM TYPE="Formulae" NAME="LSXAccVch">$$IsAccountingVch:$VoucherTypeName</SYSTEM>')


def voucher_lines(company, d_from, d_to):
    """One batch of voucher lines (dates inclusive)."""
    df = _query(_TXN_FIELDS, "LSXLines", _TXN_COLLS, TXN_COLS, company, d_from, d_to)
    df['$Date'] = df['$Date'].map(iso_date)
    df['$Amount'] = df['$Amount'].map(num)
    df['$VoucherId'] = pd.to_numeric(df['$VoucherId'], errors='coerce').astype(float)  # as ODBC
    return df


# ── Ledger master (same columns as the ODBC Ledger table read) ───────────────
LEDGER_COLS = ['$Name', '$_PrimaryGroup', '$Parent', '$OpeningBalance', '$ClosingBalance',
               '$_PrevYearBalance', '$_PartyGSTIN1', '$PAN']
_LED_COMPUTES = ["OpAmt : $OpeningBalance", "ClAmt : $ClosingBalance",
                 "PyAmt : $_PrevYearBalance"]
_LED_FIELDS = ["$Name", "$_PrimaryGroup", "$Parent", _signed("$OpAmt"), _signed("$ClAmt"),
               _signed("$PyAmt"), "$_PartyGSTIN", "$IncomeTaxNumber"]
_LED_COLLS = ('<COLLECTION NAME="LSXLed"><TYPE>Ledger</TYPE>'
              '<FETCH>Name, Parent, OpeningBalance, ClosingBalance, PartyGSTIN, IncomeTaxNumber</FETCH>'
              f'{_computes(_LED_COMPUTES)}</COLLECTION>')


def ledger_master(company, d_from, d_to):
    """Ledger master; closing balances as at d_to (the year end)."""
    df = _query(_LED_FIELDS, "LSXLed", _LED_COLLS, LEDGER_COLS, company, d_from, d_to)
    for c in ('$OpeningBalance', '$ClosingBalance', '$_PrevYearBalance'):
        df[c] = df[c].map(num)
    return df


# ── Group master: BS/PL nature and gross-profit flag ─────────────────────────
def groups_master(company):
    colls = ('<COLLECTION NAME="LSXGrp"><TYPE>Group</TYPE>'
             '<FETCH>Name, IsRevenue, AffectsGrossProfit</FETCH></COLLECTION>')
    df = _query(["$_PrimaryGroup", "$IsRevenue", "$AffectsGrossProfit"], "LSXGrp", colls,
                ['$_PrimaryGroup', '$IsRevenue', '$AffectsGrossProfit'], company)
    for c in ('$IsRevenue', '$AffectsGrossProfit'):
        df[c] = df[c].map(lambda v: 1 if str(v).strip().lower() in ("yes", "1", "true") else 0)
    return df


# ── Month-wise closing stock entered on ledgers ──────────────────────────────
STOCK_COLS = ['LedName', 'LedParent', 'StockDate', 'StockAmount']


def stock_closing(company):
    colls = ('<COLLECTION NAME="LSXStkLed"><TYPE>Ledger</TYPE>'
             '<FETCH>Name, Parent, LedgerClosingValues</FETCH></COLLECTION>'
             '<COLLECTION NAME="LSXStk"><SOURCECOLLECTION>LSXStkLed</SOURCECOLLECTION>'
             '<WALK>LedgerClosingValues</WALK>'
             + _computes(["LedName : $().Name", "LedParent : $().Parent",
                          "StkDate : $Date", "StkAmt : $Amount"]) + '</COLLECTION>')
    # A date entered with the amount left BLANK means "not entered" (the previous
    # value carries on), not nil stock - the signed amount alone would read "0",
    # so blanks are sent as empty text (verified on live Tally 2026-12-03).
    df = _query(["$LedName", "$LedParent", "$StkDate",
                 'if $$IsEmpty:$StkAmt then "" else ' + _signed("$StkAmt")], "LSXStk", colls,
                STOCK_COLS, company)
    df['StockDate'] = df['StockDate'].map(iso_date)
    df['StockAmount'] = df['StockAmount'].map(lambda v: num(v) if str(v).strip() else float("nan"))
    return df
