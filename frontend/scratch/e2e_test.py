import httpx
import time
import uuid

API_BASE = "http://localhost:8000"

def run_e2e():
    client = httpx.Client(base_url=API_BASE, timeout=300.0)
    
    email = f"test_{uuid.uuid4()}@example.com"
    password = "SecurePassword123!"
    
    print("1. Register user")
    res = client.post("/auth/register", json={
        "email": email,
        "password": password,
        "full_name": "E2E Test User"
    })
    print(res.status_code)
    if res.status_code != 201:
        return
        
    print("2. Login")
    res = client.post("/auth/login", json={
        "email": email,
        "password": password
    })
    print(res.status_code)
    token = res.json()["access_token"]
    
    client.headers.update({"Authorization": f"Bearer {token}"})
    
    print("3. Configure email provider")
    res = client.post("/api/email-provider/connect", json={
        "provider_type": "smtp",
        "smtp_host": "smtp.example.com",
        "smtp_port": 587,
        "smtp_username": email,
        "smtp_password": "password",
        "from_email": email,
        "from_name": "Test User"
    })
    print(res.status_code)
    
    print("4. Verify deliverability")
    res = client.get("/api/deliverability/health")
    print(res.status_code)
    
    print("5. Discover leads")
    res = client.post("/api/lead-discovery/start", json={
        "keywords": f"AI companies {uuid.uuid4().hex[:8]}",
        "location": "San Francisco",
        "max_results": 2
    })
    print(res.status_code, res.text.encode('utf-8'))
    if res.status_code != 201:
        return
    job_id = res.json()["id"]
    
    print("Waiting for discovery job...")
    while True:
        res = client.get(f"/api/lead-discovery/jobs/{job_id}")
        status = res.json()["status"]
        print("Status:", status)
        if status in ("completed", "failed", "cancelled"):
            break
        time.sleep(2)
        
    print("6. Review discovered leads")
    res = client.get(f"/api/lead-discovery/{job_id}/companies?limit=10")
    print(res.status_code)
    cards = res.json()
    if not cards:
        print("No cards found.")
        return
        
    domain_ids = [c["id"] for c in cards if c.get("best_email")]
    if not domain_ids:
        print("No emails found.")
        return
        
    print("7. Add leads to Lead Management")
    res = client.post(f"/api/lead-discovery/{job_id}/bulk-import", json={
        "discovered_domain_ids": domain_ids
    })
    print(res.status_code, res.text.encode('utf-8'))
    
    print("Checking leads")
    res = client.get("/leads")
    leads_resp = res.json()
    leads = leads_resp.get("leads", [])
    if not leads:
        print("No leads in DB")
        return
        
    lead_id = leads[0]["id"]
    
    print("8. Run Research Agent (Enrich)")
    res = client.post(f"/leads/{lead_id}/enrich")
    print(res.status_code, res.text.encode('utf-8'))
    
    # Wait for research to finish if needed
    time.sleep(5)
    
    print("9. Generate email")
    res = client.post("/api/generate-email", json={
        "lead_id": lead_id,
        "context": "We sell B2B software."
    })
    print(res.status_code, res.text.encode('utf-8'))
    if res.status_code == 200:
        email_body = res.json().get("body", "Test body")
    else:
        email_body = "Test body"
        
    print("10. Run spam/quality check")
    res = client.post("/api/spam-check", json={
        "subject": "Hello",
        "body": email_body
    })
    print(res.status_code, res.text.encode('utf-8'))
    
    print("11. Create campaign")
    res = client.post("/api/campaigns", json={
        "name": "E2E Campaign",
        "description": "Test"
    })
    print(res.status_code, res.text.encode('utf-8'))
    campaign_id = res.json()["id"]
    
    print("12. Add approved leads")
    res = client.post(f"/api/campaigns/{campaign_id}/leads", json={
        "lead_ids": [lead_id]
    })
    print(res.status_code, res.text.encode('utf-8'))
    
    print("13. Start campaign")
    res = client.post(f"/api/{campaign_id}/activate")
    print(res.status_code, res.text.encode('utf-8'))
    
    print("Done E2E journey.")

if __name__ == "__main__":
    run_e2e()
