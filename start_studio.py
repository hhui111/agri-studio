import subprocess
import time
import urllib.request

def start_studio():
    print("=== 拉起 8899 服务 ===")
    cmd = ['launchctl', 'start', 'com.csmvp.agri.studio']
    subprocess.run(cmd)
    
    print("等待 8899 启动...")
    for i in range(20):
        time.sleep(1)
        try:
            req = urllib.request.Request("http://127.0.0.1:8899/api/health")
            with urllib.request.urlopen(req, timeout=2) as resp:
                if resp.status == 200:
                    print(f"✅ 8899 服务已成功启动！(耗时 {i+1}s)")
                    return True
        except Exception:
            pass
            
    # 如果 launchctl start 没有拉起，直接执行 start_8899.sh
    print("通过 start_8899.sh 启动...")
    subprocess.Popen(['/bin/bash', '/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/start_8899.sh'])
    for i in range(20):
        time.sleep(1)
        try:
            req = urllib.request.Request("http://127.0.0.1:8899/api/health")
            with urllib.request.urlopen(req, timeout=2) as resp:
                if resp.status == 200:
                    print(f"✅ 8899 服务已成功启动！(耗时 {i+1}s)")
                    return True
        except Exception:
            pass
    return False

if __name__ == '__main__':
    start_studio()
