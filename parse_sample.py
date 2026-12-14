import re

with open("/tmp/sample_86089.txt", "r", encoding="utf-8", errors="ignore") as f:
    text = f.read()

threads = re.split(r'\n\s*(\d+\s+Thread_\d+)', text)
print(f"Total parts: {len(threads)}")
for i in range(1, len(threads), 2):
    header = threads[i]
    content = threads[i+1] if i+1 < len(threads) else ""
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    print(f"\n--- {header} ---")
    for l in lines[-8:]:
        print("  ", l)
