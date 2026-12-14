import subprocess
import time
from pathlib import Path
import psutil

def check_and_restart():
    agri_pids = []
    for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
        try:
            cmd = proc.info.get('cmdline') or []
            cmd_str = " ".join(cmd)
            if "agri_studio.py" in cmd_str and proc.pid != psutil.Process().pid:
                agri_pids.append(proc)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

    print(f"Found running agri_studio processes: {[p.pid for p in agri_pids]}")
    for p in agri_pids:
        print(f"Terminating PID {p.pid}...")
        try:
            p.terminate()
            p.wait(timeout=5)
        except Exception as e:
            print(f"Kill fallback for PID {p.pid}: {e}")
            try:
                p.kill()
            except Exception:
                pass

    time.sleep(1)

    # 启动新的后台进程
    log_file = Path("/path/to/home/csMVP/agri_studio/agri_studio.log")
    with open(log_file, "a", encoding="utf-8") as out:
        new_proc = subprocess.Popen(
            ["/opt/miniconda3/bin/python", "-u", "agri_studio.py"],
            cwd="/path/to/home/csMVP/agri_studio",
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    print(f"Successfully spawned new agri_studio.py with PID {new_proc.pid}")

    # 等待端口就绪
    time.sleep(2)
    import urllib.request
    try:
        req = urllib.request.Request("http://127.0.0.1:8899/api/ping")
        with urllib.request.urlopen(req, timeout=3) as res:
            print("Ping response status:", res.status)
    except Exception as e:
        print("Ping error (might use different ping endpoint):", e)

if __name__ == "__main__":
    check_and_restart()
