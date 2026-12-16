"""Build a self-contained walkthrough with original raw XML."""
import json, base64, gzip
from pathlib import Path
ROOT=Path(__file__).parent
core=(ROOT/"src/settlement.py").read_text()
pdf=(ROOT/"src/reporting.py").read_text()
query=(ROOT/"sql/reconcile.sql").read_text()
raw={p.name:p.read_bytes().decode("utf-8") for p in sorted((ROOT/"data/raw/ieso").glob("*.xml"))}
assert all(txt.encode()==(ROOT/"data/raw/ieso"/name).read_bytes() for name,txt in raw.items())
encoded=base64.b64encode(gzip.compress(json.dumps(raw).encode(),mtime=0)).decode()
cells=[]
def md(s): cells.append({"cell_type":"markdown","metadata":{},"source":s.splitlines(keepends=True)})
def code(s): cells.append({"cell_type":"code","execution_count":None,"metadata":{},"outputs":[],"source":s.splitlines(keepends=True)})
md("""# Ontario Energy Settlement & Reconciliation Engine
**Guided portfolio exercise | November 2026 | Actual public IESO prices, fictional customers and meter records**

We implement an illustrative customer contract benchmarked to Ontario day-ahead prices, not actual IESO settlements or a real bill. Complete each stage yourself. Inspect every control and, on Databricks, verify that independent reconciliation runs using **Spark SQL**. The Python and SQLite path are locally tested; Databricks-specific execution requires your own workspace.

Data source: [IESO public XML directory](https://reports-public.ieso.ca/public/DAHourlyOntarioZonalPrice/). Real settlement rules include more components; see [IESO settlement guide](https://www.ieso.ca/-/media/Files/IESO/Document-Library/settlements/Introduction-to-the-IESO-Settlement-Process.pdf).
""")
md("""## 0 — Environment
The core engine uses Python's standard library. Run %pip install reportlab **only if** ReportLab is not already available; on Databricks use a new first cell for that command, then restart Python if prompted. Statement PDFs are demonstration documents, not payable invoices.""")
code("""import importlib.util
print("ReportLab available:", importlib.util.find_spec("reportlab") is not None)
print("Databricks Spark session available:", "spark" in globals())
""")
md("## 1 — Load reusable engine functions\nThe cell defines the ingestion, validation, calculation, and reconciliation functions. Review the functions; do not confuse these independent simulations with production IESO rules.")
code(core)
md("## 2 — Ingest and validate real source reports\nThe following cell contains a compressed, exact copy of the 30 original XML reports, so you can reproduce the frozen source without making network requests. Parse source names, revisions, delivery dates and zonal price; preserve SHA-256 lineage. Each report must contain hours 1–24 exactly once.")
code(f"""import base64, gzip, json
RAW_SNAPSHOT = {encoded!r}
raw_reports={{k:v.encode("utf-8") for k,v in json.loads(gzip.decompress(base64.b64decode(RAW_SNAPSHOT))).items()}}
prices=ingest_reports(raw_reports)
print("Reports:",len(raw_reports),"Validated hourly observations:",len(prices))
print("Price range (CAD/MWh):",min(float(p["price_cad_mwh"]) for p in prices),max(float(p["price_cad_mwh"]) for p in prices))
print(prices[0])
""")
md("## 3 — Meter data and quality gate\nThree fictional sites × 720 delivery intervals. Four intentionally planted errors test the gate; the separate corrected fixture stands in for an authorized replacement data delivery. We never silently impute an invalid meter.")
code("""meter=simulate_meter(prices)
dirty=corrupt_meter(meter)
issues=validate_meter(dirty,prices)
print("Seeded exceptions:",len(issues))
for issue in issues: print(issue)
try:
    calculate(prices,dirty)
except ValueError as error:
    print("PASS: invalid input blocked",error)
else:
    raise AssertionError("Dirty pipeline should have been blocked")
assert validate_meter(meter,prices)==[]
print("Corrected fixture:",len(meter),"validated intervals")
""")
md("## 4 — Calculate the settlement ledger\nFor this illustrative contract alone, per-hour import charge = price × imported MWh; export credit = price × exported MWh; service charge = CAD $2.50/MWh of imports. Exact integer-cent rounding per monetary component. Net due = import charge − export credit + service charge.")
code("""ledger=calculate(prices,meter)
py_summary=summarize(ledger)
print("Ledger rows:",len(ledger))
for item in py_summary: print(item)
assert all(r["net_due_cents"]==r["import_cost_cents"]-r["export_credit_cents"]+r["service_fee_cents"] for r in ledger)
""")
md("## 5 — Recompute using independent SQL\nThis SQL starts from validated meter and price inputs, not the calculated ledger. On Databricks the cell uses Spark DataFrames and temporary SQL views. Other notebooks use SQLite for the same independent query. Inspect printed backend and all components; do not claim Databricks unless Spark SQL actually runs.")
code(f"""RECONCILE_SQL={query!r}
if "spark" in globals():
    spark.createDataFrame([{{k:r[k] for k in ("delivery_date","hour","price_cents_mwh")}} for r in prices]).createOrReplaceTempView("price")
    spark.createDataFrame([{{k:r[k] for k in ("site_id","delivery_date","hour","import_kwh","export_kwh")}} for r in meter]).createOrReplaceTempView("meter")
    spark.createDataFrame([{{"fee_cents_mwh":FEE_CENTS_PER_MWH}}]).createOrReplaceTempView("contract")
    sql_summary=[r.asDict() for r in spark.sql(RECONCILE_SQL).collect()]
    sql_backend="Spark SQL"
else:
    sql_summary=sql_reconcile(prices,meter,RECONCILE_SQL)
    sql_backend="SQLite SQL (local fallback)"
print("SQL backend:",sql_backend)
print("Python == independent SQL:",py_summary==sql_summary)
assert py_summary==sql_summary
""")
md("## 6 — Mock legacy statement comparison and release control\nThe fictional reference file includes a deliberate $12.50 discrepancy at SITE-003. The gate compares every available SQL component and reference net due. A nonzero difference is held, not silently reconciled.")
code("""reference=legacy_reference(prices,meter)
result=reconcile(py_summary,sql_summary,reference)
for r in result: print(r["site_id"],r["status"],f"net CAD {r['net_due_cents']/100:,.2f}",f"variance CAD {r['variance_cents']/100:,.2f}")
assert [r["status"] for r in result]==["RECONCILED","RECONCILED","HELD"]
""")
md("## 7 — Generate auditable customer-ready demonstration statements\nThe release function rejects any held settlement. Export the detail ledger, control evidence, source manifest and approved PDF examples to a fresh folder. If ReportLab is absent, install it as described in step 0 before continuing.")
code(pdf)
code("""from datetime import datetime, timezone
source_manifest=[{k:r[k] for k in ("delivery_date","source_file","source_url","revision","created_at","source_sha256")} for r in prices if r["hour"]==1]
config={"period_start":START,"period_end":END,"currency":"CAD","service_fee_cents_mwh":FEE_CENTS_PER_MWH,"meter_seed":1729,"rounding":"half away from zero per hourly monetary component","pricing":"illustrative customer contract indexed to DA Ontario zonal energy price","customer_meter_reference":"simulated"}
snapshot=hashlib.sha256(json.dumps([source_manifest,config,meter,reference],sort_keys=True).encode()).hexdigest()
run_id=snapshot[:16]
out=Path.cwd()/("settlement_demo_"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f"))
out.mkdir(parents=True, exist_ok=False)
for name,rows in [
    ("market_prices.csv",prices),("source_manifest.csv",source_manifest),("meter_raw_dirty.csv",dirty),
    ("meter_corrected_fixture.csv",meter),("meter_quality_exceptions.csv",issues),("settlement_interval_ledger.csv",ledger),
    ("python_summary.csv",py_summary),("sql_summary.csv",sql_summary),("legacy_reference_simulated.csv",reference),
    ("reconciliation_report.csv",result),("held_settlements.csv",[r for r in result if r["status"]=="HELD"])]:
    write_csv(out/name,rows)
for r in result:
    if r["status"]=="RECONCILED":
        draw_statement(out/"statements"/f"{r['site_id']}_demo_statement.pdf",r,SITES[r["site_id"]]["customer"],START,END,FEE_CENTS_PER_MWH,run_id)
audit={"run_id":run_id,"snapshot_sha256":snapshot,**config,"sql_backend":sql_backend,"price_intervals":len(prices),
       "ledger_rows":len(ledger),"quality_exceptions":len(issues),"reconciled":sum(r["status"]=="RECONCILED" for r in result),
       "held":sum(r["status"]=="HELD" for r in result),
       "output_sha256":{str(f.relative_to(out)):hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(out.rglob("*")) if f.is_file()}}
(out/"audit_manifest.json").write_text(json.dumps(audit,indent=2))
print("Output path:",out)
print("Statements issued:",len(list((out/"statements").glob("*.pdf"))))
assert not (out/"statements"/"SITE-003_demo_statement.pdf").exists()
""")
md("""## 8 — Interpret the results and prepare for an interview
- Why are raw XML and source hashes retained?
- Why does a duplicate/missing meter gate fail closed?
- Why does a price-indexed simulation not constitute actual IESO settlement experience?
- Why independently calculate SQL totals instead of querying the Python ledger?
- How would you add real-time deviation adjustments, contract versions, Delta persistence, scheduled jobs and a formal approval process?
""")
nb={"cells":cells,"metadata":{"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"},"language_info":{"name":"python","version":"3"}},"nbformat":4,"nbformat_minor":4}
(ROOT/"notebooks/energy_settlement_walkthrough.ipynb").write_text(json.dumps(nb,indent=1))
