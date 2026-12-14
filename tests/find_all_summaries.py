from pathlib import Path

for base in [Path("/path/to/home/.openclaw"), Path("/path/to/home/csMVP")]:
    for p in base.glob("**/build_summary*.json"):
        print(p)
