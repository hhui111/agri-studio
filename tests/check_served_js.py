import urllib.request
import re

url = "http://127.0.0.1:8899/static/js/tabs/matrix_publish.js"
try:
    with urllib.request.urlopen(url, timeout=3) as resp:
        content = resp.read().decode('utf-8')
        print(f"Status: {resp.status}, length: {len(content)}")
        if "synthTs > pubTs" in content:
            print("FOUND: synthTs > pubTs in served file!")
        else:
            print("NOT FOUND in served file! Searching for synthTs:")
            for m in re.finditer(r"synthTs", content):
                start = max(0, m.start() - 50)
                end = min(len(content), m.start() + 50)
                print(content[start:end])
except Exception as e:
    print(f"Error: {e}")
