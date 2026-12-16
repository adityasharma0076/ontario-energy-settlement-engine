"""Run educational settlement pipeline with reproducible controls and release gate."""
from pathlib import Path
import argparse
import hashlib
import json
from src.settlement import *
from src.reporting import draw_statement

ROOT=Path(__file__).parent
ISSUE_COLUMNS=["code","site_id","delivery_date","hour","detail"]

def run(out_dir):
    out=Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise ValueError("Select a new or empty output directory to prevent stale statements")
    out.mkdir(parents=True,exist_ok=True)
    raw={f.name:f.read_bytes() for f in (ROOT/"data/raw/ieso").glob("*.xml")}
    price=ingest_reports(raw)
    clean=simulate_meter(price)
    dirty=corrupt_meter(clean)
    issues=validate_meter(dirty,price)
    if len(issues)!=4: raise AssertionError(f"Expected four seeded meter issues, got {issues}")
    # Must fail closed on dirty inputs; corrected readings are a separate synthetic replacement fixture.
    blocked=False
    try: calculate(price,dirty)
    except ValueError: blocked=True
    if not blocked: raise AssertionError("Dirty meter calculation was not blocked")
    clean_issues=validate_meter(clean,price)
    if clean_issues: raise AssertionError(clean_issues)
    ledger=calculate(price,clean)
    summary=summarize(ledger)
    query=(ROOT/"sql/reconcile.sql").read_text()
    sql_summary=sql_reconcile(price,clean,query)
    reference=legacy_reference(price,clean)
    result=reconcile(summary,sql_summary,reference)
    source_manifest=[{k:r[k] for k in ("delivery_date","source_file","source_url","revision","created_at","source_sha256")} for r in price if r["hour"]==1]
    config={"period_start":START,"period_end":END,"currency":"CAD","service_fee_cents_mwh":FEE_CENTS_PER_MWH,"meter_seed":1729,"rounding":"half away from zero per hourly monetary component","pricing":"illustrative customer contract indexed to DA Ontario zonal energy price","customer_meter_reference":"simulated"}
    snapshot=hashlib.sha256(json.dumps([source_manifest,config,clean,reference],sort_keys=True).encode()).hexdigest()
    run_id=snapshot[:16]
    for file,rows in [
        ("market_prices.csv",price),("source_manifest.csv",source_manifest),("meter_raw_dirty.csv",dirty),
        ("meter_corrected_fixture.csv",clean),("meter_quality_exceptions.csv",issues),
        ("settlement_interval_ledger.csv",ledger),("python_summary.csv",summary),("sql_summary.csv",sql_summary),
        ("legacy_reference_simulated.csv",reference),("reconciliation_report.csv",result),
        ("held_settlements.csv",[r for r in result if r["status"]=="HELD"])
    ]: write_csv(out/file,rows)
    approved=[r for r in result if r["status"]=="RECONCILED"]
    held=[r for r in result if r["status"]=="HELD"]
    for r in approved:
        draw_statement(out/"statements"/f"{r['site_id']}_demo_statement.pdf",r,SITES[r["site_id"]]["customer"],START,END,FEE_CENTS_PER_MWH,run_id)
    manifest={
        "run_id":run_id,"snapshot_sha256":snapshot,**config,
        "raw_market_reports":len(raw),"validated_price_intervals":len(price),
        "dirty_meter_rows":len(dirty),"quality_exceptions":len(issues),"dirty_run_blocked":blocked,
        "corrected_meter_intervals":len(clean),"clean_quality_exceptions":len(clean_issues),
        "ledger_rows":len(ledger),"sql_customer_totals_matching":sum(not r["sql_mismatch_fields"] for r in result),
        "statements_reconciled":len(approved),"statements_held":len(held),
        "net_due_all_cents":sum(r["net_due_cents"] for r in result),
        "net_due_released_demo_cents":sum(r["net_due_cents"] for r in approved),
        "held_variance_cents":sum(r["variance_cents"] for r in held),
        "controls": [{"control":"complete unique price hours","status":"PASS"},{"control":"seeded dirty-meter gate","status":"PASS"},{"control":"clean-meter coverage and range","status":"PASS"},{"control":"SQL independent reconciliation","status":"PASS" if all(not r["sql_mismatch_fields"] for r in result) else "FAIL"},{"control":"legacy statement release gate","status":"HELD" if held else "PASS"}],
        "release_policy":"only exact SQL and legacy mock matches receive demonstration PDFs"
    }
    manifest["output_sha256"]={str(f.relative_to(out)):hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(out.rglob("*")) if f.is_file()}
    (out/"audit_manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    print(json.dumps({k:v for k,v in manifest.items() if k!="output_sha256"},indent=2))
    return manifest

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--out",default=str(ROOT/"output"))
    run(p.parse_args().out)
