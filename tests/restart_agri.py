import os
import signal
import subprocess
import time
import psutil
from pathlib import Path

def main():
    print("--- 准备停止旧的 8899 进程 ---")
    current_pid = os.getpid()
    for p in psutil.process_iter(['pid', 'name', 'cmdline']):
        try:
            if p.pid == current_pid:
                continue
            cmd = " ".join(p.info.get('cmdline') or [])
            if "agri_studio.py" in cmd:
                print(f"找到旧进程 PID {p.pid}，正在终止...")
                p.terminate()
                try:
                    p.wait(timeout=3)
                    print(f"PID {p.pid} 优雅退出。")
                except psutil.TimeoutExpired:
                    print(f"PID {p.pid} 超时未退出，强制 kill...")
                    p.kill()
                    p.wait(timeout=2)
                    print(f"PID {p.pid} 已强制 kill。")
        except (psutil.NoSuchProcess, psutil.AccessDenied) as e:
            print(f"进程异常: {e}")

    # 清除旧的 lock 文件（如果存在）
    lock_file = Path.home() / ".agri_studio" / "start_8899.listen.lock"
    if lock_file.exists():
        try:
            lock_file.unlink()
            print("清除旧的 start_8899.listen.lock 成功。")
        except Exception as e:
            print(f"清除锁文件失败: {e}")

    time.sleep(1)

    # 启动新的 8899 服务
    log_file = Path("/path/to/home/csMVP/agri_studio/agri_studio.log")
    print("正在拉起全新 8899 服务进程...")
    with open(log_file, "a", encoding="utf-8") as out:
        proc = subprocess.Popen(
            ["/opt/miniconda3/bin/python", "-u", "agri_studio.py"],
            cwd="/path/to/home/csMVP/agri_studio",
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    print(f"全新 8899 服务拉起成功！新 PID: {proc.pid}")

if __name__ == "__main__":
    main()
