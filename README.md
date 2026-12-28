# Audit Lite (Ledger Scrutiny Tool)

A Windows desktop tool for Chartered Accountants. It reads data from Tally, runs scrutiny, TDS, GST, MSME and Clause 44 checks, shows dashboards, and presents the results in a local app.

Data stays on your computer or your own shared folder.

## Install (Windows)
1. Download `LS_Tool_Setup.exe` from the latest [release](https://github.com/Deepakca-IT/Ledger_Scrutiny_Tool/releases/latest).
2. Run it. Windows may warn about an unrecognised app: choose **More info, Run anyway**.
3. Open Tally with **Run as administrator** (so it can save the setting) and turn on the connection: **F1 (Help) → Settings → Connectivity → Client/Server configuration**: set **TallyPrime acts as** to **Both** (or Server) and the **port to 9400**, then restart Tally.

No TDL file and no ODBC setup is needed.

Upgrading from an older licensed version starts with empty data. The old `Documents\LSTool` folder is renamed, never deleted.

## Extracting from Tally
- Open the company (or every branch company of a group) in Tally. It does not have to be the active company.
- In Audit Lite, go to **Extract from Tally**, list the open companies, choose them and set **Data up to** (always from 1-April; for an internal audit pick the audit date).
- For a group concern the branches are joined automatically after each extraction.
- Tally is read one month at a time, so large companies do not run Tally out of memory.
- Use **Report period** at the top of every page to choose the months the reports cover.

## Auto-sync (optional)
Sidebar → **⏱ Auto-sync from Tally**: choose companies and times, then **Save & schedule**. Windows runs the sync at those times without opening the app: each company is extracted from 1-April up to the date you choose for it (**today**, **end of last month** or a **fixed date**) using the Tally company/branches you last extracted by hand (do one manual extraction first). Keep Tally open with those companies loaded (the Tally whose title shows **:9400**) and the PC logged in. The Overview shows the last result; log files are in the `logs` folder beside the data.

## Updates
The app checks GitHub each time it opens (at most once an hour). A new version downloads in the background and installs the next time you open the app. Use **Check for updates** in the sidebar to check now and see the progress. If a release needs new Python packages, the app asks you to run the new installer instead.

## Run from source
### Requirements
- Windows and Python 3.12
- Tally with the connection on port 9400 (see Install, step 3)

### Run
```
pip install -r requirements.txt
python web_server.py
```

## Important
- Review every result professionally before use.
- Never add client data, exports or reports to this repository or its issues.

## Licence
MIT. See [LICENSE](LICENSE).
