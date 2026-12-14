import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, "/path/to/home/csMVP/agri_studio")

import api_matrix_publish

def main():
    res = api_matrix_publish.list_ai_media_today()
    print("Total items returned by list_ai_media_today():", len(res.get("items", [])))
    print("Success:", res.get("success"))

if __name__ == "__main__":
    main()
