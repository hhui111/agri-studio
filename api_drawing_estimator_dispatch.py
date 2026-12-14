# -*- coding: utf-8 -*-
"""
独立微服务：为 8899 工作台提供【图纸清单价格测算】后端 API
运行在 127.0.0.1:8897，与 8899 工作台天然互联
"""
import storage_paths
from flask import Flask, request, jsonify
from flask_cors import CORS
import sys
from pathlib import Path

app = Flask(__name__)
CORS(app)

current_dir = Path(__file__).resolve().parent
if str(current_dir) not in sys.path:
    sys.path.insert(0, str(current_dir))

import api_drawing_estimator

@app.route('/api/budget/drawing_estimate/<action>', methods=['GET', 'POST', 'OPTIONS'])
def drawing_estimate(action):
    req_data = request.json or {} if request.method == 'POST' else request.args
    folder_path = req_data.get('folder_path', str(storage_paths.LABOR_PROJECTS_ROOT / '测试工程_天府新区精装商务中心/图纸卷宗'))
    
    try:
        if action == 'list_available_folders':
            base_dir = storage_paths.LABOR_PROJECTS_ROOT
            folders = []
            if base_dir.exists():
                for p in sorted(base_dir.iterdir()):
                    if p.is_dir() and not p.name.startswith('.'):
                        sub_drawings = [s for s in p.iterdir() if s.is_dir() and ('图纸' in s.name or 'draw' in s.name.lower())]
                        chosen = sub_drawings[0] if sub_drawings else p
                        folders.append({
                            'name': p.name,
                            'path': str(chosen),
                            'rel_name': f"{p.name} ({chosen.name})" if chosen != p else p.name
                        })
            return jsonify({'status': 'success', 'folders': folders})
        elif action == 'step1_verify_dwg_pdf':
            return jsonify(api_drawing_estimator.step1_verify_dwg_pdf(folder_path))
        elif action == 'step2_catalog_version':
            return jsonify(api_drawing_estimator.step2_analyze_catalog_version(folder_path))
        elif action == 'step3_cost_factors':
            return jsonify(api_drawing_estimator.step3_extract_cost_factors())
        elif action == 'step4_boq_audit':
            boq_file_path = req_data.get('boq_file_path')
            return jsonify(api_drawing_estimator.step4_audit_boq_vs_drawings(folder_path, boq_file_path))
        elif action == 'step5_hongye_excel':
            return jsonify(api_drawing_estimator.step5_generate_hongye_excel())
        elif action == 'step6_supplement_boq':
            return jsonify(api_drawing_estimator.step6_generate_supplement_boq())
        elif action == 'step7_measurement_sheet':
            return jsonify(api_drawing_estimator.step7_generate_measurement_sheet())
        elif action == 'step_ai_takeoff_engine':
            proj_id = int(req_data.get('project_id') or 1)
            t_id = int(req_data.get('task_id') or 1)
            return jsonify(api_drawing_estimator.step_ai_takeoff_engine(folder_path, proj_id, t_id))
        elif action == 'get_ai_takeoff_elements':
            proj_id = int(req_data.get('project_id') or 1)
            disc = req_data.get('discipline')
            cat = req_data.get('category')
            limit = int(req_data.get('limit') or 5000)
            return jsonify(api_drawing_estimator.get_ai_takeoff_elements(proj_id, disc, cat, limit))
        elif action == 'sync_ai_takeoff_to_boq':
            proj_id = int(req_data.get('project_id') or 1)
            return jsonify(api_drawing_estimator.sync_ai_takeoff_to_boq(proj_id))
        else:
            return jsonify({'status': 'error', 'message': f'未知测算指令: {action}'}), 400
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/health')
def health():
    return jsonify({'status': 'ok', 'service': 'drawing_estimator', 'port': 8897})

if __name__ == '__main__':
    app.run(host='127.0.0.1', port=8897, debug=False)
