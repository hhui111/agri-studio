import urllib.request

try:
    with urllib.request.urlopen("http://127.0.0.1:8899/api/health", timeout=2) as resp:
        print("Status:", resp.status)
        print("Response:", resp.read().decode('utf-8'))
except Exception as e:
    print("Health check failed:", e)

try:
    with urllib.request.urlopen("http://127.0.0.1:8899/api/matrix_publish/tasks", timeout=2) as resp:
        print("Tasks endpoint status:", resp.status)
except Exception as e:
    print("Tasks check failed:", e)
