"""Deterministic educational settlement engine, deliberately not an ISO billing implementation."""
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import csv
import hashlib
import random
import sqlite3
import xml.etree.ElementTree as ET

NS = {"i": "http://www.ieso.ca/schema"}
BASE_URL = "https://reports-public.ieso.ca/public/DAHourlyOntarioZonalPrice"
START, END = "2026-11-01", "2026-11-30"
FEE_CENTS_PER_MWH = 250  # illustrative $2.50/MWh on imported energy
SITES = {
    "SITE-001": {"customer": "Maple Works", "capacity_kwh": 2200, "base": 1150},
    "SITE-002": {"customer": "Harbour Logistics", "capacity_kwh": 1800, "base": 800},
    "SITE-003": {"customer": "Cedar Energy", "capacity_kwh": 2400, "base": 350},
}
# All customer names and meter values are fictional.

def date_keys(start=START, end=END):
    a,b=date.fromisoformat(start),date.fromisoformat(end)
    if b<a: raise ValueError("Inverted date range")
    return [(str(a+timedelta(days=d)), h) for d in range((b-a).days+1) for h in range(1,25)]

def exact_price_cents(value):
    x=Decimal(value)*100
    if not x.is_finite() or x!=x.to_integral_value():
        raise ValueError(f"Price must have at most two decimals: {value}")
    return int(x)

def parse_report(payload, source_name):
    root=ET.fromstring(payload)
    if root.get("docID")!="DAHourlyOntarioZonalPrice": raise ValueError("Unexpected report type")
    delivery=root.findtext("i:DocBody/i:DeliveryDate",namespaces=NS)
    date.fromisoformat(delivery)
    revision=root.findtext("i:DocHeader/i:DocRevision",namespaces=NS)
    created=root.findtext("i:DocHeader/i:CreatedAt",namespaces=NS)
    if not revision or not created: raise ValueError("Missing report provenance")
    checksum=hashlib.sha256(payload).hexdigest()
    rows=[]
    for interval in root.findall("i:DocBody/i:HourlyPriceComponents",NS):
        h=int(interval.findtext("i:PricingHour",namespaces=NS))
        raw=interval.findtext("i:ZonalPrice",namespaces=NS)
        rows.append({"delivery_date":delivery,"hour":h,"price_cents_mwh":exact_price_cents(raw),
                     "price_cad_mwh":f"{Decimal(raw):.2f}",
                     "price_flag":interval.findtext("i:Flag",default="",namespaces=NS),
                     "source_file":source_name,"source_url":f"{BASE_URL}/{source_name}",
                     "revision":revision,"created_at":created,"source_sha256":checksum})
    if sorted(r["hour"] for r in rows)!=list(range(1,25)):
        raise ValueError(f"{source_name}: expected exactly hours 1–24")
    return rows

def ingest_reports(report_payloads, start=START, end=END):
    rows=[r for name, payload in sorted(report_payloads.items()) for r in parse_report(payload,name)]
    actual=Counter((r["delivery_date"],r["hour"]) for r in rows)
    if actual!=Counter(date_keys(start,end)):
        raise ValueError("Price coverage/uniqueness failed; no settlement permitted")
    return sorted(rows,key=lambda r:(r["delivery_date"],r["hour"]))

def simulate_meter(prices, seed=1729):
    rng=random.Random(seed)
    rows=[]
    for p in prices:
        h=p["hour"]; weekday=date.fromisoformat(p["delivery_date"]).weekday()<5
        for sid, cfg in SITES.items():
            # Fictional consumption profile and occasional fictional export.
            base=cfg["base"]+(260 if 8<=h<=18 else -145)+(90 if weekday else -80)
            imported=max(0,base+rng.randint(-80,80)); exported=0
            if sid=="SITE-003" and 11<=h<=15:
                exported=250+rng.randint(0,400); imported=0
            rows.append({"site_id":sid,"delivery_date":p["delivery_date"],"hour":h,
                         "import_kwh":imported,"export_kwh":exported,
                         "meter_record_id":f"{sid}/{p['delivery_date']}/{h:02d}"})
    return rows

def corrupt_meter(clean):
    rows=[dict(r) for r in clean]
    # Deliberate faults are on separate intervals.
    rows.append(dict(rows[0]))            # duplicate key
    rows.pop(12)                          # missing key
    rows[25]["import_kwh"]=-55            # invalid reading
    rows[40]["export_kwh"]=999999         # implausible reading
    return rows

def validate_meter(rows, prices):
    expected={(sid,p["delivery_date"],p["hour"]) for sid in SITES for p in prices}
    counts=Counter()
    issues=[]
    def add(code,key,detail):
        sid,d,h=key
        issues.append({"code":code,"site_id":sid,"delivery_date":d,"hour":h,"detail":detail})
    for row in rows:
        key=(row["site_id"],row["delivery_date"],row["hour"])
        counts[key]+=1
        if key not in expected:
            add("UNEXPECTED_KEY",key,"Unknown site or interval outside approved price calendar")
            continue
        cap=SITES[key[0]]["capacity_kwh"]
        imp,exp=row["import_kwh"],row["export_kwh"]
        if type(imp) is not int or type(exp) is not int:
            add("INVALID_METER",key,"Meter values must be integer kWh")
        elif not (0<=imp<=cap and 0<=exp<=cap):
            add("INVALID_METER",key,f"Meter readings outside 0–{cap} kWh per hourly interval")
    for key,n in sorted(counts.items()):
        if n>1: add("DUPLICATE_KEY",key,f"{n} rows for the same site/date/hour")
    for key in sorted(expected-set(counts)): add("MISSING_KEY",key,"No reading for expected interval")
    return sorted(issues,key=lambda v:(v["site_id"],v["delivery_date"],str(v["hour"]),v["code"]))

def round_cents(numerator):
    """Price cents/MWh x kWh / 1000, rounded half away from zero."""
    sign=-1 if numerator<0 else 1
    return sign*((abs(numerator)+500)//1000)

def calculate(prices, meter, fee_cents=FEE_CENTS_PER_MWH):
    issues=validate_meter(meter,prices)
    if issues: raise ValueError(f"Meter gate blocked calculation: {len(issues)} issues")
    pmap={(p["delivery_date"],p["hour"]):p for p in prices}
    ledger=[]
    for m in sorted(meter,key=lambda v:(v["site_id"],v["delivery_date"],v["hour"])):
        p=pmap[m["delivery_date"],m["hour"]]
        rate=p["price_cents_mwh"]
        ic=round_cents(rate*m["import_kwh"])
        ec=round_cents(rate*m["export_kwh"])
        fee=round_cents(fee_cents*m["import_kwh"])
        ledger.append({**m,"price_cents_mwh":rate,"price_cad_mwh":p["price_cad_mwh"],
                       "fee_cents_mwh":fee_cents,"import_cost_cents":ic,
                       "export_credit_cents":ec,"service_fee_cents":fee,
                       "net_due_cents":ic-ec+fee,"price_source_file":p["source_file"],
                       "price_source_sha256":p["source_sha256"]})
    return ledger

NUMERIC=("import_kwh","export_kwh","import_cost_cents","export_credit_cents","service_fee_cents","net_due_cents")
def summarize(ledger):
    groups=defaultdict(lambda:dict.fromkeys(NUMERIC,0))
    count=Counter()
    for r in ledger:
        key=r["site_id"]; count[key]+=1
        for c in NUMERIC: groups[key][c]+=r[c]
    return [{"site_id":sid,"intervals":count[sid],**vals} for sid,vals in sorted(groups.items())]

def decimal_cents(rate,quantity):
    return int((Decimal(rate)*Decimal(quantity)/Decimal(1000)).quantize(Decimal("1"),rounding=ROUND_HALF_UP))

def legacy_reference(prices,meter,fee_cents=FEE_CENTS_PER_MWH):
    """Fictional independent legacy-like charges, with a planted $12.50 statement error."""
    rates={(p["delivery_date"],p["hour"]):p["price_cents_mwh"] for p in prices}
    totals=defaultdict(int)
    for m in meter:
        r=rates[m["delivery_date"],m["hour"]]
        totals[m["site_id"]]+=decimal_cents(r,m["import_kwh"])-decimal_cents(r,m["export_kwh"])+decimal_cents(fee_cents,m["import_kwh"])
    totals["SITE-003"]+=1250
    return [{"site_id":site,"reference_statement_id":f"LEGACY-DEMO-{site}",
            "reference_due_cents":val,"reference_type":"simulated_legacy"} for site,val in sorted(totals.items())]

def sql_reconcile(prices,meter,sql,fee=FEE_CENTS_PER_MWH):
    with sqlite3.connect(":memory:") as conn:
        conn.row_factory=sqlite3.Row
        conn.execute("CREATE TABLE price (delivery_date TEXT, hour INTEGER, price_cents_mwh INTEGER, PRIMARY KEY(delivery_date,hour))")
        conn.execute("CREATE TABLE meter (site_id TEXT, delivery_date TEXT, hour INTEGER, import_kwh INTEGER, export_kwh INTEGER, PRIMARY KEY(site_id,delivery_date,hour))")
        conn.execute("CREATE TABLE contract (fee_cents_mwh INTEGER NOT NULL)")
        conn.execute("INSERT INTO contract VALUES (?)",(fee,))
        conn.executemany("INSERT INTO price VALUES (?,?,?)",[(r["delivery_date"],r["hour"],r["price_cents_mwh"]) for r in prices])
        conn.executemany("INSERT INTO meter VALUES (?,?,?,?,?)",[(r["site_id"],r["delivery_date"],r["hour"],r["import_kwh"],r["export_kwh"]) for r in meter])
        return [dict(r) for r in conn.execute(sql)]

def reconcile(summary,sql_summary,reference):
    py={r["site_id"]:r for r in summary}
    sq={r["site_id"]:r for r in sql_summary}
    ref={r["site_id"]:r for r in reference}
    if set(py)!=set(sq) or set(py)!=set(ref) or len(py)!=len(summary) or len(sq)!=len(sql_summary) or len(ref)!=len(reference):
        raise ValueError("Missing or duplicate reconciliation keys")
    out=[]
    for sid,p in sorted(py.items()):
        comparisons=["intervals",*NUMERIC]
        diffs=[c for c in comparisons if p[c]!=sq[sid][c]]
        difference=p["net_due_cents"]-ref[sid]["reference_due_cents"]
        status="RECONCILED" if not diffs and difference==0 else "HELD"
        out.append({**p,"sql_due_cents":sq[sid]["net_due_cents"],"sql_mismatch_fields":";".join(diffs),
                    "reference_due_cents":ref[sid]["reference_due_cents"],
                    "reference_statement_id":ref[sid]["reference_statement_id"],
                    "variance_cents":difference,"status":status,
                    "hold_reason":"" if status=="RECONCILED" else ("SQL mismatch" if diffs else "Legacy statement variance")})
    return out

def write_csv(path,rows,columns=None):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    if columns is None:
        if not rows: raise ValueError("Supply columns for an empty result")
        columns=list(rows[0])
    with path.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=columns); w.writeheader(); w.writerows(rows)
