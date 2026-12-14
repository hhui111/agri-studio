import json
from pathlib import Path
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
t03 = next((x for x in tasks if x.get("id") == "pub_1793150289886_3659"), None)
print("=== Morning task for Video 03 ===")
if t03:
    print("lead_keyword:", t03.get("lead_keyword"))
    print("lead_magnet_title:", t03.get("lead_magnet_title"))
    print("private_message_lead:", t03.get("private_message_lead"))
    print("first_comment:", t03.get("first_comment"))
    print("resource_meta:", t03.get("resource_meta"))
    print("trigger_words:", t03.get("trigger_words"))
