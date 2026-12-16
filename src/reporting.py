"""Generate a clearly labelled demonstration statement only after all controls pass."""
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
from reportlab.lib.colors import HexColor, white

NAVY=HexColor("#173953")
TEAL=HexColor("#147D79")
MUTED=HexColor("#526578")
LINE=HexColor("#D8E1E8")

def dollars(cents):
    return (f"-${abs(cents)/100:,.2f}" if cents<0 else f"${cents/100:,.2f}")

def draw_statement(path, row, customer, start, end, fee_cents, run_id):
    if row["status"]!="RECONCILED" or row["variance_cents"]!=0 or row["sql_mismatch_fields"]:
        raise ValueError("Held settlement cannot be issued")
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    c=canvas.Canvas(str(path),pagesize=letter, invariant=True)
    c.setTitle(f"Illustrative settlement statement - {row['site_id']}")
    c.setAuthor("Independent educational portfolio")
    W,H=letter
    c.setFillColor(NAVY); c.rect(0,H-116,W,116,fill=1,stroke=0)
    c.setFillColor(white); c.setFont("Helvetica-Bold",20)
    c.drawString(42,H-45,"Energy settlement statement")
    c.setFont("Helvetica",10); c.drawString(42,H-65,f"Delivery period: {start} to {end}  |  CAD")
    c.setFont("Helvetica-Bold",11); c.drawString(42,H-89,"EDUCATIONAL DEMONSTRATION - NOT PAYABLE")
    c.setFillColor(NAVY); c.setFont("Helvetica-Bold",15); c.drawString(42,644,customer)
    c.setFont("Helvetica",10); c.setFillColor(MUTED)
    c.drawString(42,627,f"Fictional customer  |  {row['site_id']}  |  {row['intervals']} hourly records")
    c.drawString(42,611,f"Statement ID: DEMO-{row['site_id']}-{end.replace('-','')}")
    c.setFillColor(HexColor("#EAF6F5")); c.roundRect(42,526,528,64,8,fill=1,stroke=0)
    c.setFillColor(TEAL); c.setFont("Helvetica-Bold",10); c.drawString(56,568,"ILLUSTRATIVE NET AMOUNT")
    c.setFont("Helvetica-Bold",23); c.drawString(56,540,dollars(row["net_due_cents"]))
    c.setFont("Helvetica-Bold",10); c.drawRightString(554,560,"RECONCILED")
    c.setFont("Helvetica",9); c.drawRightString(554,543,"Python, SQL and mock statement agree")
    c.setFillColor(NAVY); c.setFont("Helvetica-Bold",12); c.drawString(42,493,"Metered energy & settlement components")
    c.setFont("Helvetica",10)
    cells=[("Imported energy",f"{row['import_kwh']/1000:,.3f} MWh"),
           ("Exported energy",f"{row['export_kwh']/1000:,.3f} MWh"),
           ("Energy import charge",dollars(row["import_cost_cents"])),
           ("Export energy credit (subtracted)",dollars(row["export_credit_cents"])),
           ("Illustrative service charge",dollars(row["service_fee_cents"])),
           ("Net amount",dollars(row["net_due_cents"]))]
    y=472
    for idx,(label,value) in enumerate(cells):
        c.setStrokeColor(LINE); c.line(42,y-9,570,y-9)
        c.setFillColor(NAVY if idx==5 else MUTED)
        c.setFont("Helvetica-Bold" if idx==5 else "Helvetica",10)
        c.drawString(42,y,label); c.drawRightString(570,y,value)
        y-=29
    c.setFillColor(NAVY); c.setFont("Helvetica-Bold",12); c.drawString(42,279,"Control summary")
    c.setFont("Helvetica",10); c.setFillColor(MUTED)
    for i,l in enumerate([
        f"Independent SQL net amount: {dollars(row['sql_due_cents'])}",
        f"Simulated legacy reference: {dollars(row['reference_due_cents'])}",
        f"Reference variance: {dollars(row['variance_cents'])} (exact match)",
        f"Run ID: {run_id}"]): c.drawString(42,260-i*16,l)
    c.setStrokeColor(LINE); c.line(42,191,570,191)
    c.setFillColor(NAVY); c.setFont("Helvetica-Bold",11); c.drawString(42,174,"Basis and limitations")
    c.setFillColor(MUTED); c.setFont("Helvetica",9.5)
    lines=[
        "Hourly IESO day-ahead Ontario zonal energy prices from public XML reports;",
        "fictional meter readings and reference statement. Quantities converted from kWh to MWh.",
        f"Illustrative import-only service charge: {dollars(fee_cents)}/MWh; each hourly component rounded to cents.",
        "Excludes real-time imbalance, LFDA, uplift, regulated charges, taxes and contract-specific terms.",
        "Not an official IESO invoice, customer bill, commercial settlement or payment request."
    ]
    for i,l in enumerate(lines): c.drawString(42,156-i*14,l)
    c.setFont("Helvetica",8); c.drawString(42,36,"Portfolio example  •  Supporting interval ledger and audit manifest accompany this statement.")
    c.showPage(); c.save()
