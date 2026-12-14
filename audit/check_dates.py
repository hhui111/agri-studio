"""分析成本日志时间段"""
import json
from datetime import datetime, timedelta

logs = []
with open('/path/to/home/.openclaw/workspace/audit/cost_logs.jsonl') as f:
    for line in f:
        if line.strip():
            try:
                logs.append(json.loads(line))
            except: pass

today = datetime.now().strftime('%Y-%m-%d')
yesterday = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')
week_ago = (datetime.now() - timedelta(days=7)).strftime('%Y-%m-%d')

t_logs = [r for r in logs if today in r.get('created_at','')]
y_logs = [r for r in logs if yesterday in r.get('created_at','')]
w_logs = [r for r in logs if r.get('created_at','')[:10] >= week_ago]

print(f'Today ({today}): {len(t_logs)} calls')
print(f'Yesterday ({yesterday}): {len(y_logs)} calls')
print(f'Last 7 days: {len(w_logs)} calls')
print(f'Date range: {logs[0]["created_at"][:10]} to {logs[-1]["created_at"][:10]}')
print(f'Total records: {len(logs)}')

# Latest record date
print(f'Latest record: {logs[-1]["created_at"]}')