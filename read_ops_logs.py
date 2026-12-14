# -*- coding: utf-8 -*-
import json
from pathlib import Path

ops_file = Path.home() / "csMVP" / "daily_ops_state.json"
if ops_file.exists():
    data = json.loads(ops_file.read_text(encoding="utf-8"))
    logs = data.get("logs") or []
    print(f"Total logs in daily_ops_state: {len(logs)}")
    for l in logs[-25:]:
        print("  ", l)
    print("Orchestrator error:", (data.get("orchestrator") or {}).get("error"))
    print("Heartbeat:", data.get("heartbeat_at"))
