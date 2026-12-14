# -*- coding: utf-8 -*-
"""
api_drawing_bridge.py
桥接模块：为 8899 工作台提供图纸清单测算的即时响应
"""
import json
import sys
from pathlib import Path

# 确保能加载当前模块
current_dir = Path(__file__).resolve().parent
if str(current_dir) not in sys.path:
    sys.path.insert(0, str(current_dir))

import api_drawing_estimator

def handle_drawing_request(action, folder_path=None):
    if not folder_path:
        folder_path = '/path/to/home/Documents/造价管理（Cost Management）/03_在建项目卷宗/测试工程_天府新区精装商务中心/图纸卷宗'

    if action == 'step1_verify_dwg_pdf':
        return api_drawing_estimator.step1_verify_dwg_pdf(folder_path)
    elif action == 'step2_catalog_version':
        return api_drawing_estimator.step2_analyze_catalog_version(folder_path)
    elif action == 'step3_cost_factors':
        return api_drawing_estimator.step3_extract_cost_factors()
    elif action == 'step4_boq_audit':
        return api_drawing_estimator.step4_audit_boq_vs_drawings()
    elif action == 'step5_hongye_excel':
        return api_drawing_estimator.step5_generate_hongye_excel()
    elif action == 'step6_supplement_boq':
        return api_drawing_estimator.step6_generate_supplement_boq()
    elif action == 'step7_measurement_sheet':
        return api_drawing_estimator.step7_generate_measurement_sheet()
    else:
        return {'status': 'error', 'message': f'未知测算指令: {action}'}
