# Tally TDL files

**Not needed for the recommended method.** LS Tool's default *Tally XML* extraction sends its own TDL with every request, so nothing has to be loaded in Tally. These files are only for the older *ODBC* method.

LS Tool reads Tally through ODBC (port 9400). These TDL files add the tables it reads. Load **one** of them in Tally (F1 → TDLs & Add-ons → F4) and restart Tally.

## Which file to load

| | `LS_V4.tdl` | `LS_V5.tdl` |
|---|---|---|
| Use for | Single companies, or group concerns extracted one branch at a time | Everything, including group concerns extracted **all branches at once** |
| Reads | Only the company that is active in Tally | The active company **and** every company loaded in Tally |
| Status | Kept for PCs that still point to it | Recommended |

Never load both: they define the same `DB_Mini` and `DB_Lite` tables, and Tally would see them twice. Also remove any older `DB_Mini` TDL.

## What each file contains

| Table | Contents | V4 | V5 |
|---|---|:-:|:-:|
| `DB_Mini` | Every accounting voucher line of the active company: voucher number and type, date, ledger, amount, the ledger's parent / group / primary group, the party with its GSTIN and PAN, and the supplier's invoice number | ✅ | ✅ |
| `DB_Lite` | `DB_Mini` summed by ledger, party and voucher type | ✅ | ✅ |
| `LS_Companies` | The list of companies loaded in Tally | | ✅ |
| `DB_Mini_Multi` | The same lines as `DB_Mini` for **every loaded company**, plus a `CompanyName` column | | ✅ |
| `Ledger_Multi` | Ledger master of every loaded company: parent, primary group, opening, closing and previous-year balance, GSTIN, PAN | | ✅ |
| `Groups_Multi` | Group master of every loaded company: BS/PL nature and gross-profit flag | | ✅ |
| `Stock_Closing` / `Stock_Closing_Multi` | Month-wise closing stock entered on ledgers (Ledger → Closing Balance by date), for the active company / every loaded company. Used by the Dashboards for monthly gross profit | | ✅ |

Both files leave out **optional and cancelled** vouchers and non-accounting vouchers (such as orders).

## Group concerns with V5

Each branch is its own Tally company. Open all of them together, then in LS Tool choose **Extract → All branches at once**. Each company becomes a branch named after the company. The 43B(h) MSME next-year verification has the same option: open every branch's next-year company together.

- **Untick a group company** in the list. It holds no vouchers of its own; it only repeats its members' vouchers, so they would be counted twice. LS Tool warns when two companies have the same vouchers.
- Tally has no usable "group company" flag. Asking Tally for a field it does not know can freeze it, so the TDL uses only standard fields.
