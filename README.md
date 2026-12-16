# Ontario Energy Settlement & Reconciliation Engine

Independent educational energy analytics portfolio project: a repeatable, auditable monthly **customer settlement simulation**, not an official IESO or commercial billing calculation.

## Results from the verified November 2026 run

| Control or result | Verified output |
|---|---:|
| Public IESO daily XML reports | 30 |
| Validated hourly market prices | 720 |
| Fictional hourly site-meter records | 2,160 |
| Seeded meter data exceptions detected | 4 |
| Python vs independent SQLite SQL agreement | 3 of 3 sites |
| Databricks Spark SQL run (author-reported output) | Successful, matching run ID |
| Automatically generated demonstration statements | 2 |
| Site held due to a simulated legacy statement mismatch | 1 ($12.50 absolute difference) |
| Automated tests | 16 passed |
| Total calculated illustrative net amount | CAD $99,544.83 |
| Amount represented by released demonstration statements | CAD $89,673.09 |

These are model results, **not actual customer savings, payments, earnings or production settlements**. The meter data, customer identities, service fee and legacy statement are fictional. Market prices are actually published IESO observations.

## Business problem and architecture

Replace repetitive spreadsheet-style financial calculations with a traceable Python workflow that validates data, computes hourly amounts, independently recomputes totals using SQL, compares against a mock legacy statement and blocks unresolved exceptions from PDF release.

1. **Raw (bronze):** 30 original public day-ahead Ontario zonal price XML reports, plus synthetic meter records. A dirty fixture contains one missing key, one duplicated key and two out-of-range readings.
2. **Validated (silver):** enforce exactly 24 published delivery-hour labels per report, one price per date/hour, and one valid meter row per site/date/hour. Preserve source URL, revision, creation timestamp and SHA-256. Do not silently fill missing data. The clean meter fixture represents a replacement dataset, not an automated correction to live data.
3. **Calculated (gold):** join validated prices and meters, calculate charges and credits in integer Canadian cents with an explicit interval-level rounding rule, and aggregate by customer site.
4. **Independent reconciliation:** SQL recomputes amounts from price and meter inputs rather than merely summing the Python ledger. Compare all components and counts. A separate mock legacy statement uses Decimal calculations, with a deliberate $12.50 difference for SITE-003.
5. **Release control:** only exact matches generate demonstration PDF statements. All unresolved items remain in the held-settlement report. Input and output hashes identify the audit snapshot.

## Data source and assumptions

- IESO report: [Day-Ahead Hourly Ontario Zonal Energy Price](https://reports-public.ieso.ca/public/DAHourlyOntarioZonalPrice/), November 1–30, 2026. Each original XML is retained as downloaded and its report revision and SHA-256 appear in the output source manifest. Report files can be revised by the publisher; the bundled files are the fixed vintage used here.
- [IESO report description](https://reports-public.ieso.ca/docrefs/helpfile/DAHourlyOntarioZonalPrice.pdf) explains the hourly pricing fields and delivery hour labels 1–24. We preserve the published date/hour key rather than interpret it as a local timestamp.
- [Introduction to the IESO Settlement Process (May 2025)](https://www.ieso.ca/-/media/Files/IESO/Document-Library/settlements/Introduction-to-the-IESO-Settlement-Process.pdf) describes the real settlement process, including adjustments not represented here.
- Meter imports and exports are deterministic synthetic integer kWh at three fictional sites. Seed 1729. This is not actual meter telemetry or a physical dispatch model.
- Imagined customer contract: use hourly DA zonal price as a benchmark for both import and export, and a fixed illustrative import-only service fee of CAD $2.50/MWh. It is **not** Rodan's, IESO's or any real customer's tariff.
- Each hourly charge is rounded to cents, half away from zero. Negative energy prices are allowed; the November fixture itself is positive. Negative-pricing and half-cent edge cases are separately tested. Net amount = import charge − export credit + service fee.
- No real-time deviations, LFDA, uplift, taxes, regulated delivery charges, loss adjustments or actual contract terms. The price-indexed contract simulation is intentionally simplified. The mock legacy statement difference is planted for demonstration, not a discovered real billing error.
- Price and meter validation are blocking gates. No settlement is calculated on the deliberately dirty fixture.

## Run locally (Python + SQLite)

From this folder:

    python -m pip install -r requirements.txt
    python -m unittest discover -s tests -v
    python run.py --out output

A run requires a new or empty output directory to prevent stale statements. The price period and sample customer scope are configured in src/settlement.py. The frozen XML files are bundled; no network is necessary. To fetch the same filenames again in a different folder:

    python fetch_prices.py --start 2026-11-01 --end 2026-11-30 --directory fresh_xml

Compare raw-report hashes before replacing the frozen snapshot. Downloads are not required and the publisher can revise reports or retire old files.

## Run hands-on in Databricks Free Edition

1. Create your own workspace using [Databricks Free Edition](https://docs.databricks.com/aws/en/getting-started/free-edition).
2. In Workspace, select a folder and use **Import** to upload notebooks/energy_settlement_walkthrough.ipynb. [Notebook import documentation](https://docs.databricks.com/aws/en/notebooks/notebook-export-import).
3. Connect the notebook to serverless compute and run cells in sequence, reading each explanation and inspecting intermediate results.
4. The notebook embeds the unchanged raw report bytes. It uses Databricks Spark SQL when a live spark session is available; otherwise it clearly labels the SQLite fallback. ReportLab is required for PDFs; if absent, install it in the notebook with the %pip install reportlab command before running the workflow.
5. Confirm the printed SQL backend is **Spark SQL** and inspect the results. Use the notebook's output path or workspace file browser to locate generated files. Free Edition is quota-limited and workspace permissions may differ.
6. Explain the release gate yourself: one site has a deliberately seeded discrepancy and must not receive a PDF.

**Validation status:** The Python + SQLite engine, data, 16 tests, PDFs, and notebook fallback were executed and verified locally. The portfolio author subsequently ran the notebook in Databricks Free Edition and reported Spark SQL, run ID 79e9da389f91407b, 2,160 validated ledger rows and two generated statements, matching the local run. See examples/databricks_run_evidence.txt for the transcribed output. Add the exported executed notebook (with outputs if available) to preserve direct evidence. This is not deployed production code.

## SQL / legacy workflow translation

| Spreadsheet-style step | Python/SQL replacement |
|---|---|
| Manually load daily price exports | XML parser + source hashes |
| VLOOKUP date and hour to attach a price | Validated join on delivery date and hour |
| Check duplicates / blank rows | Explicit expected-key and range checks |
| ROUND(price × kWh / 1000, 2) on each dollar component | Exact integer-cent equivalent of interval rounding, supporting signed rates |
| SUMIFS by customer | Independent SQL GROUP BY from raw validated inputs |
| Compare old and new invoice totals | Site-level comparison with exact acceptance threshold |
| Export a statement from Excel | PDF generation only when status is RECONCILED |

This comparison documents a migration pattern; no proprietary VBA macro was accessed or reverse-engineered.

## File guide

- src/settlement.py: parsing, deterministic fictional meter generation, gates, tariff math, SQL reconciliation, release decisions.
- src/reporting.py: customer-ready demonstration PDF.
- sql/reconcile.sql: independent formula and aggregate query, designed for SQLite or Spark SQL.
- run.py, fetch_prices.py: reproducible runner and download utility.
- tests/test_settlement.py: 16 automated tests.
- data/raw/ieso/: 30 source XML reports.
- examples/november_2026/: verified output dataset, exception report, audit manifest, reconciled statements, held item.
- notebooks/energy_settlement_walkthrough.ipynb: self-contained guided notebook for Databricks or Colab.
- requirements.txt: ReportLab for PDF generation; core computation uses Python standard library.

## Interview practice

Explain how we establish a unique interval key, why missing meters block downstream processing, why integer cents avoid floating-point drift, why independent SQL reconciliation differs from summing the calculated ledger, what the planted discrepancy means, and which market charges are excluded. Next production-design steps: authoritative meter delivery, contract versions, exception ownership and approvals, Delta tables, access controls and scheduled jobs.

## Suggested GitHub description

Educational settlement automation using public IESO day-ahead price reports, synthetic customer meters, Python and independent SQL reconciliation, exception gates, and auditable demonstration PDF statements.
