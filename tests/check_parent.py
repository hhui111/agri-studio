import psutil

p = psutil.Process(24928)
print("PID:", p.pid)
print("Name:", p.name())
print("Cmdline:", p.cmdline())
print("Status:", p.status())
print("Username:", p.username())
print("Create time:", p.create_time())
try:
    print("PPID:", p.ppid())
    print("CWD:", p.cwd())
except Exception as e:
    print("PPID error:", e)
