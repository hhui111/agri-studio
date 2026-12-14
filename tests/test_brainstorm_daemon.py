import socket
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DAEMON = ROOT / "brainstorm_ai_daemon.py"


def test_duplicate_daemon_start_exits_cleanly_without_traceback():
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    port = listener.getsockname()[1]
    try:
        result = subprocess.run(
            [sys.executable, str(DAEMON), "--port", str(port)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=10,
        )
    finally:
        listener.close()

    assert result.returncode == 0
    assert "已被占用" in result.stdout
    assert "Traceback" not in result.stdout + result.stderr
