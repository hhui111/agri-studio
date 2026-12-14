#!/usr/bin/env python3
import sys
import pytest

if __name__ == "__main__":
    exit_code = pytest.main([
        "-v",
        "tests/test_lightning_media_routing.py",
        "tests/test_content_acquisition_loop.py"
    ])
    sys.exit(exit_code)
