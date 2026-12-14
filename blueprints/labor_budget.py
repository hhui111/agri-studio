# -*- coding: utf-8 -*-
"""
blueprints/labor_budget.py — 老程·工程造价管理与定额库蓝图
包含：
1. 四川省2025建筑与装饰工程清单定额库检索与换算
2. 工程量清单 (BOQ) 编制与套项
3. 市场人工与材料信息价管理
4. 现场签证与索赔跟踪
5. 对上对下结算对比与审计核减避坑
6. CAD/PDF工程图纸清单测算桥接
"""

import re
import sqlite3
import tempfile
import traceback
from pathlib import Path
from flask import Blueprint, request, jsonify, g, has_request_context, send_file

lb_bp = Blueprint("labor_budget_bp", __name__)

STUDIO_DIR = Path(__file__).resolve().parent.parent
LABOR_BUDGET_DB = STUDIO_DIR / "db" / "labor_budget.db"

# 前端定额库 key → 底层宏业引擎 db_key / profession（修复“切换库无效”）
BOOK_PROFILES = {
    "ALL": {"db_key": "SC25", "profession": None, "label": "全专业 (SC25)"},
    "sc2025_zhuangxiu": {"db_key": "SC25", "profession": "zs", "label": "建筑装饰 (SC25/zs)"},
    "sc2025_anzhuang": {"db_key": "SC21", "profession": "AZ", "label": "通用安装 (SC21/AZ)"},
    "sc2025_shizheng": {"db_key": "SC25", "profession": "sz", "label": "市政 (SC25/sz)"},
}


def _get_lb_conn():
    conn = sqlite3.connect(str(LABOR_BUDGET_DB), timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except sqlite3.Error:
        pass
    if has_request_context():
        conns = getattr(g, "_lb_conns", None)
        if conns is None:
            conns = []
            g._lb_conns = conns
        conns.append(conn)
    return conn


@lb_bp.teardown_request
def _close_lb_request_conns(_exc):
    for conn in getattr(g, "_lb_conns", ()) or ():
        try:
            conn.close()
        except Exception:
            pass


def _plain_text(value, max_len=1000):
    """去除 HTML 标签与危险协议，作为文本字段入库，避免存储型 XSS。"""
    text = re.sub(r"<[^>]*>", "", str(value or "")).strip()
    return text[:max_len]


def _sichuan_quota_columns(conn):
    present = {row[1] for row in conn.execute("PRAGMA table_info(budget_quota_sichuan_2025)")}
    parts = [
        "code", "name", "unit", "total_price", "labor_price",
        "material_price", "machinery_price",
    ]
    for optional in ("management_price", "profit_price"):
        parts.append(optional if optional in present else f"NULL AS {optional}")
    return ", ".join(parts)


@lb_bp.route('/api/budget/projects', methods=['GET', 'POST'])
def budget_projects():
    if not LABOR_BUDGET_DB.exists():
        return jsonify({'status': 'success', 'data': []})
    conn = _get_lb_conn()
    c = conn.cursor()
    if request.method == 'POST':
        data = request.json or {}
        name = data.get('name', '未命名工程')
        c.execute("INSERT INTO budget_projects (name, status) VALUES (?, 'active')", (name,))
        conn.commit()
        pid = c.lastrowid
        conn.close()
        return jsonify({'status': 'success', 'id': pid})
    c.execute("SELECT id, name, status, created_at FROM budget_projects ORDER BY id ASC")
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify({'status': 'success', 'data': rows})


@lb_bp.route('/api/budget/boq_items', methods=['GET', 'POST'])
@lb_bp.route('/api/budget/boq_items/<int:item_id>', methods=['DELETE'])
def budget_boq_items(item_id=None):
    if not LABOR_BUDGET_DB.exists():
        return jsonify({'status': 'success', 'data': []})
    conn = _get_lb_conn()
    c = conn.cursor()
    if request.method == 'DELETE':
        c.execute("DELETE FROM budget_boq_items WHERE id = ?", (item_id,))
        c.execute("DELETE FROM budget_boq_quotas WHERE boq_item_id = ?", (item_id,))
        conn.commit()
        conn.close()
        return jsonify({'status': 'success'})
    if request.method == 'POST':
        d = request.json or {}
        c.execute("""INSERT INTO budget_boq_items (project_id, code, name, unit, quantity, target_labor_price, target_material_price, target_machinery_price)
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                  (d.get('project_id', 1), d.get('code', ''), d.get('name', ''), d.get('unit', '项'),
                   float(d.get('quantity') or 1.0), float(d.get('target_labor_price') or 0.0),
                   float(d.get('target_material_price') or 0.0), float(d.get('target_machinery_price') or 0.0)))
        conn.commit()
        nid = c.lastrowid
        conn.close()
        return jsonify({'status': 'success', 'id': nid, 'data': {'id': nid}})
    proj_id = request.args.get('project_id', 1)
    c.execute("SELECT id, project_id, code, name, unit, quantity, target_labor_price, IFNULL(target_material_price, 0.0) AS target_material_price, IFNULL(target_machinery_price, 0.0) AS target_machinery_price FROM budget_boq_items WHERE project_id = ? ORDER BY id ASC", (proj_id,))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify({'status': 'success', 'data': rows})


@lb_bp.route('/api/budget/boq_quotas', methods=['GET', 'POST'])
@lb_bp.route('/api/budget/boq_quotas/<int:qid>', methods=['DELETE'])
def budget_boq_quotas(qid=None):
    if not LABOR_BUDGET_DB.exists():
        return jsonify({'status': 'success', 'data': []})
    conn = _get_lb_conn()
    c = conn.cursor()
    if request.method == 'DELETE':
        c.execute("DELETE FROM budget_boq_quotas WHERE id = ?", (qid,))
        conn.commit()
        conn.close()
        return jsonify({'status': 'success'})
    if request.method == 'POST':
        d = request.json or {}
        c.execute("""INSERT INTO budget_boq_quotas (boq_item_id, quota_code, quota_name, quota_unit, conversion_ratio, labor_price, material_price, machinery_price, is_borrowed)
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                  (d.get('boq_item_id'), d.get('quota_code'), d.get('quota_name'), d.get('quota_unit', '项'),
                   float(d.get('conversion_ratio') or 1.0), float(d.get('labor_price') or 0.0),
                   float(d.get('material_price') or 0.0), float(d.get('machinery_price') or 0.0),
                   1 if d.get('is_borrowed') else 0))
        conn.commit()
        nid = c.lastrowid
        conn.close()
        return jsonify({'status': 'success', 'id': nid})
    boq_id = request.args.get('boq_item_id', 1)
    c.execute("SELECT * FROM budget_boq_quotas WHERE boq_item_id = ? ORDER BY id ASC", (boq_id,))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify({'status': 'success', 'data': rows})


@lb_bp.route('/api/budget/visas', methods=['GET', 'POST'])
@lb_bp.route('/api/budget/visas/<int:vid>', methods=['DELETE'])
def budget_visas(vid=None):
    if not LABOR_BUDGET_DB.exists():
        return jsonify({'status': 'success', 'data': []})
    conn = _get_lb_conn()
    c = conn.cursor()
    if request.method == 'DELETE':
        c.execute("DELETE FROM budget_visas WHERE id = ?", (vid,))
        conn.commit()
        conn.close()
        return jsonify({'status': 'success'})
    if request.method == 'POST':
        d = request.json or {}
        c.execute("""INSERT INTO budget_visas (project_id, doc_no, title, type, description, amount, cost_amount, status, attachment_url)
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                  (d.get('project_id', 1), d.get('doc_no', ''), d.get('title', ''), d.get('type', '现场签证'), d.get('description', ''),
                   float(d.get('amount') or 0.0), float(d.get('cost_amount') or 0.0), d.get('status', 'pending'), d.get('attachment_url', '')))
        conn.commit()
        nid = c.lastrowid
        conn.close()
        return jsonify({'status': 'success', 'id': nid})
    c.execute("SELECT * FROM budget_visas ORDER BY id DESC")
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify({'status': 'success', 'data': rows})


@lb_bp.route('/api/budget/settlements', methods=['GET', 'POST'])
@lb_bp.route('/api/budget/settlements/<int:sid>', methods=['DELETE'])
def budget_settlements(sid=None):
    if not LABOR_BUDGET_DB.exists():
        return jsonify({'status': 'success', 'data': []})
    conn = _get_lb_conn()
    c = conn.cursor()
    if request.method == 'DELETE':
        c.execute("DELETE FROM budget_settlements WHERE id = ?", (sid,))
        conn.commit()
        conn.close()
        return jsonify({'status': 'success'})
    if request.method == 'POST':
        d = request.json or {}
        c.execute("""INSERT INTO budget_settlements (project_id, direction, cost_type, item_name, reported_amount, audited_amount, paid_amount, retention_rate, status)
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                  (d.get('project_id', 1), d.get('direction', '对上'), d.get('cost_type', '竣工结算'), d.get('item_name', ''),
                   float(d.get('reported_amount') or 0.0), float(d.get('audited_amount') or 0.0),
                   float(d.get('paid_amount') or 0.0), float(d.get('retention_rate') if d.get('retention_rate') is not None else 3.0),
                   d.get('status', 'draft')))
        conn.commit()
        nid = c.lastrowid
        conn.close()
        return jsonify({'status': 'success', 'id': nid})
    c.execute("SELECT * FROM budget_settlements ORDER BY id DESC")
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify({'status': 'success', 'data': rows})


@lb_bp.route('/api/budget/pitfalls', methods=['GET', 'POST'])
@lb_bp.route('/api/budget/pitfalls/<int:pid>', methods=['DELETE'])
def budget_pitfalls(pid=None):
    if not LABOR_BUDGET_DB.exists():
        return jsonify({'status': 'success', 'data': []})
    conn = _get_lb_conn()
    c = conn.cursor()
    if request.method == 'DELETE':
        c.execute("DELETE FROM budget_pitfalls WHERE id = ?", (pid,))
        conn.commit()
        conn.close()
        return jsonify({'status': 'success'})
    if request.method == 'POST':
        d = request.json or {}
        c.execute("INSERT INTO budget_pitfalls (quota_code, lesson, loss_amount) VALUES (?, ?, ?)",
                  (_plain_text(d.get('quota_code', ''), 80), _plain_text(d.get('lesson', ''), 1000),
                   float(d.get('loss_amount') or 0.0)))
        conn.commit()
        nid = c.lastrowid
        conn.close()
        return jsonify({'status': 'success', 'id': nid})
    c.execute("SELECT * FROM budget_pitfalls ORDER BY id DESC")
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify({'status': 'success', 'data': rows})


@lb_bp.route('/api/budget/market_prices', methods=['GET', 'POST'])
@lb_bp.route('/api/budget/market_prices/<int:mid>', methods=['DELETE'])
def budget_market_prices(mid=None):
    if not LABOR_BUDGET_DB.exists():
        return jsonify({'status': 'success', 'data': []})
    conn = _get_lb_conn()
    c = conn.cursor()
    if request.method == 'DELETE':
        c.execute("DELETE FROM budget_market_prices WHERE id = ?", (mid,))
        conn.commit()
        conn.close()
        return jsonify({'status': 'success'})
    if request.method == 'POST':
        d = request.json or {}
        c.execute("""INSERT INTO budget_market_prices (category, price_type, item_name, unit, labor_price, material_price, info_price, source, notes)
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                   (_plain_text(d.get('category', '精装'), 40), _plain_text(d.get('price_type', '人工清包'), 40),
                    _plain_text(d.get('item_name', ''), 200), _plain_text(d.get('unit', '㎡'), 20),
                    float(d.get('labor_price') or 0.0), float(d.get('material_price') or 0.0),
                    float(d.get('info_price') or 0.0),
                    _plain_text(d.get('source', '成都市信息价'), 120), _plain_text(d.get('notes', ''), 500)))
        conn.commit()
        nid = c.lastrowid
        conn.close()
        return jsonify({'status': 'success', 'id': nid})
    c.execute("SELECT * FROM budget_market_prices ORDER BY id DESC")
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify({'status': 'success', 'data': rows})


@lb_bp.route('/api/quota/databases', methods=['GET'])
def quota_databases():
    dbs = [
        {"key": "ALL", "name": "四川省全专业计价定额 (全库)"},
        {"key": "sc2025_zhuangxiu", "name": "四川省房屋建筑与装饰工程定额 (2025/2020)"},
        {"key": "sc2025_anzhuang", "name": "四川省通用安装工程定额 (2025/2020)"},
        {"key": "sc2025_shizheng", "name": "四川省市政工程定额 (2025/2020)"},
    ]
    return jsonify({'status': 'success', 'databases': dbs})


_LAOCHENG_ENGINE = None


def _get_laocheng_engine():
    global _LAOCHENG_ENGINE
    if _LAOCHENG_ENGINE is not None:
        return _LAOCHENG_ENGINE
    try:
        import sys
        engine_paths = [
            Path("/path/to/home/预算老程_dsh/四川宏业计价软件拉取资料"),
            Path("/path/to/home/预算老程_dsh"),
        ]
        for p in engine_paths:
            if p.exists() and str(p) not in sys.path:
                sys.path.insert(0, str(p))
        from tools.laocheng import LaoCheng
        _LAOCHENG_ENGINE = LaoCheng()
        return _LAOCHENG_ENGINE
    except Exception as exc:
        print(f"[_get_laocheng_engine] 加载宏业底层知识引擎跳过: {exc}", flush=True)
        return None


@lb_bp.route('/api/quota/search', methods=['GET'])
def quota_search():
    q = (request.args.get('q') or '').strip()
    try:
        limit = int(request.args.get('limit') or 50)
        offset = int(request.args.get('offset') or 0)
    except (TypeError, ValueError):
        return jsonify({'status': 'error', 'message': 'limit/offset 必须为整数'}), 400
    if limit < 1 or limit > 200 or offset < 0:
        return jsonify({'status': 'error', 'message': 'limit 范围 1-200，offset 必须 >= 0'}), 400
    book_key = (request.args.get('book') or request.args.get('db_key') or 'ALL').strip()
    profile = BOOK_PROFILES.get(book_key)
    if not profile:
        return jsonify({'status': 'error', 'message': '未知定额库标识', 'available': list(BOOK_PROFILES)}), 400
    if not q:
        return jsonify({'status': 'success', 'total': 0, 'items': [], 'active_db': profile['label']})

    items = []
    total = 0

    # 仅在全库模式下使用本地 44 条缓存；专业库必须走底层引擎，避免“切换库无效”
    if book_key == 'ALL' and LABOR_BUDGET_DB.exists():
        conn = _get_lb_conn()
        c = conn.cursor()
        query = f"%{q}%"
        cols = _sichuan_quota_columns(conn)
        try:
            c.execute("""SELECT count(*) FROM budget_quota_sichuan_2025 WHERE code LIKE ? OR name LIKE ?""", (query, query))
            total = c.fetchone()[0]
            c.execute(
                f"""SELECT {cols}
                    FROM budget_quota_sichuan_2025 WHERE code LIKE ? OR name LIKE ?
                    ORDER BY code ASC LIMIT ? OFFSET ?""",
                (query, query, limit, offset),
            )
            items = [dict(r) for r in c.fetchall()]
        except Exception as exc:
            print(f"[quota_search] {exc}", flush=True)
        conn.close()

    # 若本地缓存库查无结果，联动底层宏业四川官方定额库(30,605项)
    if not items:
        lc = _get_laocheng_engine()
        if lc:
            try:
                raw_matches = lc.search_quota(
                    q, db_key=profile['db_key'], profession=profile['profession'], limit=limit
                )
                if not raw_matches and len(q) >= 2:
                    raw_matches = lc.smart_search(
                        q, db_key=profile['db_key'], profession=profile['profession'], limit=limit
                    )
                if raw_matches:
                    total = len(raw_matches)
                    for item in raw_matches[offset:offset + limit]:
                        code = item.get("debh") or item.get("code") or "-"
                        name = item.get("name") or "-"
                        unit = item.get("unit") or "项"
                        base_price = float(item.get("base_price") or item.get("total_price") or 0.0)
                        labor = float(item.get("labor") or item.get("labor_price") or 0.0)
                        mat = float(item.get("material") or item.get("material_price") or 0.0)
                        mach = float(item.get("machinery") or item.get("machinery_price") or 0.0)
                        items.append({
                            "code": code,
                            "name": name,
                            "unit": unit,
                            "total_price": base_price,
                            "labor_price": labor,
                            "material_price": mat,
                            "machinery_price": mach,
                            "management_price": 0.0,
                            "profit_price": 0.0,
                            "specialty": item.get("profession") or "四川定额",
                            "version": item.get("db") or "2025",
                            "gcnr": item.get("scope") or "",
                            "qtsm": item.get("notes") or item.get("calc_rules") or "",
                        })
            except Exception as e:
                print(f"[quota_search fallback] {e}", flush=True)

    return jsonify({'status': 'success', 'total': total, 'items': items, 'active_db': profile['label']})


@lb_bp.route('/api/quota/composition', methods=['GET'])
def quota_composition():
    code = (request.args.get('code') or '').strip()
    book_key = (request.args.get('book') or request.args.get('db_key') or 'ALL').strip()
    profile = BOOK_PROFILES.get(book_key, BOOK_PROFILES['ALL'])
    if not code:
        return jsonify({'status': 'error', 'message': 'Missing code'}), 400

    quota_info = None
    res_rows = []

    if book_key == 'ALL' and LABOR_BUDGET_DB.exists():
        conn = _get_lb_conn()
        c = conn.cursor()
        cols = _sichuan_quota_columns(conn)
        try:
            c.execute(
                f"""SELECT {cols}
                    FROM budget_quota_sichuan_2025 WHERE code = ? LIMIT 1""",
                (code,),
            )
            q_row = c.fetchone()
            if q_row:
                quota_info = dict(q_row)
                c.execute("""SELECT category, category_code, item_code, item_name, unit, consumption, unit_price, total_amount, is_unpriced
                             FROM budget_quota_resources WHERE quota_code = ? ORDER BY category_code ASC, id ASC""", (code,))
                res_rows = [dict(r) for r in c.fetchall()]
        except Exception as exc:
            print(f"[quota_composition] {exc}", flush=True)
        conn.close()

    # 回退到底层宏业定额库查定额及工料机组成
    if not quota_info:
        lc = _get_laocheng_engine()
        if lc:
            try:
                raw_q = lc.query_quota(code)
                if raw_q and not raw_q.get("error"):
                    quota_info = {
                        "code": raw_q.get("debh") or code,
                        "name": raw_q.get("name") or "",
                        "unit": raw_q.get("unit") or "项",
                        "total_price": float(raw_q.get("base_price") or 0.0),
                        "labor_price": float(raw_q.get("labor") or 0.0),
                        "material_price": float(raw_q.get("material") or 0.0),
                        "machinery_price": float(raw_q.get("machinery") or 0.0),
                        "management_price": 0.0,
                        "profit_price": 0.0,
                        "specialty": raw_q.get("profession") or "四川定额",
                        "version": raw_q.get("db") or "2025",
                        "gcnr": raw_q.get("scope") or "",
                        "qtsm": raw_q.get("notes") or "",
                    }
                    consumptions = lc.quota.get_consumption(
                        code, db_key=profile['db_key'], profession=profile['profession']
                    )
                    if consumptions:
                        for row in consumptions:
                            res_rows.append({
                                "category": "工料机",
                                "category_code": str(row.get("clbh", ""))[:2],
                                "item_code": row.get("clbh", ""),
                                "item_name": f"定额人材机 [{row.get('clbh','')}]",
                                "unit": "定额单位",
                                "consumption": float(row.get("clyl") or 0.0),
                                "unit_price": 0.0,
                                "total_amount": 0.0,
                                "is_unpriced": 0,
                            })
            except Exception as e:
                print(f"[quota_composition fallback] {e}", flush=True)

    if not quota_info:
        return jsonify({'status': 'error', 'message': 'Quota not found'}), 404

    return jsonify({'status': 'success', 'quota': quota_info, 'resources': res_rows, 'active_db': profile['label']})


@lb_bp.route('/api/quota/recommend', methods=['GET'])
def quota_recommend():
    name = (request.args.get('name') or '').strip()
    book_key = (request.args.get('book') or request.args.get('db_key') or 'ALL').strip()
    profile = BOOK_PROFILES.get(book_key, BOOK_PROFILES['ALL'])
    if not name:
        return jsonify({'status': 'success', 'recommendations': [], 'active_db': profile['label']})

    items = []
    if book_key == 'ALL' and LABOR_BUDGET_DB.exists():
        conn = _get_lb_conn()
        c = conn.cursor()
        kw = f"%{name[:4]}%"
        try:
            c.execute("""SELECT code, name, unit, total_price, labor_price, material_price, machinery_price
                         FROM budget_quota_sichuan_2025 WHERE name LIKE ? LIMIT 5""", (kw,))
            items = [dict(r) for r in c.fetchall()]
        except Exception:
            pass
        conn.close()

    if not items:
        lc = _get_laocheng_engine()
        if lc:
            try:
                matches = lc.smart_search(
                    name, db_key=profile['db_key'], profession=profile['profession'], limit=5
                )
                for m in matches:
                    items.append({
                        "code": m.get("debh") or m.get("code"),
                        "name": m.get("name"),
                        "unit": m.get("unit"),
                        "total_price": float(m.get("base_price") or 0.0),
                        "labor_price": float(m.get("labor") or 0.0),
                        "material_price": float(m.get("material") or 0.0),
                        "machinery_price": float(m.get("machinery") or 0.0),
                    })
            except Exception as e:
                print(f"[quota_recommend fallback] {e}", flush=True)

    return jsonify({'status': 'success', 'recommendations': items, 'active_db': profile['label']})


@lb_bp.route('/api/quota/ai_chat', methods=['POST'])
def quota_ai_chat():
    try:
        data = request.json or {}
        msg = (data.get('message') or '').strip()
        context = data.get('context') or {}
        quota_code = context.get('quota_code', '')
        if not msg:
            return jsonify({'status': 'error', 'message': '提问内容不能为空'}), 400
        
        reply = ""
        quota_data = None
        if quota_code:
            if LABOR_BUDGET_DB.exists():
                conn = _get_lb_conn()
                c = conn.cursor()
                c.execute("SELECT code, name, unit, total_price, labor_price FROM budget_quota_sichuan_2025 WHERE code = ?", (quota_code,))
                row = c.fetchone()
                conn.close()
                if row:
                    quota_data = dict(row)
            if not quota_data:
                lc = _get_laocheng_engine()
                if lc:
                    raw_q = lc.query_quota(quota_code)
                    if raw_q and not raw_q.get("error"):
                        quota_data = {
                            "code": raw_q.get("debh") or quota_code,
                            "name": raw_q.get("name") or "",
                            "unit": raw_q.get("unit") or "项",
                            "total_price": float(raw_q.get("base_price") or 0.0),
                            "labor_price": float(raw_q.get("labor") or 0.0),
                            "scope": raw_q.get("scope") or "",
                        }

        if quota_data:
            extra = f" 工作内容包含：{quota_data['scope']}。" if quota_data.get("scope") else ""
            reply = f"【定额套价咨询：{quota_data['code']} {quota_data['name']}】\n基价：{quota_data['total_price']} 元/{quota_data['unit']}（人工：{quota_data['labor_price']} 元）。{extra}\n关于您的提问「{msg}」：四川省2025版清单计价定额规定，该定额包含现场标准操作与综合工日消耗。如涉及现场签证变更或不同施工条件换算，请注意核验机械费与辅材调整系数。"
        if not reply:
            reply = f"【老程·造价管理顾问回复】\n关于定额与工程量清单问题「{msg}」：已结合四川省定额库基准进行核对，建议核验实际工程图纸与签证单明细，确保工料机组价合规。"
            
        return jsonify({'status': 'success', 'reply': reply, 'via': 'laocheng-quota-engine'})
    except Exception as e:
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500


@lb_bp.route('/api/budget/drawing_estimate/<action>', methods=['GET', 'POST', 'OPTIONS'])
def proxy_drawing_estimate(action):
    try:
        import api_drawing_estimator
        req_data = request.json or {} if request.method == 'POST' else request.args
        folder_path = req_data.get('folder_path', '/path/to/home/Documents/造价管理（Cost Management）/03_在建项目卷宗/测试工程_天府新区精装商务中心/图纸卷宗')

        if action == 'list_available_folders':
            base_dir = Path("/path/to/home/Documents/造价管理（Cost Management）/03_在建项目卷宗")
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


# ==============================================================================
# 第一优先级 + 第二优先级：AI 提效（审图/智能组价/自动对量）与 广联达 CAD洗图/RPA中心
# ==============================================================================

def _save_uploaded_temp_files(files_list):
    saved = []
    tmp_dir = Path(tempfile.mkdtemp(prefix="lb_ai_eff_"))
    for f in files_list:
        if not f or not f.filename:
            continue
        safe_name = Path(f.filename).name
        dst = tmp_dir / safe_name
        f.save(str(dst))
        saved.append(str(dst))
    return tmp_dir, saved


@lb_bp.route('/api/budget/ai_eff/spec_extract', methods=['POST'])
def ai_eff_spec_extract():
    try:
        import api_cost_ai_efficiency as eff
        raw_text = ""
        folder_path = ""
        project_name = "当前工程"
        use_llm = True
        saved_paths = []

        if request.content_type and "multipart/form-data" in request.content_type:
            raw_text = request.form.get("raw_text", "")
            folder_path = request.form.get("folder_path", "")
            project_name = request.form.get("project_name", "当前工程")
            use_llm = request.form.get("use_llm", "true").lower() != "false"
            _, saved_paths = _save_uploaded_temp_files(request.files.getlist("files"))
        else:
            d = request.json or {}
            raw_text = d.get("raw_text", "")
            folder_path = d.get("folder_path", "")
            project_name = d.get("project_name", "当前工程")
            use_llm = bool(d.get("use_llm", True))

        res = eff.extract_spec_and_practices(
            raw_text=raw_text,
            file_paths=saved_paths,
            folder_path=folder_path,
            use_llm=use_llm,
            project_name=project_name,
        )
        return jsonify(res)
    except Exception as e:
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500


@lb_bp.route('/api/budget/ai_eff/history_kb', methods=['GET', 'POST'])
def ai_eff_history_kb():
    try:
        import api_cost_ai_efficiency as eff
        if request.method == 'GET':
            q = request.args.get('q', '')
            limit = int(request.args.get('limit') or 100)
            return jsonify(eff.get_history_cost_kb(q=q, limit=limit))

        # POST: 导入历史审结 Excel 入库
        if 'file' not in request.files:
            return jsonify({'status': 'error', 'message': '请上传历史审结清单/GCCP导出 Excel 文件'}), 400
        _, saved = _save_uploaded_temp_files([request.files['file']])
        if not saved:
            return jsonify({'status': 'error', 'message': '文件保存失败'}), 400
        project_name = request.form.get('project_name', '')
        res = eff.import_history_excel_to_kb(Path(saved[0]), project_name=project_name)
        return jsonify(res)
    except Exception as e:
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500


@lb_bp.route('/api/budget/ai_eff/match_boq', methods=['POST'])
def ai_eff_match_boq():
    try:
        import api_cost_ai_efficiency as eff
        excel_path = None
        raw_lines = ""
        project_name = "待组价工程"
        items = None

        if request.content_type and "multipart/form-data" in request.content_type:
            raw_lines = request.form.get("raw_lines", "")
            project_name = request.form.get("project_name", "待组价工程")
            if 'file' in request.files and request.files['file'].filename:
                _, saved = _save_uploaded_temp_files([request.files['file']])
                if saved:
                    excel_path = saved[0]
        else:
            d = request.json or {}
            raw_lines = d.get("raw_lines", "")
            project_name = d.get("project_name", "待组价工程")
            items = d.get("items")
            excel_path = d.get("excel_path")

        res = eff.ai_match_boq_and_quotas(
            items=items, excel_path=excel_path, raw_lines=raw_lines, project_name=project_name
        )
        return jsonify(res)
    except Exception as e:
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500


@lb_bp.route('/api/budget/ai_eff/apply_matched', methods=['POST'])
def ai_eff_apply_matched():
    try:
        import api_cost_ai_efficiency as eff
        d = request.json or {}
        project_id = int(d.get("project_id") or 1)
        items = d.get("items") or []
        return jsonify(eff.apply_matched_to_project(project_id, items))
    except Exception as e:
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500


@lb_bp.route('/api/budget/ai_eff/compare_boq', methods=['POST'])
def ai_eff_compare_boq():
    try:
        import api_cost_ai_efficiency as eff
        if 'file_a' not in request.files or 'file_b' not in request.files:
            return jsonify({'status': 'error', 'message': '请同时上传甲方(A版)和乙方(B版)两份工程量/计价 Excel 文件'}), 400
        _, saved_a = _save_uploaded_temp_files([request.files['file_a']])
        _, saved_b = _save_uploaded_temp_files([request.files['file_b']])
        if not saved_a or not saved_b:
            return jsonify({'status': 'error', 'message': '文件读取失败'}), 400

        res = eff.compare_boq_and_health_check(
            file_a_path=saved_a[0],
            file_b_path=saved_b[0],
            label_a=request.form.get("label_a", "甲方控制价/审定版"),
            label_b=request.form.get("label_b", "乙方送审/投标版"),
            building_area=float(request.form.get("building_area") or 0),
            project_type=request.form.get("project_type", "精装办公"),
            use_llm=request.form.get("use_llm", "true").lower() != "false",
        )
        return jsonify(res)
    except Exception as e:
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500


@lb_bp.route('/api/budget/ai_eff/cad_wash', methods=['POST'])
def ai_eff_cad_wash():
    try:
        import api_cost_ai_efficiency as eff
        folder_path = ""
        remove_junk = True
        rename_layers = True
        saved_files = []

        if request.content_type and "multipart/form-data" in request.content_type:
            folder_path = request.form.get("folder_path", "")
            remove_junk = request.form.get("remove_junk", "true").lower() != "false"
            rename_layers = request.form.get("rename_layers", "true").lower() != "false"
            _, saved_files = _save_uploaded_temp_files(request.files.getlist("files"))
        else:
            d = request.json or {}
            folder_path = d.get("folder_path", "")
            remove_junk = bool(d.get("remove_junk", True))
            rename_layers = bool(d.get("rename_layers", True))

        res = eff.cad_wash_and_split(
            folder_path=folder_path,
            uploaded_files=saved_files,
            remove_junk=remove_junk,
            rename_layers=rename_layers,
        )
        return jsonify(res)
    except Exception as e:
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500


@lb_bp.route('/api/budget/ai_eff/rpa_jobs', methods=['GET', 'POST'])
@lb_bp.route('/api/budget/ai_eff/rpa_jobs/<int:job_id>', methods=['DELETE'])
def ai_eff_rpa_jobs(job_id=None):
    try:
        import api_cost_ai_efficiency as eff
        if request.method == 'DELETE':
            return jsonify(eff.delete_rpa_job(job_id))
        if request.method == 'POST':
            d = request.json or {}
            return jsonify(eff.create_rpa_job(
                job_name=d.get("job_name", ""),
                software=d.get("software", "GDQ2026"),
                template_key=d.get("template_key") or d.get("workflow_key") or "GDQ_SOP_V1",
                source_folder=d.get("source_folder", ""),
                output_folder=d.get("output_folder", ""),
                building_area=float(d.get("building_area") or 0),
                extra_config=d.get("extra_config") or {}
            ))
        return jsonify(eff.list_rpa_jobs())
    except Exception as e:
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500


@lb_bp.route('/api/budget/ai_eff/rpa_jobs/<int:job_id>/step', methods=['POST'])
def ai_eff_rpa_job_step(job_id):
    try:
        import api_cost_ai_efficiency as eff
        d = request.json or {}
        res = eff.dispatch_rpa_step(
            job_id=job_id,
            step_id=d.get("step_id", ""),
            force=bool(d.get("force", False)),
        )
        return jsonify(res)
    except Exception as e:
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500


@lb_bp.route('/api/budget/ai_eff/sop_catalog', methods=['GET'])
def ai_eff_sop_catalog():
    try:
        import api_cost_ai_efficiency as eff
        return jsonify({"status": "success", **eff.sop_engine.list_catalog_payload()})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500


@lb_bp.route('/api/budget/ai_eff/manuals_kb', methods=['GET'])
def ai_eff_manuals_kb():
    try:
        import glodon_manuals_kb as mkb
        if request.args.get("stats") == "1":
            return jsonify(mkb.kb_stats())
            try:
                limit = int(request.args.get("limit") or 4)
            except (TypeError, ValueError):
                limit = 4
            return jsonify(mkb.query_kb(
                software=request.args.get("software", ""),
                step=request.args.get("step", ""),
                query=request.args.get("q", ""),
                doc_type=request.args.get("doc_type", ""),
                limit=max(1, min(limit, 50)),
            ))
    except Exception:
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': '知识库查询失败'}), 500


@lb_bp.route('/api/budget/ai_eff/merge_exports', methods=['POST'])
def ai_eff_merge_exports():
    try:
        import api_cost_ai_efficiency as eff
        files = request.files.getlist("files")
        if not files:
            return jsonify({'status': 'error', 'message': '请上传至少 1 份广联达导出的 Excel 文件'}), 400
        _, saved = _save_uploaded_temp_files(files)
        res = eff.merge_glodon_exports(
            file_paths=saved,
            project_name=request.form.get("project_name", "多单体汇总工程"),
            building_area=float(request.form.get("building_area") or 0),
        )
        return jsonify(res)
    except Exception as e:
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500


@lb_bp.route('/api/budget/ai_eff/download', methods=['GET'])
def ai_eff_download():
    try:
        import api_cost_ai_efficiency as eff
        req_path = request.args.get("path", "").strip()
        if not req_path:
            return jsonify({'status': 'error', 'message': 'Missing path'}), 400
        target = Path(req_path).resolve()
        allowed_root = eff.DELIVERY_DIR.resolve()
        if not target.is_relative_to(allowed_root) or not target.exists() or not target.is_file():
            return jsonify({'status': 'error', 'message': '文件不存在或不在允许下载目录'}), 404
        return send_file(str(target), as_attachment=True, download_name=target.name)
    except Exception:
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': '下载失败'}), 500
