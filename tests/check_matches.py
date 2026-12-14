import sys

with open("/private/tmp/claude-501/-Users-your-user/1c813da7-2f4c-43a3-8a18-eaf997ce0412/tasks/b8b113osp.output", "r", encoding="utf-8", errors="ignore") as f:
    for i, line in enumerate(f):
        if i < 30:
            print(line.strip())
        else:
            break
