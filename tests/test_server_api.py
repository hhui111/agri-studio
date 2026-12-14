import json
import urllib.request

try:
    req = urllib.request.Request("http://localhost:8899/api/matrix_publish?action=list_state")
    with urllib.request.urlopen(req, timeout=5) as response:
        data = json.loads(response.read().decode("utf-8"))
        print(f"Status: {data.get('status')}, Tasks: {len(data.get('tasks', []))}")
        pending = [t for t in data.get('tasks', []) if t.get('status') == '待发布']
        print(f"Pending tasks count: {len(pending)}")
        for p in pending:
            print(f"  {p.get('account_name')}: {p.get('publish_time')} - {p.get('title', '')[:15]}")
except Exception as e:
    print(f"Error requesting local server: {e}")
