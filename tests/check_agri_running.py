import psutil
from datetime import datetime

for p in psutil.process_iter(['pid', 'name', 'cmdline', 'create_time']):
    try:
        cmd = " ".join(p.info.get('cmdline') or [])
        if "agri_studio.py" in cmd:
            ctime = datetime.fromtimestamp(p.info['create_time']).strftime("%Y-%m-%d %H:%M:%S")
            print(f"PID: {p.info['pid']} | Created: {ctime} | Status: {p.status()} | Cmd: {cmd[:60]}")
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        pass
