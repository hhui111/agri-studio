#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression: every frontend api('action')/creatorApi('action') must be routed by agri_studio.py."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JS_GLOBS = [ROOT / "web" / "static" / "js" / "tabs", ROOT / "web" / "static" / "js"]
AGRI_STUDIO = ROOT / "agri_studio.py"

ACTION_CALL_PATTERNS = [
    re.compile(r"""\bapi\(\s*['"]([^'"]+)['"]"""),
    re.compile(r"""\bcreatorApi\(\s*['"]([^'"]+)['"]"""),
]
BACKEND_PATTERNS = [
    re.compile(r"""action\s*==\s*['"]([^'"]+)['"]"""),
    re.compile(r"""action\s+in\s+\[([^\]]+)\]"""),
    re.compile(r"""action\s+in\s+\{([^}]+)\}"""),
    re.compile(r"""action\s+in\s+\(([^)]+)\)"""),
]
STARTSWITH_PATTERN = re.compile(r"""action\.startswith\(\s*['"]([^'"]+)['"]\s*\)""")

ALLOWED_PREFIXES = (
    "/api/",  # direct REST route, not unified /api action
    # These namespaces are dispatched by their domain routers instead of one
    # literal branch per action in this large compatibility entrypoint.
    "audit.",
    "content.",
    "land.",
    "growth.",
)


def frontend_actions():
    rows = []
    seen_files = set()
    for base in JS_GLOBS:
        if not base.exists():
            continue
        for path in sorted(base.glob("*.js")):
            if path in seen_files:
                continue
            seen_files.add(path)
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pattern in ACTION_CALL_PATTERNS:
                for match in pattern.finditer(text):
                    action = match.group(1)
                    if action.startswith(ALLOWED_PREFIXES):
                        continue
                    line = text.count("\n", 0, match.start()) + 1
                    rows.append((action, path.relative_to(ROOT).as_posix(), line))
    return rows


def backend_actions():
    text = AGRI_STUDIO.read_text(encoding="utf-8", errors="ignore")
    actions = set()
    for pattern in BACKEND_PATTERNS:
        for match in pattern.finditer(text):
            if "==" in pattern.pattern:
                actions.add(match.group(1))
            else:
                for item in re.findall(r"""['"]([^'"]+)['"]""", match.group(1)):
                    actions.add(item)
    for match in re.finditer(r'''@register_action\(\s*["']([^"']+)["']\s*\)''', text):
        actions.add(match.group(1))
    return actions


def backend_startswith_prefixes():
    """Extract all action.startswith('prefix_') catch-all patterns."""
    text = AGRI_STUDIO.read_text(encoding="utf-8", errors="ignore")
    prefixes = set()
    for match in STARTSWITH_PATTERN.finditer(text):
        prefixes.add(match.group(1))
    return prefixes


def main():
    front = frontend_actions()
    back = backend_actions()
    prefixes = backend_startswith_prefixes()

    def is_routed(action_name):
        if action_name in back:
            return True
        for prefix in prefixes:
            if action_name.startswith(prefix):
                return True
        return False

    missing = [(a, f, line) for a, f, line in front if not is_routed(a)]
    if missing:
        print("❌ Missing /api action routes:")
        for action, file, line in missing:
            print(f"  - {action} @ {file}:{line}")
        raise SystemExit(1)
    unique_front = set(a for a, _, _ in front)
    prefix_covered = sum(1 for a in unique_front if a not in back and any(a.startswith(p) for p in prefixes))
    print(f"OK: {len(unique_front)} frontend actions are routed by agri_studio.py "
          f"({len(unique_front) - prefix_covered} explicit, {prefix_covered} via startswith catch-all)")


if __name__ == "__main__":
    main()
