import os
import sys
from dotenv import load_dotenv

load_dotenv()
from app.services.pdl_service import PDLService

def main():
    api_key = os.getenv("PDL_API_KEY")
    if not api_key:
        print("❌ Error: PDL_API_KEY not found in .env")
        return
        
    print(f"✅ Loaded PDL_API_KEY: {api_key[:5]}...{api_key[-5:] if len(api_key) > 10 else ''}")
    
    svc = PDLService(api_key=api_key)
    test_domain = sys.argv[1] if len(sys.argv) > 1 else "openai.com"
        
    print(f"\\n🔍 Searching for decision makers at: {test_domain}")
    
    # We will temporarily print raw output inside test_pdl.py to see exactly what PDL is saying
    import requests
    query = f"SELECT * FROM person WHERE job_company_website='{test_domain}' AND job_title_levels IN ('cxo', 'owner', 'partner', 'director', 'vp')"
    params = {'api_key': api_key, 'sql': query, 'size': 5}
    response = requests.get('https://api.peopledatalabs.com/v5/person/search', params=params)
    print(f"RAW STATUS: {response.status_code}")
    print(f"RAW JSON: {response.text[:1000]}")
    
    results = svc.search_decision_makers(test_domain, limit=5)
    
    if not results:
        print("\\n⚠️ No results found or API error occurred.")
        return
        
    print(f"\n✅ Found {len(results)} decision makers:")
    for i, r in enumerate(results, 1):
        print(f"\n[{i}] {r['title']}")
        print(f"    Name:  {r['first_name']} {r['last_name']}")
        print(f"    Email: {r['email']}")
        print(f"    LinkedIn: {r['linkedin']}")

if __name__ == "__main__":
    main()
