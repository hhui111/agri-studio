import subprocess

try:
    res = subprocess.run(["pgrep", "-fl", "python"], capture_output=True, text=True)
    print("Python processes:")
    print(res.stdout)
except Exception as e:
    print("Error:", e)
