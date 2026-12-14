# -*- coding: utf-8 -*-
"""
test_scheduler_knowledge_sync_hook.py - 验证 douyin_scheduler 调度挂接与增量反哺触发
"""
import sys
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CSMVP_ROOT = PROJECT_ROOT.parent
sys.path.insert(0, str(CSMVP_ROOT / "douyin"))

import douyin_scheduler

def test_hook():
    print("=" * 80)
    print("🧪 验证 douyin_scheduler 增量提炼反哺钩子函数")
    print("=" * 80)

    # 1. 验证函数存在
    assert hasattr(douyin_scheduler, "trigger_exposure_knowledge_sync"), "未找到 trigger_exposure_knowledge_sync 函数"
    print("✅ 1. 函数挂接存在: douyin_scheduler.trigger_exposure_knowledge_sync")

    # 2. 执行调用测试
    print("🚀 2. 执行调度钩子调用...")
    douyin_scheduler.trigger_exposure_knowledge_sync(process_all=False)
    print("✅ 3. 调度钩子执行顺利完成，无任何异常！")
    print("=" * 80)

if __name__ == "__main__":
    test_hook()
