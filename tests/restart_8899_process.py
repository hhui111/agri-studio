import os
import signal
import time
import urllib.request

pid = 75719
print(f"Checking if PID {pid} is alive...")
try:
    os.kill(pid, 0)
    print(f"PID {pid} is alive. Sending SIGTERM...")
    os.kill(pid, signal.SIGTERM)
    print(f"SIGTERM sent to PID {pid}.")
except ProcessLookupError:
    print(f"PID {pid} not found.")
except Exception as e:
    print(f"Error signaling PID {pid}: {e}")

# Wait for 8899 to restart
print("Waiting for 8899 to come back online...")
for i in range(15):
    time.sleep(1)
    try:
        with urllib.request.urlopen("http://127.0.0.1:8899/api/health", timeout=1) as resp:
            if resp.status == 200:
                print(f"8899 is ONLINE! (Attempt {i+1})")
                break
    except Exception:
        print(f"Waiting for 8899... ({i+1}/15)")
