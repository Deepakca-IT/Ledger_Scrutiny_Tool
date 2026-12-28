import warnings
import pandas as pd
import time
import os
import paths

warnings.filterwarnings('ignore')

import re
ILLEGAL_CHARS_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f]')

def clean_df(df):
    return df.apply(lambda col: col.map(
        lambda v: ILLEGAL_CHARS_RE.sub('', v) if isinstance(v, str) else v
    ))


# Files saved by the old ODBC extraction have column names in varying CASE — the same
# field has come back as both $VoucherTypeName and $vouchertypename on different
# runs, which silently breaks name-based lookups downstream. Every reader routes
# CSVs through normalize_txn_columns() so casing can never matter again.
CANON_TXN_COLS = [
    'Branch', '$VoucherNumber', '$Supplier_VchNo', '$VoucherId', '$Date',
    '$VoucherTypeName', '$VchTypeParent', '$Particulars', '$Amount',
    '$Led_Parent', '$Led_Group', '$Led_BaseGroup', '$Party_LedName',
    '$Led_GSTIN', '$Led_PAN', '$Party_Flag',
]
_CANON_BY_LOWER = {c.lower(): c for c in CANON_TXN_COLS}


def normalize_txn_columns(df):
    """Trim whitespace and restore the canonical CASE of known transaction
    columns. Unknown columns are left untouched. Returns the same df."""
    df.columns = [
        _CANON_BY_LOWER.get(str(c).strip().lower(), str(c).strip())
        for c in df.columns
    ]
    return df


EXCLUDE_BASE_GROUPS = {
    'Duties & Taxes', 'Direct Expenses', 'Indirect Expenses',
    'Direct Income', 'Indirect Income', 'Sales Accounts', 'Purchase Accounts',
    'Bank Accounts', 'Cash-in-Hand', 'Bank OD Accounts'
}

EXPENSE_BASE_GROUPS = {'Direct Expenses', 'Indirect Expenses'}

PARTY_BASE_GROUPS = {'Sundry Debtors', 'Sundry Creditors','Loans (Liability)', 'Loans & Advances (Asset)', 'Unsecured Loans'}


def derive_party_ledger(df_transactions, master_map):
    """
    For vouchers where $Party_LedName is blank:
    - Single candidate → DERIVED
    - Multi expense + multi party → AMBIGUOUS
    - 1 expense + multi party → split always
    """
    blank_mask = (
        df_transactions['$Party_LedName'].isna() |
        (df_transactions['$Party_LedName'].astype(str).str.strip() == '') |
        (df_transactions['$Party_LedName'].astype(str).str.strip() == 'nan')
    )

    df_transactions['$Party_Flag'] = 'ORIGINAL'

    if not blank_mask.any():
        return df_transactions

    blank_vchs = df_transactions.loc[blank_mask, '$VoucherId'].unique()

    for vch in blank_vchs:
        vch_rows = df_transactions[df_transactions['$VoucherId'] == vch]

        candidates = vch_rows[
            ~vch_rows['$Led_BaseGroup'].isin(EXCLUDE_BASE_GROUPS)
        ]['$Particulars'].dropna().unique().tolist()
        candidates = [c for c in candidates if str(c).strip() not in ['', 'nan']]

        vch_mask = (df_transactions['$VoucherId'] == vch) & blank_mask

        if len(candidates) == 1:
            party = candidates[0]
            df_transactions.loc[vch_mask, '$Party_LedName'] = party
            df_transactions.loc[vch_mask, '$Party_Flag']    = 'DERIVED'
            gstin = master_map.get(party, {}).get('$_PartyGSTIN1', '')
            pan   = master_map.get(party, {}).get('$PAN', '')
            df_transactions.loc[vch_mask, '$Led_GSTIN'] = gstin
            df_transactions.loc[vch_mask, '$Led_PAN']   = pan

        elif len(candidates) > 1:
            # Check if 1 expense + multi party — defer to Pass 2
            expense_rows = vch_rows[vch_rows['$Led_BaseGroup'].isin(EXPENSE_BASE_GROUPS)]
            party_rows   = vch_rows[vch_rows['$Led_BaseGroup'].isin(PARTY_BASE_GROUPS)]

            if len(expense_rows) > 1 or len(party_rows) < 2:
                # Multi expense or not a clean split case → AMBIGUOUS
                df_transactions.loc[vch_mask, '$Party_LedName'] = ' | '.join(candidates)
                df_transactions.loc[vch_mask, '$Party_Flag']    = 'AMBIGUOUS'
            # else: leave blank — Pass 2 will handle split

    # ── Split: 1 expense + multi party (always on) ───────────────────────────
    exp_vchs = df_transactions[
        (
            df_transactions['$Led_BaseGroup'].isin(EXPENSE_BASE_GROUPS) |
            (
                (df_transactions['$Led_BaseGroup'] == 'Duties & Taxes') &
                (df_transactions['$Particulars'].str.lower().str.contains('tds|tax deducted', na=False))
            )
        ) &
        ~df_transactions['$Particulars'].str.lower().str.contains('round', na=False)
    ]['$VoucherId'].unique()

    grp = df_transactions.groupby('$VoucherId')
    rows_to_add, rows_to_remove = [], []

    for vch in exp_vchs:
        vch_rows     = grp.get_group(vch)
        expense_rows = vch_rows[
            vch_rows['$Led_BaseGroup'].isin(EXPENSE_BASE_GROUPS) |
            (
                (vch_rows['$Led_BaseGroup'] == 'Duties & Taxes') &
                (vch_rows['$Particulars'].str.lower().str.contains('tds|tax deducted', na=False))
            )
        ]
        party_rows   = vch_rows[vch_rows['$Led_BaseGroup'].isin(PARTY_BASE_GROUPS)]

        if len(expense_rows) == 1 and len(party_rows) >= 2:
            exp_row       = expense_rows.iloc[0]
            total_exp     = abs(float(exp_row['$Amount']))
            total_party   = party_rows['$Amount'].apply(lambda x: abs(float(x))).sum()
            running_total = 0.0

            for i, (_, p_row) in enumerate(party_rows.iterrows()):
                pname  = p_row['$Particulars']
                pamt   = abs(float(p_row['$Amount']))
                if i == len(party_rows) - 1:
                    split_amt = round(total_exp - running_total, 2)
                else:
                    split_amt = round((pamt / total_party) * total_exp, 2)
                    running_total += split_amt
                flag   = 'SPLIT_ROUNDING' if abs(split_amt - pamt) > 0.01 else 'SPLIT'
                nr     = exp_row.copy()
                nr['$Amount']        = split_amt if float(exp_row['$Amount']) > 0 else -split_amt
                nr['$Party_LedName'] = pname
                nr['$Party_Flag']    = flag
                nr['$Led_GSTIN']     = master_map.get(pname, {}).get('$_PartyGSTIN1', '')
                nr['$Led_PAN']       = master_map.get(pname, {}).get('$PAN', '')
                rows_to_add.append(nr)
            rows_to_remove.extend(expense_rows.index.tolist())

    if rows_to_remove:
        df_transactions = df_transactions.drop(index=rows_to_remove)
    if rows_to_add:
        df_transactions = pd.concat([df_transactions, pd.DataFrame(rows_to_add)], ignore_index=True)

    return df_transactions



# ── Shared XML helpers ────────────────────────────────────────────────────────
def _check_tally(companies, single=False):
    """Clean the ticked company list and make sure Tally answers. Returns the list."""
    from engines import tally_xml as tx
    companies = [str(c).strip() for c in (companies or []) if str(c).strip()]
    if not companies:
        raise ValueError("Choose at least one Tally company")
    if single and len(companies) != 1:
        raise ValueError("A single company is extracted from exactly one Tally company")
    stems = [branch_file_stem(c).lower() for c in companies]
    if len(set(stems)) != len(stems):
        raise ValueError("Two ticked companies give the same branch file name")
    if not tx.is_running():
        raise RuntimeError("Tally is not answering on port 9400. Open Tally and check "
                           "F1 > Settings > Connectivity (Client/Server: Both, port 9400).")
    return companies


def _same_vouchers(vch_sets):
    """Warnings for companies holding exactly the same vouchers (a group company)."""
    names, out = list(vch_sets), []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if vch_sets[a] and vch_sets[a] == vch_sets[b]:
                out.append(f"'{a}' and '{b}' have exactly the same vouchers — one of them "
                           "is probably a group company. Untick it and extract again.")
    return out


def _vch_set(t):
    return set(zip(t['$VoucherId'].astype(str), t['$Date'].astype(str),
                   t['$Particulars'].astype(str), t['$Amount'].astype(str)))


def _pull_ledger_master(tally_company, d_from, d_to):
    """Ledger master only (closing as at d_to) with BS/PL nature + gross-profit flag.
    Shared by the previous-year (scrutiny) and NCE master extractions."""
    from engines import tally_xml as tx
    led = clean_df(tx.ledger_master(tally_company, d_from, d_to))
    grp = tx.groups_master(tally_company).drop_duplicates(subset=['$_PrimaryGroup'])
    led = led.merge(grp, on='$_PrimaryGroup', how='left')
    led['$Nature_Led'] = led['$IsRevenue'].apply(lambda x: 'PL' if x == 1 else 'BS')
    led['$GP'] = led['$AffectsGrossProfit'].apply(lambda x: 1 if x == 1 else 0)
    return led.drop(columns=['$IsRevenue', '$AffectsGrossProfit'])


def _branch_key(name):
    """Company / branch name without its year tag: the same branch in two years."""
    s = re.sub(r"\(\s*\d{4}\s*-\s*\d{2,4}\s*\)", " ", str(name or "").replace("_", " "))
    return re.sub(r"\s+", " ", s).strip(" -").lower()


def extract_prev_year(company_name: str, fy: str, companies, concern_type: str = "Single Company",
                      replace_existing: bool = True, progress=None):
    """Last year's closing balances (as at 31-March before `fy`) for the opening
    balance check. Each ticked Tally company is either last year's own company or
    this year's company when its books also hold last year.

    Group concern: a company is matched to this year's branch by name without the
    year tag, so 'X (2024-25)' is compared with branch 'X (2025-26)'.
    replace_existing removes this year's other PrevYear_ files (always, for a single company).
    Returns {"branches": [(company, ledgers)], "warnings": [...]}."""
    from engines import tally_xml as tx
    if not company_name:
        raise ValueError("Company name is required")
    single = concern_type == "Single Company"
    companies = _check_tally(companies, single)
    y = int(str(fy)[:4]) - 1
    d_from, d_to = tx.fy_dates(f"{y}-{(y + 1) % 100:02d}")
    out_dir = paths.extracted_dir(company_name, fy)
    out_dir.mkdir(parents=True, exist_ok=True)

    current = {}
    for f in out_dir.glob("*_MasterData.csv"):
        if not f.name.startswith("PrevYear_"):
            stem = f.name[:-len("_MasterData.csv")]
            current.setdefault(_branch_key(stem), []).append(stem)
    pulled, warnings_, used = [], [], {}
    for i, co in enumerate(companies):
        if progress:
            progress(f"{co}: closing balances as at {d_to:%d-%b-%Y}", i / len(companies))
        led = _pull_ledger_master(co, d_from, d_to)
        if led.empty:
            warnings_.append(f"'{co}' returned no ledgers — is it open in Tally?")
            continue
        # A company whose books start this year would only repeat its own openings.
        if not any(len(tx.voucher_lines(co, a, b)) for a, b in tx.months(d_from, d_to)):
            warnings_.append(f"'{co}' has no vouchers in {y}-{(y + 1) % 100:02d}. Its books probably "
                             "start later, so it cannot give last year's closing. Not used.")
            continue
        if single:
            stem = company_name.strip().replace(" ", "_")
        else:
            own = branch_file_stem(co)
            same = current.get(_branch_key(co), [])
            exact = [x for x in same if x.lower() == own.lower()]
            stem = (exact or same)[0] if exact or len(same) == 1 else own
            if not exact and len(same) != 1:
                warnings_.append(f"'{co}' matches no single branch of this year by name, so its "
                                 "opening balances are not compared.")
            if stem.lower() in used:
                raise ValueError(f"'{used[stem.lower()]}' and '{co}' are the same branch. "
                                 "Tick only one of them.")
            used[stem.lower()] = co
        pulled.append((co, stem, led))
    if pulled:                                    # keep the old files when nothing was read
        keep = set()
        for co, stem, led in pulled:
            f = out_dir / f"PrevYear_{stem}_MasterData.csv"
            led.to_csv(f, index=False)
            keep.add(f.name.lower())
        for f in out_dir.glob("PrevYear_*_MasterData.csv"):
            if (replace_existing or single) and f.name.lower() not in keep:
                f.unlink()
                print(f"Removed old previous-year file {f.name}")
    return {"branches": [(co, len(led)) for co, _s, led in pulled], "warnings": warnings_}


def extract_nce_master(company_name: str, fy: str, tally_company: str, branch: bool = False):
    """NCE: ledger master only (balances as at the year end), kept apart from LS.
    Single company -> financials/masters/master.csv (ready to use).
    Group concern (branch=True) -> masters/_branch_<company>.csv, one per company;
    consolidate_nce_master() then sums them into master.csv. Returns the path."""
    from engines import tally_xml as tx
    if not company_name or not fy:
        raise ValueError("Company name and financial year are required")
    co = _check_tally([tally_company], single=True)[0]
    out_dir = paths.masters_dir(company_name, str(fy).strip())
    out_dir.mkdir(parents=True, exist_ok=True)
    led = _pull_ledger_master(co, *tx.fy_dates(fy))
    if led.empty:
        raise RuntimeError(f"'{co}' returned no ledgers — is it open in Tally?")
    if branch:
        led.insert(0, "Branch", co)
        out_file = out_dir / f"_branch_{branch_file_stem(co)}.csv"
    else:
        out_file = out_dir / "master.csv"
    led.to_csv(out_file, index=False)
    return str(out_file)


# ── NCE master consolidation / reuse (pure pandas — no Tally) ─────────────────
_NCE_MASTER_NUM   = ['$OpeningBalance', '$ClosingBalance', '$_PrevYearBalance']
_NCE_MASTER_FIRST = ['$Parent', '$_PartyGSTIN1', '$PAN', '$Nature_Led', '$GP']
_NCE_MASTER_COLS  = ['$Name', '$_PrimaryGroup', '$Parent', '$OpeningBalance',
                     '$ClosingBalance', '$_PrevYearBalance', '$_PartyGSTIN1',
                     '$PAN', '$Nature_Led', '$GP']


def _consolidate_master_df(df):
    """Sum ledger balances across branches, grouped by (ledger name + primary
    group). Non-numeric fields take the first value; the Branch column is
    dropped. Works for a single branch (a no-op group-by) and many."""
    df = df.copy()
    df.columns = [c.strip() for c in df.columns]
    if '$Name' not in df.columns or '$_PrimaryGroup' not in df.columns:
        raise ValueError("Master file is missing $Name / $_PrimaryGroup columns.")
    for c in _NCE_MASTER_NUM:
        df[c] = pd.to_numeric(df[c], errors='coerce').fillna(0) if c in df.columns else 0
    for c in _NCE_MASTER_FIRST:
        if c not in df.columns:
            df[c] = ''
    df['$Name'] = df['$Name'].fillna('').astype(str).str.strip()
    df['$_PrimaryGroup'] = df['$_PrimaryGroup'].fillna('').astype(str).str.strip()
    agg = {c: 'sum' for c in _NCE_MASTER_NUM}
    agg.update({c: 'first' for c in _NCE_MASTER_FIRST})
    out = df.groupby(['$Name', '$_PrimaryGroup'], as_index=False).agg(agg)
    return out[_NCE_MASTER_COLS]


def list_nce_branch_masters(company_name: str, fy: str):
    """Branch names already extracted for the NCE master (group mode)."""
    d = paths.masters_dir(company_name, fy)
    return sorted(p.stem[len("_branch_"):] for p in d.glob("_branch_*.csv"))


def consolidate_nce_master(company_name: str, fy: str):
    """Sum all extracted branch masters into financials/masters/master.csv.
    Returns (n_branches, n_ledgers)."""
    d = paths.masters_dir(company_name, fy)
    files = sorted(d.glob("_branch_*.csv"))
    if not files:
        raise FileNotFoundError("No branch masters extracted yet for this year.")
    df = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    out = _consolidate_master_df(df)
    out.to_csv(d / "master.csv", index=False)
    print(f"✅ NCE master consolidated from {len(files)} branch(es): {len(out)} ledgers.")
    return len(files), len(out)


def build_nce_master_from_ls(company_name: str, fy: str):
    """Reuse the Ledger-Scrutiny consolidated master to build the NCE master —
    no Tally connection. Sums by (ledger name + primary group), so a group's
    branch-wise LS master collapses to one consolidated NCE master. Writes
    financials/masters/master.csv (LS data is never modified). Returns n_ledgers."""
    src = paths.consolidated_dir(company_name, fy) / "Conso_MasterData.csv"
    if not src.exists():
        raise FileNotFoundError(
            "No Ledger Scrutiny master for this year — run the LS extraction "
            "first, or extract fresh from Tally.")
    out = _consolidate_master_df(pd.read_csv(src))
    dest_dir = paths.masters_dir(company_name, fy)
    os.makedirs(str(dest_dir), exist_ok=True)
    out.to_csv(dest_dir / "master.csv", index=False)
    print(f"✅ NCE master built from Ledger Scrutiny: {len(out)} ledgers.")
    return len(out)


def extract_msme_verify(company_name: str, fy: str, companies, upto=None,
                        concern_type: str = "Single Company", replace_existing: bool = True,
                        progress=None):
    """43B(h) next-year verification: Sundry Creditors lines of the year AFTER `fy`,
    from 1-April to `upto`, read from each ticked company one month at a time.
    Single company -> msme/msme_verify.csv. Group concern -> one
    msme_verify_<branch_file_stem(company)>.csv per company with a Branch column;
    payments are pooled by party, so the branch is for display only.
    replace_existing removes this year's other msme_verify files (always, for a single
    company), so nothing is counted twice.
    Returns {"branches": [(company, rows)], "warnings": [...]}."""
    from engines import tally_xml as tx
    if not company_name:
        raise ValueError("Company name is required")
    single = concern_type == "Single Company"
    companies = _check_tally(companies, single)
    y = int(str(fy)[:4]) + 1
    d_from, d_end = tx.fy_dates(f"{y}-{(y + 1) % 100:02d}")
    d_to = upto or d_end
    if not d_from <= d_to <= d_end:
        raise ValueError(f"The date must be between {d_from:%d-%b-%Y} and {d_end:%d-%b-%Y}")
    batches = list(tx.months(d_from, d_to))
    pulled, warnings_, sets, n = [], [], {}, 0
    for co in companies:
        parts = []
        for b_from, b_to in batches:
            parts.append(tx.voucher_lines(co, b_from, b_to))
            n += 1
            if progress:
                progress(f"{co}: {b_from:%b-%Y}", n / (len(companies) * len(batches)))
        t = normalize_txn_columns(clean_df(pd.concat(parts, ignore_index=True)))
        if t.empty:
            warnings_.append(f"'{co}' has no vouchers from {d_from:%d-%b-%Y} to {d_to:%d-%b-%Y}. "
                             "Is it next year's company, and open in Tally?")
            continue
        sets[co] = _vch_set(t)
        t = t[t['$Led_BaseGroup'].astype(str).str.strip().str.lower() == 'sundry creditors']
        t = t[MSME_COLS].copy()
        if not single:
            t.insert(0, "Branch", co)
        pulled.append((co, t))
    if pulled:                                    # keep the old files when nothing was read
        out_dir = paths.msme_dir(company_name, fy)
        out_dir.mkdir(parents=True, exist_ok=True)
        keep = set()
        for co, t in pulled:
            f = out_dir / ("msme_verify.csv" if single else f"msme_verify_{branch_file_stem(co)}.csv")
            t.to_csv(f, index=False)
            keep.add(f.name.lower())
        for f in out_dir.glob("msme_verify*.csv"):
            if (replace_existing or single) and f.name.lower() not in keep:
                f.unlink()
                print(f"Removed old verification file {f.name}")
    return {"branches": [(co, len(t)) for co, t in pulled],
            "warnings": warnings_ + _same_vouchers(sets)}


MSME_COLS = ['$VoucherNumber', '$VoucherId', '$Date', '$VoucherTypeName', '$VchTypeParent',
             '$Particulars', '$Amount', '$Led_Parent', '$Led_Group', '$Led_BaseGroup',
             '$Party_LedName']


def _finish_extract(df_transactions, ledger_full_df, groups_df):
    """Shared post-processing of one company's raw pull: PAN from GSTIN, BS/PL
    nature + gross-profit flag on the master, party derivation on the voucher
    lines. Used by main_xml() for each company."""
    # Auto fill PAN from GSTIN in master data
    ledger_full_df['$PAN'] = ledger_full_df.apply(
        lambda row: str(row['$_PartyGSTIN1'])[2:12]
        if str(row['$PAN']).strip() in ['', 'nan', 'None', 'Missing']
        and len(str(row['$_PartyGSTIN1']).strip()) == 15
        else row['$PAN'], axis=1
    )
    
    # Enrich ledger master with BS/PL and GP
    ledger_full_df = ledger_full_df.merge(
        groups_df[['$_PrimaryGroup', '$IsRevenue', '$AffectsGrossProfit']],
        left_on='$_PrimaryGroup',
        right_on='$_PrimaryGroup',
        how='left'
    )
    ledger_full_df['$Nature_Led'] = ledger_full_df['$IsRevenue'].apply(
        lambda x: 'PL' if x == 1 else 'BS')
    ledger_full_df['$GP'] = ledger_full_df['$AffectsGrossProfit'].apply(
        lambda x: 1 if x == 1 else 0)
    ledger_full_df.drop(columns=['$IsRevenue', '$AffectsGrossProfit'], inplace=True)

    # Build master lookup once — used in both passes
    master_map = ledger_full_df.set_index('$Name')[
        ['$_PartyGSTIN1', '$PAN']
    ].to_dict('index')

    # ── Pass 1: Blank party derive ────────────────────────────────────────────
    print("Deriving party ledgers and splitting multi-party expenses...")
    df_transactions = derive_party_ledger(df_transactions, master_map)

    # Auto fill PAN from GSTIN where missing
    def fill_pan_from_gstin(row):
        pan   = str(row['$Led_PAN']).strip()
        gstin = str(row['$Led_GSTIN']).strip()
        if pan in ['', 'nan', 'None', 'Missing'] and len(gstin) == 15:
            return gstin[2:12]
        return row['$Led_PAN']
    df_transactions['$Led_PAN'] = df_transactions.apply(fill_pan_from_gstin, axis=1)
    print("✅ PAN auto-filled from GSTIN where missing.")


    # ── Stats ─────────────────────────────────────────────────────────────────
    flag_counts = df_transactions['$Party_Flag'].value_counts().to_dict()
    print(f"✅ Flag summary: {flag_counts}")

    return df_transactions, ledger_full_df


def _save_single_company_extras(df_transactions, ledger_full_df, txn_out_dir):
    """Single Company only: filter options, export log, Conso master and RP
    ledger list straight into consolidated/ (no consolidation step needed)."""
    try:
        import json
        from datetime import datetime
        filt = df_transactions.copy()
        filter_options = {
            "tds_ledgers": sorted(filt[filt['$Led_BaseGroup'] == 'Duties & Taxes']['$Particulars'].dropna().unique().tolist()),
            "party_names": sorted(filt['$Party_LedName'].dropna().unique().tolist()),
            "expenses"   : sorted(filt[filt['$Led_BaseGroup'].isin(['Direct Expenses','Indirect Expenses'])]['$Particulars'].dropna().unique().tolist()),
            "gst_ledgers": sorted(filt[filt['$Led_BaseGroup'] == 'Duties & Taxes']['$Particulars'].dropna().unique().tolist())
        }
        with open(os.path.join(txn_out_dir, "Filter_Options.json"), 'w') as f:
            json.dump(filter_options, f)
        with open(os.path.join(txn_out_dir, "Export_Log.txt"), 'w') as f:
            f.write(f"Export Date: {datetime.now()}\nFile Name, Number of Rows\nTransactions_1.csv, {len(df_transactions)}\n")
        ledger_full_df.to_csv(os.path.join(txn_out_dir, "Conso_MasterData.csv"), index=False)
        INCLUDE_GROUPS = {
            'Sundry Debtors', 'Sundry Creditors',
            'Loans (Liability)', 'Loans & Advances (Asset)',
            'Capital Account', 'Investments',
            'Secured Loans', 'Unsecured Loans',
            'Bank Accounts', 'Bank OD Accounts'
        }
        rp_ledgers = sorted(
            ledger_full_df[ledger_full_df['$_PrimaryGroup'].isin(INCLUDE_GROUPS)]['$Name']
            .dropna().unique().tolist()
        )
        with open(os.path.join(txn_out_dir, "RP_Ledgers.json"), 'w') as f:
            json.dump(rp_ledgers, f)
        print("✅ Filter options, log and master saved to consolidated.")
    except Exception as e:
        print(f"⚠️ Post-extract save failed: {e}")


# ── Month-wise closing stock (entered on stock ledgers) ───────────
STOCK_COLS = ['LedName', 'LedParent', 'StockDate', 'StockAmount']


def _save_stock(raw, ledger_master, out_file):
    """Keep only Stock-in-Hand ledgers (by the ledger master's primary group);
    a dated entry without an amount stays blank (= not entered). Writes nothing when there is
    no month-wise stock, and removes a stale file in that case."""
    if os.path.exists(out_file):
        os.remove(out_file)
    if raw is None or raw.empty or ledger_master is None or ledger_master.empty:
        return 0
    names = set(ledger_master.loc[ledger_master['$_PrimaryGroup'].astype(str).str.strip()
                                  == 'Stock-in-Hand', '$Name'].astype(str).str.strip())
    s = raw[raw['LedName'].astype(str).str.strip().isin(names)].copy()
    if s.empty:
        return 0
    # Blank amount = not entered (kept blank; the dashboards carry the previous value).
    s['StockAmount'] = pd.to_numeric(s['StockAmount'], errors='coerce')
    s[STOCK_COLS].to_csv(out_file, index=False)
    print(f"✅ Month-wise stock: {len(s)} dated value(s) -> {os.path.basename(out_file)}")
    return len(s)


# ── Branch files (group concern) ─────────────────────────────────────────────
_BAD_FILE_CHARS_RE = re.compile(r'[\/:*?"<>|]')


def branch_file_stem(company):
    """File-name stem for a branch named after its Tally company:
    'ABC, Mumbai(2025-26)' -> 'ABC,_Mumbai(2025-26)'. Characters Windows does
    not allow in file names become '-'; spaces become '_'."""
    return _BAD_FILE_CHARS_RE.sub('-', str(company).strip()).replace(' ', '_')


def list_existing_branches(company_name: str, fy: str):
    """Branch file stems already extracted for this year (current year only)."""
    d = paths.extracted_dir(company_name, fy)
    if not d.exists():
        return []
    return sorted(f.name[:-len("_Transactions.csv")] for f in d.glob("*_Transactions.csv"))


# ── Extraction (Tally XML; no TDL needed, Tally's own period is ignored) ─────
def main_xml(company_name: str, fy: str, companies, concern_type: str = "Group Concern",
             replace_existing: bool = True, progress=None, days=None, upto=None):
    """STEP 1 over Tally's XML server, one month per request, so even very large
    companies never run Tally out of memory. Each ticked Tally company is read
    for the whole tax year chosen in the app (Tally's own period is ignored).

    upto: last date to extract (internal audits: 1-Apr .. audit date); default the
    year end. Ledger closing balances are then as at that date.
    Single Company: exactly one company; files as follows
      (consolidated/Transactions_1.csv + extras, extracted/<name>_MasterData.csv).
    Group Concern: one branch per company (extracted/<stem>_*.csv).
    progress(text, fraction) is called as batches finish (for a progress bar).
    Returns {"seconds", "branches": [(company, stem, txn_rows, ledgers)], "warnings"}."""
    from engines import tally_xml as tx
    if not company_name:
        raise ValueError("Company name is required")
    single = concern_type == "Single Company"
    companies = _check_tally(companies, single)
    stems = ([company_name.strip().replace(" ", "_")] if single
             else [branch_file_stem(c) for c in companies])

    t0 = time.time()
    d_from, d_to = tx.fy_dates(fy)
    if upto is not None:
        if not (d_from <= upto <= d_to):
            raise ValueError(f"'Data up to' must be within the tax year ({d_from:%d-%b-%Y} "
                             f"to {d_to:%d-%b-%Y})")
        d_to = upto
    batches = list(tx.months(d_from, d_to, days))
    steps = len(companies) * (len(batches) + 1)
    done_steps = 0

    def tick(text):
        nonlocal done_steps
        done_steps += 1
        if progress:
            progress(text, min(done_steps / steps, 1.0))
        print(text)

    out_dir = paths.extracted_dir(company_name, fy)
    out_dir.mkdir(parents=True, exist_ok=True)
    warnings_, done, vch_sets = [], [], {}
    for co, stem in zip(companies, stems):
        parts = []
        for b_from, b_to in batches:
            parts.append(tx.voucher_lines(co, b_from, b_to))
            tick(f"{co}: {b_from:%b-%Y} — {len(parts[-1]):,} lines")
        txn = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=tx.TXN_COLS)
        led = tx.ledger_master(co, d_from, d_to)
        grp = tx.groups_master(co).drop_duplicates(subset=['$_PrimaryGroup'])
        stock = tx.stock_closing(co)
        tick(f"{co}: masters — {len(led):,} ledgers")
        if txn.empty and led.empty:
            warnings_.append(f"'{co}' returned no data — is it open in Tally?")
            continue
        txn = normalize_txn_columns(clean_df(txn))
        led = clean_df(led)
        led.insert(7, '$Nature_Led', '')
        txn, led = _finish_extract(txn, led, grp)
        if single:
            cons = paths.consolidated_dir(company_name, fy)
            cons.mkdir(parents=True, exist_ok=True)
            txn.to_csv(cons / "Transactions_1.csv", index=False)
            led.to_csv(out_dir / f"{stem}_MasterData.csv", index=False)
            _save_single_company_extras(txn, led, str(cons))
        else:
            txn.to_csv(out_dir / f"{stem}_Transactions.csv", index=False)
            led.to_csv(out_dir / f"{stem}_MasterData.csv", index=False)
        _save_stock(stock, led, str(out_dir / f"{stem}_Stock.csv"))
        done.append((co, stem, len(txn), len(led)))
        vch_sets[co] = _vch_set(txn)

    warnings_ += _same_vouchers(vch_sets)
    if replace_existing and done and not single:
        keep = {s.lower() for _, s, _, _ in done}
        for f in (list(out_dir.glob("*_Transactions.csv")) + list(out_dir.glob("*_MasterData.csv"))
                  + list(out_dir.glob("*_Stock.csv"))):
            if f.name.startswith("PrevYear_"):
                continue
            stem = next(f.name[:-len(sfx)] for sfx in ("_Transactions.csv", "_MasterData.csv",
                                                       "_Stock.csv") if f.name.endswith(sfx))
            if stem.lower() not in keep:
                f.unlink()
                print(f"Removed old branch file {f.name}")
    if done:
        import company_info
        company_info.save_data_period(company_name, fy, d_from, d_to)
    print("✅ XML extraction completed!")
    return {"seconds": round(time.time() - t0, 1), "branches": done, "warnings": warnings_}
