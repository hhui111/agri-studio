"""财务审计 - 成本分析脚本"""
import json
from collections import defaultdict, Counter
from pathlib import Path
from datetime import datetime

COST_LOG = Path.home() / ".openclaw" / "workspace" / "audit" / "cost_logs.jsonl"
MODEL_PRICES = {
    "doubao-lite":   {"tier": "cheap",   "input": 0.3, "output": 0.6},
    "doubao-pro":    {"tier": "normal",  "input": 0.8, "output": 2.0},
    "doubao-1.5":    {"tier": "normal",  "input": 0.8, "output": 2.0},
    "deepseek-v3":   {"tier": "premium", "input": 1.0, "output": 2.0},
    "doubao-seedream": {"tier": "cheap", "per_image": 0.2},
    "seedream":      {"tier": "cheap",   "per_image": 0.2},
    "seedance":      {"tier": "normal",  "per_video": 2.0},
    "gemini-image":  {"tier": "cheap",   "per_image": 0.15},
    "edge_tts":      {"tier": "cheap",   "per_char": 0.00001},
}

def calc_cost(service, tokens_in=0, tokens_out=0, count=1):
    price = MODEL_PRICES.get(service, {})
    if "per_image" in price:
        return price["per_image"] * count
    elif "per_video" in price:
        return price["per_video"] * count
    elif "per_char" in price:
        return price["per_char"] * count
    else:
        return (tokens_in * price.get("input", 0) + tokens_out * price.get("output", 0)) / 1_000_000

if not COST_LOG.exists():
    print("NO_COST_DATA")
    exit(0)

logs = []
with open(COST_LOG) as f:
    for line in f:
        if line.strip():
            try:
                logs.append(json.loads(line))
            except:
                pass

today_str = datetime.now().strftime("%Y-%m-%d")
now = datetime.now()

# All time stats
total_calls = len(logs)
total_cost = 0.0
total_tok_in = 0
total_tok_out = 0
by_svc = Counter()
by_task = Counter()
by_tier = Counter()

for r in logs:
    svc = r.get("service", "?")
    task = r.get("task_type", "?")
    tier = r.get("tier", "unknown")
    ti = r.get("tokens_in", 0)
    to = r.get("tokens_out", 0)
    cnt = r.get("count", 1)
    cost = calc_cost(svc, ti, to, cnt)
    total_cost += cost
    total_tok_in += ti
    total_tok_out += to
    by_svc[svc] += 1
    by_task[task] += 1
    by_tier[tier] += 1

# Today only
today_logs = [r for r in logs if today_str in r.get("created_at", "")]
today_cost = 0.0
today_tok = 0
for r in today_logs:
    svc = r.get("service", "?")
    ti = r.get("tokens_in", 0)
    to = r.get("tokens_out", 0)
    cnt = r.get("count", 1)
    cost = calc_cost(svc, ti, to, cnt)
    today_cost += cost
    today_tok += ti + to

# This month (last 30 days)
month_logs = [r for r in logs if r.get("created_at", "")[:10] >= (now - __import__('datetime').timedelta(days=30)).strftime("%Y-%m-%d")]
month_cost = 0.0
for r in month_logs:
    svc = r.get("service", "?")
    ti = r.get("tokens_in", 0)
    to = r.get("tokens_out", 0)
    cnt = r.get("count", 1)
    cost = calc_cost(svc, ti, to, cnt)
    month_cost += cost

print(f"TOTAL_CALLS|{total_calls}")
print(f"TOTAL_COST|{total_cost:.4f}")
print(f"TOTAL_TOKENS_IN|{total_tok_in}")
print(f"TOTAL_TOKENS_OUT|{total_tok_out}")
print(f"TODAY_CALLS|{len(today_logs)}")
print(f"TODAY_COST|{today_cost:.4f}")
print(f"TODAY_TOKENS|{today_tok}")
print(f"MONTH_COST|{month_cost:.4f}")
print(f"---")
for svc, cnt in by_svc.most_common():
    print(f"SVC|{svc}|{cnt}")
print(f"---")
for task, cnt in by_task.most_common():
    print(f"TASK|{task}|{cnt}")
print(f"---")
for tier, cnt in by_tier.most_common():
    print(f"TIER|{tier}|{cnt}")