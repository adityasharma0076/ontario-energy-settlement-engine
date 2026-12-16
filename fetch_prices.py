"""Download a single vintage of public IESO daily DAM Ontario zonal price reports."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import URLError
import argparse
import time

BASE = "https://reports-public.ieso.ca/public/DAHourlyOntarioZonalPrice"
def filename(day):
    return f"PUB_DAHourlyOntarioZonalPrice_{day:%Y%m%d}.xml"

def fetch_one(day, directory):
    f = directory / filename(day)
    if f.exists():
        return f
    url = f"{BASE}/{f.name}"
    for retry in range(3):
        try:
            with urlopen(Request(url, headers={"User-Agent":"Portfolio research (public market data)"}), timeout=20) as resp:
                payload=resp.read()
            if b"<DeliveryDate>" not in payload:
                raise ValueError(f"Unexpected response for {day}")
            temp=f.with_suffix(".tmp")
            temp.write_bytes(payload)
            temp.replace(f)
            return f
        except (OSError, URLError, ValueError):
            if retry==2: raise
            time.sleep(2**retry)

if __name__ == "__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--start",default="2026-11-01")
    ap.add_argument("--end",default="2026-11-30")
    ap.add_argument("--directory",type=Path,default=Path(__file__).parent/"data/raw/ieso")
    ns=ap.parse_args()
    start,end=date.fromisoformat(ns.start),date.fromisoformat(ns.end)
    if end<start: raise SystemExit("End date precedes start")
    ns.directory.mkdir(parents=True,exist_ok=True)
    days=[start+timedelta(days=i) for i in range((end-start).days+1)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for f in pool.map(lambda day: fetch_one(day,ns.directory),days):
            print("Downloaded",f.name,flush=True)
