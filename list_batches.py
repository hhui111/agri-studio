from pathlib import Path

batches = Path("/path/to/home/csMVP/agri_studio/data/fast_mix/batches")
if batches.exists():
    for p in sorted(batches.glob("*"), reverse=True)[:5]:
        print(f"Batch: {p.name}")
        for mp4 in p.glob("**/*.mp4"):
            print(f"  MP4: {mp4.name} ({mp4.stat().st_size / 1024 / 1024:.2f} MB)")
        for side in p.glob("**/*.voice.json"):
            print(f"  Voice JSON: {side.name} -> {side.read_text(encoding='utf-8')}")
else:
    print("Batches dir not found")
