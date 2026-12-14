import urllib.request
import json

try:
    req = urllib.request.urlopen("http://127.0.0.1:8899/api/content_loop/state", timeout=5)
    data = json.loads(req.read().decode())
    print("Content loop status keys:", list(data.keys()))
    print("Step:", data.get("step"), data.get("step_name"))
    print("Loop stage:", data.get("loop_stage"))
    print("Running:", data.get("is_running"))
    print("Substatus:", data.get("substatus"))
    print("Message:", data.get("message"))
    print("Resume status:", data.get("resume_status"))
    print("Last error:", data.get("last_error"))
    print("Checkpoint step:", data.get("checkpoint_step"))
    print("Workflow state:", data.get("workflow_state"))
except Exception as e:
    print("Error calling /api/content_loop/state:", e)
