import urllib.request
import json

req_data = json.dumps({"action": "get_stock_business_types"}).encode("utf-8")
req = urllib.request.Request(
    "http://127.0.0.1:8899/api",
    data=req_data,
    headers={"Content-Type": "application/json"}
)

try:
    with urllib.request.urlopen(req, timeout=5) as resp:
        print("Status:", resp.status)
        data = resp.read().decode("utf-8")
        print("Response:", data[:200])
        print("Reload triggered successfully!")
except Exception as e:
    print("Request failed:", e)
