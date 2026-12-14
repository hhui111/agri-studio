import os
import signal

try:
    os.kill(24928, signal.SIGTERM)
    print("SIGTERM sent successfully")
except Exception as e:
    print(f"Failed to send SIGTERM: {type(e).__name__}: {e}")
