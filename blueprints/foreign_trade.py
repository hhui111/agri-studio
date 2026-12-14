# -*- coding: utf-8 -*-
"""
blueprints/foreign_trade.py — 外贸出海经营中心与社媒巡检蓝图
包含：
1. 外贸利润计算器与产品线定价 (UQD/切割片/滴灌/批头)
2. 4大海外社媒巡检报告与留证
3. 领英免费账号客拓额度保护与决策人评分门禁 (LinkedIn Guardrail)
"""

import json
import mimetypes
from pathlib import Path
from flask import Blueprint, request, jsonify, send_file, make_response

ft_bp = Blueprint("foreign_trade_bp", __name__)

STUDIO_DIR = Path(__file__).resolve().parent.parent
PATROL_ROOT = Path("/path/to/home/Documents/外贸经营管理（Lao W）/08_自动化/social_patrol")
FOREIGN_TRADE_CALCULATOR = STUDIO_DIR / "web" / "templates" / "foreign_trade_profit_calculator.html"
FOREIGN_TRADE_SKU_SOURCE = STUDIO_DIR / "data" / "foreign_trade_profit" / "SKUs_统一数据源_v3.1_20260809.json"
FOREIGN_TRADE_PROFIT_DIR = STUDIO_DIR / "data" / "foreign_trade_profit"

FOREIGN_TRADE_PROFIT_PRODUCTS = {
    "uqd": ("UQD 液冷快换接头", "uqd.json"),
    "cutting_disc": ("树脂切割片 50片装", "cutting_disc.json"),
    "driver_bit": ("精密螺丝刀批头 25合一", "driver_bit.json"),
    "drip": ("滴灌系统组合套件 100FT", "drip.json"),
}

# 引入领英客拓评分门禁模块
try:
    import sys
    guardrail_dir = "/path/to/home/Documents/外贸经营管理（Lao W）/08_自动化"
    if guardrail_dir not in sys.path:
        sys.path.insert(0, guardrail_dir)
    from linkedin_guardrail import linkedin_guardrail
except Exception as _lg_err:
    linkedin_guardrail = None
    print(f"[foreign_trade_bp] LinkedInGuardrail 加载提示: {_lg_err}")

try:
    import foreign_trade_social_auth
except Exception as _fsa_err:
    foreign_trade_social_auth = None
    print(f"[foreign_trade_bp] foreign_trade_social_auth 加载提示: {_fsa_err}")


# ===== 社媒巡检 =====

@ft_bp.route('/foreign-trade/social-patrol/')
def foreign_trade_social_patrol_page():
    page_file = STUDIO_DIR / 'web' / 'social_patrol.html'
    if not page_file.is_file():
        return "social_patrol.html not found", 404
    resp = send_file(page_file, mimetype="text/html; charset=utf-8")
    resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    return resp

@ft_bp.route('/api/foreign-trade/social-patrol/report')
def ft_social_patrol_report():
    latest_json = PATROL_ROOT / 'reports' / 'latest.json'
    if latest_json.is_file():
        try:
            return jsonify(json.loads(latest_json.read_text(encoding='utf-8')))
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    return jsonify({'error': 'no report yet'}), 404

@ft_bp.route('/api/foreign-trade/social-patrol/history')
def ft_social_patrol_history():
    rep_dir = PATROL_ROOT / 'reports'
    files = []
    if rep_dir.is_dir():
        for p in sorted(rep_dir.glob('2026-*.json'), reverse=True):
            files.append(p.stem)
    return jsonify(files[:30])

@ft_bp.route('/foreign-trade/social-patrol/screenshots/<path:filename>')
def ft_social_patrol_screenshots(filename):
    shot_dir = PATROL_ROOT / 'screenshots'
    target = (shot_dir / filename).resolve()
    if not str(target).startswith(str(shot_dir.resolve())) or not target.is_file():
        return "Screenshot Not Found", 404
    ctype, _ = mimetypes.guess_type(str(target))
    return send_file(str(target), mimetype=ctype or 'image/png')


# ===== 利润计算器 =====

@ft_bp.route('/foreign-trade/profit-calculator/')
def foreign_trade_profit_calculator():
    """只读加载外贸利润计算器"""
    if not FOREIGN_TRADE_CALCULATOR.is_file():
        return "利润计算器文件不存在", 404
    response = send_file(FOREIGN_TRADE_CALCULATOR, mimetype="text/html; charset=utf-8", conditional=True)
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; "
        "script-src 'self' 'unsafe-inline' https://cdn.tailwindcss.com; "
        "connect-src 'self'; frame-ancestors 'self'; base-uri 'self'; form-action 'self'"
    )
    return response

@ft_bp.route('/foreign-trade/profit-calculator/SKUs_统一数据源_v3.1_20260809.json')
def foreign_trade_profit_calculator_data():
    if not FOREIGN_TRADE_SKU_SOURCE.is_file():
        return jsonify({"success": False, "error": "SKU唯一数据源不存在"}), 404
    return send_file(FOREIGN_TRADE_SKU_SOURCE, mimetype="application/json", conditional=True)

@ft_bp.route('/foreign-trade/profit/<product_key>/')
def foreign_trade_product_profit_page(product_key):
    product = FOREIGN_TRADE_PROFIT_PRODUCTS.get(product_key)
    if not product:
        return "未知外贸品类", 404
    from flask import render_template
    response = make_response(render_template(
        "templates/foreign_trade_profit_calculator.html", product_key=product_key, product_name=product[0]
    ))
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
        "connect-src 'self'; frame-ancestors 'self'; base-uri 'self'; form-action 'self'"
    )
    return response

@ft_bp.route('/api/foreign-trade/profit/<product_key>')
def foreign_trade_product_profit_data(product_key):
    product = FOREIGN_TRADE_PROFIT_PRODUCTS.get(product_key)
    if not product:
        return jsonify({"success": False, "error": "未知外贸品类"}), 404
    path = FOREIGN_TRADE_PROFIT_DIR / product[1]
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return jsonify({"success": False, "error": f"利润数据读取失败: {exc}"}), 500
    payload["success"] = True
    payload["product_key"] = product_key
    return jsonify(payload)


# ===== 领英客拓额度保护与评分门禁 API =====

@ft_bp.route('/api/foreign-trade/linkedin/quota', methods=['GET'])
def api_linkedin_quota():
    if not linkedin_guardrail:
        return jsonify({"success": False, "error": "领英门禁系统未就绪"}), 500
    try:
        quota = linkedin_guardrail.get_quota_status()
        return jsonify({"success": True, "quota": quota})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@ft_bp.route('/api/foreign-trade/linkedin/evaluate', methods=['POST'])
def api_linkedin_evaluate():
    if not linkedin_guardrail:
        return jsonify({"success": False, "error": "领英门禁系统未就绪"}), 500
    data = request.json or {}
    lead = data.get("lead", {})
    note_draft = data.get("note_draft", "")
    try:
        plan = linkedin_guardrail.plan_outreach(lead, note_draft)
        return jsonify({"success": True, "plan": plan})
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve), "blocked": True}), 400
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@ft_bp.route('/api/foreign-trade/linkedin/record', methods=['POST'])
def api_linkedin_record():
    if not linkedin_guardrail:
        return jsonify({"success": False, "error": "领英门禁系统未就绪"}), 500
    data = request.json or {}
    lead = data.get("lead", {})
    mode = data.get("mode", "no_note")
    note_text = data.get("note_text", "")
    try:
        res = linkedin_guardrail.record_invitation_sent(lead, mode, note_text)
        return jsonify({"success": True, "quota": res})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


# ===== 出海社媒登录态管理与一键桌面唤起 =====

@ft_bp.route('/api/foreign-trade/social-accounts/status', methods=['GET'])
def api_social_accounts_status():
    if not foreign_trade_social_auth:
        return jsonify({"success": False, "error": "社媒会话管理模块未就绪"}), 500
    try:
        res = foreign_trade_social_auth.get_social_accounts_status()
        return jsonify(res)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@ft_bp.route('/api/foreign-trade/social-accounts/launch-login', methods=['POST'])
def api_social_accounts_launch_login():
    if not foreign_trade_social_auth:
        return jsonify({"success": False, "error": "社媒会话管理模块未就绪"}), 500
    data = request.json or {}
    platform = data.get("platform", "")
    try:
        res = foreign_trade_social_auth.launch_social_login_async(platform)
        return jsonify(res)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

