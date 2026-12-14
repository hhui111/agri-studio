import os

for pid in [75719, 2180]:
    try:
        os.kill(pid, 0)
        print(f"PID {pid} is ALIVE")
    except OSError as e:
        print(f"PID {pid} is DEAD ({e})")
