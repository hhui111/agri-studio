"""
CEO 总控 · 路由分发器
将 /api 请求按事业部前缀分发到 land / content / growth / audit
"""
import json, traceback
from flask import request, jsonify, session

from .orchestrator import ceo

# 事业部路由注册表
DIVISION_ROUTERS = {}  # { "land": land_router, "content": content_router, ... }

# 安全动作白名单
PROTECTED_WRITE_ACTIONS = set()
AGRI_PRODUCTION_ACTIONS = set()
PROMO_PRODUCTION_ACTIONS = set()

# 动态注册处理器
ACTION_HANDLERS = {}

LOCAL_ALLOWED_ORIGINS = (
    "http://127.0.0.1:8899",
    "http://localhost:8899",
    "http://0.0.0.0:8899",
    "http://127.0.0.1:8899/",
    "http://localhost:8899/",
    "http://0.0.0.0:8899/",
)


def _local_origin_allowed():
    origin = request.headers.get("Origin", "")
    referer = request.headers.get("Referer", "")
    if origin and not origin.startswith(LOCAL_ALLOWED_ORIGINS):
        return False
    if referer and not referer.startswith(LOCAL_ALLOWED_ORIGINS):
        return False
    return True


def _request_write_token(body=None):
    body = body if isinstance(body, dict) else {}
    return (
        request.headers.get("X-Agri-Studio-Token")
        or request.form.get("_token")
        or body.get("_token")
        or ""
    )


def register_division(name, router_func):
    """注册事业部路由"""
    DIVISION_ROUTERS[name] = router_func


def register_action(name, handler):
    """注册全局 action"""
    ACTION_HANDLERS[name] = handler


def dispatch_action(action, body):
    """
    统一 action 分发
    优先级：ACTION_HANDLERS > 事业部路由 > 未知
    """
    # 1. 全局注册的 action
    if action in ACTION_HANDLERS:
        return ACTION_HANDLERS[action](body)

    # 2. 按前缀分发到事业部
    if "." in action:
        division, sub_action = action.split(".", 1)
        if division in DIVISION_ROUTERS:
            try:
                return DIVISION_ROUTERS[division](sub_action, body)
            except Exception as e:
                traceback.print_exc()
                return {"success": False, "error": str(e)}

    # 3. 兼容旧 action (无前缀) - 按顺序尝试各事业部路由
    for name, router in DIVISION_ROUTERS.items():
        try:
            result = router(action, body)
            # 只有 success=True 才算匹配成功；success=False 表示该路由不认识此 action
            if result.get("success") is True:
                return result
        except Exception:
            pass

    return {"success": False, "error": f"Unknown action: {action}"}


def handle_api():
    """Flask /api 统一入口"""
    try:
        body = request.get_json() or {}
        action = body.get("action", "")

        # CEO 级别 action
        if action == "ceo_status":
            return jsonify({"success": True, "status": ceo.get_full_status()})

        if action == "ceo_alerts":
            return jsonify({
                "success": True,
                "alerts": ceo.get_alerts(
                    limit=body.get("limit", 20),
                    unacked_only=body.get("unacked_only", False),
                ),
            })

        if action == "ceo_ack_alert":
            ok = ceo.ack_alert(body.get("alert_id", ""))
            return jsonify({"success": ok})

        result = dispatch_action(action, body)
        return jsonify(result)

    except Exception as e:
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500


def register_all_routes(app):
    """向 Flask app 注册所有页面路由"""
    from flask import render_template, send_from_directory
    from pathlib import Path
    import secrets

    BASE = Path(__file__).resolve().parent.parent

    @app.route("/")
    def index():
        if "write_token" not in session:
            session["write_token"] = secrets.token_urlsafe(32)
        return render_template("index.html", studio_write_token=session["write_token"])

    @app.route("/api/write_token")
    def api_write_token():
        if not _local_origin_allowed():
            return jsonify({"success": False, "error": "仅允许本地工作台页面刷新写入令牌"}), 403
        session["write_token"] = secrets.token_urlsafe(32)
        return jsonify({"success": True, "token": session["write_token"]})

    @app.route("/favicon.ico")
    def favicon():
        return send_from_directory(BASE / "web" / "static", "favicon.svg", mimetype="image/svg+xml")

    @app.route("/tabs/<path:name>")
    def get_tab(name):
        tab_map = {
            "land": "land.html",
            "content": "content.html",
            "growth": "growth.html",
            "audit": "audit.html",
            # 兼容旧路径
            "daily_ops": "land.html",
            "resource_management": "land.html",
            "hotspot": "content.html",
            "ai_fast_mix": "content.html",
            "agri": "content.html",
            "promo": "content.html",
            "creator": "content.html",
            "exposure": "growth.html",
            "wechat": "growth.html",
            "miniprogram": "land.html",
            "knowledge": "audit.html",
            "policy": "content.html",
        }
        filename = tab_map.get(name, f"{name}.html")
        return send_from_directory(BASE / "web" / "tabs", filename)

    @app.route("/api", methods=["POST"])
    def api():
        return handle_api()

    @app.route("/static/<path:name>")
    def static_files(name):
        return send_from_directory(BASE / "web" / "static", name)

    print("✅ CEO 路由注册完成")
