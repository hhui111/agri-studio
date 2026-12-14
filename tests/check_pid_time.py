try:
    import psutil
    p = psutil.Process(24928)
    from datetime import datetime
    ctime = datetime.fromtimestamp(p.create_time()).strftime("%Y-%m-%d %H:%M:%S")
    print(f"PID 24928 create time: {ctime}")
    print(f"PID 24928 cmdline: {p.cmdline()}")
except Exception as e:
    print(f"Error: {e}")
