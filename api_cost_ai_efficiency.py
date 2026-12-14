# -*- coding: utf-8 -*-
"""
api_cost_ai_efficiency.py
老程·造价管理 — AI 提效与广联达 RPA 协同引擎 (第一优先级 + 第二优先级)

第一优先级（最快见效）：
1. AI 审图提取做法表与建模前参数（PDF / DOCX / TXT / 目录扫描 ➔ 结构化参数 + 做法表 + 答疑预警 + Excel）
2. 历史造价库 RAG + 四川官方定额 AI 辅助套清单/组价（支持历史表入库、批量匹配、一键写入组价台、导出底稿）
3. 甲乙双版 AI 自动对量 & 造价指标体检（自动列识别、Top争议项标红、指标基准预警、审核报告初稿 + Excel）

第二优先级（稳步提效）：
4. CAD 自动拆图洗图与广联达导图预处理（DXF 矢量图层清洗规范化、DWG/PDF 专业拆图归档、ODA 批转脚本、导图清单）
5. 广联达 GTJ/GQI/GCCP RPA 批处理中心（任务队列持久化、Windows RPA Python/影刀脚本包生成、多单体导出表一键清洗汇总）
"""

import concurrent.futures
import copy
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sqlite3
import sys
import threading
import traceback
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

import storage_paths

STUDIO_DIR = Path(__file__).resolve().parent
COST_STUDIO_DIR = STUDIO_DIR.parent / "cost_studio"
if str(COST_STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(COST_STUDIO_DIR))

try:
    from cs_paths import LABOR_BUDGET_DB, connect_labor_db, is_allowed_source
except ImportError:
    LABOR_BUDGET_DB = STUDIO_DIR / "db" / "labor_budget.db"
    def connect_labor_db(timeout=10.0):
        if not LABOR_BUDGET_DB.exists() or LABOR_BUDGET_DB.stat().st_size == 0:
            raise RuntimeError(f"主库缺失：{LABOR_BUDGET_DB}")
        return sqlite3.connect(f"file:{LABOR_BUDGET_DB.as_posix()}?mode=rw", uri=True, timeout=timeout)
    def is_allowed_source(p):
        return True

LABOR_ROOT = storage_paths.LABOR_ROOT
DELIVERY_DIR = LABOR_ROOT / "04_算量与计价底稿" / "AI提效交付"
try:
    DELIVERY_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    # 外接/共享盘（如 MacDisk）暂未挂载时降级到本地 SSD 交付目录，避免 8900 启动崩溃
    DELIVERY_DIR = COST_STUDIO_DIR / "data" / "delivery_fallback"
    DELIVERY_DIR.mkdir(parents=True, exist_ok=True)


def _get_conn():
    conn = connect_labor_db(timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except sqlite3.Error:
        pass
    return conn


def ensure_tables():
    """初始化第一、第二优先级所需的持久化表（幂等，不破坏原有表）。"""
    conn = _get_conn()
    try:
        c = conn.cursor()
        c.execute("""
            CREATE TABLE IF NOT EXISTS budget_ai_history_kb (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_name TEXT DEFAULT '',
                specialty TEXT DEFAULT '土建装饰',
                boq_code TEXT DEFAULT '',
                boq_name TEXT NOT NULL,
                feature_desc TEXT DEFAULT '',
                unit TEXT DEFAULT '㎡',
                quota_code TEXT DEFAULT '',
                quota_name TEXT DEFAULT '',
                conversion_ratio REAL DEFAULT 1.0,
                labor_price REAL DEFAULT 0.0,
                material_price REAL DEFAULT 0.0,
                machinery_price REAL DEFAULT 0.0,
                comprehensive_price REAL DEFAULT 0.0,
                source TEXT DEFAULT '历史审结库',
                audit_note TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS budget_ai_rpa_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_name TEXT NOT NULL,
                software TEXT DEFAULT 'GDQ2026',
                template_key TEXT DEFAULT 'GDQ_SOP_V1',
                workflow_key TEXT DEFAULT 'GDQ_SOP_V1',
                current_step TEXT DEFAULT 'S0',
                steps_state_json TEXT DEFAULT '[]',
                building_area REAL DEFAULT 0.0,
                source_folder TEXT DEFAULT '',
                output_folder TEXT DEFAULT '',
                config_json TEXT DEFAULT '{}',
                status TEXT DEFAULT 'ready',
                script_path TEXT DEFAULT '',
                last_run_at TEXT DEFAULT '',
                last_result TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        for col_sql in (
            "ALTER TABLE budget_ai_rpa_jobs ADD COLUMN workflow_key TEXT DEFAULT 'GDQ_SOP_V1'",
            "ALTER TABLE budget_ai_rpa_jobs ADD COLUMN current_step TEXT DEFAULT 'S0'",
            "ALTER TABLE budget_ai_rpa_jobs ADD COLUMN steps_state_json TEXT DEFAULT '[]'",
            "ALTER TABLE budget_ai_rpa_jobs ADD COLUMN building_area REAL DEFAULT 0.0",
        ):
            try:
                c.execute(col_sql)
            except sqlite3.Error:
                pass
        c.execute("""
            CREATE TABLE IF NOT EXISTS budget_ai_rpa_step_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER NOT NULL,
                step_id TEXT NOT NULL,
                worker_action TEXT DEFAULT '',
                status TEXT DEFAULT '',
                gate_passed INTEGER DEFAULT 0,
                gate_summary TEXT DEFAULT '',
                checks_json TEXT DEFAULT '[]',
                evidence_json TEXT DEFAULT '[]',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS budget_ai_eff_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                module TEXT NOT NULL,
                title TEXT NOT NULL,
                summary TEXT DEFAULT '',
                output_file TEXT DEFAULT '',
                meta_json TEXT DEFAULT '{}',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()

        # 若历史造价库为空，自动从现有 budget_boq_items + budget_boq_quotas 同步初始化
        cnt = c.execute("SELECT COUNT(*) FROM budget_ai_history_kb").fetchone()[0]
        if cnt == 0:
            _seed_history_kb_from_db(conn)
    finally:
        conn.close()


def _seed_history_kb_from_db(conn):
    """将已有项目清单与定额挂接沉淀为企业历史造价知识库初始资产。"""
    c = conn.cursor()
    try:
        rows = c.execute("""
            SELECT
                COALESCE(p.name, '历史基准工程') AS project_name,
                b.code AS boq_code,
                b.name AS boq_name,
                b.unit AS unit,
                q.quota_code,
                q.quota_name,
                COALESCE(q.conversion_ratio, 1.0) AS conversion_ratio,
                COALESCE(q.labor_price, 0.0) AS labor_price,
                COALESCE(q.material_price, 0.0) AS material_price,
                COALESCE(q.machinery_price, 0.0) AS machinery_price
            FROM budget_boq_items b
            JOIN budget_boq_quotas q ON q.boq_item_id = b.id
            LEFT JOIN budget_projects p ON p.id = b.project_id
            LIMIT 500
        """).fetchall()
        for r in rows:
            ratio = float(r["conversion_ratio"] or 1.0)
            lp = float(r["labor_price"] or 0.0) * ratio
            mp = float(r["material_price"] or 0.0) * ratio
            mcp = float(r["machinery_price"] or 0.0) * ratio
            comp = round(lp + mp + mcp, 2)
            c.execute("""
                INSERT INTO budget_ai_history_kb
                (project_name, specialty, boq_code, boq_name, feature_desc, unit,
                 quota_code, quota_name, conversion_ratio, labor_price, material_price,
                 machinery_price, comprehensive_price, source, audit_note)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                r["project_name"],
                _guess_specialty(r["boq_name"]),
                r["boq_code"] or "",
                r["boq_name"] or "",
                "",
                r["unit"] or "项",
                r["quota_code"] or "",
                r["quota_name"] or "",
                ratio,
                round(lp, 2),
                round(mp, 2),
                round(mcp, 2),
                comp,
                "系统历史项目沉淀",
                "已核验定额挂接与折算系数"
            ))
        conn.commit()
    except Exception:
        pass


def _log_run(module, title, summary, output_file="", meta=None):
    try:
        conn = _get_conn()
        conn.execute(
            "INSERT INTO budget_ai_eff_runs (module, title, summary, output_file, meta_json) VALUES (?, ?, ?, ?, ?)",
            (module, title, summary, str(output_file or ""), json.dumps(meta or {}, ensure_ascii=False))
        )
        conn.commit()
        conn.close()
    except Exception:
        pass


WORKBUDDY2API_BASE_URL = os.getenv("WORKBUDDY2API_BASE_URL", "http://127.0.0.1:8319/v1").strip().rstrip("/")
WORKBUDDY2API_API_KEY = os.getenv("WORKBUDDY2API_API_KEY", "workbuddy-local").strip() or "workbuddy-local"
WORKBUDDY2API_MODELS = [
    m.strip()
    for m in os.getenv("WORKBUDDY2API_MODEL", "deepseek-v4.1-flash,hy4flash-free").split(",")
    if m.strip()
] or ["deepseek-v4.1-flash", "hy4flash-free"]


def _call_workbuddy2api_with_meta(prompt, max_tokens=1500, json_mode=False, timeout=60):
    """第一顺位：调用本机 WorkBuddy2API（OpenAI 兼容 chat/completions），返回详细状态。"""
    import urllib.request

    base_url = os.getenv("WORKBUDDY2API_BASE_URL", WORKBUDDY2API_BASE_URL).strip().rstrip("/")
    api_key = os.getenv("WORKBUDDY2API_API_KEY", WORKBUDDY2API_API_KEY).strip() or "workbuddy-local"
    raw_models = os.getenv("WORKBUDDY2API_MODEL", "").strip()
    models = [m.strip() for m in raw_models.split(",") if m.strip()] if raw_models else list(WORKBUDDY2API_MODELS)
    errors = []
    if not base_url or not models:
        return {"ok": False, "text": None, "provider": "", "model": "", "fallback_used": False, "errors": ["WorkBuddy2API 未配置地址或模型"]}

    url = f"{base_url}/chat/completions"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    for idx, model_id in enumerate(models):
        payload = {
            "model": model_id,
            "messages": [{"role": "user", "content": str(prompt or "")}],
            "temperature": 0.3,
            "max_tokens": int(max_tokens or 1500),
            "stream": False,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = json.loads(resp.read().decode("utf-8", errors="replace"))
            choices = body.get("choices") or []
            if choices:
                msg = choices[0].get("message") or {}
                content = str(msg.get("content") or "").strip()
                if content:
                    content = re.sub(r"<think>[\s\S]*?</think>", "", content, flags=re.I).strip()
                    if content:
                        return {
                            "ok": True,
                            "text": content,
                            "provider": "workbuddy2api",
                            "model": model_id,
                            "fallback_used": idx > 0,
                            "errors": errors,
                        }
            err_msg = f"WorkBuddy2API/{model_id}: 返回空正文"
            errors.append(err_msg)
            print(f"⚠️ 8900 {err_msg}", flush=True)
        except Exception as exc:
            # 若上游拒绝 json_object 参数，去掉 response_format 再试一次
            if json_mode and "response_format" in payload:
                try:
                    payload.pop("response_format", None)
                    req2 = urllib.request.Request(
                        url,
                        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                        headers=headers,
                        method="POST",
                    )
                    with urllib.request.urlopen(req2, timeout=timeout) as resp2:
                        body2 = json.loads(resp2.read().decode("utf-8", errors="replace"))
                    choices2 = body2.get("choices") or []
                    if choices2:
                        content2 = str((choices2[0].get("message") or {}).get("content") or "").strip()
                        content2 = re.sub(r"<think>[\s\S]*?</think>", "", content2, flags=re.I).strip()
                        if content2:
                            return {
                                "ok": True,
                                "text": content2,
                                "provider": "workbuddy2api",
                                "model": model_id,
                                "fallback_used": idx > 0,
                                "errors": errors,
                            }
                except Exception as exc2:
                    exc = exc2
            err_msg = f"WorkBuddy2API/{model_id}: {exc}"
            errors.append(err_msg)
            print(f"⚠️ 8900 {err_msg}，尝试下一顺位", flush=True)
    return {"ok": False, "text": None, "provider": "", "model": "", "fallback_used": False, "errors": errors}


def _call_workbuddy2api(prompt, max_tokens=1500, json_mode=False, timeout=60):
    return _call_workbuddy2api_with_meta(prompt, max_tokens=max_tokens, json_mode=json_mode, timeout=timeout).get("text")


def _try_call_llm_with_meta(prompt, max_tokens=1500, json_mode=False):
    """8900 LLM 调用链（带完整诊断状态）：WorkBuddy2API（deepseek-v4.1-flash → hy4flash-free）→ Ollama Cloud → Google AI Studio。"""
    wb_res = _call_workbuddy2api_with_meta(prompt, max_tokens=max_tokens, json_mode=json_mode)
    errors = list(wb_res.get("errors") or [])
    if wb_res.get("ok") and wb_res.get("text"):
        fallback_used = bool(wb_res.get("fallback_used"))
        model = wb_res.get("model") or ""
        return {
            "ok": True,
            "text": wb_res["text"],
            "provider": "workbuddy2api",
            "model": model,
            "degraded": fallback_used,
            "fallback_used": fallback_used,
            "errors": errors,
            "summary": (
                f"主模型调用失败，已自动切换同通道备用模型 workbuddy2api/{model}"
                if fallback_used
                else f"主模型 workbuddy2api/{model} 调用成功"
            ),
        }
    try:
        import llm_router
        router_res = llm_router.complete(
            str(prompt or ""),
            max_tokens=max_tokens or 1500,
            json_mode=json_mode,
            skip_cliapi=True,
        )
        if router_res and router_res.get("success") and router_res.get("text"):
            text = str(router_res["text"]).strip()
            text = re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.I).strip()
            if text:
                prov = str(router_res.get("provider") or "fallback")
                mdl = str(router_res.get("model") or "")
                return {
                    "ok": True,
                    "text": text,
                    "provider": prov,
                    "model": mdl,
                    "degraded": True,
                    "fallback_used": True,
                    "errors": errors,
                    "summary": f"WorkBuddy2API 主通道不可用，已自动兜底至 {prov}/{mdl}",
                }
        err_r = (router_res or {}).get("error") or "兜底通道未返回有效正文"
        errors.append(f"兜底通道(Ollama/Google): {err_r}")
    except Exception as exc:
        errors.append(f"兜底通道(Ollama/Google): {exc}")
    return {
        "ok": False,
        "text": None,
        "provider": "",
        "model": "",
        "degraded": True,
        "fallback_used": False,
        "errors": errors,
        "summary": "所有大语言模型通道均调用失败，本次已自动降级为纯规则引擎结果",
    }


def _try_call_llm(prompt, max_tokens=1500, json_mode=False):
    """8900 LLM 调用链：第一顺位 WorkBuddy2API（deepseek-v4.1-flash → hy4flash-free）→ 兜底 Ollama Cloud → Google AI Studio（已移除 CLIProxyAPI）。"""
    return _try_call_llm_with_meta(prompt, max_tokens=max_tokens, json_mode=json_mode).get("text")


def _guess_specialty(text):
    t = str(text or "")
    if any(k in t for k in ["配电", "电缆", "灯", "插座", "开关", "桥架", "照明", "强电", "弱电", "配管", "穿线"]):
        return "建筑电气"
    if any(k in t for k in ["给水", "排水", "喷淋", "消火栓", "管道", "阀门", "卫生间", "水表", "地漏"]):
        return "给排水消防"
    if any(k in t for k in ["空调", "风管", "风口", "风机", "多联机", "新风", "排烟", "保温"]):
        return "暖通空调"
    if any(k in t for k in ["钢筋", "混凝土", "模板", "桩", "土方", "砌体", "砖", "基础", "垫层"]):
        return "土建结构"
    if any(k in t for k in ["吊顶", "石膏板", "龙骨", "地砖", "乳胶漆", "木饰面", "岩板", "门", "窗", "踢脚线", "隔墙", "腻子", "涂料", "防水"]):
        return "装饰装修"
    return "土建装饰"


def _normalize_text(s):
    return re.sub(r"[\s_\-\(\)（）【】\[\]，,。\.、:：/\\]+", "", str(s or "").lower())


def _tokenize_cn(s):
    s = str(s or "").lower()
    words = re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", s)
    bigrams = set()
    cn_chars = re.findall(r"[\u4e00-\u9fff]", s)
    for i in range(len(cn_chars) - 1):
        bigrams.add(cn_chars[i] + cn_chars[i + 1])
    return set(words) | bigrams


def _sim_score(a, b):
    ta = _tokenize_cn(a)
    tb = _tokenize_cn(b)
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    union = len(ta | tb)
    return inter / union if union else 0.0


def _infer_conversion_ratio(quota_unit, boq_unit):
    qu = str(quota_unit or "").strip().lower().replace("㎡", "m2").replace("m²", "m2").replace("m³", "m3")
    bu = str(boq_unit or "").strip().lower().replace("㎡", "m2").replace("m²", "m2").replace("m³", "m3")
    if qu.startswith("100") and not bu.startswith("100"):
        return 0.01
    if qu.startswith("10") and not qu.startswith("100") and not bu.startswith("10"):
        return 0.1
    if qu.startswith("1000") and not bu.startswith("1000"):
        return 0.001
    return 1.0


def _style_header_row(ws, row_idx, max_col, fill_hex="0F766E"):
    fill = PatternFill("solid", fgColor=fill_hex)
    font = Font(name="PingFang SC", size=10, bold=True, color="FFFFFF")
    thin = Side(style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for col in range(1, max_col + 1):
        cell = ws.cell(row=row_idx, column=col)
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
    ws.row_dimensions[row_idx].height = 24


def _auto_fit_columns(ws, max_width=46):
    for col in ws.columns:
        max_len = 8
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            val = str(cell.value or "")
            # 中文字符按2宽度估算
            w = sum(2 if ord(ch) > 127 else 1 for ch in val.split("\n")[0])
            if w > max_len:
                max_len = w
        ws.column_dimensions[col_letter].width = min(max_len + 4, max_width)


def _extract_text_from_file(filepath: Path):
    """支持 PDF / DOCX / TXT / MD / XLSX 提取纯文本。"""
    ext = filepath.suffix.lower()
    if ext in (".txt", ".md", ".csv", ".json"):
        for enc in ("utf-8", "gb18030", "gbk", "latin-1"):
            try:
                return filepath.read_text(encoding=enc)
            except Exception:
                continue
        return ""
    if ext == ".docx":
        try:
            import docx
            doc = docx.Document(str(filepath))
            parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
            for tbl in doc.tables:
                for row in tbl.rows:
                    cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                    if any(cells):
                        parts.append(" | ".join(cells))
            return "\n".join(parts)
        except Exception:
            return ""
    if ext == ".pdf":
        # 优先使用 pdftotext（速度快且中文排版保真）
        try:
            res = subprocess.run(
                ["pdftotext", "-layout", str(filepath), "-"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20
            )
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout
        except Exception:
            pass
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(filepath))
            texts = []
            for page in reader.pages[:40]:
                t = page.extract_text() or ""
                if t.strip():
                    texts.append(t)
            return "\n".join(texts)
        except Exception:
            return ""
    if ext in (".xlsx", ".xls"):
        try:
            wb = openpyxl.load_workbook(str(filepath), data_only=True, read_only=True)
            lines = []
            for sname in wb.sheetnames[:6]:
                ws = wb[sname]
                lines.append(f"=== Sheet: {sname} ===")
                for i, row in enumerate(ws.iter_rows(values_only=True)):
                    if i > 120:
                        break
                    vals = [str(v).strip() for v in row if v is not None and str(v).strip()]
                    if vals:
                        lines.append(" | ".join(vals))
            wb.close()
            return "\n".join(lines)
        except Exception:
            return ""
    return ""


# ==============================================================================
# 第一优先级（一）：AI 审图提取做法表 & 建模前参数拆解
# ==============================================================================

def extract_spec_and_practices(raw_text="", file_paths=None, folder_path="", use_llm=True, project_name="当前工程"):
    """
    提取设计总说明 / 做法表 / 招标文件中的关键建模参数、做法明细及审图答疑预警。
    """
    ensure_tables()
    combined_parts = []
    scanned_files = []

    if raw_text and raw_text.strip():
        combined_parts.append(raw_text.strip())

    paths_to_read = []
    for fp in (file_paths or []):
        p = Path(fp)
        if p.exists() and p.is_file():
            paths_to_read.append(p)

    if folder_path and Path(folder_path).exists():
        fdir = Path(folder_path)
        # 优先找说明/做法/材料/答疑/目录相关 PDF/DOCX/TXT
        priority_kws = ["说明", "做法", "材料", "答疑", "目录", "I0", "电饰施-00", "门窗", "招标"]
        all_candidates = [
            f for f in fdir.rglob("*")
            if f.is_file() and f.suffix.lower() in (".pdf", ".docx", ".txt", ".md") and not f.name.startswith(".")
        ]
        prioritized = [f for f in all_candidates if any(k in f.name for k in priority_kws)]
        chosen = (prioritized[:8] if prioritized else all_candidates[:6])
        for p in chosen:
            if p not in paths_to_read:
                paths_to_read.append(p)

    for p in paths_to_read[:10]:
        txt = _extract_text_from_file(p)
        if txt.strip():
            scanned_files.append({"name": p.name, "path": str(p), "chars": len(txt)})
            combined_parts.append(f"\n【来源文件: {p.name}】\n{txt[:12000]}")

    full_text = "\n".join(combined_parts).strip()
    if not full_text:
        return {
            "status": "error",
            "message": "未检测到有效文本内容。请粘贴设计说明/做法表文本、上传 PDF/DOCX/TXT 文件，或选择包含说明图纸的项目文件夹。"
        }

    # 1. 规则引擎提取核心建模参数
    modeling_params = _rule_extract_modeling_params(full_text)
    practices = _rule_extract_practices(full_text)
    rfi_warnings = _rule_extract_rfi_warnings(full_text, modeling_params, practices)

    # 2. 若开启 LLM，进行深度补充与润色（带严格 JSON 容错）
    ai_used = False
    llm_status = None
    if use_llm:
        prompt = f"""你是资深造价咨询总工（熟悉广联达 GTJ/GQI 建模与四川2025清单定额）。
请阅读以下工程设计说明/做法表/招标文件节选，提取结构化 JSON（仅输出 JSON，不要 markdown 代码块）：
{{
  "modeling_params": [
    {{"category": "结构/建筑/装修/安装", "param": "参数名", "value": "提取值", "gtj_setting": "广联达建模设置建议"}}
  ],
  "practices": [
    {{"code": "做法编号或部位", "part": "部位(地面/墙面/顶棚/防水等)", "layers": "构造层次与规格", "quota_hint": "建议套用定额方向"}}
  ],
  "rfi_warnings": [
    {{"level": "高/中", "issue": "图纸矛盾或漏项风险点", "suggestion": "建议向设计/甲方发出的答疑话术"}}
  ]
}}
文本内容（节选）：
{full_text[:6500]}
"""
        llm_meta = _try_call_llm_with_meta(prompt, max_tokens=1800, json_mode=True)
        llm_status = {k: v for k, v in llm_meta.items() if k != "text"}
        raw_llm = llm_meta.get("text")
        if raw_llm:
            try:
                cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_llm.strip(), flags=re.S)
                parsed = json.loads(cleaned)
                if isinstance(parsed.get("modeling_params"), list) and parsed["modeling_params"]:
                    existing_keys = {p["param"] for p in modeling_params}
                    for item in parsed["modeling_params"]:
                        if item.get("param") and item["param"] not in existing_keys:
                            modeling_params.append({
                                "category": item.get("category", "AI提取"),
                                "param": item.get("param", ""),
                                "value": item.get("value", ""),
                                "gtj_setting": item.get("gtj_setting", "请在广联达工程设置中核对")
                            })
                            existing_keys.add(item["param"])
                if isinstance(parsed.get("practices"), list) and parsed["practices"]:
                    existing_p = {(x["code"], x["part"]) for x in practices}
                    for item in parsed["practices"]:
                        k = (item.get("code", ""), item.get("part", ""))
                        if item.get("layers") and k not in existing_p:
                            practices.append({
                                "code": item.get("code", "做法"),
                                "part": item.get("part", "建筑装饰"),
                                "layers": item.get("layers", ""),
                                "quota_hint": item.get("quota_hint", "结合四川2025定额核对")
                            })
                            existing_p.add(k)
                if isinstance(parsed.get("rfi_warnings"), list) and parsed["rfi_warnings"]:
                    existing_w = {w["issue"] for w in rfi_warnings}
                    for item in parsed["rfi_warnings"]:
                        if item.get("issue") and item["issue"] not in existing_w:
                            rfi_warnings.append({
                                "level": item.get("level", "中"),
                                "issue": item.get("issue", ""),
                                "suggestion": item.get("suggestion", "")
                            })
                            existing_w.add(item["issue"])
                ai_used = True
            except Exception as parse_exc:
                if isinstance(llm_status, dict):
                    llm_status["ok"] = False
                    llm_status["degraded"] = True
                    llm_status["errors"] = list(llm_status.get("errors") or []) + [f"模型返回 JSON 解析失败: {parse_exc}"]
                    llm_status["summary"] = "大语言模型返回格式无法解析为 JSON，本次已降级为纯规则引擎结果"

    # 3. 落盘标准 Excel 交付件
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_proj = re.sub(r"[^\w\u4e00-\u9fff\-]", "_", project_name)[:30]
    out_path = DELIVERY_DIR / f"AI审图_建模参数与做法表_{safe_proj}_{ts}.xlsx"
    _write_spec_excel(out_path, project_name, modeling_params, practices, rfi_warnings)

    _log_run(
        "P1_SPEC_EXTRACT",
        f"AI审图提取：{project_name}",
        f"扫描 {len(scanned_files)} 份文件，提取建模参数 {len(modeling_params)} 项、做法 {len(practices)} 条、答疑预警 {len(rfi_warnings)} 条",
        output_file=str(out_path),
        meta={"ai_used": ai_used, "files": len(scanned_files), "llm_status": llm_status}
    )

    return {
        "status": "success",
        "project_name": project_name,
        "ai_enhanced": ai_used,
        "llm_status": llm_status,
        "scanned_files": scanned_files,
        "total_chars": len(full_text),
        "modeling_params": modeling_params,
        "practices": practices,
        "rfi_warnings": rfi_warnings,
        "excel_path": str(out_path),
        "excel_name": out_path.name
    }


def _rule_extract_modeling_params(text):
    params = []
    rules = [
        ("结构参数", "混凝土强度等级", r"(C\d{2}(?:\s*[-~～/、]\s*C\d{2})*)", "GTJ【工程设置-楼层管理-混凝土标号】按构件分层设置"),
        ("结构参数", "抗震设防/抗震等级", r"((?:抗震等级|抗震设防烈度)[^\n。；;]{0,30})", "GTJ【工程信息-抗震等级】直接影响钢筋锚固与搭接长度"),
        ("结构参数", "钢筋牌号与规格", r"(HRB\d{3}E?(?:[、/，,\s]+HRB\d{3}E?)*)", "GTJ【比重/钢筋设置】核对带E抗震钢筋及损耗"),
        ("结构参数", "钢筋保护层厚度", r"(保护层(?:厚度)?[^\n。；;]{0,35})", "GTJ【工程设置-保护层】按地下/地上与环境类别分别设定"),
        ("建筑砌体", "隔墙/砌体材料", r"((?:ALC|蒸压加气混凝土|轻钢龙骨|空心砖|加气块|蒸压灰砂砖)[^\n。；;]{0,35})", "GTJ【砌体墙】区分材质厚度，核对拉结筋与构造柱设置"),
        ("防水保温", "防水做法/等级", r"((?:防水等级|SBS|JS|聚氨酯|卷材防水|涂膜防水)[^\n。；;]{0,40})", "GTJ【房间/屋面/基础防水】核对上翻高度与附加层"),
        ("装饰装修", "吊顶体系", r"((?:轻钢龙骨|石膏板|铝扣板|铝方通|矿棉板)[^\n。；;]{0,40})", "核对吊杆间距、龙骨类型(U型/C型)及跌级灯槽"),
        ("机电安装", "电线电缆/管材规格", r"((?:WDZN-BYJ|BV|YJV|KBG|JDG|PPR|UPVC|镀锌钢管)[^\n。；;]{0,35})", "GQI【管线识别】核对阻燃耐火等级及穿管材质"),
    ]
    for cat, pname, pat, tip in rules:
        matches = re.findall(pat, text, flags=re.I)
        if matches:
            uniq = []
            for m in matches:
                val = re.sub(r"\s+", " ", m).strip()
                if val and val not in uniq:
                    uniq.append(val)
            params.append({
                "category": cat,
                "param": pname,
                "value": "；".join(uniq[:4]),
                "gtj_setting": tip
            })
    return params


def _rule_extract_practices(text):
    practices = []
    # 匹配常见做法编号，如 地1、楼2、墙3、顶1、内墙1、外墙2、屋1、防水1、WD-01、FL-01 等
    pat = re.compile(
        r"(?:^|\n)\s*((?:地面|楼面|内墙|外墙|墙面|顶棚|天棚|吊顶|屋面|踢脚|防水|油漆|涂料|地|楼|墙|顶|屋|FL|WL|CL|WD|ST)[\-\s]?\d{1,3}[A-Za-z]?)\s*[:：|、\s]+([^\n]{8,160})"
    )
    seen = set()
    for m in pat.finditer(text):
        code = m.group(1).strip()
        layers = re.sub(r"\s+", " ", m.group(2)).strip()
        if code in seen:
            continue
        seen.add(code)
        part = "建筑装饰"
        if any(k in code for k in ["地", "楼", "FL"]):
            part = "楼地面"
        elif any(k in code for k in ["墙", "WL", "踢脚"]):
            part = "墙柱面"
        elif any(k in code for k in ["顶", "吊", "CL"]):
            part = "天棚吊顶"
        elif any(k in code for k in ["屋", "防水"]):
            part = "屋面及防水"
        practices.append({
            "code": code,
            "part": part,
            "layers": layers,
            "quota_hint": f"按【{part}】分层套用四川2025定额，注意找平/粘结层厚度换算"
        })
        if len(practices) >= 30:
            break
    return practices


def _rule_extract_rfi_warnings(text, params, practices):
    warnings = []
    checks = [
        ("高", ["暂估", "待定", "甲方确认", "二次深化", "详见大样", "另详"], "图纸存在“待定/二次深化/详见大样”表述", "建议在答疑中明确是否纳入本次招标范围，若纳入请明确材质规格或设为暂估价。"),
        ("高", ["拆除", "垃圾外运", "垃圾清运"], "涉及拆除工程但需核对垂直运输与垃圾外运运距", "建议明确场内垂直运输方式（电梯/人工）及垃圾外运综合运距，避免结算索赔。"),
        ("中", ["品牌", "同等档次", "参照"], "涉及指定或推荐品牌表述", "建议核对品牌表与招标清单特征是否一致，主材认质认价机制需在合同中锁定。"),
        ("中", ["图集", "标准图", "川J", "22G101", "16G101"], "引用标准图集节点", "请核对引用的图集版本号是否仍为现行有效版（如 16G101 vs 22G101 钢筋平法差异）。"),
    ]
    for lvl, kws, issue, sug in checks:
        hit = [k for k in kws if k in text]
        if hit:
            warnings.append({
                "level": lvl,
                "issue": f"{issue}（命中关键词：{'、'.join(hit[:3])}）",
                "suggestion": sug
            })
    if not any("保护层" in p["param"] for p in params):
        warnings.append({
            "level": "中",
            "issue": "未在提取文本中检测到明确的“钢筋保护层厚度”参数",
            "suggestion": "请核查结构设计总说明或补充答疑，避免 GTJ 默认保护层与图纸不符导致钢筋量偏差。"
        })
    if not practices:
        warnings.append({
            "level": "中",
            "issue": "未自动识别出标准编号的建筑/装修做法表",
            "suggestion": "若做法表为扫描图片 PDF，建议先在 CAD 中导出文字版或粘贴做法表文本再次提取。"
        })
    return warnings


def _write_spec_excel(out_path: Path, project_name, params, practices, warnings):
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "1_建模前核心参数"
    ws1.append(["类别", "参数名称", "提取值 / 规格要求", "广联达 GTJ/GQI 建模设置建议"])
    _style_header_row(ws1, 1, 4)
    for p in params:
        ws1.append([p.get("category", ""), p.get("param", ""), p.get("value", ""), p.get("gtj_setting", "")])
    _auto_fit_columns(ws1)

    ws2 = wb.create_sheet("2_建筑装修做法表")
    ws2.append(["做法编号", "工程部位", "构造层次与材料规格", "建议定额套用方向"])
    _style_header_row(ws2, 1, 4, fill_hex="0369A1")
    for pr in practices:
        ws2.append([pr.get("code", ""), pr.get("part", ""), pr.get("layers", ""), pr.get("quota_hint", "")])
    _auto_fit_columns(ws2)

    ws3 = wb.create_sheet("3_图纸答疑与风控预警")
    ws3.append(["风险等级", "图纸矛盾 / 漏项风险点", "建议答疑话术与处理措施"])
    _style_header_row(ws3, 1, 3, fill_hex="B91C1C")
    for w in warnings:
        ws3.append([w.get("level", ""), w.get("issue", ""), w.get("suggestion", "")])
    _auto_fit_columns(ws3)

    wb.save(str(out_path))


# ==============================================================================
# 第一优先级（二）：历史造价库 RAG + 四川官方定额 AI 辅助套清单/组价
# ==============================================================================

def get_history_cost_kb(q="", limit=100):
    ensure_tables()
    conn = _get_conn()
    try:
        c = conn.cursor()
        total = c.execute("SELECT COUNT(*) FROM budget_ai_history_kb").fetchone()[0]
        if q.strip():
            like = f"%{q.strip()}%"
            rows = c.execute("""
                SELECT * FROM budget_ai_history_kb
                WHERE boq_name LIKE ? OR feature_desc LIKE ? OR quota_code LIKE ? OR quota_name LIKE ? OR project_name LIKE ?
                ORDER BY id DESC LIMIT ?
            """, (like, like, like, like, like, limit)).fetchall()
        else:
            rows = c.execute("SELECT * FROM budget_ai_history_kb ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return {"status": "success", "total": total, "items": [dict(r) for r in rows]}
    finally:
        conn.close()


def _parse_boq_excel_rows(filepath: Path):
    """智能识别广联达/宏业/通用工程量清单 Excel 的列并提取标准行。"""
    wb = openpyxl.load_workbook(str(filepath), data_only=True)
    items = []
    for sname in wb.sheetnames:
        ws = wb[sname]
        header_row = None
        col_map = {}
        for r_idx in range(1, min(ws.max_row + 1, 30)):
            vals = [str(ws.cell(r_idx, c).value or "").strip() for c in range(1, min(ws.max_column + 1, 20))]
            joined = " ".join(vals)
            if ("名称" in joined or "项目名称" in joined) and any(k in joined for k in ["单位", "工程量", "数量", "单价", "编码"]):
                header_row = r_idx
                for c_idx, v in enumerate(vals, 1):
                    vl = v.replace(" ", "").replace("\n", "")
                    if any(k in vl for k in ["项目编码", "清单编码", "定额编号", "编码", "编号"]) and "code" not in col_map:
                        col_map["code"] = c_idx
                    elif any(k in vl for k in ["项目名称", "名称", "清单名称", "工程名称"]) and "name" not in col_map:
                        col_map["name"] = c_idx
                    elif any(k in vl for k in ["项目特征", "特征描述", "规格", "工作内容"]) and "feature" not in col_map:
                        col_map["feature"] = c_idx
                    elif any(k in vl for k in ["计量单位", "单位"]) and "unit" not in col_map:
                        col_map["unit"] = c_idx
                    elif any(k in vl for k in ["工程量", "工程数量", "数量", "清单量"]) and "qty" not in col_map:
                        col_map["qty"] = c_idx
                    elif any(k in vl for k in ["综合单价", "单价"]) and "price" not in col_map:
                        col_map["price"] = c_idx
                    elif any(k in vl for k in ["合价", "金额", "总价"]) and "total" not in col_map:
                        col_map["total"] = c_idx
                    elif any(k in vl for k in ["定额编号", "套用定额"]) and "quota_code" not in col_map:
                        col_map["quota_code"] = c_idx
                break
        if not header_row or "name" not in col_map:
            continue
        for r_idx in range(header_row + 1, ws.max_row + 1):
            name = str(ws.cell(r_idx, col_map["name"]).value or "").strip()
            if not name or name in ("合计", "小计", "本页小计", "总计", "分部小计"):
                continue
            code = str(ws.cell(r_idx, col_map.get("code", 0)).value or "").strip() if col_map.get("code") else ""
            feat = str(ws.cell(r_idx, col_map.get("feature", 0)).value or "").strip() if col_map.get("feature") else ""
            unit = str(ws.cell(r_idx, col_map.get("unit", 0)).value or "").strip() if col_map.get("unit") else ""
            qty = _to_float(ws.cell(r_idx, col_map.get("qty", 0)).value) if col_map.get("qty") else 0.0
            price = _to_float(ws.cell(r_idx, col_map.get("price", 0)).value) if col_map.get("price") else 0.0
            total = _to_float(ws.cell(r_idx, col_map.get("total", 0)).value) if col_map.get("total") else 0.0
            if total == 0.0 and qty > 0 and price > 0:
                total = round(qty * price, 2)
            # 过滤纯标题行（无单位且无量无价）
            if not unit and qty == 0 and price == 0 and total == 0:
                continue
            items.append({
                "sheet": sname,
                "code": code,
                "name": name,
                "feature": feat,
                "unit": unit or "项",
                "qty": round(qty, 4),
                "price": round(price, 2),
                "total": round(total, 2),
            })
    wb.close()
    return items


def _to_float(v):
    if v is None:
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^\d\.\-]", "", str(v))
    try:
        return float(s) if s else 0.0
    except Exception:
        return 0.0


def import_history_excel_to_kb(filepath: Path, project_name=""):
    """将公司历史审结清单/GCCP导出 Excel 清洗入库到企业造价知识库。"""
    ensure_tables()
    rows = _parse_boq_excel_rows(filepath)
    if not rows:
        return {"status": "error", "message": "未能在 Excel 中识别出有效的工程量清单行，请检查表头是否包含「项目名称」「单位」「单价」等列。"}
    proj = project_name.strip() or filepath.stem
    conn = _get_conn()
    inserted = 0
    try:
        c = conn.cursor()
        for r in rows:
            if not r["name"]:
                continue
            c.execute("""
                INSERT INTO budget_ai_history_kb
                (project_name, specialty, boq_code, boq_name, feature_desc, unit,
                 quota_code, quota_name, conversion_ratio, comprehensive_price, source, audit_note)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                proj,
                _guess_specialty(r["name"] + " " + r["feature"]),
                r["code"],
                r["name"],
                r["feature"][:300],
                r["unit"],
                r["code"],
                r["name"],
                1.0,
                r["price"],
                f"历史导入:{filepath.name}",
                "企业历史已审结清单沉淀"
            ))
            inserted += 1
        conn.commit()
    finally:
        conn.close()
    return {"status": "success", "inserted": inserted, "project_name": proj}


def ai_match_boq_and_quotas(items=None, excel_path=None, raw_lines="", project_name="待组价工程"):
    """
    结合【企业历史造价库】+【四川官方定额库】+【市场询价库】对清单批量智能匹配定额与参考综合单价。
    """
    ensure_tables()
    input_items = list(items or [])

    if excel_path and Path(excel_path).exists():
        input_items.extend(_parse_boq_excel_rows(Path(excel_path)))

    if raw_lines and raw_lines.strip():
        for idx, line in enumerate(raw_lines.strip().splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            parts = re.split(r"[\t,|，]+", line)
            name = parts[0].strip()
            unit = parts[1].strip() if len(parts) > 1 and parts[1].strip() else "㎡"
            qty = _to_float(parts[2]) if len(parts) > 2 else 1.0
            feat = parts[3].strip() if len(parts) > 3 else ""
            input_items.append({
                "code": f"BOQ-{idx:03d}",
                "name": name,
                "feature": feat,
                "unit": unit,
                "qty": qty if qty > 0 else 1.0,
                "price": 0.0
            })

    if not input_items:
        return {"status": "error", "message": "请上传待组价的清单 Excel，或在文本框中输入清单项（每行格式：项目名称, 单位, 工程量, 特征描述）。"}

    conn = _get_conn()
    try:
        kb_rows = [dict(r) for r in conn.execute("SELECT * FROM budget_ai_history_kb").fetchall()]
        quota_rows = [dict(r) for r in conn.execute(
            "SELECT code, name, unit, total_price, labor_price, material_price, machinery_price FROM budget_quota_sichuan_2025"
        ).fetchall()]
        mp_rows = [dict(r) for r in conn.execute("SELECT * FROM budget_market_prices").fetchall()]
    finally:
        conn.close()

    results = []
    total_est_amount = 0.0
    kb_hits = 0
    quota_hits = 0

    for item in input_items[:300]:
        query_text = f"{item.get('name', '')} {item.get('feature', '')}".strip()
        boq_unit = item.get("unit") or "项"
        qty = float(item.get("qty") or 1.0)

        # 1. 匹配企业历史库
        best_kb, best_kb_score = None, 0.0
        for kr in kb_rows:
            sc = _sim_score(query_text, f"{kr.get('boq_name', '')} {kr.get('feature_desc', '')} {kr.get('quota_name', '')}")
            if sc > best_kb_score:
                best_kb_score = sc
                best_kb = kr

        # 2. 匹配四川官方定额库
        best_q, best_q_score = None, 0.0
        for qr in quota_rows:
            sc = _sim_score(query_text, f"{qr.get('code', '')} {qr.get('name', '')}")
            if sc > best_q_score:
                best_q_score = sc
                best_q = qr

        # 3. 匹配市场询价底牌库
        best_mp, best_mp_score = None, 0.0
        for mr in mp_rows:
            sc = _sim_score(query_text, f"{mr.get('category', '')} {mr.get('item_name', '')}")
            if sc > best_mp_score:
                best_mp_score = sc
                best_mp = mr

        # 融合决策
        if best_kb and best_kb_score >= 0.28 and best_kb_score >= best_q_score:
            kb_hits += 1
            ratio = float(best_kb.get("conversion_ratio") or 1.0)
            est_price = float(best_kb.get("comprehensive_price") or 0.0)
            if est_price <= 0:
                est_price = float(best_kb.get("labor_price") or 0) + float(best_kb.get("material_price") or 0) + float(best_kb.get("machinery_price") or 0)
            match_source = f"历史造价库 ({best_kb.get('project_name', '')})"
            quota_code = best_kb.get("quota_code") or ""
            quota_name = best_kb.get("quota_name") or best_kb.get("boq_name") or ""
            quota_unit = best_kb.get("unit") or boq_unit
            labor_p = float(best_kb.get("labor_price") or 0)
            mat_p = float(best_kb.get("material_price") or 0)
            mac_p = float(best_kb.get("machinery_price") or 0)
            confidence = min(98, int(round(best_kb_score * 100 + 25)))
            risk_tip = best_kb.get("audit_note") or "复用历史已审结子目，请核对本期信息价调差"
        elif best_q and best_q_score >= 0.12:
            quota_hits += 1
            ratio = _infer_conversion_ratio(best_q.get("unit"), boq_unit)
            labor_p = round(float(best_q.get("labor_price") or 0) * ratio, 2)
            mat_p = round(float(best_q.get("material_price") or 0) * ratio, 2)
            mac_p = round(float(best_q.get("machinery_price") or 0) * ratio, 2)
            est_price = round(float(best_q.get("total_price") or (labor_p + mat_p + mac_p)) * ratio, 2)
            match_source = "四川2025官方定额库"
            quota_code = best_q.get("code") or ""
            quota_name = best_q.get("name") or ""
            quota_unit = best_q.get("unit") or boq_unit
            confidence = min(92, int(round(best_q_score * 100 + 20)))
            risk_tip = f"已按单位自动推算折算系数 {ratio}，建议复核主材市场价"
        elif best_mp and best_mp_score >= 0.2:
            ratio = 1.0
            labor_p = float(best_mp.get("labor_price") or 0)
            mat_p = float(best_mp.get("material_price") or 0)
            mac_p = 0.0
            est_price = round(labor_p + mat_p, 2)
            match_source = f"市场询价底牌库 ({best_mp.get('source', '')})"
            quota_code = "MARKET-REF"
            quota_name = best_mp.get("item_name") or ""
            quota_unit = best_mp.get("unit") or boq_unit
            confidence = min(85, int(round(best_mp_score * 100 + 20)))
            risk_tip = "按市场实询价参考，请补充定额子目或按独立费计列"
        else:
            ratio = 1.0
            labor_p = mat_p = mac_p = est_price = 0.0
            match_source = "待人工补充定额"
            quota_code = "UNMATCHED"
            quota_name = "未命中高置信度定额，建议人工检索补充"
            quota_unit = boq_unit
            confidence = 20
            risk_tip = "新工艺/非标项，建议询价并录入企业历史库"

        est_total = round(est_price * qty, 2)
        total_est_amount += est_total
        results.append({
            "boq_code": item.get("code") or "",
            "boq_name": item.get("name") or "",
            "feature": item.get("feature") or "",
            "unit": boq_unit,
            "qty": qty,
            "specialty": _guess_specialty(query_text),
            "quota_code": quota_code,
            "quota_name": quota_name,
            "quota_unit": quota_unit,
            "conversion_ratio": ratio,
            "labor_price": labor_p,
            "material_price": mat_p,
            "machinery_price": mac_p,
            "est_unit_price": est_price,
            "est_total": est_total,
            "confidence": confidence,
            "match_source": match_source,
            "risk_tip": risk_tip,
        })

    # 导出组价底稿 Excel
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_proj = re.sub(r"[^\w\u4e00-\u9fff\-]", "_", project_name)[:30]
    out_path = DELIVERY_DIR / f"AI智能组价底稿_{safe_proj}_{ts}.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "AI智能套清单组价底稿"
    ws.append([
        "清单编码", "项目名称", "项目特征", "专业", "单位", "工程量",
        "推荐定额编号", "推荐定额名称", "定额单位", "折算系数",
        "参考综合单价(元)", "测算合价(元)", "置信度(%)", "匹配来源", "造价审核提示"
    ])
    _style_header_row(ws, 1, 15)
    for r in results:
        ws.append([
            r["boq_code"], r["boq_name"], r["feature"], r["specialty"], r["unit"], r["qty"],
            r["quota_code"], r["quota_name"], r["quota_unit"], r["conversion_ratio"],
            r["est_unit_price"], r["est_total"], r["confidence"], r["match_source"], r["risk_tip"]
        ])
    ws.append(["", "合计", "", "", "", "", "", "", "", "", "", round(total_est_amount, 2), "", "", ""])
    _auto_fit_columns(ws)
    wb.save(str(out_path))

    _log_run(
        "P1_AI_QUOTA_MATCH",
        f"AI智能组价：{project_name}",
        f"共匹配 {len(results)} 项清单（历史库命中 {kb_hits} 项，四川定额命中 {quota_hits} 项），测算总价 ¥{total_est_amount:,.2f}",
        output_file=str(out_path)
    )

    return {
        "status": "success",
        "project_name": project_name,
        "total_items": len(results),
        "kb_hits": kb_hits,
        "quota_hits": quota_hits,
        "total_est_amount": round(total_est_amount, 2),
        "results": results,
        "excel_path": str(out_path),
        "excel_name": out_path.name,
    }


def apply_matched_to_project(project_id, matched_items):
    """将 AI 匹配好的清单项与定额子目一键写入当前项目组价台（budget_boq_items + budget_boq_quotas）。"""
    ensure_tables()
    if not matched_items:
        return {"status": "error", "message": "没有可写入的清单项"}
    conn = _get_conn()
    added_boq = 0
    added_quota = 0
    try:
        c = conn.cursor()
        for it in matched_items:
            c.execute("""
                INSERT INTO budget_boq_items
                (project_id, code, name, unit, quantity, target_labor_price, target_material_price, target_machinery_price)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                int(project_id),
                it.get("boq_code", ""),
                it.get("boq_name", "未命名清单"),
                it.get("unit", "项"),
                float(it.get("qty") or 1.0),
                round(float(it.get("labor_price") or 0.0) * 0.9, 2),
                round(float(it.get("material_price") or 0.0) * 0.92, 2),
                round(float(it.get("machinery_price") or 0.0) * 0.95, 2),
            ))
            boq_id = c.lastrowid
            added_boq += 1
            if it.get("quota_code") and it.get("quota_code") != "UNMATCHED":
                ratio = float(it.get("conversion_ratio") or 1.0)
                base_l = float(it.get("labor_price") or 0.0) / ratio if ratio else 0.0
                base_m = float(it.get("material_price") or 0.0) / ratio if ratio else 0.0
                base_mac = float(it.get("machinery_price") or 0.0) / ratio if ratio else 0.0
                c.execute("""
                    INSERT INTO budget_boq_quotas
                    (boq_item_id, quota_code, quota_name, quota_unit, conversion_ratio, labor_price, material_price, machinery_price, is_borrowed)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
                """, (
                    boq_id,
                    it.get("quota_code"),
                    it.get("quota_name", ""),
                    it.get("quota_unit", it.get("unit", "项")),
                    ratio,
                    round(base_l, 2),
                    round(base_m, 2),
                    round(base_mac, 2),
                ))
                added_quota += 1
        conn.commit()
    finally:
        conn.close()
    return {"status": "success", "added_boq": added_boq, "added_quota": added_quota}


# ==============================================================================
# 第一优先级（三）：甲乙双版 AI 自动对量 & 造价指标体检
# ==============================================================================

BENCHMARKS = {
    "精装办公": {"unit_cost_range": (1200, 2800), "desc": "成都甲级/标准精装办公空间"},
    "高层住宅": {"unit_cost_range": (2400, 4200), "desc": "成都常规高层住宅建安工程"},
    "标准厂房": {"unit_cost_range": (1400, 2600), "desc": "钢结构/框架标准工业厂房"},
    "商业公建": {"unit_cost_range": (3200, 6500), "desc": "商业综合体/医院/学校公建"},
}


def compare_boq_and_health_check(file_a_path, file_b_path, label_a="甲方控制价/审定版", label_b="乙方送审/投标版",
                                 building_area=0.0, project_type="精装办公", use_llm=True):
    """
    甲乙双版工程量/计价 Excel 自动对齐核量、标红 Top 争议项、进行单方造价指标体检并生成审核报告初稿。
    """
    ensure_tables()
    rows_a = _parse_boq_excel_rows(Path(file_a_path))
    rows_b = _parse_boq_excel_rows(Path(file_b_path))
    if not rows_a or not rows_b:
        return {"status": "error", "message": f"解析失败：A版有效行 {len(rows_a)} 条，B版有效行 {len(rows_b)} 条。请确认上传的是包含「项目名称」「工程量」「单价/合价」的 Excel。"}

    # 聚合相同名称/编码
    def _aggregate(rows):
        agg = {}
        for r in rows:
            key = _normalize_text(r["name"])
            if not key:
                continue
            if key not in agg:
                agg[key] = dict(r)
            else:
                agg[key]["qty"] = round(agg[key]["qty"] + r["qty"], 4)
                agg[key]["total"] = round(agg[key]["total"] + r["total"], 2)
                if agg[key]["qty"] > 0:
                    agg[key]["price"] = round(agg[key]["total"] / agg[key]["qty"], 2)
        return agg

    map_a = _aggregate(rows_a)
    map_b = _aggregate(rows_b)

    matched_keys_b = set()
    comparisons = []

    for ka, ra in map_a.items():
        rb = map_b.get(ka)
        matched_kb = ka if rb else None
        if not rb:
            # 模糊匹配未命中的 B 项
            best_kb, best_sc = None, 0.0
            for kb, cand in map_b.items():
                if kb in matched_keys_b:
                    continue
                sc = _sim_score(ra["name"], cand["name"])
                if sc > best_sc:
                    best_sc = sc
                    best_kb = kb
            if best_kb and best_sc >= 0.55:
                rb = map_b[best_kb]
                matched_kb = best_kb

        if rb and matched_kb:
            matched_keys_b.add(matched_kb)
            qty_diff = round(rb["qty"] - ra["qty"], 4)
            price_diff = round(rb["price"] - ra["price"], 2)
            amt_diff = round(rb["total"] - ra["total"], 2)
            diff_pct = round((amt_diff / ra["total"] * 100), 2) if ra["total"] else (100.0 if amt_diff else 0.0)
            status = "一致" if abs(amt_diff) < 1 and abs(qty_diff) < 0.01 else ("量价双差" if (abs(qty_diff) >= 0.01 and abs(price_diff) >= 0.5) else ("工程量差异" if abs(qty_diff) >= 0.01 else "单价差异"))
            comparisons.append({
                "name": ra["name"],
                "unit": ra["unit"],
                "specialty": _guess_specialty(ra["name"]),
                "qty_a": ra["qty"], "price_a": ra["price"], "total_a": ra["total"],
                "qty_b": rb["qty"], "price_b": rb["price"], "total_b": rb["total"],
                "qty_diff": qty_diff, "price_diff": price_diff, "amount_diff": amt_diff,
                "diff_pct": diff_pct, "status": status
            })
        else:
            comparisons.append({
                "name": ra["name"],
                "unit": ra["unit"],
                "specialty": _guess_specialty(ra["name"]),
                "qty_a": ra["qty"], "price_a": ra["price"], "total_a": ra["total"],
                "qty_b": 0.0, "price_b": 0.0, "total_b": 0.0,
                "qty_diff": -ra["qty"], "price_diff": -ra["price"], "amount_diff": -ra["total"],
                "diff_pct": -100.0, "status": "乙方漏项"
            })

    for kb, rb in map_b.items():
        if kb not in matched_keys_b:
            comparisons.append({
                "name": rb["name"],
                "unit": rb["unit"],
                "specialty": _guess_specialty(rb["name"]),
                "qty_a": 0.0, "price_a": 0.0, "total_a": 0.0,
                "qty_b": rb["qty"], "price_b": rb["price"], "total_b": rb["total"],
                "qty_diff": rb["qty"], "price_diff": rb["price"], "amount_diff": rb["total"],
                "diff_pct": 100.0, "status": "乙方多报/新增"
            })

    comparisons.sort(key=lambda x: abs(x["amount_diff"]), reverse=True)

    sum_a = round(sum(x["total_a"] for x in comparisons), 2)
    sum_b = round(sum(x["total_b"] for x in comparisons), 2)
    net_diff = round(sum_b - sum_a, 2)
    audit_cut_rate = round((net_diff / sum_b * 100), 2) if sum_b else 0.0

    # 专业分布 & 指标体检
    spec_totals = defaultdict(lambda: {"a": 0.0, "b": 0.0})
    for c in comparisons:
        spec_totals[c["specialty"]]["a"] += c["total_a"]
        spec_totals[c["specialty"]]["b"] += c["total_b"]

    health_checks = []
    bench = BENCHMARKS.get(project_type, BENCHMARKS["精装办公"])
    lo, hi = bench["unit_cost_range"]
    area = float(building_area or 0.0)
    if area > 0:
        unit_a = round(sum_a / area, 2)
        unit_b = round(sum_b / area, 2)
        lvl = "正常" if lo <= unit_b <= hi else ("偏高预警" if unit_b > hi else "偏低预警")
        health_checks.append({
            "metric": f"单方造价 ({project_type})",
            "value_a": f"¥{unit_a:,.2f}/㎡",
            "value_b": f"¥{unit_b:,.2f}/㎡",
            "benchmark": f"¥{lo}~{hi}/㎡ ({bench['desc']})",
            "level": lvl
        })
    else:
        health_checks.append({
            "metric": "单方造价体检",
            "value_a": f"总额 ¥{sum_a:,.2f}",
            "value_b": f"总额 ¥{sum_b:,.2f}",
            "benchmark": "填入建筑面积(㎡)可激活单方造价基准预警",
            "level": "提示"
        })

    if abs(audit_cut_rate) > 10:
        health_checks.append({
            "metric": "整体核减/偏差率",
            "value_a": f"¥{sum_a:,.2f}",
            "value_b": f"偏差 {audit_cut_rate:+.2f}%",
            "benchmark": "常规结算核减率区间 ±5%~10%",
            "level": "高风险预警"
        })
    else:
        health_checks.append({
            "metric": "整体核减/偏差率",
            "value_a": f"¥{sum_a:,.2f}",
            "value_b": f"偏差 {audit_cut_rate:+.2f}%",
            "benchmark": "常规结算核减率区间 ±5%~10%",
            "level": "正常"
        })

    extra_cnt = sum(1 for x in comparisons if x["status"] == "乙方多报/新增")
    miss_cnt = sum(1 for x in comparisons if x["status"] == "乙方漏项")
    health_checks.append({
        "metric": "清单增漏项检查",
        "value_a": f"乙方漏项 {miss_cnt} 条",
        "value_b": f"乙方多报/新增 {extra_cnt} 条",
        "benchmark": "重点核查新增项是否具备有效签证/变更令",
        "level": "偏高预警" if (extra_cnt + miss_cnt) > 5 else "正常"
    })

    # 生成审核报告初稿 Markdown
    top10 = comparisons[:10]
    top_lines = "\n".join(
        f"{i}. **{x['name']}**（{x['status']}）：A版 ¥{x['total_a']:,.2f} vs B版 ¥{x['total_b']:,.2f}，差额 **¥{x['amount_diff']:+,.2f}**（量差 {x['qty_diff']:+.2f}{x['unit']}，价差 ¥{x['price_diff']:+.2f}）"
        for i, x in enumerate(top10, 1)
    )
    report_md = f"""# 工程造价对量审核报告（AI初稿）

- **对比基准**：A版（{label_a}） vs B版（{label_b}）
- **造价总额对比**：A版 ¥{sum_a:,.2f} ｜ B版 ¥{sum_b:,.2f} ｜ 净差额 **¥{net_diff:+,.2f}**（偏差率 {audit_cut_rate:+.2f}%）
- **比对条目**：共对齐 {len(comparisons)} 项（乙方新增/多报 {extra_cnt} 项，乙方漏项 {miss_cnt} 项）

## 一、Top 10 核心争议项（按绝对金额差排序）
{top_lines}

## 二、专业造价分布
""" + "\n".join(
        f"- **{sp}**：A版 ¥{v['a']:,.2f} ｜ B版 ¥{v['b']:,.2f} ｜ 差额 ¥{v['b'] - v['a']:+,.2f}"
        for sp, v in spec_totals.items()
    ) + "\n\n## 三、审计复核建议\n1. 对 Top 10 量价争议项逐项调取广联达底稿计算式及现场签证单复核。\n2. 对乙方新增项核查设计变更指令与认质认价审批链。\n3. 确认主要材料调差期号与合同约定风险幅度（±5%）一致。"

    llm_status = None
    if use_llm and top10:
        llm_meta = _try_call_llm_with_meta(
            f"你是资深造价咨询审核总工。请根据以下对量结果，写一段200字以内的【审核结论与谈判抓手建议】，简明专业：\n总额A={sum_a}, 总额B={sum_b}, 净差={net_diff}({audit_cut_rate}%), Top差异项：\n{top_lines[:1500]}",
            max_tokens=450
        )
        llm_status = {k: v for k, v in llm_meta.items() if k != "text"}
        llm_summary = llm_meta.get("text")
        if llm_summary:
            report_md += f"\n\n## 四、AI 总工谈判抓手建议\n{llm_summary}"

    # 导出对量核对表 Excel（带红黄标色）
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = DELIVERY_DIR / f"AI自动对量与争议核对表_{ts}.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "甲乙双版对量核对表"
    ws.append([
        "项目名称", "专业", "单位",
        f"{label_a}-量", f"{label_a}-单价", f"{label_a}-合价",
        f"{label_b}-量", f"{label_b}-单价", f"{label_b}-合价",
        "工程量差", "单价差", "金额差(B-A)", "偏差率(%)", "差异定性"
    ])
    _style_header_row(ws, 1, 14)
    red_fill = PatternFill("solid", fgColor="FEE2E2")
    yel_fill = PatternFill("solid", fgColor="FEF3C7")
    for idx, x in enumerate(comparisons, 2):
        ws.append([
            x["name"], x["specialty"], x["unit"],
            x["qty_a"], x["price_a"], x["total_a"],
            x["qty_b"], x["price_b"], x["total_b"],
            x["qty_diff"], x["price_diff"], x["amount_diff"], x["diff_pct"], x["status"]
        ])
        if abs(x["amount_diff"]) >= 10000 or x["status"] in ("乙方多报/新增", "乙方漏项"):
            for col in range(1, 15):
                ws.cell(idx, col).fill = red_fill
        elif abs(x["amount_diff"]) >= 1000:
            for col in range(1, 15):
                ws.cell(idx, col).fill = yel_fill
    _auto_fit_columns(ws)

    ws2 = wb.create_sheet("造价指标体检")
    ws2.append(["体检指标", label_a, label_b, "行业基准参考", "预警状态"])
    _style_header_row(ws2, 1, 5, fill_hex="0369A1")
    for h in health_checks:
        ws2.append([h["metric"], h["value_a"], h["value_b"], h["benchmark"], h["level"]])
    _auto_fit_columns(ws2)
    wb.save(str(out_path))

    _log_run(
        "P1_AUTO_COMPARE",
        f"AI自动对量：{label_a} vs {label_b}",
        f"共比对 {len(comparisons)} 项，A版 ¥{sum_a:,.2f}，B版 ¥{sum_b:,.2f}，差额 ¥{net_diff:+,.2f}",
        output_file=str(out_path)
    )

    return {
        "status": "success",
        "label_a": label_a,
        "label_b": label_b,
        "sum_a": sum_a,
        "sum_b": sum_b,
        "net_diff": net_diff,
        "audit_cut_rate": audit_cut_rate,
        "total_compared": len(comparisons),
        "extra_count": extra_cnt,
        "miss_count": miss_cnt,
        "top_disputes": comparisons[:50],
        "health_checks": health_checks,
        "specialty_breakdown": [
            {"specialty": sp, "total_a": round(v["a"], 2), "total_b": round(v["b"], 2), "diff": round(v["b"] - v["a"], 2)}
            for sp, v in spec_totals.items()
        ],
        "report_md": report_md,
        "llm_status": llm_status,
        "excel_path": str(out_path),
        "excel_name": out_path.name
    }


# ==============================================================================
# 第二优先级（一）：CAD 自动拆图洗图 & 广联达导图预处理
# ==============================================================================

GLODON_LAYER_MAP = [
    (["axis", "dote", "轴网", "轴线"], "GLD_AXIS_轴网"),
    (["col", "zhu", "柱"], "GLD_COL_柱"),
    (["wall", "qiang", "墙"], "GLD_WALL_墙"),
    (["beam", "liang", "梁"], "GLD_BEAM_梁"),
    (["slab", "ban", "板"], "GLD_SLAB_板"),
    (["win", "door", "窗", "门"], "GLD_DOOR_WIN_门窗"),
    (["dim", "标注", "size"], "GLD_DIM_尺寸标注"),
    (["text", "pub_text", "文字", "说明"], "GLD_TEXT_文字标注"),
    (["mep", "elec", "light", "照明", "插座", "强电", "弱电", "配电"], "GLD_ELEC_电气"),
    (["pipe", "water", "给水", "排水", "消防", "喷淋"], "GLD_PLUMB_给排水"),
    (["hvac", "duct", "风管", "空调", "暖通"], "GLD_HVAC_暖通"),
]

JUNK_LAYER_KWS = ["hatch", "填充", "furniture", "家具", "tree", "绿化", "defpoints", "viewport", "视口", "图框", "title", "stamp", "签章", "cloud", "云线"]


def _wash_dxf_file(src_dxf: Path, dst_dxf: Path, remove_junk=True, rename_layers=True):
    """
    零依赖纯 Python DXF 图层统计与实体清洗引擎：
    扫描 ENTITIES 段，按图层过滤杂线/填充/家具/图框，并将核心构件图层映射为广联达标准前缀。
    """
    lines = src_dxf.read_text(encoding="utf-8", errors="ignore").splitlines()
    if len(lines) < 4:
        shutil.copy2(src_dxf, dst_dxf)
        return {"layers_before": 0, "entities_before": 0, "entities_after": 0, "removed": 0, "mapped_layers": {}}

    # 简化状态机解析 DXF 组码对 (code, value)
    pairs = []
    i = 0
    while i + 1 < len(lines):
        pairs.append((lines[i].strip(), lines[i + 1].strip()))
        i += 2

    out_pairs = []
    in_entities = False
    cur_entity = []
    entities_before = 0
    entities_after = 0
    removed = 0
    layers_seen = Counter()
    mapped_layers = {}

    def _map_layer(layer_name):
        ll = layer_name.lower()
        for kws, std_name in GLODON_LAYER_MAP:
            if any(k in ll for k in kws):
                return std_name
        return layer_name

    def _is_junk(layer_name):
        ll = layer_name.lower()
        return any(k in ll for k in JUNK_LAYER_KWS)

    def _flush_entity(ent):
        nonlocal entities_before, entities_after, removed
        if not ent:
            return
        entities_before += 1
        layer = "0"
        for c, v in ent:
            if c == "8":
                layer = v
                break
        layers_seen[layer] += 1
        if remove_junk and _is_junk(layer):
            removed += 1
            return
        new_layer = _map_layer(layer) if rename_layers else layer
        if new_layer != layer:
            mapped_layers[layer] = new_layer
        for c, v in ent:
            if c == "8" and rename_layers:
                out_pairs.append((c, new_layer))
            else:
                out_pairs.append((c, v))
        entities_after += 1

    idx = 0
    while idx < len(pairs):
        code, val = pairs[idx]
        if code == "0" and val == "SECTION" and idx + 1 < len(pairs) and pairs[idx + 1] == ("2", "ENTITIES"):
            in_entities = True
            out_pairs.append((code, val))
            out_pairs.append(pairs[idx + 1])
            idx += 2
            continue
        if in_entities:
            if code == "0" and val == "ENDSEC":
                _flush_entity(cur_entity)
                cur_entity = []
                in_entities = False
                out_pairs.append((code, val))
                idx += 1
                continue
            if code == "0":
                _flush_entity(cur_entity)
                cur_entity = [(code, val)]
            else:
                cur_entity.append((code, val))
            idx += 1
            continue
        out_pairs.append((code, val))
        idx += 1

    dst_dxf.parent.mkdir(parents=True, exist_ok=True)
    with dst_dxf.open("w", encoding="utf-8") as f:
        for c, v in out_pairs:
            f.write(f"{c}\n{v}\n")

    return {
        "layers_before": len(layers_seen),
        "entities_before": entities_before,
        "entities_after": entities_after,
        "removed": removed,
        "mapped_layers": mapped_layers,
        "top_layers": layers_seen.most_common(10)
    }


def cad_wash_and_split(folder_path="", uploaded_files=None, remove_junk=True, rename_layers=True, copy_to_pack=True):
    """
    CAD 自动拆图洗图 & 广联达 GTJ/GQI 导图准备包生成：
    1. 扫描文件夹/上传文件内的 DWG / DXF / PDF；
    2. 自动隔离外部参照(XREF)/图例/图框/重复旧版；
    3. 按专业（建筑结构/室内精装/电气/给排水/暖通）分目录规范化拆图归档；
    4. 对 DXF 执行真实矢量图层清洗与广联达标准图层重命名；
    5. 生成《广联达导图清洗清单.xlsx》与 Windows ODA 批转 DWG→DXF 脚本。
    """
    ensure_tables()
    files = []
    base_name = "图纸洗图包"

    if folder_path and Path(folder_path).exists():
        fdir = Path(folder_path)
        base_name = fdir.name
        files.extend([
            f for f in fdir.rglob("*")
            if f.is_file() and f.suffix.lower() in (".dwg", ".dxf", ".pdf") and not f.name.startswith(".")
        ])
    for uf in (uploaded_files or []):
        p = Path(uf)
        if p.exists() and p.is_file():
            files.append(p)

    if not files:
        return {"status": "error", "message": "未找到可处理的 DWG / DXF / PDF 图纸文件，请确认文件夹路径或上传图纸。"}

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_base = re.sub(r"[^\w\u4e00-\u9fff\-]", "_", base_name)[:24]
    pack_dir = DELIVERY_DIR / f"广联达导图洗净包_{safe_base}_{ts}"
    pack_dir.mkdir(parents=True, exist_ok=True)

    buckets = {
        "01_建筑结构平面": [],
        "02_室内精装施工图": [],
        "03_建筑电气安装": [],
        "04_给排水及消防": [],
        "05_暖通空调防排烟": [],
        "99_隔离杂图与外部参照": [],
    }
    dxf_wash_reports = []
    detail_rows = []

    for f in files:
        ext = f.suffix.lower()
        name_l = f.name.lower()
        path_l = str(f).lower()

        is_junk = any(k in name_l or k in path_l for k in ["xref", "legend", "title block", "图例", "图框", "旧版", "作废", "bak"])
        if is_junk:
            bucket = "99_隔离杂图与外部参照"
            action = "已隔离（不导入广联达）"
        elif any(k in path_l for k in ["电饰施", "电气", "照明", "配电", "插座", "强电", "弱电"]):
            bucket = "03_建筑电气安装"
            action = "归类至 GQI 电气导图包"
        elif any(k in path_l for k in ["水施", "给排水", "喷淋", "消防"]):
            bucket = "04_给排水及消防"
            action = "归类至 GQI 给排水导图包"
        elif any(k in path_l for k in ["暖通", "空调", "排烟"]) or re.match(r"^[kK]\d", f.stem):
            bucket = "05_暖通空调防排烟"
            action = "归类至 GQI 暖通导图包"
        elif any(k in path_l for k in ["结施", "结构", "建施", "梁", "柱", "板", "基础"]):
            bucket = "01_建筑结构平面"
            action = "归类至 GTJ 土建导图包"
        else:
            bucket = "02_室内精装施工图"
            action = "归类至 GTJ 装饰导图包"

        target_file = pack_dir / bucket / f.name
        wash_note = ""

        if ext == ".dxf" and not is_junk:
            rep = _wash_dxf_file(f, target_file, remove_junk=remove_junk, rename_layers=rename_layers)
            dxf_wash_reports.append({"file": f.name, **rep})
            action = f"DXF矢量洗净（过滤杂项 {rep['removed']} 个，规范图层 {len(rep['mapped_layers'])} 个）"
            wash_note = f"实体 {rep['entities_before']}→{rep['entities_after']}"
        elif copy_to_pack:
            target_file.parent.mkdir(parents=True, exist_ok=True)
            if not target_file.exists():
                try:
                    # 大文件用软链节省磁盘空间，小文件直接复制
                    if f.stat().st_size > 20 * 1024 * 1024:
                        os.symlink(str(f), str(target_file))
                        wash_note = "大文件软链归档"
                    else:
                        shutil.copy2(str(f), str(target_file))
                        wash_note = "已归档到规范目录"
                except Exception:
                    wash_note = "仅登记路径"

        buckets[bucket].append(f.name)
        detail_rows.append({
            "file_name": f.name,
            "ext": ext.upper().lstrip("."),
            "bucket": bucket,
            "action": action,
            "wash_note": wash_note,
            "size_kb": round(f.stat().st_size / 1024, 1),
            "src_path": str(f)
        })

    # 生成 ODA DWG→DXF 批转脚本（供 Windows 广联达主机一键把 DWG 批量转 DXF 再洗图）
    oda_bat = pack_dir / "00_Windows一键DWG转DXF洗图脚本.bat"
    oda_bat.write_text(
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        "echo === 老程造价 · ODA 批量 DWG 转 DXF 预处理脚本 ===\r\n"
        "set ODA_EXE=\"C:\\Program Files\\ODA\\ODAFileConverter\\ODAFileConverter.exe\"\r\n"
        "if not exist %ODA_EXE% (\r\n"
        "  echo 请先安装免费 ODA File Converter 并核对安装路径！\r\n"
        "  pause & exit /b 1\r\n"
        ")\r\n"
        "mkdir \"%~dp0\\DXF_Converted\" 2>nul\r\n"
        "%ODA_EXE% \"%~dp0\" \"%~dp0\\DXF_Converted\" ACAD2018 DXF 1 1 *.dwg\r\n"
        "echo 转换完成！可将 DXF_Converted 目录拖回本系统执行图层矢量洗图。\r\n"
        "pause\r\n",
        encoding="utf-8"
    )

    # 导出洗图清单 Excel
    excel_path = pack_dir / "00_广联达导图清洗清单.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "广联达导图清洗清单"
    ws.append(["图纸文件名", "格式", "归类目录", "处理动作", "洗图备注", "大小(KB)", "原路径"])
    _style_header_row(ws, 1, 7)
    for r in detail_rows:
        ws.append([r["file_name"], r["ext"], r["bucket"], r["action"], r["wash_note"], r["size_kb"], r["src_path"]])
    _auto_fit_columns(ws)
    wb.save(str(excel_path))

    _log_run(
        "P2_CAD_WASH",
        f"CAD洗图拆图：{base_name}",
        f"共处理 {len(detail_rows)} 份图纸（隔离杂图 {len(buckets['99_隔离杂图与外部参照'])} 份，DXF矢量清洗 {len(dxf_wash_reports)} 份）",
        output_file=str(excel_path)
    )

    return {
        "status": "success",
        "pack_dir": str(pack_dir),
        "excel_path": str(excel_path),
        "excel_name": excel_path.name,
        "oda_script_path": str(oda_bat),
        "total_files": len(detail_rows),
        "isolated_junk_count": len(buckets["99_隔离杂图与外部参照"]),
        "dxf_washed_count": len(dxf_wash_reports),
        "bucket_summary": {k: len(v) for k, v in buckets.items()},
        "dxf_wash_reports": dxf_wash_reports,
        "details": detail_rows[:200],
    }


# ==============================================================================
# 第二优先级（二）：广联达分专业 SOP 闯关状态机 & 每步硬门禁质检中心
# ==============================================================================

import sys as _sys
_COST_STUDIO_DIR = STUDIO_DIR.parent / "cost_studio"
if str(_COST_STUDIO_DIR) not in _sys.path:
    _sys.path.insert(0, str(_COST_STUDIO_DIR))

import glodon_sop_engine as sop_engine
import glodon_manuals_kb as manuals_kb

def attach_manual_prescriptions(software: str, step_id: str, fail_summary: str, failed_checks: list) -> list:
    """门禁未过（blocked）时，自动提取关键词并从官方手册知识库拉取 Top 3 排错处方指引。"""
    try:
        parent_step = str(step_id or "").split(".")[0]
        check_texts = []
        for c in (failed_checks or []):
            if isinstance(c, dict):
                check_texts.append(str(c.get("name") or "") + " " + str(c.get("detail") or ""))
        text_corpus = str(fail_summary or "") + " " + " ".join(check_texts)
        vocab = [
            "标高", "层高", "轴网", "偏心", "坐标", "桩号", "图纸", "分割", "比例",
            "加密锁", "授权", "独基", "承台", "筏板", "基础梁", "垫层", "土方", "开挖", "回填",
            "放坡", "工作面", "方格网", "三角网", "路基", "路面", "中心线", "横断面", "纵断面",
            "管道", "检查井", "雨水", "污水", "同槽", "倒坡", "连通", "扣减", "平衡",
            "柱", "暗柱", "墙", "剪力墙", "梁", "原位标注", "板", "受力筋", "负筋",
            "构造柱", "过梁", "圈梁", "砌体", "拉结筋", "房间", "封闭", "天棚", "地面", "踢脚",
            "侧壁", "门窗", "屋面", "保温", "合法性", "云检查", "回路", "配电箱", "线管", "桥架",
            "定额", "清单", "换算", "调差", "信息价", "暂估价", "取费", "税金", "清标", "报表", "汇总"
        ]
        matched_kws = [w for w in vocab if w in text_corpus]
        # 扩充 S1 审图与导图高频词：若 text_corpus 含 PDF / 缺图 / 目录 / 导图 / 损坏 / 审图，自动加入检索词 图纸、分割、定位
        if any(w in text_corpus for w in ("PDF", "pdf", "缺图", "目录", "导图", "损坏", "审图")):
            for extra_kw in ("图纸", "分割", "定位"):
                if extra_kw not in matched_kws:
                    matched_kws.append(extra_kw)

        chunks = []
        for kw in matched_kws:
            res = manuals_kb.query_kb(software=software, step=parent_step, query=kw, limit=3)
            for ck in (res.get("chunks") or []):
                if ck["chapter_path"] not in [x["chapter_path"] for x in chunks]:
                    chunks.append(ck)
                if len(chunks) >= 3:
                    break
            if len(chunks) >= 3:
                break

        if len(chunks) < 3 and matched_kws:
            for kw in matched_kws:
                res = manuals_kb.query_kb(software=software, step="", query=kw, limit=3)
                for ck in (res.get("chunks") or []):
                    if ck["chapter_path"] not in [x["chapter_path"] for x in chunks]:
                        chunks.append(ck)
                    if len(chunks) >= 3:
                        break
                if len(chunks) >= 3:
                    break

        if len(chunks) < 3:
            res = manuals_kb.query_kb(software=software, step=parent_step, query="", limit=3)
            for ck in (res.get("chunks") or []):
                if ck["chapter_path"] not in [x["chapter_path"] for x in chunks]:
                    chunks.append(ck)
                if len(chunks) >= 3:
                    break

        prescriptions = []
        for c in chunks[:3]:
            prescriptions.append({
                "chapter": c.get("chapter_path", ""),
                "module_cat": c.get("module_cat", ""),
                "sop_step": c.get("sop_step", ""),
                "snippet": (c.get("content") or "")[:400],
                "char_len": c.get("char_len", 0),
            })
        return prescriptions
    except Exception as _e:
        print(f"⚠️ 手册排错处方拉取异常: {_e}", flush=True)
        return []


_S1_EXECUTOR = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix="s1_bg")
_S1_RUNNING_JOBS = set()
_S1_LOCK = threading.Lock()

RPA_TEMPLATES = {
    k: {
        "name": v["name"],
        "software": v["software"],
        "specialty": v["specialty"],
        "skill_name": v["skill_name"],
        "summary": v["summary"],
        "steps": [f"{s['title']} ➔ 【{s['gate_name']}】" for s in v["steps"]],
        "step_defs": v["steps"],
    }
    for k, v in sop_engine.SOP_WORKFLOWS.items()
}


def _reconcile_live_hd_pdfs(
    s1_1_dir: str,
    cached_pdfs: list,
    inv_data: dict | None = None,
) -> list:
    """确保返回给前端的 hd_pdfs 列表与磁盘实际 PDF 100% 一致，杜绝改名/重切后的 404 死链。"""
    if not s1_1_dir:
        return cached_pdfs or []
    s1_1_p = Path(s1_1_dir)
    if not s1_1_p.is_dir():
        return cached_pdfs or []

    sheets_dir = s1_1_p / "hd_pdfs_sheets"
    disk_sheet_pdfs = list(sheets_dir.rglob("*.pdf")) if sheets_dir.is_dir() else []

    # 快速通道：缓存非空、全部路径存在，且若存在单图目录则数量一致
    if cached_pdfs:
        all_exist = all(
            isinstance(x, dict) and x.get("pdf_path") and Path(x["pdf_path"]).is_file()
            for x in cached_pdfs
        )
        if all_exist and (not disk_sheet_pdfs or len(disk_sheet_pdfs) == len(cached_pdfs)):
            return cached_pdfs

    # 自愈通道 1：优先用 s1_1_inventory.json + materialize_sheet_pdfs 幂等重建（不重转 PDF）
    try:
        inv = inv_data
        if not inv:
            inv_p = s1_1_p / "s1_1_inventory.json"
            if inv_p.is_file():
                inv = json.loads(inv_p.read_text(encoding="utf-8"))
        sheets = (inv or {}).get("sheets") or []
        if sheets:
            from s1_sheet_splitter import materialize_sheet_pdfs  # type: ignore
            mat = materialize_sheet_pdfs(s1_1_dir=s1_1_p, sheets=sheets)
            live = mat.get("pdfs") or []
            if live:
                return live
    except Exception:
        pass

    # 自愈通道 2：直接扫描磁盘 hd_pdfs_sheets/（兜底）
    if disk_sheet_pdfs:
        rebuilt = []
        for p in sorted(disk_sheet_pdfs):
            rel_s = str(p.relative_to(sheets_dir))
            disc = p.parent.name if p.parent != sheets_dir else "其他"
            rebuilt.append({
                "source": p.name,
                "label": p.stem,
                "rel_source": rel_s,
                "discipline": disc,
                "pdf_path": str(p),
                "pdf_rel": str(p.relative_to(s1_1_p)),
                "size_kb": round(p.stat().st_size / 1024.0, 1),
                "ok": True,
            })
        return rebuilt

    return [x for x in (cached_pdfs or []) if isinstance(x, dict) and x.get("pdf_path") and Path(x["pdf_path"]).is_file()]


def _enrich_job_row(row_dict):
    wf_key = row_dict.get("workflow_key") or row_dict.get("template_key") or "GDQ_SOP_V1"
    spec = sop_engine.get_workflow_spec(wf_key)
    wf_key = spec["workflow_key"]
    row_dict["workflow_key"] = wf_key
    row_dict["workflow_name"] = spec["name"]
    row_dict["specialty"] = spec["specialty"]
    row_dict["skill_name"] = spec["skill_name"]

    steps_state = []
    try:
        steps_state = json.loads(row_dict.get("steps_state_json") or "[]")
    except Exception:
        steps_state = []
    if not steps_state:
        steps_state = sop_engine.build_initial_steps_state(wf_key)
        # ROADMAP_8900 P0-2：旧历史记录只标"未经门禁复核"，绝不再按文字推断成 pass
        if "已完成" in (row_dict.get("last_result") or "") and "导入" in (row_dict.get("last_result") or ""):
            for st in steps_state:
                if st["step_id"] in ("S0", "S1", "S2"):
                    st["status"] = "unverified"
                    st["gate_passed"] = False
                    st["synthesized"] = True
                    st["gate_summary"] = "历史记录，未经门禁复核"

    row_dict["steps_state"] = steps_state
    # 动态补齐存量任务与子步未挂载的排错处方
    row_software = row_dict.get("software") or spec.get("software") or "GTJ2026"
    for s in steps_state:
        if s.get("status") in ("blocked", "error", "fail") and not s.get("manual_prescriptions"):
            s["manual_prescriptions"] = attach_manual_prescriptions(
                row_software,
                s.get("step_id", ""),
                s.get("gate_summary", ""),
                s.get("checks", []),
            )
        for ss in (s.get("sub_steps") or []):
            if ss.get("status") == "pending":
                ss.pop("manual_prescriptions", None)
            elif ss.get("status") in ("blocked", "error", "fail") and not ss.get("manual_prescriptions"):
                ss["manual_prescriptions"] = attach_manual_prescriptions(
                    row_software,
                    ss.get("sub_id") or s.get("step_id", ""),
                    ss.get("gate_summary") or ss.get("operation") or "",
                    ss.get("checks", []),
                )

    row_dict["passed_steps"] = sum(1 for s in steps_state if s.get("status") == "pass")
    row_dict["blocked_steps"] = sum(1 for s in steps_state if s.get("status") in ("blocked", "error"))
    row_dict["total_steps"] = len(steps_state)
    # ROADMAP_8900 P0-2：三段可信度（脚本跑过 / 门禁通过 / 人工确认），仅展示层推导
    try:
        if str(_COST_STUDIO_DIR) not in _sys.path:
            _sys.path.insert(0, str(_COST_STUDIO_DIR))
        import job_trust_state as _jts
        _cfg_t = json.loads(row_dict.get("config_json") or "{}")
        row_dict.update(_jts.derive_trust_state(row_dict, steps_state, _cfg_t))
    except Exception as _jts_err:
        row_dict["trust_label"] = f"⚠️ 可信度推导失败：{_jts_err}"
    try:
        cfg_obj = json.loads(row_dict.get("config_json") or "{}")
        if isinstance(cfg_obj, dict) and cfg_obj.get("project_spec"):
            row_dict["project_spec"] = cfg_obj["project_spec"]
            _out_r = row_dict.get("output_folder") or cfg_obj.get("project_output_root") or ""
            _deliv_r = cfg_obj.get("s1_deliverables") or {}
            _s1_1_r = _deliv_r.get("s1_1_dir") or (str(Path(_out_r) / "S1_整理图纸与看图审图" / "S1.1_清标与造价数据提取") if _out_r else "")
            row_dict["hd_pdfs"] = _reconcile_live_hd_pdfs(_s1_1_r, cfg_obj["project_spec"].get("hd_pdfs") or [])
            if cfg_obj["project_spec"].get("hd_pdfs_raw"):
                row_dict["hd_pdfs_raw"] = cfg_obj["project_spec"]["hd_pdfs_raw"]
            if cfg_obj["project_spec"].get("hd_pdfs_split_summary"):
                row_dict["hd_pdfs_split_summary"] = cfg_obj["project_spec"]["hd_pdfs_split_summary"]
    except Exception:
        pass
    return row_dict


def list_rpa_jobs():
    ensure_tables()
    conn = _get_conn()
    try:
        raw_rows = [dict(r) for r in conn.execute("SELECT * FROM budget_ai_rpa_jobs ORDER BY id DESC LIMIT 50").fetchall()]
        jobs = [_enrich_job_row(r) for r in raw_rows]
        runs = [dict(r) for r in conn.execute("SELECT * FROM budget_ai_eff_runs ORDER BY id DESC LIMIT 20").fetchall()]
        step_logs = [dict(r) for r in conn.execute("SELECT * FROM budget_ai_rpa_step_runs ORDER BY id DESC LIMIT 40").fetchall()]
        # 手册驱动详细子步骤只在 API 展示层注入，不写进 build_initial_steps_state：
        # 各大软件步骤均统一挂载官方手册 Playbook 蓝图与实时知识库章节
        workflows_for_ui = copy.deepcopy(sop_engine.SOP_WORKFLOWS)
        try:
            _sys.path.insert(0, str(_COST_STUDIO_DIR))
            import glodon_suite_playbooks as suite_pb
            for _wf_key, _wf in workflows_for_ui.items():
                _sw = _wf.get("software") or ""
                for _s in _wf.get("steps", []):
                    _sid = _s.get("step_id", "")
                    _bp = suite_pb.get_suite_step_blueprint(_sw, _wf_key, _sid)
                    _s["manual_blueprint"] = _bp
                    if not _s.get("sub_steps") and _bp.get("sub_steps"):
                        _s["sub_steps"] = _bp["sub_steps"]
        except Exception as _pb_err:
            print(f"⚠️ 统一手册 Playbook UI 注入失败: {_pb_err}", flush=True)
        return {
            "status": "success",
            "software_catalog": sop_engine.SOFTWARE_CATALOG,
            "workflows": workflows_for_ui,
            "templates": RPA_TEMPLATES,
            "jobs": jobs,
            "step_logs": step_logs,
            "recent_runs": runs,
        }
    finally:
        conn.close()


def _run_s1_background(jid: int, source_folder: str, output_folder: str, building_area: float, extra_config: dict, job_name: str, wf_key: str, first_sid: str):
    """受控后台线程执行 S1 AI 审图与门禁核验，避免阻塞 HTTP 请求线程。"""
    with _S1_LOCK:
        if jid in _S1_RUNNING_JOBS:
            return
        _S1_RUNNING_JOBS.add(jid)

    try:
        conn = _get_conn()
        try:
            row = conn.execute("SELECT * FROM budget_ai_rpa_jobs WHERE id = ?", (int(jid),)).fetchone()
            if not row:
                return
            job = dict(row)
        finally:
            conn.close()

        steps_state = []
        try:
            steps_state = json.loads(job.get("steps_state_json") or "[]")
        except Exception:
            steps_state = sop_engine.build_initial_steps_state(wf_key)
        cfg = {}
        try:
            cfg = json.loads(job.get("config_json") or "{}")
        except Exception:
            cfg = {}

        # 保持 Mac 本机运行标记
        cfg["running_on"] = "mac_s1"
        pricing_profile = (extra_config or {}).get("pricing_profile") if isinstance(extra_config, dict) else cfg.get("pricing_profile")
        out_dir = output_folder.strip() if output_folder else (job.get("output_folder") or str(DELIVERY_DIR / "RPA输出"))
        _s1_frontier = "S1.2"
        try:
            _sys.path.insert(0, str(_COST_STUDIO_DIR))
            import s1_substep_engine
            _s1_frontier = s1_substep_engine.ACTIVE_FRONTIER
            s1_pre = s1_substep_engine.run_s1_substeps(
                source_folder, force=False, job_id=int(jid), out_dir=out_dir,
                pricing_profile=pricing_profile, job_name=job_name,
            )
            pre_tel = dict(s1_pre.get("telemetry") or {})
            frontier = str(pre_tel.get("sub_step_frontier") or "S1.1")
            pre_detail = ((s1_pre.get("sub_steps") or {}).get(frontier) or {}).get("detail") or "S1 已执行"
            evidence = [p for p in (
                s1_pre.get("deliverables", {}).get("excel_path"),
                s1_pre.get("deliverables", {}).get("word_path"),
                s1_pre.get("deliverables", {}).get("s1_2_excel_path"),
                s1_pre.get("deliverables", {}).get("s1_2_word_path"),
                s1_pre.get("s1_1_inventory_path"),
            ) if p]
            g0 = sop_engine.verify_step_gate(
                wf_key, first_sid, "done", pre_detail,
                evidence, telemetry=pre_tel, source_folder=source_folder,
                building_area=float(building_area or 0),
            )
            if s1_pre.get("project_output_root"):
                out_dir = s1_pre["project_output_root"]
                cfg["project_output_root"] = out_dir
            if s1_pre.get("deliverables"):
                cfg["s1_deliverables"] = s1_pre["deliverables"]
            if s1_pre.get("project_spec"):
                cfg["project_spec"] = s1_pre["project_spec"]
        except Exception as _e:
            g0 = sop_engine.verify_step_gate(
                wf_key, first_sid, "blocked", f"S1 引擎异常：{_e}", [],
                telemetry={"sub_step_frontier": _s1_frontier},
                source_folder=source_folder, building_area=float(building_area or 0),
            )
            pre_tel = {"sub_step_frontier": _s1_frontier}
            s1_pre = {}

        if steps_state:
            steps_state[0]["status"] = g0["status"]
            steps_state[0]["gate_passed"] = g0["gate_passed"]
            steps_state[0]["gate_summary"] = g0["gate_summary"]
            steps_state[0]["checks"] = g0["checks"]
            steps_state[0]["evidence_files"] = g0.get("evidence_files") or []
            steps_state[0]["updated_at"] = g0["audited_at"]
            if g0.get("sub_steps") and steps_state[0].get("sub_steps"):
                gmap = {gs["sub_id"]: gs for gs in g0["sub_steps"]}
                for ss in steps_state[0]["sub_steps"]:
                    gs = gmap.get(ss["sub_id"])
                    if gs:
                        ss.update({k: gs[k] for k in ("status", "gate_passed", "gate_summary", "checks", "evidence_files", "updated_at")})

        next_step = first_sid
        if g0.get("status") == "partial":
            init_status = "ready"
            cfg["auto_mode"] = False
            cfg["s1_parked_after"] = (pre_tel or {}).get("sub_step_frontier") or "S1.1"
            last_result = g0["gate_summary"]
        elif g0["gate_passed"] and len(steps_state) > 1:
            next_step = steps_state[1]["step_id"]
            init_status = "ready"
            last_result = f"{g0['gate_summary']} ➔ 下一步待执行 {next_step}"
        else:
            init_status = "blocked"
            cfg["auto_mode"] = False
            last_result = g0["gate_summary"]

        cfg["s1_job_dir"] = (pre_tel or {}).get("s1_job_dir") or str(_COST_STUDIO_DIR / "data" / "s1_jobs" / f"job_{jid}")
        cfg["s1_1_inventory_path"] = (pre_tel or {}).get("s1_1_inventory_path") or ""

        # 清除 running_on 标记，更新完成状态与最新时间戳
        cfg.pop("running_on", None)
        finish_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        conn = _get_conn()
        try:
            conn.execute(
                "UPDATE budget_ai_rpa_jobs SET current_step=?, steps_state_json=?, config_json=?, output_folder=?, status=?, last_result=?, last_run_at=? WHERE id=?",
                (next_step, json.dumps(steps_state, ensure_ascii=False),
                 json.dumps(cfg, ensure_ascii=False), out_dir, init_status, last_result, finish_time, int(jid)),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception as exc:
        err_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        err_msg = f"S1 后台执行崩溃: {exc}"
        try:
            conn = _get_conn()
            try:
                row = conn.execute("SELECT config_json FROM budget_ai_rpa_jobs WHERE id=?", (int(jid),)).fetchone()
                _c = {}
                if row:
                    try:
                        _c = json.loads(row["config_json"] or "{}")
                    except Exception:
                        pass
                _c.pop("running_on", None)
                conn.execute(
                    "UPDATE budget_ai_rpa_jobs SET status='blocked', last_result=?, last_run_at=?, config_json=? WHERE id=?",
                    (err_msg, err_time, json.dumps(_c, ensure_ascii=False), int(jid))
                )
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass
    finally:
        with _S1_LOCK:
            _S1_RUNNING_JOBS.discard(jid)


def _is_recent_within_seconds(created_at_val, max_seconds=60):
    """判定数据库记录的时间戳是否在最近指定秒数以内，严格兼顾 SQLite UTC 与本地时区。"""
    if not created_at_val:
        return False
    try:
        s = str(created_at_val).strip().replace("T", " ")
        if "." in s:
            s = s.split(".")[0]
        dt = datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
        now_loc = datetime.now()
        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        diff1 = (now_utc - dt).total_seconds()
        diff2 = (now_loc - dt).total_seconds()
        if (-5 <= diff1 <= max_seconds) or (-5 <= diff2 <= max_seconds):
            return True
    except Exception:
        pass
    return False


def create_rpa_job(job_name, software="GDQ2026", template_key="GDQ_SOP_V1", source_folder="", output_folder="", building_area=0.0, extra_config=None):
    ensure_tables()
    sw_meta = next((s for s in sop_engine.SOFTWARE_CATALOG if s["code"] == software), None)
    if sw_meta and not sw_meta.get("installed", True):
        return {
            "status": "error",
            "message": f"软件 {software} 尚未在 Windows 工作站安装开通，请选择已实装软件（GDQ2026 / GTJ2026 / GQI2026 / 四川GCCP6.0）。",
        }

    if not template_key or template_key not in sop_engine.SOP_WORKFLOWS:
        template_key = (sw_meta or {}).get("default_workflow") or sop_engine.get_workflow_spec(template_key)["workflow_key"]

    spec = sop_engine.get_workflow_spec(template_key)
    wf_key = spec["workflow_key"]
    software = software or spec["software"]
    steps_state = sop_engine.build_initial_steps_state(wf_key)
    first_step = steps_state[0]["step_id"]

    target_job_name = (job_name or "").strip() or spec["name"]
    clean_src = (source_folder or "").strip()

    # 60 秒内防重复创建保护：命中已有同工程同目录同软件的活跃任务时直接复用，杜绝重复创建和重复起线程
    conn = _get_conn()
    try:
        cand_rows = [
            dict(r) for r in conn.execute(
                """
                SELECT id, workflow_key, current_step, status, last_result, script_path, created_at,
                       (strftime('%s', 'now') - strftime('%s', created_at)) AS diff_sec_utc,
                       (strftime('%s', 'now', 'localtime') - strftime('%s', created_at)) AS diff_sec_loc
                FROM budget_ai_rpa_jobs
                WHERE TRIM(job_name) = TRIM(?) AND TRIM(source_folder) = TRIM(?) AND software = ?
                  AND status IN ('running', 'ready', 'queued')
                ORDER BY id DESC LIMIT 5
                """,
                (target_job_name, clean_src, software),
            ).fetchall()
        ]
        for cand in cand_rows:
            diff_u = cand.get("diff_sec_utc")
            diff_l = cand.get("diff_sec_loc")
            is_recent = False
            if diff_u is not None and -5 <= diff_u <= 60:
                is_recent = True
            elif diff_l is not None and -5 <= diff_l <= 60:
                is_recent = True
            elif _is_recent_within_seconds(cand.get("created_at"), 60):
                is_recent = True

            if is_recent:
                existing_id = cand["id"]
                sp = cand.get("script_path") or ""
                return {
                    "status": "success",
                    "id": existing_id,
                    "job_name": target_job_name,
                    "deduplicated": True,
                    "workflow_key": cand.get("workflow_key") or wf_key,
                    "current_step": cand.get("current_step") or first_step,
                    "script_path": sp,
                    "script_name": Path(sp).name if sp else "",
                    "last_result": "60秒内已存在相同工程任务，已自动为您切换到该任务",
                    "background_running": (cand.get("status") == "running"),
                }
    finally:
        conn.close()

    run_gtj_s1 = steps_state[0].get("worker_action") == "GTJ_S1_DRAWING_REVIEW"
    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if run_gtj_s1:
        init_status = "running"
        last_run_at = now_iso
        last_result = "已创建并提交后台并行执行 S1..."
    else:
        init_status = "ready"
        last_run_at = ""
        last_result = f"已装载【{spec['name']}】共 {len(steps_state)} 道质检门禁，待从 {first_step} 启动"

    s1_project_spec, s1_hd_pdfs = {}, []

    out_dir = output_folder.strip() or str(DELIVERY_DIR / "RPA输出")
    cfg = {
        "workflow_key": wf_key,
        "workflow_name": spec["name"],
        "skill_name": spec["skill_name"],
        "building_area": float(building_area or 0),
        "project_spec": s1_project_spec,
        "hd_pdfs": s1_hd_pdfs,
        # GTJ 任务必须先在干净工程上做工程设置：残留的脏工程（被反复插入楼层的旧工程）
        # 会让 S2 楼层表断言失败并连带规则/砼标号全部漏执行。工作台自愈阶段会先关闭
        # 残留工程、再新建干净工程，最后才执行 S2 真实手册 Playbook。
        "gtj_fresh_project_needed": (wf_key == "GTJ_SOP_V1"),
        **(extra_config or {}),
    }
    if run_gtj_s1:
        cfg["running_on"] = "mac_s1"

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_name = re.sub(r"[^\w\u4e00-\u9fff\-]", "_", job_name or wf_key)[:28]
    bundle_path = DELIVERY_DIR / f"广联达SOP闯关包_{safe_name}_{ts}.zip"
    _build_rpa_bundle_zip(bundle_path, job_name or spec["name"], software, wf_key, source_folder, out_dir, spec)

    conn = _get_conn()
    try:
        c = conn.cursor()
        c.execute("""
            INSERT INTO budget_ai_rpa_jobs
            (job_name, software, template_key, workflow_key, current_step, steps_state_json, building_area,
             source_folder, output_folder, config_json, status, script_path, last_result, last_run_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            job_name or spec["name"],
            software,
            wf_key,
            wf_key,
            first_step,
            json.dumps(steps_state, ensure_ascii=False),
            float(building_area or 0),
            source_folder,
            out_dir,
            json.dumps(cfg, ensure_ascii=False),
            init_status,
            str(bundle_path),
            last_result,
            last_run_at,
        ))
        conn.commit()
        jid = c.lastrowid
    finally:
        conn.close()

    if run_gtj_s1:
        _S1_EXECUTOR.submit(
            _run_s1_background,
            jid=jid,
            source_folder=source_folder,
            output_folder=out_dir,
            building_area=float(building_area or 0),
            extra_config=extra_config,
            job_name=job_name or spec["name"],
            wf_key=wf_key,
            first_sid=first_step,
        )

    _log_run("P2_RPA_JOB", f"创建分专业SOP闯关任务：{job_name or spec['name']}", f"软件={software}，工序={wf_key}", output_file=str(bundle_path))
    ret = {
        "status": "success",
        "id": jid,
        "job_name": target_job_name,
        "workflow_key": wf_key,
        "current_step": first_step,
        "script_path": str(bundle_path),
        "script_name": bundle_path.name,
        "last_result": last_result,
    }
    if run_gtj_s1:
        ret["background_running"] = True
        ret["last_result"] = "已创建并提交后台并行执行 S1..."
    return ret


def create_self_update_job():
    """创建一条 Worker 远程热更新指令，经 8900 原生队列下发 SELF_UPDATE。

    彻底不依赖 SSH 22：worker 从 /worker/download_agent 拉取自身新版本，
    语法校验通过后备份、原子替换、回报、自重启。
    """
    ensure_tables()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    steps_state = [{
        "step_id": "SELF_UPDATE",
        "code": "WORKER_SELF_UPDATE",
        "title": "Worker 远程热更新（HTTP 自更新，不依赖 SSH）",
        "operation": "从 8900 下载最新 glodon_win_worker.py，py_compile 校验后备份并原子替换；回报 sha256 后自重启",
        "executor": "win_worker",
        "worker_action": "SELF_UPDATE",
        "gate_name": "Gate-WU Worker 自更新校验门禁",
        "verify_method": "py_compile.doraise + sha256 + 回传成功后再自重启",
        "gate_criteria": [
            "下载脚本必须通过 py_compile 语法校验，失败绝不覆盖旧版",
            "替换前备份为 glodon_win_worker.py.bak",
            "回报 status=success 并附新文件字节数/sha256",
        ],
        "status": "queued",
        "gate_passed": False,
        "gate_summary": "⏳ 已下发 Worker 自更新指令，等待执行机下载校验并自重启",
        "checks": [],
        "evidence_files": [],
        "updated_at": now,
    }]
    cfg = {
        "workflow_key": "WORKER_SELF_UPDATE",
        "workflow_name": "Worker 远程热更新",
        "skill_name": "glodon-gtj-modeling",
        "auto_mode": False,
        "current_worker_action": "SELF_UPDATE",
        "self_update": True,
    }
    conn = _get_conn()
    try:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO budget_ai_rpa_jobs
            (job_name, software, template_key, workflow_key, current_step, steps_state_json,
             building_area, source_folder, output_folder, config_json, status, script_path, last_result)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            "Worker远程热更新_HTTP通道", "GTJ2026", "WORKER_SELF_UPDATE", "WORKER_SELF_UPDATE",
            "SELF_UPDATE", json.dumps(steps_state, ensure_ascii=False), 0.0,
            "", str(DELIVERY_DIR / "RPA输出"), json.dumps(cfg, ensure_ascii=False),
            "queued", "", "[SELF_UPDATE] 已下发 Worker 自更新指令，等待执行机回传新版 sha256",
        ))
        conn.commit()
        jid = int(cur.lastrowid)
    finally:
        conn.close()
    return {
        "status": "success",
        "id": jid,
        "job_id": jid,
        "worker_action": "SELF_UPDATE",
        "message": f"Worker 自更新指令已下发（任务 #{jid}），执行机将自动下载、校验、替换、回报并重启",
    }


def dispatch_rpa_step(job_id: int, step_id: str = "", force: bool = False):
    """
    分步闯关调度器：
    1. 严格校验前置步骤门禁是否全部 PASS（未加 force=True 严禁带病越级执行）；
    2. 本机可即时核验的步骤（如 Mac 本地路径 S0 清标）直接完成 Gate 判定；
    3. 需 Windows 广联达 UIA 执行的步骤，写入 current_worker_action 并推入队列由 V3 执行机拉取。
    """
    ensure_tables()
    conn = _get_conn()
    try:
        row = conn.execute("SELECT * FROM budget_ai_rpa_jobs WHERE id = ?", (int(job_id),)).fetchone()
        if not row:
            return {"status": "error", "message": f"未找到任务 #{job_id}"}
        job = _enrich_job_row(dict(row))
        wf_key = job["workflow_key"]
        steps_state = job["steps_state"]

        # 未指定 step_id 时自动定位第一个未通过的步骤
        target_idx = None
        if step_id:
            for i, s in enumerate(steps_state):
                if s["step_id"] == step_id:
                    target_idx = i
                    break
            if target_idx is None:
                return {"status": "error", "message": f"工序 {wf_key} 中不存在步骤 {step_id}"}
        else:
            for i, s in enumerate(steps_state):
                if s.get("status") != "pass":
                    target_idx = i
                    break
            if target_idx is None:
                return {"status": "success", "already_completed": True, "message": f"任务 #{job_id} 全部工序门禁均已绿灯通过！"}

        # 硬门禁拦截：检查所有前置步骤是否已 PASS
        if not force and target_idx > 0:
            unpassed_prev = [s["step_id"] for s in steps_state[:target_idx] if s.get("status") != "pass"]
            if unpassed_prev:
                _sw = job.get("software", "")
                _blocked_sid = steps_state[target_idx]["step_id"]
                _fail_msg = f"🛑 门禁拦截：前置步骤 {', '.join(unpassed_prev)} 尚未通过检验，严禁越级执行 {_blocked_sid}！"
                _prescriptions = attach_manual_prescriptions(_sw, _blocked_sid, _fail_msg, [{"name": "前置工序未闭合", "detail": f"未过工序: {', '.join(unpassed_prev)}"}])
                steps_state[target_idx]["manual_prescriptions"] = _prescriptions
                return {
                    "status": "blocked",
                    "message": _fail_msg,
                    "manual_prescriptions": _prescriptions,
                }

        target_step = steps_state[target_idx]
        sid = target_step["step_id"]
        src_folder = job.get("source_folder") or ""

        # GTJ S1 本机微步：开放至 ACTIVE_FRONTIER。产物按微步分目录落在项目总卷宗。
        if target_step["worker_action"] == "GTJ_S1_DRAWING_REVIEW":
            conn.close()
            _s1_frontier = "S1.2"
            now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            _conn = _get_conn()
            try:
                _cfg_now = {}
                try:
                    _cfg_now = json.loads(job.get("config_json") or "{}")
                except Exception:
                    pass
                _cfg_now["running_on"] = "mac_s1"
                _conn.execute("UPDATE budget_ai_rpa_jobs SET status='running', last_run_at=?, config_json=? WHERE id=?",
                              (now_iso, json.dumps(_cfg_now, ensure_ascii=False), int(job_id)))
                _conn.commit()
            finally:
                _conn.close()
            try:
                _sys.path.insert(0, str(_COST_STUDIO_DIR))
                import s1_substep_engine
                _s1_frontier = s1_substep_engine.ACTIVE_FRONTIER
                _cfg_now = {}
                try:
                    _cfg_now = json.loads(job.get("config_json") or "{}")
                except Exception:
                    _cfg_now = {}
                s1_result = s1_substep_engine.run_s1_substeps(
                    src_folder, force=bool(force), job_id=int(job_id),
                    out_dir=job.get("output_folder") or "",
                    pricing_profile=_cfg_now.get("pricing_profile"),
                    job_name=job.get("job_name") or "",
                    stop_after=s1_substep_engine.ACTIVE_FRONTIER,
                )
                telemetry = dict(s1_result.get("telemetry") or {})
                frontier = str(telemetry.get("sub_step_frontier") or s1_substep_engine.ACTIVE_FRONTIER)
                msg = (s1_result.get("sub_steps") or {}).get(frontier, {}).get("detail") or f"{frontier} 已执行"
                _deliv = s1_result.get("deliverables") or {}
                saved = [p for p in (
                    _deliv.get("excel_path"),
                    _deliv.get("word_path"),
                    _deliv.get("s1_2_excel_path"),
                    _deliv.get("s1_2_word_path"),
                    s1_result.get("s1_1_inventory_path"),
                ) if p]
            except Exception as exc:
                telemetry = {"sub_step_frontier": _s1_frontier, "engine_error": str(exc)}
                msg = f"S1 引擎异常：{exc}"
                saved = []
            return record_worker_step_report(
                job_id=int(job_id),
                step_id=sid,
                worker_status="done",
                worker_message=msg,
                saved_files=saved,
                telemetry=telemetry,
            )
        if target_step["worker_action"] == "VERIFY_INPUT_DRAWINGS" and src_folder.startswith("/"):
            conn.close()
            return record_worker_step_report(
                job_id=int(job_id),
                step_id=sid,
                worker_status="done",
                worker_message="本机源目录物理清标",
                saved_files=[],
                telemetry={},
            )

        cfg = {}
        try:
            cfg = json.loads(job.get("config_json") or "{}")
        except Exception:
            pass
        cfg["current_step"] = sid
        # 双机路径隔离：source_folder 是 Mac 端 S1 看图审图用的本机卷宗路径；
        # Windows 执行机只能消费自己的磁盘路径。派发 win_worker 步骤时，单独下发
        # win_source_folder / win_output_folder，避免把 POSIX 路径误送给 Windows 端
        # 触发“拒绝越界工程路径”，同时保留数据库里的 Mac 路径供 Gate-1 审计。
        if target_step.get("executor") == "win_worker" or target_step.get("worker_action") not in (
            "VERIFY_INPUT_DRAWINGS", "GTJ_S1_DRAWING_REVIEW"
        ):
            if cfg.get("win_source_folder") is None:
                cfg["win_source_folder"] = "" if src_folder.startswith("/") else src_folder
            if cfg.get("win_output_folder") is None:
                win_out = job.get("output_folder") or ""
                cfg["win_output_folder"] = win_out if win_out[:2] in ("C:", "D:") else "C:\\CostStudioWorker\\outbox"
        # S2 干净工程自愈（工作台内部状态机，非人工代跑）：
        # 首次执行 S2 前，先派发 RESET_PROJECT 关闭 GTJ 里残留的脏工程（典型症状：楼层表
        # 被反复插入成 20+ 层），回欢迎页后由 LAUNCH_AND_VERIFY 新建干净工程，最后才重派
        # S2 真实手册 Playbook。三个阶段均为 prep，绝不判 pass、绝不越级。
        if (sid == "S2" and cfg.get("gtj_fresh_project_needed")
                and not cfg.get("gtj_fresh_project_reset_done")):
            cfg["gtj_fresh_project_reset_done"] = True
            cfg["gtj_fresh_project_launch_needed"] = True
            cfg.pop("actions", None)
            cfg.pop("manual_playbook", None)
            cfg["current_worker_action"] = "EXEC_UIA_SEQUENCE"
            try:
                _sys.path.insert(0, str(_COST_STUDIO_DIR))
                import gtj_manual_playbooks as _mpb
                cfg["actions"] = _mpb.get_playbook("RESET_PROJECT")["actions"]
            except Exception as _re:
                cfg["actions"] = [
                    {"op": "close_modals"},
                    {"op": "keys", "keys": "^w"},
                    {"op": "sleep", "sec": 1.0},
                    {"op": "click_win_btn", "win_title": "提示", "text": "否", "depth": 5},
                    {"op": "click_text", "text": "关闭工程", "region": [0, 0, 500, 400], "required": False},
                    {"op": "keys", "keys": "%{F4}"},
                    {"op": "sleep", "sec": 1.5},
                    {"op": "click_win_btn", "win_title": "提示", "text": "否", "depth": 5},
                    {"op": "dump_ocr", "tag": "gtj_reset_after_close"},
                    {"op": "snap", "tag": "gtj_reset_project_closed"},
                ]
            cfg["gtj_prep_kind"] = "reset_project"
            target_step["status"] = "queued"
            target_step["gate_summary"] = "⏳ 工作台自愈：先关闭残留脏工程，再新建干净工程，随后执行 S2 手册流程..."
            target_step["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn.execute("""
                UPDATE budget_ai_rpa_jobs
                SET current_step = ?, steps_state_json = ?, config_json = ?, status = 'queued',
                    last_result = ?
                WHERE id = ?
            """, (
                sid, json.dumps(steps_state, ensure_ascii=False),
                json.dumps(cfg, ensure_ascii=False),
                f"[{sid}] 已派发工作台自愈关闭脏工程动作，等待执行机回传...",
                int(job_id),
            ))
            conn.commit()
            return {
                "status": "success", "job_id": int(job_id), "step_id": sid,
                "worker_action": "EXEC_UIA_SEQUENCE", "prep_kind": "reset_project",
                "message": f"步骤 {sid} 工作台自愈：先关闭残留脏工程（不判通过）",
            }

        # GTJ 被用户关掉后的自愈：上一次回传明确说"找不到 GTJ2026 主窗口"时，
        # 先派发工作台已有的 LAUNCH_AND_VERIFY 真实启动动作，再继续手册 playbook。
        # 这是工作台内部状态机自愈，不是人工代跑。
        if cfg.get("gtj_launch_needed") and sid != "S1":
            cfg["gtj_launch_needed"] = False
            cfg["gtj_launch_prep_done"] = True
            cfg.pop("actions", None)
            cfg.pop("manual_playbook", None)
            cfg["current_worker_action"] = "LAUNCH_AND_VERIFY"
            target_step["status"] = "queued"
            target_step["gate_summary"] = "⏳ GTJ2026 未运行，工作台已先派发真实启动/新建工程动作，完成后继续本步手册流程..."
            target_step["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn.execute("""
                UPDATE budget_ai_rpa_jobs
                SET current_step = ?, steps_state_json = ?, config_json = ?, status = 'queued',
                    last_result = ?
                WHERE id = ?
            """, (
                sid,
                json.dumps(steps_state, ensure_ascii=False),
                json.dumps(cfg, ensure_ascii=False),
                f"[{sid}] 已派发 GTJ2026 启动自愈动作，等待执行机回传...",
                int(job_id),
            ))
            conn.commit()
            return {
                "status": "success",
                "job_id": int(job_id),
                "step_id": sid,
                "worker_action": "LAUNCH_AND_VERIFY",
                "message": f"步骤 {sid} 检测到 GTJ2026 未运行，工作台已先派发真实启动动作",
            }

        # 手册驱动 playbook：全套 6 款软件以官方手册的功能路线为核心，统一挂载蓝图，
        # 兼容转成当前 Windows worker 支持的 EXEC_UIA_SEQUENCE 动作；门禁仍按 SOP 原硬指标判定。
        sent_worker_action = target_step["worker_action"]
        playbook_meta = None
        _sw = job.get("software", "")
        try:
            _sys.path.insert(0, str(_COST_STUDIO_DIR))
            import glodon_suite_playbooks as suite_pb
            import gtj_manual_playbooks as manual_pb

            pb_ctx = None
            if _sw == "GTJ2026" or str(wf_key).startswith("GTJ"):
                if sid == "S2":
                    spec = cfg.get("project_spec") or job.get("project_spec") or {}
                    if not spec:
                        raise ValueError("S2 派发失败：任务缺少 project_spec，禁止用硬编码参数执行工程设置")
                    pb_ctx = manual_pb.context_from_project_spec(spec)
                    phase = cfg.get("s2_phase") or "RULES_CHECK"
                    cfg["s2_phase"] = phase
                    pb = manual_pb.get_s2_phase_playbook(phase, pb_ctx)
                else:
                    pb = manual_pb.get_playbook(sid, pb_ctx)
            else:
                pb = suite_pb.get_suite_step_blueprint(_sw, wf_key, sid, cfg)

            if pb.get("worker_action") or pb.get("actions"):
                if pb.get("actions"):
                    cfg["actions"] = pb["actions"]
                elif cfg.get("actions"):
                    cfg.pop("actions", None)
                sent_worker_action = pb.get("worker_action") or sent_worker_action

            # 统一提取 6 款软件的手册结构化蓝图并注入
            suite_bp = suite_pb.get_suite_step_blueprint(_sw, wf_key, sid, cfg)
            playbook_meta = {
                "step_id": sid,
                "software": _sw,
                "manual_chapters": pb.get("manual_chapters") or suite_bp.get("manual_chapters") or [],
                "functions": pb.get("functions") or suite_bp.get("functions") or [],
                "why_this_step": suite_bp.get("why_this_step") or "",
                "pitfall_tips": suite_bp.get("pitfall_tips") or "",
                "review_checkpoints": suite_bp.get("review_checkpoints") or [],
                "sub_steps": pb.get("sub_steps") or suite_bp.get("sub_steps") or [],
                "context": pb.get("context") or {},
            }
            cfg["manual_playbook"] = playbook_meta
            # 留痕写入当前步状态 steps_state 供专家复核溯源
            target_step["manual_chapters"] = playbook_meta["manual_chapters"]
            target_step["manual_blueprint"] = playbook_meta
        except Exception as _pe:
            print(f"⚠️ 步骤派发手册蓝图组装异常: {_pe}", flush=True)

        cfg["current_worker_action"] = sent_worker_action

        # 自动从 SQLite FTS5 手册知识库按需拉取本步专属的操作指引（完整段落保留，不硬截断）
        kb_hit = manuals_kb.query_kb(software=_sw, step=sid, limit=3)
        cfg["step_manual_hints"] = [
            {
                "chapter": c["chapter_path"],
                "module_cat": c.get("module_cat", ""),
                "content": c["content"],
                "snippet": c["content"][:600],
            }
            for c in (kb_hit.get("chunks") or [])
        ]
        target_step["step_manual_hints"] = cfg["step_manual_hints"]

        target_step["status"] = "queued"
        if playbook_meta:
            fn_text = "、".join(playbook_meta["functions"][:3])
            target_step["gate_summary"] = f"⏳ 已按官方手册功能路线【{fn_text}】派发，等待回传门禁核验..."
        else:
            target_step["gate_summary"] = f"⏳ 已派发至 Windows 执行机执行【{target_step['worker_action']}】，等待回传门禁核验..."
        target_step["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        conn.execute("""
            UPDATE budget_ai_rpa_jobs
            SET current_step = ?, steps_state_json = ?, config_json = ?, status = 'queued',
                last_result = ?
            WHERE id = ?
        """, (
            sid,
            json.dumps(steps_state, ensure_ascii=False),
            json.dumps(cfg, ensure_ascii=False),
            f"[{sid}] 已派发至 Windows 广联达执行队列，等待门禁核验...",
            int(job_id),
        ))
        conn.commit()
        return {
            "status": "success",
            "job_id": int(job_id),
            "step_id": sid,
            "worker_action": sent_worker_action,
            "message": f"步骤 {sid}（{target_step['title']}）已派发至 Windows 广联达队列",
        }
    finally:
        try:
            conn.close()
        except Exception:
            pass


def run_s1_local_review_and_pdfs(job_id: int, pdf_all: bool = False, force: bool = False):
    """8900 工作台 S1 内生核心能力：DWG 矢量直读提参 + 批量转高清矢量 PDF，并将结果持久化到任务 config_json。"""
    ensure_tables()
    conn = _get_conn()
    try:
        row = conn.execute("SELECT * FROM budget_ai_rpa_jobs WHERE id = ?", (int(job_id),)).fetchone()
        if not row:
            return {"status": "error", "message": f"未找到任务 #{job_id}"}
        job = dict(row)
        src_folder = (job.get("source_folder") or "").strip()
        if not src_folder or not src_folder.startswith("/"):
            return {"status": "error", "message": f"任务 #{job_id} 的图纸源路径不是 Mac 本机路径，无法执行本地矢量审图与转 PDF：{src_folder}"}
        src_path = Path(src_folder).expanduser().resolve()
        if not src_path.exists():
            return {"status": "error", "message": f"源图纸目录不存在：{src_folder}"}

        import gtj_s1_drawing_reviewer as s1_rev
        out_dir = _COST_STUDIO_DIR / "data" / "s1_jobs" / f"job_{int(job_id)}" / "review"
        if force and (out_dir / "高清PDF").exists():
            import dwg_to_pdf_engine as pdf_eng
            # 先按需强制重转
            pass
        report = s1_rev.build_gtj_project_spec(
            src_dir=src_path,
            out_dir=out_dir,
            project_name=job.get("job_name") or src_path.name,
            generate_pdfs=True,
            pdf_all=pdf_all,
        )
        cfg = {}
        try:
            cfg = json.loads(job.get("config_json") or "{}")
        except Exception:
            cfg = {}
        cfg["project_spec"] = report["project_spec"]
        cfg["s1_report_md"] = report.get("report_md", "")
        cfg["s1_report_json"] = report.get("report_json", "")
        cfg["hd_pdf_summary"] = report.get("hd_pdf_summary", {})
        conn.execute(
            "UPDATE budget_ai_rpa_jobs SET config_json = ? WHERE id = ?",
            (json.dumps(cfg, ensure_ascii=False), int(job_id)),
        )
        conn.commit()

        ev_files = [p for p in (report.get("report_md"), report.get("report_json")) if p]
        for item in (report["project_spec"].get("hd_pdfs") or [])[:12]:
            if item.get("pdf_path"):
                ev_files.append(item["pdf_path"])

        return {
            "status": "success",
            "job_id": int(job_id),
            "summary": report["gate_1_precheck"]["summary"],
            "project_spec": report["project_spec"],
            "hd_pdf_summary": report.get("hd_pdf_summary", {}),
            "evidence_files": ev_files,
            "telemetry": {
                "input_files_count": report.get("cad_files_count", 0),
                "spec_params_ready": bool((report.get("gate_1_precheck") or {}).get("spec_params_ready")),
                "missing_fields": (report.get("project_spec") or {}).get("missing_fields") or [],
                "rule_source": (report.get("project_spec") or {}).get("rule_source") or "",
                "hd_pdfs_count": len(report["project_spec"].get("hd_pdfs") or []),
            },
        }
    except Exception as e:
        return {"status": "error", "message": f"S1 矢量审图与高清 PDF 转换失败: {e}"}
    finally:
        try:
            conn.close()
        except Exception:
            pass


def record_worker_step_report(job_id: int, step_id: str, worker_status: str, worker_message: str, saved_files: list, telemetry: dict = None):
    """接收 Windows 执行机回传结果，立即运行 Gatekeeper 门禁核验并更新任务状态机。"""
    ensure_tables()
    conn = _get_conn()
    try:
        row = conn.execute("SELECT * FROM budget_ai_rpa_jobs WHERE id = ?", (int(job_id),)).fetchone()
        if not row:
            return {"status": "error", "message": f"未找到任务 #{job_id}"}
        job = _enrich_job_row(dict(row))
        wf_key = job["workflow_key"]
        steps_state = job["steps_state"]
        sid = step_id or job.get("current_step") or steps_state[0]["step_id"]
        cfg = {}
        try:
            cfg = json.loads(row["config_json"] or "{}")
        except Exception:
            cfg = {}
        # 真机遥测落盘到任务配置：审计官可直接穿透查看 OCR 命中、动作 trace 与
        # Gate-2 四个强断言字段，避免"门禁结论有、证据无"的黑箱。
        if telemetry:
            cfg["last_worker_telemetry"] = telemetry

        # SELF_UPDATE 是 Worker 远程热更新的维护动作，不属于 GTJ SOP 业务步骤，
        # 绝不能套用 Gate-1 图纸门禁（否则成功更新也会被误判 blocked，交付不干净）。
        # 只要回传 telemetry 带 self_update=True 且 worker 回报 done/success，直接判本任务完成。
        if (cfg.get("self_update") or wf_key == "WORKER_SELF_UPDATE") and (telemetry or {}).get("self_update"):
            _su_ok = worker_status in ("done", "success", "ok")
            cfg["last_worker_telemetry"] = telemetry
            if _su_ok:
                for _s in steps_state:
                    if _s.get("step_id") == sid:
                        _s["status"] = "completed"
                        _s["gate_passed"] = True
                        _s["gate_summary"] = (
                            f"✅ Worker 自更新成功：{telemetry.get('new_bytes')} bytes, "
                            f"sha256={(telemetry.get('sha256') or '')[:16]}…, server_url={telemetry.get('server_url')}"
                        )
                        _s["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        break
                conn.execute(
                    "UPDATE budget_ai_rpa_jobs SET config_json=?, steps_state_json=?, status='completed', "
                    "last_result=?, last_run_at=? WHERE id=?",
                    (json.dumps(cfg, ensure_ascii=False), json.dumps(steps_state, ensure_ascii=False),
                     f"✅ [SELF_UPDATE] Worker 自更新完成并已自重启上线：{telemetry.get('new_bytes')} bytes, "
                     f"sha256={(telemetry.get('sha256') or '')[:16]}…",
                     datetime.now().strftime("%Y-%m-%d %H:%M:%S"), int(job_id)),
                )
                conn.commit()
                return {"status": "success", "job_id": int(job_id), "step_id": sid,
                        "overall_status": "completed", "prep_only": False,
                        "message": "Worker 远程热更新完成（下载/校验/替换/自重启闭环）"}
            # 回传失败：明确标记 blocked，不误判为图纸门禁问题
            _prescriptions = attach_manual_prescriptions(job.get("software", ""), sid, worker_message, [])
            for _s in steps_state:
                if _s.get("step_id") == sid:
                    _s["status"] = "blocked"
                    _s["gate_summary"] = f"🛑 Worker 自更新失败：{worker_message}"
                    _s["manual_prescriptions"] = _prescriptions
                    break
            conn.execute(
                "UPDATE budget_ai_rpa_jobs SET config_json=?, steps_state_json=?, status='blocked', "
                "last_result=?, last_run_at=? WHERE id=?",
                (json.dumps(cfg, ensure_ascii=False), json.dumps(steps_state, ensure_ascii=False),
                 f"🛑 [SELF_UPDATE] Worker 自更新失败：{worker_message}",
                 datetime.now().strftime("%Y-%m-%d %H:%M:%S"), int(job_id)),
            )
            conn.commit()
            return {"status": "success", "job_id": int(job_id), "step_id": sid,
                    "overall_status": "blocked", "prep_only": False,
                    "manual_prescriptions": _prescriptions,
                    "message": f"Worker 自更新失败：{worker_message}"}

        # 铁律：LAUNCH_AND_VERIFY 是工作台自愈预热动作，绝不代表当前业务步骤已完成。
        # 只要当前下发的 worker_action 还是它，回传一律按 prep_only 处理：
        # 不调用 Gatekeeper、不把本步判 pass、不推进 current_step。
        _prep_kind = cfg.get("gtj_prep_kind") or ""
        launch_prep_report = bool(
            sid != "S1" and (
                cfg.get("current_worker_action") == "LAUNCH_AND_VERIFY"
                or _prep_kind in ("reset_project", "fresh_project_launch")
            )
        )
        if launch_prep_report:
            # reset_project（关闭脏工程）/ fresh_project_launch（新建干净工程）/ LAUNCH_AND_VERIFY
            # 都是工作台自愈准备动作，一律 prep_only：不判 pass、不推进、下一拍重派真实 Playbook。
            # 现场遥测原样落盘：#194 暴露 LAUNCH_AND_VERIFY 回报 done 但桌面无 GTJ 窗口的黑箱，
            # 审计官必须能看到 worker 当时到底看到了哪些窗口。
            cfg["gtj_last_prep_telemetry"] = telemetry
            _was_launch_op = cfg.get("current_worker_action") == "LAUNCH_AND_VERIFY"
            _prep_ok = worker_status == "done"
            if _was_launch_op and _prep_kind != "reset_project":
                _gtj_titles = [
                    str(w.get("title") or "")
                    for w in ((telemetry or {}).get("glodon_windows") or [])
                    if isinstance(w, dict)
                ]
                # 欢迎页/登录页标题没有工程名 "- [xxx]"，不能当成建模工程已就绪。
                # #194 实测：worker 回报窗口存在，但截图是欢迎页账号登录，随后 GTJ 退出。
                _prep_ok = _prep_ok and any("- [" in t and "]" in t for t in _gtj_titles)
            if not _prep_ok:
                _retries = int(cfg.get("gtj_launch_retries") or 0) + 1
                cfg["gtj_launch_retries"] = _retries
                cfg["gtj_launch_prep_done"] = False
                # 失败后下一拍必须再派 LAUNCH_AND_VERIFY，不能改派 S2 手册动作
                # （#201/#203：手册点击被误记成启动失败，向导再也没有被重填）。
                cfg["gtj_launch_needed"] = True
                cfg["gtj_prep_kind"] = "fresh_project_launch"
                if _retries >= 4:
                    _fail_msg = f"🛑 [{sid}] GTJ 启动准备连续4次未真正就绪，停止自愈（请检查执行机 GTJ2026 是否可正常启动）"
                    _prescriptions = attach_manual_prescriptions(job.get("software", "") or "GTJ2026", sid, _fail_msg, [{"name": "软件启动探针", "detail": "GTJ主窗口未就绪"}])
                    logs = cfg.get("autopilot_log") or []
                    logs.append({"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "msg": _fail_msg})
                    cfg["autopilot_log"] = logs[-60:]
                    for _s in steps_state:
                        if _s.get("step_id") == sid:
                            _s["status"] = "blocked"
                            _s["gate_summary"] = _fail_msg
                            _s["manual_prescriptions"] = _prescriptions
                            break
                    conn.execute(
                        "UPDATE budget_ai_rpa_jobs SET config_json=?, steps_state_json=?, status='blocked', "
                        "current_step=?, last_result=?, last_run_at=? WHERE id=?",
                        (json.dumps(cfg, ensure_ascii=False), json.dumps(steps_state, ensure_ascii=False),
                         sid, _fail_msg, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), int(job_id)),
                    )
                    conn.commit()
                    return {"status": "success", "job_id": int(job_id), "step_id": sid,
                            "overall_status": "blocked", "prep_only": True, "prep_ok": False,
                            "manual_prescriptions": _prescriptions,
                            "message": _fail_msg}
                logs = cfg.get("autopilot_log") or []
                logs.append({"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                             "msg": f"⚠️ [{sid}] GTJ 启动准备未进入建模工程（status={worker_status}, windows={len((telemetry or {}).get('glodon_windows') or [])}；欢迎页/账号登录页不算就绪），自愈重试 {_retries}/4"})
                cfg["autopilot_log"] = logs[-60:]
                conn.execute(
                    "UPDATE budget_ai_rpa_jobs SET config_json=?, status='ready', current_step=?, "
                    "last_result=?, last_run_at=? WHERE id=?",
                    (json.dumps(cfg, ensure_ascii=False), sid,
                     f"[{sid}] GTJ 启动准备未就绪，工作台自愈重试 {_retries}/4",
                     datetime.now().strftime("%Y-%m-%d %H:%M:%S"), int(job_id)),
                )
                conn.commit()
                return {"status": "success", "job_id": int(job_id), "step_id": sid,
                        "overall_status": "ready", "prep_only": True, "prep_ok": False,
                        "message": "GTJ 启动准备未真正就绪，工作台自愈重试"}
            _prep_label = {
                "reset_project": "关闭残留脏工程",
                "fresh_project_launch": "新建干净工程",
            }.get(_prep_kind, "启动 GTJ")
            if _prep_kind == "reset_project":
                # 脏工程已关闭，下一拍派发 LAUNCH_AND_VERIFY 新建干净工程
                cfg["gtj_launch_needed"] = True
                cfg["gtj_prep_kind"] = "fresh_project_launch"
            else:
                cfg["gtj_prep_kind"] = ""
            cfg["gtj_launch_prep_done"] = True
            cfg["current_step"] = sid  # 明确保持当前步不变
            cfg.pop("current_worker_action", None)  # 清掉瞬时动作，下一拍由 autopilot 重派真实 Playbook
            cfg.pop("autopilot_blocked_at", None)
            logs = cfg.get("autopilot_log") or []
            logs.append({"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                         "msg": f"🔧 [{sid}] {_prep_label} 仅为准备动作：本步未判通过，下一拍继续自愈/重派真实 Playbook"})
            cfg["autopilot_log"] = logs[-60:]
            for s in steps_state:
                if s["step_id"] == sid:
                    s["status"] = "queued"
                    s["gate_passed"] = False
                    s["gate_summary"] = "ℹ️ GTJ2026 启动准备完成，本步未判通过；工作台正在重派真实手册流程"
                    s["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    break
            conn.execute("""
                UPDATE budget_ai_rpa_jobs
                SET current_step = ?, steps_state_json = ?, config_json = ?, status = 'ready',
                    last_result = ?, last_run_at = ?
                WHERE id = ?
            """, (
                sid,
                json.dumps(steps_state, ensure_ascii=False),
                json.dumps(cfg, ensure_ascii=False),
                f"[{sid}] LAUNCH_AND_VERIFY 准备完成（未判通过），已重新排入手册流程队列",
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                int(job_id),
            ))
            conn.commit()
            return {
                "status": "success",
                "job_id": int(job_id),
                "step_id": sid,
                "next_step": sid,
                "overall_status": "ready",
                "prep_only": True,
                "current_step": sid,
                "message": f"[{sid}] GTJ 启动准备完成，本步未判通过；工作台下一拍重派真实手册流程",
            }

        # 工作台自愈：执行机明确回传"找不到 GTJ2026 主窗口"（用户刚关掉软件）不是业务门禁失败，
        # 先让状态机回到 ready 并打标，下次派发时由工作台自己拉起 GTJ2026 再继续执行手册步骤。
        _msg = worker_message or ""
        gtj_launch_needed = (
            sid != "S1"
            and (
                "未找到标题包含 [GTJ2026] 的主窗口" in _msg
                # S2 手册序列依赖"工程设置"顶层菜单；找不到说明 GTJ 还停在欢迎页/未建成工程，
                # 同样交给工作台的 LAUNCH_AND_VERIFY 自愈动作真实新建工程。
                or (sid == "S2" and "找到按钮文字 [工程设置]" in _msg)
            )
        )
        # 自愈次数封顶：GTJ 启动/新建向导偶发需要更长时间，放宽到 4 次；
        # 仍找不到可操作主窗口才判定为"窗口无法置前/软件反复退出"的真实现场问题。
        if gtj_launch_needed:
            _retries = int(cfg.get("gtj_launch_retries") or 0)
            if _retries >= 4:
                gtj_launch_needed = False
                worker_message = (worker_message or "") + "（工作台已连续4次尝试拉起GTJ仍未稳定在前台，停止自愈）"
            else:
                cfg["gtj_launch_retries"] = _retries + 1

        # ---- S2 分段微步：规则核验 → 工程信息 → 楼层表 → 砼标号 ----
        # 每段独立回传、独立断言、独立截屏；某段失败只 block 该段，不必整条长链重跑。
        phase_final_gate_done = False
        phase = cfg.get("s2_phase") if sid == "S2" else ""
        if phase and phase != "DONE" and not gtj_launch_needed:
            phase_evidence = cfg.setdefault("s2_phase_evidence", {})
            phase_evidence[phase] = telemetry or {}
            _texts = []
            for _rd in ((telemetry or {}).get("ocr_reads") or {}).values():
                if isinstance(_rd, dict):
                    _texts.extend(str(t) for t in (_rd.get("texts") or []))
            for _a in ((telemetry or {}).get("ocr_assertions") or []):
                if isinstance(_a, dict):
                    _texts.extend(str(x) for x in (_a.get("hits") or []))
                    _texts.append(str(_a.get("sample_text") or ""))
            _joined = " | ".join(t for t in _texts if t)
            _spec = cfg.get("project_spec") or {}
            _rules_need = (
                "2024-四川",
                "四川省建设工程计价标准(2025)",
                "工程量清单项目计量标准(2024-四川)",
                "四川省房屋建筑工程量清单计价定额(2025)",
            )
            _eave = _spec.get("eave_height_m")
            try:
                _eave_txt = str(int(float(_eave))) if float(_eave) == int(float(_eave)) else str(_eave)
            except (TypeError, ValueError):
                _eave_txt = str(_eave or "")
            if phase in ("RULES_CHECK", "RULES_MODIFY"):
                _phase_ok = all(k in _joined for k in _rules_need)
            elif phase == "PROJECT_INFO":
                _phase_ok = (
                    "二级抗震" in _joined
                    and ("7度" in _joined or "0.10" in _joined)
                    and "有人防" in _joined
                    and _eave_txt in _joined
                    and ("剪力墙" in _joined or "框剪" in _joined)
                )
            elif phase == "FLOORS":
                _phase_ok = (
                    ("第12层" in _joined or "12层" in _joined)
                    and ("第-1层" in _joined or "地下1层" in _joined)
                    and "5.1" in _joined
                    and "首层=6" in _joined
                    and "第2层=3" in _joined
                    and "第12层=3" in _joined
                )
            elif phase == "CONCRETE":
                _hits = set(re.findall(r"C\d{2}", _joined))
                _spec_grades = set()
                for _grp in (_spec.get("concrete_grades") or {}).values():
                    if isinstance(_grp, dict):
                        for _v in _grp.values():
                            _m = re.search(r"C\d{2}", str(_v))
                            if _m:
                                _spec_grades.add(_m.group(0))
                _phase_ok = bool(_spec_grades) and _spec_grades.issubset(_hits) and {"C35", "C30", "C25"}.issubset(_hits)
            else:
                _phase_ok = True

            if phase == "RULES_CHECK" and not _phase_ok:
                # 先查未命中四件套：改派修改规则，不把整步判死。
                cfg["s2_phase"] = "RULES_MODIFY"
                logs = cfg.get("autopilot_log") or []
                logs.append({"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                             "msg": "🔎 S2[RULES_CHECK] 现场规则不是 2024-四川/2025 四件套，改派 RULES_MODIFY"})
                cfg["autopilot_log"] = logs[-60:]
                for _s in steps_state:
                    if _s.get("step_id") == "S2":
                        _s["status"] = "queued"
                        _s["gate_passed"] = False
                        _s["gate_summary"] = "🔎 当前计算规则未命中四件套，工作台继续派发修改规则"
                        _s["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        break
                conn.execute(
                    "UPDATE budget_ai_rpa_jobs SET config_json=?, steps_state_json=?, status='ready', "
                    "current_step=?, last_result=?, last_run_at=? WHERE id=?",
                    (json.dumps(cfg, ensure_ascii=False), json.dumps(steps_state, ensure_ascii=False),
                     sid, "[S2/RULES_CHECK] 四件套未命中，下一微步 RULES_MODIFY",
                     datetime.now().strftime("%Y-%m-%d %H:%M:%S"), int(job_id)),
                )
                conn.commit()
                return {"status": "success", "job_id": int(job_id), "step_id": sid,
                        "phase": phase, "phase_passed": False, "next_phase": "RULES_MODIFY",
                        "overall_status": "ready", "message": "[S2/RULES_CHECK] 改派修改规则"}

            if not _phase_ok:
                _phase_msg = f"🛑 S2[{phase}] 分段门禁拦截：现场 OCR 未取得该微步的硬证据"
                _prescriptions = attach_manual_prescriptions(job.get("software", "") or "GTJ2026", "S2", _phase_msg, [{"name": f"S2-{phase}", "detail": "未命中硬证据"}])
                logs = cfg.get("autopilot_log") or []
                logs.append({"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "msg": _phase_msg})
                cfg["autopilot_log"] = logs[-60:]
                cfg["autopilot_blocked_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                for _s in steps_state:
                    if _s.get("step_id") == "S2":
                        _s["status"] = "blocked"
                        _s["gate_passed"] = False
                        _s["gate_summary"] = _phase_msg
                        _s["manual_prescriptions"] = _prescriptions
                        _s["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        break
                conn.execute(
                    "UPDATE budget_ai_rpa_jobs SET config_json=?, steps_state_json=?, status='blocked', "
                    "current_step=?, last_result=?, last_run_at=? WHERE id=?",
                    (json.dumps(cfg, ensure_ascii=False), json.dumps(steps_state, ensure_ascii=False),
                     sid, _phase_msg, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), int(job_id)),
                )
                conn.commit()
                return {"status": "success", "job_id": int(job_id), "step_id": sid,
                        "phase": phase, "phase_passed": False, "overall_status": "blocked",
                        "manual_prescriptions": _prescriptions,
                        "message": _phase_msg}

            logs = cfg.get("autopilot_log") or []
            logs.append({"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                         "msg": f"✅ S2[{phase}] 分段通过并保存，继续下一微步"})
            cfg["autopilot_log"] = logs[-60:]
            if phase == "RULES_CHECK":
                # 先查后改命中：直接置真，跳过 RULES_MODIFY，避免再弹修改规则/另存为。
                cfg["s2_rules_verified"] = True
                next_phase = "PROJECT_INFO"
            elif phase == "RULES_MODIFY":
                cfg["s2_rules_verified"] = True
                next_phase = "PROJECT_INFO"
            elif phase == "PROJECT_INFO":
                next_phase = "FLOORS"
            elif phase == "FLOORS":
                next_phase = "CONCRETE"
            else:
                next_phase = "DONE"

            if next_phase != "DONE":
                cfg["s2_phase"] = next_phase
                for _s in steps_state:
                    if _s.get("step_id") == "S2":
                        _s["status"] = "queued"
                        _s["gate_summary"] = f"✅ S2[{phase}] 已验真并保存，工作台继续派发 [{next_phase}]"
                        _s["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        break
                conn.execute(
                    "UPDATE budget_ai_rpa_jobs SET config_json=?, steps_state_json=?, status='ready', "
                    "current_step=?, last_result=?, last_run_at=? WHERE id=?",
                    (json.dumps(cfg, ensure_ascii=False), json.dumps(steps_state, ensure_ascii=False),
                     sid, f"[S2/{phase}] 分段通过，下一微步 {next_phase}",
                     datetime.now().strftime("%Y-%m-%d %H:%M:%S"), int(job_id)),
                )
                conn.commit()
                return {"status": "success", "job_id": int(job_id), "step_id": sid,
                        "phase": phase, "phase_passed": True, "next_phase": next_phase,
                        "overall_status": "ready", "message": f"[S2/{phase}] 分段通过，下一微步 {next_phase}"}

            # 四个微步全部通过：合并全部现场证据，走一次 Gate-2 总门禁。
            merged = {
                "ocr_reads": {},
                "ocr_assertions": [],
                "glodon_windows": (telemetry or {}).get("glodon_windows") or [],
                "screenshot": (telemetry or {}).get("screenshot"),
            }
            for _p, _t in phase_evidence.items():
                if not isinstance(_t, dict):
                    continue
                merged["ocr_reads"].update(_t.get("ocr_reads") or {})
                merged["ocr_assertions"].extend(_t.get("ocr_assertions") or [])
                for _k in ("s2_rules_verified", "s2_floors_verified",
                           "height_closure_err_mm", "concrete_grades_verified"):
                    if _k in _t:
                        merged[_k] = _t[_k]
            cfg["s2_phase"] = "DONE"
            gate_res = sop_engine.verify_step_gate(
                workflow_key=wf_key, step_id=sid, worker_status=worker_status,
                worker_message=worker_message, saved_files=saved_files or [],
                telemetry=merged, source_folder=job.get("source_folder") or "",
                building_area=float(job.get("building_area") or 0.0),
                project_spec=(cfg.get("project_spec") or job.get("project_spec") or {}),
            )
            phase_final_gate_done = True

        if not phase_final_gate_done:
            gate_res = sop_engine.verify_step_gate(
                workflow_key=wf_key,
                step_id=sid,
                worker_status=worker_status,
                worker_message=worker_message,
                saved_files=saved_files or [],
                telemetry=telemetry or {},
                source_folder=job.get("source_folder") or "",
                building_area=float(job.get("building_area") or 0.0),
                project_spec=(cfg.get("project_spec") or job.get("project_spec") or {}),
            )

        next_step_id = sid
        _sw = job.get("software", "")
        for idx, s in enumerate(steps_state):
            if s["step_id"] == sid:
                s["status"] = "queued" if gtj_launch_needed else gate_res["status"]
                s["gate_passed"] = gate_res["gate_passed"]
                s["gate_summary"] = (
                    "ℹ️ 执行机回传 GTJ2026 未运行，工作台自愈：下一步先真实启动软件再重跑本步手册流程"
                    if gtj_launch_needed else gate_res["gate_summary"]
                )
                s["checks"] = gate_res["checks"]
                s["evidence_files"] = gate_res["evidence_files"]
                s["updated_at"] = gate_res["audited_at"]
                # 门禁未通过时自动挂载官方排错处方
                if not gate_res["gate_passed"] and s["status"] in ("blocked", "error", "fail"):
                    s["manual_prescriptions"] = attach_manual_prescriptions(
                        _sw, sid, gate_res.get("gate_summary", ""), gate_res.get("checks", [])
                    )
                # 详细子步骤：用门禁判定结果覆盖运行态（逐子步状态/证据落地到 steps_state）
                if gate_res.get("sub_steps") and s.get("sub_steps"):
                    gmap = {gs["sub_id"]: gs for gs in gate_res["sub_steps"]}
                    for ss in s["sub_steps"]:
                        gs = gmap.get(ss["sub_id"])
                        if gs:
                            ss["status"] = gs["status"]
                            ss["gate_passed"] = gs["gate_passed"]
                            ss["gate_summary"] = gs["gate_summary"]
                            ss["checks"] = gs["checks"]
                            ss["evidence_files"] = gs["evidence_files"]
                            ss["updated_at"] = gs["updated_at"]
                            if ss["status"] == "pending":
                                ss.pop("manual_prescriptions", None)
                            elif not gs["gate_passed"] and ss["status"] in ("blocked", "error", "fail"):
                                ss["manual_prescriptions"] = attach_manual_prescriptions(
                                    _sw, ss.get("sub_id", sid), gs.get("gate_summary", ""), gs.get("checks", [])
                                )
                if gate_res["gate_passed"] and idx + 1 < len(steps_state):
                    next_step_id = steps_state[idx + 1]["step_id"]
                break

        all_passed = all(s.get("status") == "pass" for s in steps_state)
        if all_passed:
            overall_status = "completed"
            summary_msg = f"🎉 全工序 {len(steps_state)} 道门禁全部绿灯通过！({worker_message})"
        elif gate_res["gate_passed"]:
            overall_status = "ready"
            summary_msg = f"[{sid}] {gate_res['gate_summary']} ➔ 待执行下一步 {next_step_id}"
            cfg.pop("gtj_launch_retries", None)
        elif gate_res.get("status") == "partial":
            overall_status = "ready"
            next_step_id = sid
            cfg["auto_mode"] = False
            cfg["s1_parked_after"] = (telemetry or {}).get("sub_step_frontier") or ""
            summary_msg = f"[{sid}] {gate_res['gate_summary']}"
        else:
            overall_status = "blocked"
            summary_msg = f"[{sid}] {gate_res['gate_summary']}"

        if gtj_launch_needed:
            overall_status = "ready"
            summary_msg = f"[{sid}] 检测到 GTJ2026 未运行，工作台自愈：先真实启动软件再重跑本步手册流程"
            cfg["gtj_launch_needed"] = True
            cfg.pop("autopilot_blocked_at", None)
            logs = cfg.get("autopilot_log") or []
            logs.append({"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                         "msg": "🔧 GTJ2026 未运行，工作台自愈：下一步先启动软件再继续手册流程"})
            cfg["autopilot_log"] = logs[-60:]

        conn.execute("""
            UPDATE budget_ai_rpa_jobs
            SET current_step = ?, steps_state_json = ?, status = ?, last_result = ?, last_run_at = ?, config_json = ?
            WHERE id = ?
        """, (
            next_step_id,
            json.dumps(steps_state, ensure_ascii=False),
            overall_status,
            summary_msg,
            gate_res["audited_at"],
            json.dumps(cfg, ensure_ascii=False),
            int(job_id),
        ))
        conn.execute("""
            INSERT INTO budget_ai_rpa_step_runs
            (job_id, step_id, worker_action, status, gate_passed, gate_summary, checks_json, evidence_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            int(job_id),
            sid,
            next((s["worker_action"] for s in steps_state if s["step_id"] == sid), ""),
            gate_res["status"],
            1 if gate_res["gate_passed"] else 0,
            gate_res["gate_summary"],
            json.dumps(gate_res["checks"], ensure_ascii=False),
            json.dumps(gate_res["evidence_files"], ensure_ascii=False),
        ))
        conn.commit()
        return {
            "status": "success",
            "job_id": int(job_id),
            "step_id": sid,
            "next_step": next_step_id,
            "overall_status": overall_status,
            "gate": gate_res,
        }
    finally:
        conn.close()


def delete_rpa_job(job_id):
    ensure_tables()
    conn = _get_conn()
    try:
        conn.execute("DELETE FROM budget_ai_rpa_jobs WHERE id = ?", (int(job_id),))
        conn.execute("DELETE FROM budget_ai_rpa_step_runs WHERE job_id = ?", (int(job_id),))
        conn.commit()
    finally:
        conn.close()
    return {"status": "success"}


def _build_rpa_bundle_zip(zip_path: Path, job_name, software, wf_key, source_folder, output_folder, spec):
    """打包真实的分专业 SOP 工序清单、每步硬性检验标准 JSON 与 V3 单一真源 Windows 执行代理。"""
    worker_py_path = _COST_STUDIO_DIR / "glodon_win_worker.py"
    worker_code = worker_py_path.read_text(encoding="utf-8") if worker_py_path.exists() else "# glodon_win_worker.py missing\n"
    sop_json = json.dumps({
        "job_name": job_name,
        "software": software,
        "workflow_key": wf_key,
        "skill_name": spec.get("skill_name"),
        "source_dir": source_folder,
        "output_dir": output_folder,
        "benchmarks": spec.get("benchmarks", {}),
        "steps": spec.get("steps", []),
    }, ensure_ascii=False, indent=2)

    steps_md = "\n".join(
        f"### {s['title']}\n- **执行动作**：{s['operation']}\n- **门禁标准（{s['gate_name']}）**：{'；'.join(s['gate_criteria'])}\n"
        for s in spec.get("steps", [])
    )
    readme = f"""# {spec['name']} — 标准化闯关技能包 ({spec.get('skill_name')})

- **任务名称**：{job_name}
- **适用软件**：{software}
- **工程目录**：`{source_folder or '待指定'}`

## 分步工序与硬性检验门禁（未过门禁严禁越级）
{steps_md}
"""
    with zipfile.ZipFile(str(zip_path), "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("glodon_win_worker.py", worker_code)
        zf.writestr("sop_gate_spec.json", sop_json)
        zf.writestr("README_工序与检验标准.md", readme)


def merge_glodon_exports(file_paths, project_name="多单体汇总工程", building_area=0.0):
    """
    本机闭环执行：把广联达 GTJ/GQI/GCCP 导出的多个单体 Excel 一键清洗、对齐、合并为《多单体工程量与造价总控表.xlsx》。
    """
    ensure_tables()
    if not file_paths:
        return {"status": "error", "message": "请至少上传 1 份广联达导出的工程量/计价 Excel 文件。"}

    monomer_summaries = []
    merged_items = {}
    grand_total = 0.0

    for fp in file_paths:
        p = Path(fp)
        if not p.exists():
            continue
        monomer_name = p.stem
        rows = _parse_boq_excel_rows(p)
        m_total = round(sum(r["total"] for r in rows), 2)
        grand_total += m_total
        monomer_summaries.append({
            "monomer": monomer_name,
            "item_count": len(rows),
            "total_amount": m_total,
            "file": p.name
        })
        for r in rows:
            key = _normalize_text(r["name"])
            if not key:
                continue
            if key not in merged_items:
                merged_items[key] = {
                    "name": r["name"],
                    "specialty": _guess_specialty(r["name"]),
                    "unit": r["unit"],
                    "total_qty": 0.0,
                    "total_amount": 0.0,
                    "monomers": {}
                }
            merged_items[key]["total_qty"] = round(merged_items[key]["total_qty"] + r["qty"], 4)
            merged_items[key]["total_amount"] = round(merged_items[key]["total_amount"] + r["total"], 2)
            merged_items[key]["monomers"][monomer_name] = round(
                merged_items[key]["monomers"].get(monomer_name, 0.0) + r["total"], 2
            )

    if not monomer_summaries:
        return {"status": "error", "message": "未能从上传的文件中解析出有效数据行。"}

    sorted_items = sorted(merged_items.values(), key=lambda x: x["total_amount"], reverse=True)
    monomer_names = [m["monomer"] for m in monomer_summaries]

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_proj = re.sub(r"[^\w\u4e00-\u9fff\-]", "_", project_name)[:28]
    out_path = DELIVERY_DIR / f"广联达多单体总控汇总表_{safe_proj}_{ts}.xlsx"

    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "1_单体造价总控"
    ws1.append(["单体名称", "清单项数", "造价总额(元)", "占比(%)", "来源文件"])
    _style_header_row(ws1, 1, 5)
    for m in monomer_summaries:
        pct = round(m["total_amount"] / grand_total * 100, 2) if grand_total else 0.0
        ws1.append([m["monomer"], m["item_count"], m["total_amount"], pct, m["file"]])
    ws1.append(["合计", sum(m["item_count"] for m in monomer_summaries), round(grand_total, 2), 100.0, ""])
    _auto_fit_columns(ws1)

    ws2 = wb.create_sheet("2_分部分项跨单体明细")
    headers = ["项目名称", "专业", "单位", "汇总工程量", "汇总合价(元)"] + [f"{mn}(元)" for mn in monomer_names]
    ws2.append(headers)
    _style_header_row(ws2, 1, len(headers), fill_hex="0369A1")
    for it in sorted_items:
        row = [it["name"], it["specialty"], it["unit"], it["total_qty"], it["total_amount"]]
        for mn in monomer_names:
            row.append(it["monomers"].get(mn, 0.0))
        ws2.append(row)
    _auto_fit_columns(ws2)
    wb.save(str(out_path))

    area = float(building_area or 0.0)
    unit_cost = round(grand_total / area, 2) if area > 0 else 0.0

    _log_run(
        "P2_RPA_MERGE",
        f"多单体汇总：{project_name}",
        f"合并 {len(monomer_summaries)} 个单体共 {len(sorted_items)} 项，总造价 ¥{grand_total:,.2f}",
        output_file=str(out_path)
    )

    return {
        "status": "success",
        "project_name": project_name,
        "monomer_count": len(monomer_summaries),
        "merged_item_count": len(sorted_items),
        "grand_total": round(grand_total, 2),
        "unit_cost": unit_cost,
        "monomer_summaries": monomer_summaries,
        "top_items": sorted_items[:50],
        "excel_path": str(out_path),
        "excel_name": out_path.name
    }


def run_job_substep(job_id: int, substep_id: str = "S1.1", force: bool = False, force_win_cad: bool = False):
    """独立触发已开放微步。当前开放 S1.1 与 S1.2，严禁跳到 S1.3 及以后。"""
    _sys.path.insert(0, str(_COST_STUDIO_DIR))
    import s1_substep_engine
    order = s1_substep_engine.S1_ORDER
    frontier = s1_substep_engine.ACTIVE_FRONTIER
    if substep_id not in order or order.index(substep_id) > order.index(frontier):
        return {
            "status": "blocked",
            "message": f"微步 {substep_id} 尚未验收开放，目前只允许执行到 {frontier}！",
            "active_frontier": frontier,
        }
    conn = _get_conn()
    try:
        row = conn.execute("SELECT * FROM budget_ai_rpa_jobs WHERE id = ?", (int(job_id),)).fetchone()
        if not row:
            return {"status": "error", "message": f"未找到任务 #{job_id}"}
        job = dict(row)
    finally:
        conn.close()

    src_folder = job.get("source_folder") or ""
    cfg = {}
    try:
        cfg = json.loads(job.get("config_json") or "{}")
    except Exception:
        cfg = {}

    # 标记运行中状态与 running_on，更新 last_run_at 防止僵尸自愈误杀
    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cfg["running_on"] = "mac_s1"
    conn = _get_conn()
    try:
        conn.execute(
            "UPDATE budget_ai_rpa_jobs SET status='running', last_run_at=?, config_json=? WHERE id=?",
            (now_iso, json.dumps(cfg, ensure_ascii=False), int(job_id))
        )
        conn.commit()
    finally:
        conn.close()

    try:
        s1_res = s1_substep_engine.run_s1_substeps(
            source_folder=src_folder,
            force=bool(force),
            job_id=int(job_id),
            out_dir=job.get("output_folder") or "",
            pricing_profile=cfg.get("pricing_profile"),
            job_name=job.get("job_name") or "",
            stop_after=substep_id,
            force_win_cad=bool(force_win_cad),
        )
        _deliv = s1_res.get("deliverables") or {}
        if substep_id == "S1.2":
            saved = [p for p in (
                _deliv.get("s1_2_excel_path"),
                _deliv.get("s1_2_word_path"),
                _deliv.get("excel_path"),
                _deliv.get("word_path"),
            ) if p]
        elif substep_id == "S1.3":
            saved = [p for p in (
                _deliv.get("s1_3_excel_path"),
                _deliv.get("s1_2_excel_path"),
                _deliv.get("s1_2_word_path"),
                _deliv.get("excel_path"),
                _deliv.get("word_path"),
            ) if p]
        elif substep_id == "S1.4":
            saved = [p for p in (
                _deliv.get("s1_4_excel_path"),
                _deliv.get("s1_3_excel_path"),
                _deliv.get("s1_2_excel_path"),
                _deliv.get("s1_2_word_path"),
                _deliv.get("excel_path"),
                _deliv.get("word_path"),
            ) if p]
        elif substep_id == "S1.5":
            saved = [p for p in (
                _deliv.get("s1_5_excel_path"),
                _deliv.get("s1_4_excel_path"),
                _deliv.get("s1_3_excel_path"),
                _deliv.get("s1_2_excel_path"),
                _deliv.get("s1_2_word_path"),
                _deliv.get("excel_path"),
                _deliv.get("word_path"),
            ) if p]
        elif substep_id == "S1.6":
            saved = [p for p in (
                _deliv.get("s1_6_excel_path"),
                _deliv.get("s1_5_excel_path"),
                _deliv.get("s1_4_excel_path"),
                _deliv.get("s1_3_excel_path"),
                _deliv.get("s1_2_excel_path"),
                _deliv.get("s1_2_word_path"),
                _deliv.get("excel_path"),
                _deliv.get("word_path"),
            ) if p]
        elif substep_id == "S1.7":
            saved = [p for p in (
                _deliv.get("s1_7_excel_path"),
                _deliv.get("s1_6_excel_path"),
                _deliv.get("s1_5_excel_path"),
                _deliv.get("s1_4_excel_path"),
                _deliv.get("s1_3_excel_path"),
                _deliv.get("s1_2_excel_path"),
                _deliv.get("s1_2_word_path"),
                _deliv.get("excel_path"),
                _deliv.get("word_path"),
            ) if p]
        elif substep_id == "S1.8":
            saved = [p for p in (
                _deliv.get("s1_8_excel_path"),
                _deliv.get("s1_7_excel_path"),
                _deliv.get("s1_6_excel_path"),
                _deliv.get("s1_5_excel_path"),
                _deliv.get("s1_4_excel_path"),
                _deliv.get("s1_3_excel_path"),
                _deliv.get("s1_2_excel_path"),
                _deliv.get("s1_2_word_path"),
                _deliv.get("excel_path"),
                _deliv.get("word_path"),
            ) if p]
        else:
            saved = [p for p in (
                _deliv.get("excel_path"),
                _deliv.get("word_path"),
                s1_res.get("s1_1_inventory_path"),
            ) if p]
        msg = (s1_res.get("sub_steps") or {}).get(substep_id, {}).get("detail") or f"{substep_id} 已执行"
        rep = record_worker_step_report(
            job_id=int(job_id),
            step_id="S1",
            worker_status="done",
            worker_message=msg,
            saved_files=saved,
            telemetry=dict(s1_res.get("telemetry") or {}),
        )
        _sub_ok = bool((s1_res.get("sub_steps") or {}).get(substep_id, {}).get("passed"))
        _sub_prescriptions = []
        if not _sub_ok:
            _sub_prescriptions = attach_manual_prescriptions(
                job.get("software", "") or "GTJ2026", substep_id, msg, []
            )
        return {
            "status": "success" if _sub_ok else "blocked",
            "job_id": int(job_id),
            "substep_id": substep_id,
            "substep_result": (s1_res.get("sub_steps") or {}).get(substep_id, {}),
            "deliverables": s1_res.get("deliverables") or {},
            "project_output_root": s1_res.get("project_output_root"),
            "gate": rep.get("gate"),
            "manual_prescriptions": _sub_prescriptions,
            "message": msg,
        }
    finally:
        # 执行完毕后清除 running_on 标记并刷新 last_run_at
        fin_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            conn = _get_conn()
            try:
                row = conn.execute("SELECT config_json FROM budget_ai_rpa_jobs WHERE id=?", (int(job_id),)).fetchone()
                _c = {}
                if row:
                    try:
                        _c = json.loads(row["config_json"] or "{}")
                    except Exception:
                        pass
                _c.pop("running_on", None)
                conn.execute(
                    "UPDATE budget_ai_rpa_jobs SET last_run_at=?, config_json=? WHERE id=?",
                    (fin_iso, json.dumps(_c, ensure_ascii=False), int(job_id))
                )
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass


def update_job_output_folder(job_id: int, output_folder: str):
    """更新任务指定的工程总文件夹路径。"""
    out_dir = str(output_folder or "").strip()
    if not out_dir:
        return {"status": "error", "message": "output_folder 不能为空"}
    conn = _get_conn()
    try:
        row = conn.execute("SELECT config_json FROM budget_ai_rpa_jobs WHERE id = ?", (int(job_id),)).fetchone()
        if not row:
            return {"status": "error", "message": f"未找到任务 #{job_id}"}
        cfg = json.loads(row[0]) if (row and row[0]) else {}
        cfg["project_output_root"] = out_dir
        conn.execute(
            "UPDATE budget_ai_rpa_jobs SET output_folder = ?, config_json = ? WHERE id = ?",
            (out_dir, json.dumps(cfg, ensure_ascii=False), int(job_id)),
        )
        conn.commit()
        return {"status": "success", "job_id": int(job_id), "output_folder": out_dir}
    finally:
        conn.close()


def get_job_s1_deliverables(job_id: int):
    """获取任务 S1 成果汇总指标、目录核对统计与下载链接。"""
    conn = _get_conn()
    try:
        row = conn.execute("SELECT * FROM budget_ai_rpa_jobs WHERE id = ?", (int(job_id),)).fetchone()
        if not row:
            return {"status": "error", "message": f"未找到任务 #{job_id}"}
        job = dict(row)
    finally:
        conn.close()

    cfg = {}
    try:
        cfg = json.loads(job.get("config_json") or "{}")
    except Exception:
        cfg = {}

    deliv = cfg.get("s1_deliverables") or {}
    out_root = job.get("output_folder") or cfg.get("project_output_root") or ""
    s1_1_dir = deliv.get("s1_1_dir") or (str(Path(out_root) / "S1_整理图纸与看图审图" / "S1.1_清标与造价数据提取") if out_root else "")

    excel_p = Path(deliv.get("excel_path") or (Path(s1_1_dir) / "图纸梳理及造价相关数据提取表.xlsx" if s1_1_dir else ""))
    word_p = Path(deliv.get("word_path") or (Path(s1_1_dir) / "图纸会审与造价答疑问题记录.docx" if s1_1_dir else ""))
    spec_p = Path(deliv.get("spec_path") or (Path(s1_1_dir) / "project_spec.json" if s1_1_dir else ""))
    inv_p = Path(deliv.get("inventory_path") or (Path(s1_1_dir) / "s1_1_inventory.json" if s1_1_dir else ""))

    inv_data = {}
    if inv_p.is_file():
        try:
            inv_data = json.loads(inv_p.read_text(encoding="utf-8"))
        except Exception:
            pass

    spec_data = cfg.get("project_spec") or {}
    hd_pdfs = _reconcile_live_hd_pdfs(s1_1_dir, spec_data.get("hd_pdfs") or [], inv_data=inv_data)
    hd_pdfs_raw = spec_data.get("hd_pdfs_raw") or []
    split_summary = spec_data.get("hd_pdfs_split_summary") or inv_data.get("hd_pdfs_split_summary") or deliv.get("hd_pdfs_split_summary") or {}
    valid_n = inv_data.get("valid_dwg_count") or deliv.get("valid_dwg_count") or 0
    pdf_n = len(hd_pdfs)
    split_count = int(split_summary.get("split_from_composite_count") or 0)
    raw_n = len(hd_pdfs_raw) if hd_pdfs_raw else (deliv.get("raw_pdfs_count") or (pdf_n if split_count == 0 else valid_n))
    raw_pct = " 100%" if (valid_n and raw_n == valid_n) else (f" {int(raw_n * 100 / valid_n)}%" if valid_n else "")
    if split_count > 0:
        hd_pdfs_coverage = f"已拆 {pdf_n} 张单图（原图 {raw_n}/{valid_n}{raw_pct}）"
    else:
        hd_pdfs_coverage = f"{raw_n}/{valid_n}{raw_pct}"

    return {
        "status": "success",
        "job_id": int(job_id),
        "job_name": job.get("job_name"),
        "project_output_root": out_root,
        "s1_1_dir": s1_1_dir,
        "valid_dwg_count": valid_n,
        "hd_pdfs_count": pdf_n,
        "raw_pdfs_count": raw_n,
        "hd_pdfs_split_summary": split_summary,
        "hd_pdfs_coverage": hd_pdfs_coverage,
        "hd_pdfs": hd_pdfs,
        "excel": {
            "path": str(excel_p),
            "name": excel_p.name,
            "exists": excel_p.is_file(),
            "size_kb": round(excel_p.stat().st_size / 1024.0, 1) if excel_p.is_file() else 0.0,
            "sheet_count": deliv.get("excel_sheet_count") or 10,
            "summary": deliv.get("excel_summary") or "10 张 GTJ 算量专项表 · 含全套图纸逐图说明/备注与原文依据",
            "download_url": f"/api/budget/ai_eff/rpa_jobs/{job_id}/download_artifact?kind=excel",
        },
        "word": {
            "path": str(word_p),
            "name": word_p.name,
            "exists": word_p.is_file(),
            "size_kb": round(word_p.stat().st_size / 1024.0, 1) if word_p.is_file() else 0.0,
            "issues_count": deliv.get("issues_count") or 0,
            "summary": deliv.get("word_summary") or f"共检出 {deliv.get('issues_count', 0)} 项造价与算量待答疑问题（含图纸齐全性、设计说明矛盾、二构砂浆待明确等）",
            "download_url": f"/api/budget/ai_eff/rpa_jobs/{job_id}/download_artifact?kind=word",
        },
        "spec": {
            "path": str(spec_p),
            "name": spec_p.name,
            "exists": spec_p.is_file(),
            "download_url": f"/api/budget/ai_eff/rpa_jobs/{job_id}/download_artifact?kind=spec",
        },
        "inventory": {
            "path": str(inv_p),
            "name": inv_p.name,
            "exists": inv_p.is_file(),
            "download_url": f"/api/budget/ai_eff/rpa_jobs/{job_id}/download_artifact?kind=inventory",
        },
        "catalog_summary": inv_data.get("catalog_summary") or deliv.get("catalog_summary") or {},
        "issues_count": deliv.get("issues_count") or 0,
        "hd_pdfs_sample": hd_pdfs,
        "s1_2": _s1_2_deliverable_view(job_id, out_root, deliv),
        "s1_3": _s1_3_deliverable_view(job_id, out_root, deliv),
        "s1_4": _s1_4_deliverable_view(job_id, out_root, deliv),
        "s1_5": _s1_5_deliverable_view(job_id, out_root, deliv),
        "s1_6": _s1_6_deliverable_view(job_id, out_root, deliv),
        "s1_7": _s1_7_deliverable_view(job_id, out_root, deliv),
        "s1_8": _s1_8_deliverable_view(job_id, out_root, deliv),
    }


def _s1_8_deliverable_view(job_id: int, out_root: str, deliv: dict) -> dict:
    """S1.8 1:1 比例几何验证状态、核心指标与 Excel 绝对路径。不返回 JSON 下载入口。"""
    s1_8_dir = deliv.get("s1_8_dir") or (
        str(Path(out_root) / "S1_整理图纸与看图审图" / "S1.8_图纸1比1比例几何验证") if out_root else ""
    )
    excel_p = Path(deliv.get("s1_8_excel_path") or (Path(s1_8_dir) / "S1.8_图纸1比1比例几何验证与异常标注台账.xlsx" if s1_8_dir else ""))
    pct_1to1 = float(deliv.get("s1_8_overall_1to1_pct") or 0.0)
    all_key_pct = float(deliv.get("s1_8_all_key_1to1_pct") or 0.0)
    valid_dims = int(deliv.get("s1_8_overall_valid_dims") or 0)
    non_1to1_cnt = int(deliv.get("s1_8_non_1to1_warning_count") or 0)
    override_cnt = int(deliv.get("s1_8_total_override_count") or 0)
    anchor_status = str(deliv.get("s1_8_anchor_status") or "-")
    key_cnt = int(deliv.get("s1_8_key_drawings_count") or 0)

    if valid_dims == 0 and s1_8_dir:
        js = Path(s1_8_dir) / "s1_8_scale_verification.json"
        if js.is_file():
            try:
                js_data = json.loads(js.read_text(encoding="utf-8"))
                pct_1to1 = float(js_data.get("overall_1to1_pct") or pct_1to1)
                all_key_pct = float(js_data.get("all_key_1to1_pct") or all_key_pct)
                valid_dims = int(js_data.get("overall_valid_dims") or valid_dims)
                non_1to1_cnt = int(js_data.get("non_1to1_warning_count") or non_1to1_cnt)
                override_cnt = int(js_data.get("total_override_count") or override_cnt)
                anchor_status = str(js_data.get("anchor_1to1_status") or anchor_status)
                key_cnt = int(js_data.get("key_drawings_count") or key_cnt)
            except Exception:
                pass

    ready = excel_p.is_file() and excel_p.stat().st_size > 5120
    summary = deliv.get("s1_8_summary") or (
        f"S1.8 1:1 比例几何验证完成 · 主力平面 1:1 命中率 {pct_1to1}% · 全量关键图 {key_cnt} 张 · 标注样本 {valid_dims:,} 条 · 非 1:1 预警 {non_1to1_cnt} 张 · 改字不改图 {override_cnt:,} 条" if ready else ""
    )
    return {
        "status": "done" if ready else "pending",
        "dir": s1_8_dir,
        "summary": summary,
        "overall_1to1_pct": pct_1to1,
        "all_key_1to1_pct": all_key_pct,
        "overall_valid_dims": valid_dims,
        "non_1to1_warning_count": non_1to1_cnt,
        "total_override_count": override_cnt,
        "anchor_status": anchor_status,
        "key_drawings_count": key_cnt,
        "elapsed_sec": deliv.get("s1_8_elapsed_sec"),
        "excel": {
            "path": str(excel_p) if str(excel_p) else "",
            "name": "S1.8_图纸1比1比例几何验证与异常标注台账.xlsx",
            "exists": excel_p.is_file(),
            "size_kb": round(excel_p.stat().st_size / 1024.0, 1) if excel_p.is_file() else 0.0,
            "summary": deliv.get("s1_8_excel_summary") or "3 张表 · 逐图1比1比例几何验证总表、非1比1缩放图与GTJ导图比例修正指南、改字不改图异常标注抽样台账",
            "download_url": f"/api/budget/ai_eff/rpa_jobs/{job_id}/download_artifact?kind=s18_excel",
            "preview_url": f"/api/budget/ai_eff/rpa_jobs/{job_id}/preview_artifact?kind=s18_excel",
        },
    }


def _s1_7_deliverable_view(job_id: int, out_root: str, deliv: dict) -> dict:
    """S1.7 门窗表与关键图纸选定状态、核心指标与 Excel 绝对路径。不返回 JSON 下载入口。"""
    s1_7_dir = deliv.get("s1_7_dir") or (
        str(Path(out_root) / "S1_整理图纸与看图审图" / "S1.7_门窗表与关键图纸选定") if out_root else ""
    )
    excel_p = Path(deliv.get("s1_7_excel_path") or (Path(s1_7_dir) / "S1.7_门窗表与GTJ关键导图清单.xlsx" if s1_7_dir else ""))
    dw_cnt = int(deliv.get("s1_7_doors_windows_count") or 0)
    key_cnt = int(deliv.get("s1_7_key_drawings_count") or 0)
    anchor_str = str(deliv.get("s1_7_ground_floor_anchor") or "")
    stage_counts = deliv.get("s1_7_stage_drawing_counts") or {}

    if (dw_cnt == 0 or key_cnt == 0) and s1_7_dir:
        js = Path(s1_7_dir) / "s1_7_doors_key_drawings.json"
        if js.is_file():
            try:
                js_data = json.loads(js.read_text(encoding="utf-8"))
                dw_cnt = int(js_data.get("doors_windows_count") or dw_cnt)
                key_cnt = int(js_data.get("key_drawings_count") or key_cnt)
                anchor_str = str(js_data.get("ground_floor_anchor", {}).get("summary") or anchor_str)
                stage_counts = js_data.get("stage_drawing_counts") or stage_counts
            except Exception:
                pass

    ready = excel_p.is_file() and excel_p.stat().st_size > 5120
    s3_n = stage_counts.get("S3_基础", 0)
    s4_n = stage_counts.get("S4_主体", 0)
    s5_n = stage_counts.get("S5_二构", 0)
    summary = deliv.get("s1_7_summary") or (
        f"S1.7 门窗表与关键图纸选定完成 · 门窗品种 {dw_cnt} 种 · 关键导图 {key_cnt} 张（S3:{s3_n} · S4:{s4_n} · S5:{s5_n}）" if ready else ""
    )
    return {
        "status": "done" if ready else "pending",
        "dir": s1_7_dir,
        "summary": summary,
        "doors_windows_count": dw_cnt,
        "key_drawings_count": key_cnt,
        "ground_floor_anchor": anchor_str,
        "stage_drawing_counts": stage_counts,
        "elapsed_sec": deliv.get("s1_7_elapsed_sec"),
        "excel": {
            "path": str(excel_p) if str(excel_p) else "",
            "name": "S1.7_门窗表与GTJ关键导图清单.xlsx",
            "exists": excel_p.is_file(),
            "size_kb": round(excel_p.stat().st_size / 1024.0, 1) if excel_p.is_file() else 0.0,
            "summary": deliv.get("s1_7_excel_summary") or "3 张表 · GTJ门窗表1比1录入清单、GTJ关键导图队列与首层基准图、门窗表原始解析证据台账",
            "download_url": f"/api/budget/ai_eff/rpa_jobs/{job_id}/download_artifact?kind=s17_excel",
        },
    }


def _s1_6_deliverable_view(job_id: int, out_root: str, deliv: dict) -> dict:
    """S1.6 逐层砼/砂浆强度矩阵状态、核心指标与 Excel 绝对路径。不返回 JSON 下载入口。"""
    s1_6_dir = deliv.get("s1_6_dir") or (
        str(Path(out_root) / "S1_整理图纸与看图审图" / "S1.6_逐层砼与砂浆强度矩阵") if out_root else ""
    )
    excel_p = Path(deliv.get("s1_6_excel_path") or (Path(s1_6_dir) / "S1.6_逐层砼砂浆强度与保护层矩阵表.xlsx" if s1_6_dir else ""))
    rows_cnt = int(deliv.get("s1_6_floor_rows_count") or 0)
    col_summary = str(deliv.get("s1_6_column_grades_summary") or "")
    beam_summary = str(deliv.get("s1_6_beam_slab_grades_summary") or "")

    if (rows_cnt == 0 or not col_summary) and s1_6_dir:
        js = Path(s1_6_dir) / "s1_6_concrete_matrix.json"
        if js.is_file():
            try:
                js_data = json.loads(js.read_text(encoding="utf-8"))
                rows_cnt = int(js_data.get("floor_rows_count") or rows_cnt)
                col_summary = str(js_data.get("column_grades_summary") or col_summary)
                beam_summary = str(js_data.get("beam_slab_grades_summary") or beam_summary)
                if not deliv.get("s1_6_foundation_grade"):
                    deliv["s1_6_foundation_grade"] = js_data.get("foundation_grade")
                if not deliv.get("s1_6_cushion_grade"):
                    deliv["s1_6_cushion_grade"] = js_data.get("cushion_grade")
                if not deliv.get("s1_6_secondary_concrete_grade"):
                    deliv["s1_6_secondary_concrete_grade"] = js_data.get("secondary_concrete_grade")
                if not deliv.get("s1_6_waterproof_grade"):
                    deliv["s1_6_waterproof_grade"] = js_data.get("waterproof_grade")
                if not deliv.get("s1_6_mortar_summary"):
                    deliv["s1_6_mortar_summary"] = js_data.get("mortar_summary")
                if not deliv.get("s1_6_cover_summary"):
                    deliv["s1_6_cover_summary"] = js_data.get("cover_summary")
                if not deliv.get("s1_6_node_core_alert_count"):
                    deliv["s1_6_node_core_alert_count"] = js_data.get("node_core_alert_count")
            except Exception:
                pass

    ready = excel_p.is_file() and excel_p.stat().st_size > 5120
    summary = deliv.get("s1_6_summary") or (
        f"S1.6 逐层砼/砂浆强度矩阵完成 · 共 {rows_cnt} 行 · 柱【{col_summary}】· 梁【{beam_summary}】" if ready else ""
    )
    return {
        "status": "done" if ready else "pending",
        "dir": s1_6_dir,
        "summary": summary,
        "floor_rows_count": rows_cnt,
        "column_grades_summary": col_summary,
        "beam_slab_grades_summary": beam_summary,
        "foundation_grade": deliv.get("s1_6_foundation_grade", ""),
        "cushion_grade": deliv.get("s1_6_cushion_grade", ""),
        "secondary_concrete_grade": deliv.get("s1_6_secondary_concrete_grade", ""),
        "waterproof_grade": deliv.get("s1_6_waterproof_grade", ""),
        "mortar_summary": deliv.get("s1_6_mortar_summary", ""),
        "cover_summary": deliv.get("s1_6_cover_summary", ""),
        "node_core_alert_count": deliv.get("s1_6_node_core_alert_count", 0),
        "elapsed_sec": deliv.get("s1_6_elapsed_sec"),
        "excel": {
            "path": str(excel_p) if str(excel_p) else "",
            "name": "S1.6_逐层砼砂浆强度与保护层矩阵表.xlsx",
            "exists": excel_p.is_file(),
            "size_kb": round(excel_p.stat().st_size / 1024.0, 1) if excel_p.is_file() else 0.0,
            "summary": deliv.get("s1_6_excel_summary") or "3 张表 · GTJ逐层砼与砂浆1比1矩阵、保护层厚度与抗渗砂浆专项汇总、多源砼砂浆保护层原始证据台账",
            "download_url": f"/api/budget/ai_eff/rpa_jobs/{job_id}/download_artifact?kind=s16_excel",
        },
    }


def _s1_5_deliverable_view(job_id: int, out_root: str, deliv: dict) -> dict:
    """S1.5 标高与楼层表状态、闭合指标与 Excel 绝对路径。不返回 JSON 下载入口。"""
    s1_5_dir = deliv.get("s1_5_dir") or (
        str(Path(out_root) / "S1_整理图纸与看图审图" / "S1.5_标高与楼层表重建") if out_root else ""
    )
    excel_p = Path(deliv.get("s1_5_excel_path") or (Path(s1_5_dir) / "S1.5_楼层标高闭合与GTJ楼层设置录入表.xlsx" if s1_5_dir else ""))
    floor_cnt = int(deliv.get("s1_5_floor_count") or 0)
    closure_st = str(deliv.get("s1_5_closure_status") or "")
    closure_err = float(deliv.get("s1_5_closure_error_mm") or 0.0)

    if (floor_cnt == 0 or not closure_st) and s1_5_dir:
        js = Path(s1_5_dir) / "s1_5_floor_table.json"
        if js.is_file():
            try:
                js_data = json.loads(js.read_text(encoding="utf-8"))
                floor_cnt = int(js_data.get("floor_count") or floor_cnt)
                closure_st = str(js_data.get("closure_status") or closure_st)
                closure_err = float(js_data.get("closure_error_mm") or closure_err)
                if not deliv.get("s1_5_above_ground_floors"):
                    deliv["s1_5_above_ground_floors"] = js_data.get("above_ground_floors")
                if not deliv.get("s1_5_underground_floors"):
                    deliv["s1_5_underground_floors"] = js_data.get("underground_floors")
                if not deliv.get("s1_5_penthouse_count"):
                    deliv["s1_5_penthouse_count"] = js_data.get("penthouse_count")
                if not deliv.get("s1_5_above_ground_sum_m"):
                    deliv["s1_5_above_ground_sum_m"] = js_data.get("above_ground_sum_m")
                if not deliv.get("s1_5_eave_height_m"):
                    deliv["s1_5_eave_height_m"] = js_data.get("eave_height_m")
                if not deliv.get("s1_5_indoor_outdoor_diff_m"):
                    deliv["s1_5_indoor_outdoor_diff_m"] = js_data.get("indoor_outdoor_diff_m")
                if not deliv.get("s1_5_default_arch_struct_diff_mm"):
                    deliv["s1_5_default_arch_struct_diff_mm"] = js_data.get("default_arch_struct_diff_mm")
                if not deliv.get("s1_5_high_formwork_count"):
                    deliv["s1_5_high_formwork_count"] = js_data.get("high_formwork_count")
            except Exception:
                pass

    ready = excel_p.is_file() and excel_p.stat().st_size > 5120
    summary = deliv.get("s1_5_summary") or (
        f"S1.5 标高与楼层表完成 · 共 {floor_cnt} 层 · 误差 {closure_err}mm ({closure_st})" if ready else ""
    )
    return {
        "status": "done" if ready else "pending",
        "dir": s1_5_dir,
        "summary": summary,
        "floor_count": floor_cnt,
        "above_ground_floors": deliv.get("s1_5_above_ground_floors", 0),
        "underground_floors": deliv.get("s1_5_underground_floors", 0),
        "penthouse_count": deliv.get("s1_5_penthouse_count", 0),
        "above_ground_sum_m": deliv.get("s1_5_above_ground_sum_m", 0.0),
        "eave_height_m": deliv.get("s1_5_eave_height_m", 0.0),
        "indoor_outdoor_diff_m": deliv.get("s1_5_indoor_outdoor_diff_m", 0.0),
        "closure_error_mm": closure_err,
        "closure_status": closure_st,
        "default_arch_struct_diff_mm": deliv.get("s1_5_default_arch_struct_diff_mm", -50),
        "high_formwork_count": deliv.get("s1_5_high_formwork_count", 0),
        "elapsed_sec": deliv.get("s1_5_elapsed_sec"),
        "excel": {
            "path": str(excel_p) if str(excel_p) else "",
            "name": "S1.5_楼层标高闭合与GTJ楼层设置录入表.xlsx",
            "exists": excel_p.is_file(),
            "size_kb": round(excel_p.stat().st_size / 1024.0, 1) if excel_p.is_file() else 0.0,
            "summary": deliv.get("s1_5_excel_summary") or "3 张表 · GTJ楼层设置1比1录入表、总高闭合与建结高差对账表、多源标高原始证据台账",
            "download_url": f"/api/budget/ai_eff/rpa_jobs/{job_id}/download_artifact?kind=s15_excel",
        },
    }


def _s1_4_deliverable_view(job_id: int, out_root: str, deliv: dict) -> dict:
    """S1.4 状态、必需参数核准与 Excel 绝对路径。不返回 JSON 下载入口。"""
    s1_4_dir = deliv.get("s1_4_dir") or (
        str(Path(out_root) / "S1_整理图纸与看图审图" / "S1.4_总说明矢量直读提参") if out_root else ""
    )
    excel_p = Path(deliv.get("s1_4_excel_path") or (Path(s1_4_dir) / "S1.4_总说明矢量直读与GTJ工程设置前置表.xlsx" if s1_4_dir else ""))
    req_ready = int(deliv.get("s1_4_required_ready") or 0)
    req_tot = int(deliv.get("s1_4_required_total") or 5)
    missing_req = list(deliv.get("s1_4_missing_required") or [])
    key_params = dict(deliv.get("s1_4_key_params") or {})

    if (req_ready == 0 or not key_params) and s1_4_dir:
        js = Path(s1_4_dir) / "s1_4_spec_params.json"
        if js.is_file():
            try:
                js_data = json.loads(js.read_text(encoding="utf-8"))
                req_ready = int(js_data.get("required_ready") or req_ready)
                req_tot = int(js_data.get("required_total") or req_tot)
                missing_req = list(js_data.get("missing_required") or missing_req)
                if not key_params:
                    key_params = dict(js_data.get("key_params") or {})
            except Exception:
                pass

    ready = excel_p.is_file()
    summary = deliv.get("s1_4_summary") or (
        f"S1.4 总说明提参完成 · 必需项 {req_ready}/{req_tot} 齐全" if ready else ""
    )
    return {
        "status": "done" if ready else "pending",
        "dir": s1_4_dir,
        "summary": summary,
        "required_ready": req_ready,
        "required_total": req_tot,
        "missing_required": missing_req,
        "key_params": key_params,
        "elapsed_sec": deliv.get("s1_4_elapsed_sec"),
        "excel": {
            "path": str(excel_p) if str(excel_p) else "",
            "name": "S1.4_总说明矢量直读与GTJ工程设置前置表.xlsx",
            "exists": excel_p.is_file(),
            "size_kb": round(excel_p.stat().st_size / 1024.0, 1) if excel_p.is_file() else 0.0,
            "summary": deliv.get("s1_4_excel_summary") or "3 张表 · GTJ工程设置1对1核心参数表、钢筋连接与锚固搭接规则表、总说明核心原文溯源表",
            "download_url": f"/api/budget/ai_eff/rpa_jobs/{job_id}/download_artifact?kind=s14_excel",
        },
    }


def _s1_3_deliverable_view(job_id: int, out_root: str, deliv: dict) -> dict:
    """S1.3 状态、专业分组覆盖与 Excel 绝对路径。不返回 JSON 下载入口。"""
    s1_3_dir = deliv.get("s1_3_dir") or (
        str(Path(out_root) / "S1_整理图纸与看图审图" / "S1.3_11类图纸专业分拣与导图路由") if out_root else ""
    )
    excel_p = Path(deliv.get("s1_3_excel_path") or (Path(s1_3_dir) / "S1.3_11类图纸专业分拣与导图路由表.xlsx" if s1_3_dir else ""))
    cov = int(deliv.get("s1_3_groups_covered") or 0)
    tot = int(deliv.get("s1_3_groups_total") or 11)
    gtj_n = int(deliv.get("s1_3_gtj_import_count") or 0)
    ex_n = int(deliv.get("s1_3_excluded_count") or 0)
    missing_req = list(deliv.get("s1_3_missing_required") or [])
    if (cov == 0 or gtj_n == 0) and s1_3_dir:
        js = Path(s1_3_dir) / "s1_3_classification.json"
        if js.is_file():
            try:
                js_data = json.loads(js.read_text(encoding="utf-8"))
                js_sum = js_data.get("summary") or {}
                cov = int(js_sum.get("groups_covered_count") or cov)
                tot = int(js_sum.get("groups_total_count") or tot)
                gtj_n = int(js_sum.get("gtj_import_count") or gtj_n)
                ex_n = int(js_sum.get("excluded_count") or ex_n)
                missing_req = list(js_sum.get("missing_required_groups") or missing_req)
            except Exception:
                pass

    ready = excel_p.is_file()
    summary = deliv.get("s1_3_summary") or (
        f"S1.3 专业分拣完成 · 11类覆盖 {cov}/{tot} 组 · GTJ拟导图 {gtj_n} 份 · 隔离 {ex_n} 份" if ready else ""
    )
    return {
        "status": "done" if ready else "pending",
        "dir": s1_3_dir,
        "summary": summary,
        "groups_covered": cov,
        "groups_total": tot,
        "gtj_import_count": gtj_n,
        "excluded_count": ex_n,
        "missing_required": missing_req,
        "elapsed_sec": deliv.get("s1_3_elapsed_sec"),
        "excel": {
            "path": str(excel_p) if str(excel_p) else "",
            "name": "S1.3_11类图纸专业分拣与导图路由表.xlsx",
            "exists": excel_p.is_file(),
            "size_kb": round(excel_p.stat().st_size / 1024.0, 1) if excel_p.is_file() else 0.0,
            "summary": deliv.get("s1_3_excel_summary") or "4 张表 · 11类分组统计与门禁矩阵、逐图分拣与GTJ导图路由、合图子图框索引、非GTJ隔离表",
            "download_url": f"/api/budget/ai_eff/rpa_jobs/{job_id}/download_artifact?kind=s13_excel",
        },
    }


def _s1_2_deliverable_view(job_id: int, out_root: str, deliv: dict) -> dict:
    """S1.2 状态、分级计数与 Excel/Word 绝对路径。不返回 JSON 下载入口。"""
    s1_2_dir = deliv.get("s1_2_dir") or (
        str(Path(out_root) / "S1_整理图纸与看图审图" / "S1.2_跨图深度审图与矛盾诊断") if out_root else ""
    )
    excel_p = Path(deliv.get("s1_2_excel_path") or (Path(s1_2_dir) / "跨图深度审图与矛盾缺漏诊断表.xlsx" if s1_2_dir else ""))
    word_p = Path(deliv.get("s1_2_word_path") or (Path(s1_2_dir) / "图纸会审与跨图矛盾专项答疑函.docx" if s1_2_dir else ""))
    counts = deliv.get("s1_2_counts") if isinstance(deliv.get("s1_2_counts"), dict) else {}
    if not counts and s1_2_dir:
        js = Path(s1_2_dir) / "s1_2_audit_result.json"
        if js.is_file():
            try:
                counts = (json.loads(js.read_text(encoding="utf-8")).get("summary") or {})
            except Exception:
                counts = {}
    p0, p1, p2 = int(counts.get("P0") or 0), int(counts.get("P1") or 0), int(counts.get("P2") or 0)
    ready = excel_p.is_file() and word_p.is_file()
    summary = deliv.get("s1_2_summary") or (
        f"S1.2 跨图审图完成 · P0阻断 {p0} 项 · P1冲突 {p1} 项 · P2提示 {p2} 项" if ready else ""
    )
    return {
        "status": "done" if ready else "pending",
        "dir": s1_2_dir,
        "summary": summary,
        "counts": {"P0": p0, "P1": p1, "P2": p2},
        "elapsed_sec": deliv.get("s1_2_elapsed_sec"),
        "excel": {
            "path": str(excel_p) if str(excel_p) else "",
            "name": "跨图深度审图与矛盾缺漏诊断表.xlsx",
            "exists": excel_p.is_file(),
            "size_kb": round(excel_p.stat().st_size / 1024.0, 1) if excel_p.is_file() else 0.0,
            "summary": deliv.get("s1_2_excel_summary") or "6 张跨图审图表 · 总说明冲突、标高闭合、门窗闭环、楼层覆盖与 GTJ 缺漏",
            "download_url": f"/api/budget/ai_eff/rpa_jobs/{job_id}/download_artifact?kind=s12_excel",
        },
        "word": {
            "path": str(word_p) if str(word_p) else "",
            "name": "图纸会审与跨图矛盾专项答疑函.docx",
            "exists": word_p.is_file(),
            "size_kb": round(word_p.stat().st_size / 1024.0, 1) if word_p.is_file() else 0.0,
            "summary": deliv.get("s1_2_word_summary") or "图纸会审专项答疑函 · 含 P0/P1/P2 分级、原文依据与设计院/甲方签字栏",
            "download_url": f"/api/budget/ai_eff/rpa_jobs/{job_id}/download_artifact?kind=s12_word",
        },
    }


_ARTIFACT_FILENAMES = {
    "excel": "图纸梳理及造价相关数据提取表.xlsx",
    "word": "图纸会审与造价答疑问题记录.docx",
    "spec": "project_spec.json",
    "inventory": "s1_1_inventory.json",
    "s12_excel": "跨图深度审图与矛盾缺漏诊断表.xlsx",
    "s12_word": "图纸会审与跨图矛盾专项答疑函.docx",
    "s13_excel": "S1.3_11类图纸专业分拣与导图路由表.xlsx",
    "s14_excel": "S1.4_总说明矢量直读与GTJ工程设置前置表.xlsx",
    "s15_excel": "S1.5_楼层标高闭合与GTJ楼层设置录入表.xlsx",
    "s16_excel": "S1.6_逐层砼砂浆强度与保护层矩阵表.xlsx",
    "s17_excel": "S1.7_门窗表与GTJ关键导图清单.xlsx",
    "s18_excel": "S1.8_图纸1比1比例几何验证与异常标注台账.xlsx",
}
_ARTIFACT_PATH_KEYS = {
    "excel": "excel_path",
    "word": "word_path",
    "spec": "spec_path",
    "inventory": "inventory_path",
    "s12_excel": "s1_2_excel_path",
    "s12_word": "s1_2_word_path",
    "s13_excel": "s1_3_excel_path",
    "s14_excel": "s1_4_excel_path",
    "s15_excel": "s1_5_excel_path",
    "s16_excel": "s1_6_excel_path",
    "s17_excel": "s1_7_excel_path",
    "s18_excel": "s1_8_excel_path",
}


def _job_artifact_target(job_id: int, kind: str):
    """定位任务成果文件。返回 (path, error_response)。"""
    from flask import jsonify
    kind = str(kind or "").strip().lower()
    if kind not in _ARTIFACT_FILENAMES:
        return None, (jsonify({"status": "error", "message": f"不支持的成果类型：{kind}"}), 400)
    conn = _get_conn()
    try:
        row = conn.execute("SELECT * FROM budget_ai_rpa_jobs WHERE id = ?", (int(job_id),)).fetchone()
        if not row:
            return None, (jsonify({"status": "error", "message": f"未找到任务 #{job_id}"}), 404)
        job = dict(row)
    finally:
        conn.close()

    cfg = {}
    try:
        cfg = json.loads(job.get("config_json") or "{}")
    except Exception:
        cfg = {}

    deliv = cfg.get("s1_deliverables") or {}
    out_root = job.get("output_folder") or cfg.get("project_output_root") or ""
    s1_1_dir = deliv.get("s1_1_dir") or (
        str(Path(out_root) / "S1_整理图纸与看图审图" / "S1.1_清标与造价数据提取") if out_root else ""
    )
    s1_2_dir = deliv.get("s1_2_dir") or (
        str(Path(out_root) / "S1_整理图纸与看图审图" / "S1.2_跨图深度审图与矛盾诊断") if out_root else ""
    )
    s1_3_dir = deliv.get("s1_3_dir") or (
        str(Path(out_root) / "S1_整理图纸与看图审图" / "S1.3_11类图纸专业分拣与导图路由") if out_root else ""
    )
    s1_4_dir = deliv.get("s1_4_dir") or (
        str(Path(out_root) / "S1_整理图纸与看图审图" / "S1.4_总说明矢量直读提参") if out_root else ""
    )
    s1_5_dir = deliv.get("s1_5_dir") or (
        str(Path(out_root) / "S1_整理图纸与看图审图" / "S1.5_标高与楼层表重建") if out_root else ""
    )
    s1_6_dir = deliv.get("s1_6_dir") or (
        str(Path(out_root) / "S1_整理图纸与看图审图" / "S1.6_逐层砼与砂浆强度矩阵") if out_root else ""
    )
    s1_7_dir = deliv.get("s1_7_dir") or (
        str(Path(out_root) / "S1_整理图纸与看图审图" / "S1.7_门窗表与关键图纸选定") if out_root else ""
    )
    s1_8_dir = deliv.get("s1_8_dir") or (
        str(Path(out_root) / "S1_整理图纸与看图审图" / "S1.8_图纸1比1比例几何验证") if out_root else ""
    )
    if kind.startswith("s18_"):
        base_dir = s1_8_dir
    elif kind.startswith("s17_"):
        base_dir = s1_7_dir
    elif kind.startswith("s16_"):
        base_dir = s1_6_dir
    elif kind.startswith("s15_"):
        base_dir = s1_5_dir
    elif kind.startswith("s14_"):
        base_dir = s1_4_dir
    elif kind.startswith("s13_"):
        base_dir = s1_3_dir
    elif kind.startswith("s12_"):
        base_dir = s1_2_dir
    else:
        base_dir = s1_1_dir
    key = _ARTIFACT_PATH_KEYS[kind]
    target_path = Path(deliv.get(key) or (Path(base_dir) / _ARTIFACT_FILENAMES[kind] if base_dir else ""))
    if not str(target_path) or not target_path.is_file():
        return None, (jsonify({"status": "error", "message": f"成果文件尚未生成：{kind}"}), 404)

    resolved_target = target_path.resolve()
    if not is_allowed_source(resolved_target):
        return None, (jsonify({"status": "error", "message": "越界访问被拒绝"}), 403)
    return resolved_target, None


def _preview_cell(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return ""
        return int(value) if value.is_integer() else round(value, 6)
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat(sep=" ", timespec="seconds")
        except Exception:
            return str(value)
    return str(value)


def preview_job_artifact(job_id: int, kind: str):
    """在线预览任务成果：Excel 多表、Word 段落与表格、spec/inventory 格式化 JSON。"""
    from flask import jsonify
    resolved, err = _job_artifact_target(job_id, kind)
    if err:
        return err
    kind = str(kind or "").strip().lower()
    render_kind = {"s12_excel": "excel", "s12_word": "word", "s13_excel": "excel", "s14_excel": "excel", "s15_excel": "excel", "s16_excel": "excel", "s17_excel": "excel", "s18_excel": "excel"}.get(kind, kind)
    try:
        if render_kind == "excel":
            wb = openpyxl.load_workbook(str(resolved), read_only=True, data_only=True)
            sheets = []
            try:
                for ws in wb.worksheets:
                    header = []
                    rows = []
                    truncated = False
                    for i, row in enumerate(ws.iter_rows(values_only=True)):
                        vals = [_preview_cell(c) for c in row]
                        if i == 0:
                            header = vals
                        else:
                            if len(rows) >= 2000:
                                truncated = True
                                break
                            rows.append(vals)
                    sheets.append({
                        "name": ws.title,
                        "header": header,
                        "rows": rows,
                        "row_count": len(rows),
                        "truncated": truncated,
                    })
            finally:
                wb.close()
            return jsonify({
                "status": "success",
                "kind": kind,
                "name": resolved.name,
                "sheets": sheets,
            })
        if render_kind == "word":
            import docx
            document = docx.Document(str(resolved))
            paragraphs = [p.text for p in document.paragraphs if (p.text or "").strip()]
            tables = []
            for table in document.tables:
                trows = []
                for row in table.rows:
                    trows.append([_preview_cell(cell.text) for cell in row.cells])
                if trows:
                    tables.append({"rows": trows})
            title = paragraphs[0] if paragraphs else resolved.stem
            return jsonify({
                "status": "success",
                "kind": kind,
                "name": resolved.name,
                "title": title,
                "paragraphs": paragraphs,
                "tables": tables,
            })
        payload = json.loads(resolved.read_text(encoding="utf-8"))
        return jsonify({
            "status": "success",
            "kind": kind,
            "name": resolved.name,
            "data": payload,
        })
    except Exception as exc:
        return jsonify({"status": "error", "message": f"预览解析失败：{exc}"}), 500


def download_job_artifact(job_id: int, kind: str):
    """安全下载任务专属成果文件。"""
    from flask import send_file
    resolved, err = _job_artifact_target(job_id, kind)
    if err:
        return err
    return send_file(
        str(resolved),
        as_attachment=True,
        download_name=resolved.name,
    )
