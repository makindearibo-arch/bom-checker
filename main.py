import requests
import smtplib
import os
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime

CLIENT_ID = os.environ.get("ZOHO_CLIENT_ID")
CLIENT_SECRET = os.environ.get("ZOHO_CLIENT_SECRET")
REFRESH_TOKEN = os.environ.get("ZOHO_REFRESH_TOKEN")
ORG_ID = os.environ.get("ZOHO_ORG_ID", "850905503")
NOTIFY_EMAIL = os.environ.get("NOTIFY_EMAIL", "makinde.aribo@micmakin.com")
SMTP_HOST = os.environ.get("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER")
SMTP_PASS = os.environ.get("SMTP_PASS")

def get_access_token():
    resp = requests.post("https://accounts.zoho.com/oauth/v2/token", data={
        "grant_type": "refresh_token",
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "refresh_token": REFRESH_TOKEN,
    })
    data = resp.json()
    if "access_token" not in data:
        raise Exception(f"Failed to get access token: {data}")
    return data["access_token"]

def get_assemblies(token):
    headers = {"Authorization": f"Zoho-oauthtoken {token}"}
    all_assemblies = []
    page = 1
    while True:
        resp = requests.get(
            "https://www.zohoapis.com/inventory/v1/assemblyorders",
            headers=headers,
            params={
                "organization_id": ORG_ID,
                "filter_by": "Status.assembled",
                "per_page": 200,
                "page": page,
                "sort_column": "assembly_date",
                "sort_order": "D",
            }
        )
        data = resp.json()
        assemblies = data.get("assembly_orders", [])
        if not assemblies:
            break
        all_assemblies.extend(assemblies)
        if not data.get("page_context", {}).get("has_more_page", False):
            break
        page += 1
    return all_assemblies

def get_bom(token, item_id):
    headers = {"Authorization": f"Zoho-oauthtoken {token}"}
    resp = requests.get(
        f"https://www.zohoapis.com/inventory/v1/compositeitems/{item_id}",
        headers=headers,
        params={"organization_id": ORG_ID}
    )
    data = resp.json()
    return data.get("composite_item", {}).get("mapped_items", [])

def check_discrepancies(token, assemblies):
    discrepancies = []
    for assembly in assemblies:
        assembly_number = assembly.get("assembly_order_number", "")
        assembly_name = assembly.get("item_name", "")
        warehouse = assembly.get("warehouse_name", "")
        build_date = assembly.get("assembly_date", "")
        item_id = assembly.get("item_id")
        actual_components = assembly.get("line_items", [])

        actual_map = {}
        for comp in actual_components:
            actual_map[str(comp.get("item_id"))] = float(comp.get("quantity", 0))

        bom_items = get_bom(token, item_id)
        if not bom_items:
            continue

        missing = []
        for bom_item in bom_items:
            bom_item_id = str(bom_item.get("item_id"))
            bom_item_name = bom_item.get("name", "Unknown")
            bom_qty = float(bom_item.get("quantity", 0))
            actual_qty = actual_map.get(bom_item_id, 0.0)
            if actual_qty < bom_qty:
                missing.append({
                    "name": bom_item_name,
                    "required": bom_qty,
                    "used": actual_qty,
                    "short": round(bom_qty - actual_qty, 4)
                })

        if missing:
            discrepancies.append({
                "assembly_number": assembly_number,
                "assembly_name": assembly_name,
                "warehouse": warehouse,
                "build_date": build_date,
                "missing": missing
            })
    return discrepancies

def send_email(discrepancies):
    today = datetime.now().strftime("%d %b %Y")
    subject = f"BOM Discrepancy Alert - {len(discrepancies)} Partial Build(s) - {today}"
    rows = ""
    for d in discrepancies:
        missing_text = "<br>".join([
            f"{m['name']} (Required: {m['required']} | Used: {m['used']} | Short: {m['short']})"
            for m in d["missing"]
        ])
        rows += f"""<tr>
            <td style="padding:8px;border:1px solid #ddd;">{d['assembly_number']}</td>
            <td style="padding:8px;border:1px solid #ddd;">{d['assembly_name']}</td>
            <td style="padding:8px;border:1px solid #ddd;">{d['warehouse']}</td>
            <td style="padding:8px;border:1px solid #ddd;">{d['build_date']}</td>
            <td style="padding:8px;border:1px solid #ddd;">{missing_text}</td>
        </tr>"""

    html = f"""<h2 style="color:#d9534f;">BOM Discrepancy Report - {today}</h2>
    <p>{len(discrepancies)} assembly order(s) with missing components:</p>
    <table style="border-collapse:collapse;width:100%;font-family:Arial,sans-serif;font-size:13px;">
        <tr style="background:#f5f5f5;">
            <th style="padding:8px;border:1px solid #ddd;text-align:left;">Assembly #</th>
            <th style="padding:8px;border:1px solid #ddd;text-align:left;">Item</th>
            <th style="padding:8px;border:1px solid #ddd;text-align:left;">Warehouse</th>
            <th style="padding:8px;border:1px solid #ddd;text-align:left;">Date</th>
            <th style="padding:8px;border:1px solid #ddd;text-align:left;">Missing Components</th>
        </tr>{rows}
    </table>
    <br><p style="color:#888;font-size:11px;">Sent automatically by Micmakin BOM Discrepancy Checker</p>"""

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = SMTP_USER
    msg["To"] = NOTIFY_EMAIL
    msg.attach(MIMEText(html, "html"))

    with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
        server.starttls()
        server.login(SMTP_USER, SMTP_PASS)
        server.sendmail(SMTP_USER, NOTIFY_EMAIL, msg.as_string())
    print(f"Email sent: {subject}")

def main():
    print(f"[{datetime.now()}] Starting BOM check...")
    token = get_access_token()
    print("Access token OK")
    assemblies = get_assemblies(token)
    print(f"Found {len(assemblies)} assemblies")
    if not assemblies:
        print("No assemblies. Done.")
        return
    discrepancies = check_discrepancies(token, assemblies)
    print(f"Found {len(discrepancies)} discrepancies")
    if discrepancies:
        send_email(discrepancies)
    else:
        print("No discrepancies. No email sent.")
    print(f"[{datetime.now()}] Done.")

if __name__ == "__main__":
    main()
