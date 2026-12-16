import unittest
from pathlib import Path
from src.settlement import *

ROOT=Path(__file__).resolve().parents[1]
class SettlementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reports={f.name:f.read_bytes() for f in (ROOT/"data/raw/ieso").glob("*.xml")}
        cls.price=ingest_reports(cls.reports)
        cls.meter=simulate_meter(cls.price)
        cls.sql=(ROOT/"sql/reconcile.sql").read_text()

    def test_market_complete(self):
        self.assertEqual(len(self.reports),30)
        self.assertEqual(len(self.price),720)
        self.assertEqual(len({(p["delivery_date"],p["hour"]) for p in self.price}),720)
    def test_price_missing_day_blocks(self):
        reports=dict(self.reports); reports.pop(next(iter(reports)))
        with self.assertRaises(ValueError): ingest_reports(reports)
    def test_price_duplicate_blocks(self):
        reports=dict(self.reports); reports["duplicate.xml"]=next(iter(reports.values()))
        with self.assertRaises(ValueError): ingest_reports(reports)
    def test_price_precision(self):
        self.assertEqual(exact_price_cents("-5.25"),-525)
        with self.assertRaises(ValueError): exact_price_cents("1.001")
    def test_meter_seed_reproducible(self):
        self.assertEqual(self.meter,simulate_meter(self.price)); self.assertEqual(len(self.meter),2160)
    def test_clean_meter(self):
        self.assertEqual(validate_meter(self.meter,self.price),[])
    def test_dirty_meter(self):
        issues=validate_meter(corrupt_meter(self.meter),self.price)
        self.assertEqual(Counter(x["code"] for x in issues),Counter({"INVALID_METER":2,"DUPLICATE_KEY":1,"MISSING_KEY":1}))
        with self.assertRaises(ValueError): calculate(self.price,corrupt_meter(self.meter))
    def test_unknown_site(self):
        meter=[dict(r) for r in self.meter]; meter[0]["site_id"]="UNAPPROVED"
        self.assertIn("UNEXPECTED_KEY",{i["code"] for i in validate_meter(meter,self.price)})
    def test_rounding_positive_and_negative(self):
        for n,ans in [(499,0),(500,1),(-499,0),(-500,-1),(1500,2),(-1500,-2),(0,0)]:
            self.assertEqual(round_cents(n),ans)
            self.assertEqual(round_cents(n),decimal_cents(n,1))
    def test_ledger_identity(self):
        ledger=calculate(self.price,self.meter)
        self.assertEqual(len(ledger),2160)
        self.assertTrue(all(r["net_due_cents"]==r["import_cost_cents"]-r["export_credit_cents"]+r["service_fee_cents"] for r in ledger))
    def test_sql_matches_all_components(self):
        self.assertEqual(summarize(calculate(self.price,self.meter)),sql_reconcile(self.price,self.meter,self.sql))
    def test_sql_negative_price(self):
        p=[dict(r) for r in self.price]; p[0]["price_cents_mwh"]=-525
        self.assertEqual(summarize(calculate(p,self.meter)),sql_reconcile(p,self.meter,self.sql))
    def test_legacy_variance_held(self):
        py=summarize(calculate(self.price,self.meter)); sql=sql_reconcile(self.price,self.meter,self.sql)
        merged=reconcile(py,sql,legacy_reference(self.price,self.meter))
        self.assertEqual([r["status"] for r in merged],["RECONCILED","RECONCILED","HELD"])
        self.assertEqual(merged[-1]["variance_cents"],-1250)
    def test_sql_mismatch_holds(self):
        py=summarize(calculate(self.price,self.meter)); sql=sql_reconcile(self.price,self.meter,self.sql)
        sql[0]["import_cost_cents"]+=1
        self.assertEqual(reconcile(py,sql,legacy_reference(self.price,self.meter))[0]["status"],"HELD")
    def test_duplicate_reference_blocks(self):
        py=summarize(calculate(self.price,self.meter)); sql=sql_reconcile(self.price,self.meter,self.sql)
        ref=legacy_reference(self.price,self.meter)
        with self.assertRaises(ValueError): reconcile(py,sql,ref+[ref[0]])
    def test_held_statement_cannot_generate(self):
        from src.reporting import draw_statement
        py=summarize(calculate(self.price,self.meter)); sql=sql_reconcile(self.price,self.meter,self.sql)
        held=reconcile(py,sql,legacy_reference(self.price,self.meter))[-1]
        with self.assertRaises(ValueError): draw_statement("should_not_exist.pdf",held,"Demo",START,END,FEE_CENTS_PER_MWH,"test")
if __name__=="__main__": unittest.main()
