"""
pytest 配置：把项目根目录加入 sys.path，
使 tests/ 下的测试仍能像在根目录一样 import 核心模块
(agri_studio, api_*, data_router, security_filter 等)。
"""
import os
import sys

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
