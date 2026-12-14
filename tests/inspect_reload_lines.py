with open("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/agri_studio.py", "r", encoding="utf-8") as f:
    lines = f.readlines()

for idx in [8798, 8799, 8800, 8811, 8812, 8813, 8963, 8964, 8965, 9165, 9166, 9167, 9361, 9362, 9363]:
    print(f"{idx}: {lines[idx-1].rstrip()}")
