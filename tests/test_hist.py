import ssl
import urllib.request
import json
import sys

try:
    with urllib.request.urlopen("http://127.0.0.1:8188/history") as resp:
        hist = json.loads(resp.read())
        # Print the last 5 UUIDs
        items = list(hist.items())[-5:]
        for pid, data in items:
            print(f"PID: {pid}")
            print(f"Outputs: {json.dumps(data.get('outputs', {}), indent=2, ensure_ascii=False)}")
            print("-" * 50)
except Exception as e:
    print(e)
