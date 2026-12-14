import urllib.request
import json

try:
    with urllib.request.urlopen("http://127.0.0.1:8899/api/health", timeout=3) as resp:
        print("Status:", resp.status)
        data = resp.read().decode("utf-8")
        print("Data:", data[:200])
except Exception as e:
    print("Health check failed:", e)
