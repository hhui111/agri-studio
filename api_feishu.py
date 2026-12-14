import os
import json
import time
import requests
from pathlib import Path

KNOWLEDGEBASE_DIR = Path.home() / ".openclaw" / "workspace" / "knowledgebase"
AGRI_PIPELINE_FINAL_DIR = Path.home() / ".openclaw" / "workspace" / "agri_pipeline" / "final"
MAX_LOCAL_REPORT_BYTES = 2 * 1024 * 1024

def _load_feishu_credential(env_name: str, default: str = "") -> str:
    """动态读取飞书凭证配置，优先环境变量，次选 ~/.agri_studio/keys.json，严禁代码硬编码"""
    val = os.getenv(env_name, "").strip()
    if val:
        return val
    keys_file = Path.home() / ".agri_studio" / "keys.json"
    if keys_file.exists():
        try:
            data = json.loads(keys_file.read_text(encoding="utf-8"))
            candidate = str(data.get(env_name.lower()) or data.get(env_name) or "").strip()
            if candidate:
                return candidate
        except Exception:
            pass
    return default

def _safe_error(exc):
    secret = _load_feishu_credential("FEISHU_APP_SECRET")
    return str(exc).replace(secret or "__NO_SECRET__", "[REDACTED]")[:500]

class LarkAPI:
    def __init__(self, app_id=None, app_secret=None):
        # 优先读取传入凭证，次选环境变量，再回退 ~/.agri_studio/keys.json (P1-16/17)
        self.app_id = app_id or _load_feishu_credential("FEISHU_APP_ID")
        self.app_secret = app_secret or _load_feishu_credential("FEISHU_APP_SECRET")
        self.tenant_access_token = ""
        self.token_expiry = 0

    def _get_tenant_access_token(self):
        if time.time() < self.token_expiry and self.tenant_access_token:
            return self.tenant_access_token

        if not self.app_id or not self.app_secret:
            print("Error fetching Feishu token: missing FEISHU_APP_ID/FEISHU_APP_SECRET")
            return None

        url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
        headers = {"Content-Type": "application/json; charset=utf-8"}
        payload = {"app_id": self.app_id, "app_secret": self.app_secret}

        try:
            resp = requests.post(url, headers=headers, data=json.dumps(payload), timeout=15)
            if resp.status_code != 200:
                raise Exception(f"HTTP status code {resp.status_code}: {resp.text[:500]}")
            data = resp.json()
            if data.get("code") == 0:
                self.tenant_access_token = data.get("tenant_access_token")
                self.token_expiry = time.time() + data.get("expire", 3600) - 60
                return self.tenant_access_token
            else:
                raise Exception(f"Feishu Auth Failed: {data.get('msg')}")
        except Exception as e:
            print(f"Error fetching Feishu token: {e}")
            return None

    def _resolve_space_id_and_parent(self, space_id, parent_node_token=None):
        """
        自动解析 space_id。如果 space_id 看起来是一个 node_token（非数字），
        则调用 get_node 接口解析出真正的 space_id，并将其 node_token 作为 parent_node_token。
        """
        if not space_id:
            return DEFAULT_SPACE_ID, parent_node_token

        space_id_str = str(space_id).strip()
        if space_id_str.isdigit():
            return space_id_str, parent_node_token

        headers = self.get_headers()
        url = f"https://open.feishu.cn/open-apis/wiki/v2/spaces/get_node?token={space_id_str}"
        try:
            resp = requests.get(url, headers=headers, timeout=15)
            if resp.status_code != 200:
                print(f"[Feishu Resolving] HTTP error {resp.status_code} for token resolution: {resp.text[:500]}")
                return space_id_str, parent_node_token

            data = resp.json()
            if data.get("code") == 0:
                node = data.get("data", {}).get("node", {})
                resolved_space_id = node.get("space_id")
                if resolved_space_id:
                    print(f"[Feishu Resolving] Resolved node_token '{space_id_str}' -> space_id '{resolved_space_id}'")
                    resolved_parent = parent_node_token or space_id_str
                    return resolved_space_id, resolved_parent
            else:
                print(f"[Feishu Resolving] Failed to resolve node '{space_id_str}': {data.get('msg')}")
        except Exception as e:
            print(f"[Feishu Resolving] Exception during node resolution: {e}")

        return space_id_str, parent_node_token


    def get_headers(self):
        token = self._get_tenant_access_token()
        if not token:
            raise RuntimeError("FEISHU_AUTH_FAILED: tenant_access_token unavailable")
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=utf-8"
        }

    def list_wiki_nodes(self, space_id, parent_node_token=None):
        """列出知识空间下的所有文档节点"""
        space_id, parent_node_token = self._resolve_space_id_and_parent(space_id, parent_node_token)
        url = f"https://open.feishu.cn/open-apis/wiki/v2/spaces/{space_id}/nodes"
        headers = self.get_headers()
        params = {"page_size": 50}
        if parent_node_token:
            params["parent_node_token"] = parent_node_token
        
        try:
            resp = requests.get(url, headers=headers, params=params, timeout=15)
            if resp.status_code != 200:
                print(f"List Wiki Nodes HTTP Error: {resp.status_code}, response: {resp.text[:500]}")
                return []
            data = resp.json()
            if data.get("code") == 0:
                return data.get("data", {}).get("items", [])
            else:
                print(f"List Wiki Nodes Error: {data.get('msg')}")
                return []
        except json.JSONDecodeError as je:
            print(f"List Wiki Nodes JSON Decode Error: {je}, response content: {resp.text[:1000]}")
            return []
        except Exception as e:
            print(f"Failed to list wiki nodes: {e}")
            return []

    def get_docx_raw_content(self, document_id):
        """获取 Docx 文档的 Raw Markdown 文本"""
        url = f"https://open.feishu.cn/open-apis/docx/v1/documents/{document_id}/raw_content"
        headers = self.get_headers()
        
        try:
            resp = requests.get(url, headers=headers, timeout=15)
            if resp.status_code != 200:
                print(f"Get Docx Content HTTP Error: {resp.status_code}, response: {resp.text[:500]}")
                return f"获取文档内容失败，HTTP 状态码: {resp.status_code}"
            data = resp.json()
            if data.get("code") == 0:
                return data.get("data", {}).get("content", "")
            else:
                print(f"Get Docx Content Error: {data.get('msg')}")
                return f"获取文档内容失败: {data.get('msg')}"
        except json.JSONDecodeError as je:
            print(f"Get Docx Content JSON Decode Error: {je}, response content: {resp.text[:1000]}")
            return f"获取文档内容失败，JSON 解析异常: {je}"
        except Exception as e:
            print(f"Failed to get docx content: {e}")
            return f"获取文档内容异常: {str(e)}"

    def create_wiki_node(self, space_id, title, content_md, parent_node_token=None):
        """在 Wiki 中创建新页面节点并写入内容"""
        space_id, parent_node_token = self._resolve_space_id_and_parent(space_id, parent_node_token)
        headers = self.get_headers()
        
        # 1. 创建文档 (docx)
        url_create_doc = "https://open.feishu.cn/open-apis/docx/v1/documents"
        payload = {"title": title}
        
        try:
            resp = requests.post(url_create_doc, headers=headers, json=payload, timeout=15)
            if resp.status_code != 200:
                return None, f"Create Doc HTTP Error: {resp.status_code}, response: {resp.text[:500]}"
            doc_data = resp.json()
        except json.JSONDecodeError as je:
            return None, f"Create Doc JSON Error: {je}, response: {resp.text[:1000]}"
        except Exception as e:
            return None, f"Create Doc Exception: {str(e)}"
            
        if doc_data.get("code") != 0:
            return None, f"Create Doc Failed: {doc_data.get('msg')}"
        
        doc_token = doc_data["data"]["document"]["document_id"]

        # 2. 写入内容
        if content_md:
            # 2.1 将 Markdown 转换为块数据
            url_convert = "https://open.feishu.cn/open-apis/docx/v1/documents/blocks/convert"
            payload_convert = {
                "content": content_md,
                "content_type": "markdown"
            }
            try:
                resp_conv = requests.post(url_convert, headers=headers, json=payload_convert, timeout=15)
                if resp_conv.status_code == 200:
                    conv_data = resp_conv.json()
                    if conv_data.get("code") == 0:
                        blocks = conv_data["data"]["blocks"]
                        children_to_add = []
                        for block in blocks:
                            new_block = {
                                "block_type": block["block_type"]
                            }
                            type_key = self._get_block_type_key(block["block_type"])
                            if type_key and type_key in block:
                                new_block[type_key] = block[type_key]
                                children_to_add.append(new_block)

                        if children_to_add:
                            # 2.2 批量写入块
                            url_append = f"https://open.feishu.cn/open-apis/docx/v1/documents/{doc_token}/blocks/{doc_token}/children"
                            # 飞书单次限制 50 个块
                            for i in range(0, len(children_to_add), 50):
                                batch = children_to_add[i:i+50]
                                resp_append = requests.post(url_append, headers=headers, json={"children": batch}, timeout=15)
                                if resp_append.status_code != 200:
                                    return None, f"Append Blocks HTTP Error: {resp_append.status_code}, response: {resp_append.text[:500]}"
                                append_data = resp_append.json()
                                if append_data.get("code") != 0:
                                    return None, f"Append Blocks Failed: {append_data.get('msg')}"
                    else:
                        print(f"Convert MD error: {conv_data.get('msg')}")
                else:
                    print(f"Convert MD HTTP status: {resp_conv.status_code}, content: {resp_conv.text[:500]}")
            except Exception as e:
                print(f"Failed to convert or write blocks: {e}")

        # 3. 挂载到 Wiki
        url_wiki = f"https://open.feishu.cn/open-apis/wiki/v2/spaces/{space_id}/nodes"
        payload_wiki = {
            "obj_token": doc_token,
            "obj_type": "docx",
            "node_type": "origin",
            "title": title
        }
        if parent_node_token:
            payload_wiki["parent_node_token"] = parent_node_token
        
        try:
            resp_wiki = requests.post(url_wiki, headers=headers, json=payload_wiki, timeout=15)
            if resp_wiki.status_code != 200:
                return doc_token, f"Wiki Mount HTTP Error: {resp_wiki.status_code}, response: {resp_wiki.text[:500]}"
            wiki_data = resp_wiki.json()
        except json.JSONDecodeError as je:
            return doc_token, f"Wiki Mount JSON Error: {je}, response: {resp_wiki.text[:1000]}"
        except Exception as e:
            return doc_token, f"Wiki Mount Exception: {str(e)}"
        
        if wiki_data.get("code") == 0:
            return doc_token, "Success"
        else:
            return doc_token, f"Wiki Mount Failed: {wiki_data.get('msg')}"

    def _get_block_type_key(self, block_type):
        """映射块类型 ID 到内容字段名"""
        mapping = {
            2: "text", 3: "heading1", 4: "heading2", 5: "heading3", 
            6: "heading4", 7: "heading5", 8: "heading6", 9: "heading7",
            10: "heading8", 11: "heading9", 12: "bullet", 13: "ordered",
            14: "code", 15: "quote", 16: "equation", 17: "todo",
            18: "bitable", 19: "callout", 20: "chat_card", 21: "diagram",
            22: "divider", 23: "file", 24: "grid", 25: "grid_column",
            26: "iframe", 27: "image", 28: "isv", 29: "mindnote",
            30: "sheet", 31: "table", 32: "table_cell", 33: "view",
            34: "quote_container", 35: "task"
        }
        return mapping.get(block_type)

    # ============================================================
    # 多维表格 (Bitable) 能力 —— 外贸作战数据库
    # ============================================================
    def bitable_add_record(self, app_token, table_id, fields):
        """向指定多维表格追加一条记录。fields 为 {字段名: 值} 字典。"""
        url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records"
        headers = self.get_headers()
        try:
            resp = requests.post(url, headers=headers, json={"fields": fields}, timeout=20)
            data = resp.json()
            if data.get("code") == 0:
                return True, data.get("data", {}).get("record", {}).get("record_id", "")
            return False, f"Bitable add failed: {data.get('msg')} (code={data.get('code')})"
        except Exception as e:
            return False, f"Bitable add exception: {e}"

    def bitable_batch_add(self, app_token, table_id, fields_list):
        """批量追加记录。fields_list 为 [{字段名: 值}, ...]。"""
        url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records/batch_create"
        headers = self.get_headers()
        try:
            payload = {"records": [{"fields": f} for f in fields_list]}
            resp = requests.post(url, headers=headers, json=payload, timeout=25)
            data = resp.json()
            if data.get("code") == 0:
                recs = data.get("data", {}).get("records", [])
                return True, [r.get("record_id", "") for r in recs]
            return False, f"Bitable batch failed: {data.get('msg')} (code={data.get('code')})"
        except Exception as e:
            return False, f"Bitable batch exception: {e}"

    def bitable_list_records(self, app_token, table_id, page_size=100, sort_field=None, desc=True):
        """列出表内记录（单页）。返回 (records, error)。"""
        url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records"
        headers = self.get_headers()
        params = {"page_size": min(int(page_size or 100), 500)}
        if sort_field:
            params["sort"] = json.dumps([{"field_name": sort_field, "desc": bool(desc)}], ensure_ascii=False)
        try:
            resp = requests.get(url, headers=headers, params=params, timeout=20)
            data = resp.json()
            if data.get("code") == 0:
                return data.get("data", {}).get("items", []), None
            return [], f"Bitable list failed: {data.get('msg')} (code={data.get('code')})"
        except Exception as e:
            return [], f"Bitable list exception: {e}"


# 默认飞书 Wiki 空间配置 (优先环境变量/keys.json，P1-16/17)
DEFAULT_SPACE_ID = _load_feishu_credential("FEISHU_DEFAULT_SPACE_ID", "7628946558825909442")

def get_feishu_client():
    return LarkAPI()

def list_nodes(space_id=DEFAULT_SPACE_ID):
    client = get_feishu_client()
    return client.list_wiki_nodes(space_id)

def list_nodes_result(space_id=DEFAULT_SPACE_ID):
    try:
        nodes = list_nodes(space_id)
        return {"success": True, "nodes": nodes if isinstance(nodes, list) else []}
    except Exception as e:
        return {"success": False, "code": "FEISHU_WIKI_LIST_FAILED", "message": _safe_error(e), "nodes": []}

def get_node_content(obj_token):
    client = get_feishu_client()
    return client.get_docx_raw_content(obj_token)

def get_node_content_result(obj_token):
    if not obj_token:
        return {"success": False, "code": "FEISHU_DOC_TOKEN_REQUIRED", "message": "obj_token 不能为空", "content": ""}
    try:
        content = get_node_content(obj_token)
        if isinstance(content, str) and content.startswith("获取文档内容失败"):
            return {"success": False, "code": "FEISHU_DOC_READ_FAILED", "message": content, "content": ""}
        return {"success": True, "content": content}
    except Exception as e:
        return {"success": False, "code": "FEISHU_DOC_READ_FAILED", "message": _safe_error(e), "content": ""}

def sync_file_to_wiki(file_path, title, space_id=DEFAULT_SPACE_ID, parent_node_token=None):
    if not str(title or "").strip():
        return False, "FEISHU_TITLE_REQUIRED: 文档标题不能为空"
    if not str(space_id or "").strip():
        return False, "FEISHU_SPACE_REQUIRED: 知识空间 ID 不能为空"
    if not os.environ.get("FEISHU_APP_ID") or not os.environ.get("FEISHU_APP_SECRET"):
        return False, "FEISHU_CREDENTIAL_MISSING: FEISHU_APP_ID/FEISHU_APP_SECRET 未配置"
    client = get_feishu_client()
    p = Path(file_path)
    if not p.exists():
        return False, "Local file does not exist"
    local = read_local_report_result(file_path)
    if not local.get("success"):
        return False, local.get("message") or local.get("code")
    
    try:
        content_md = local.get("content", "")
        doc_token, status = client.create_wiki_node(space_id, title.strip(), content_md, parent_node_token)
        if status == "Success":
            return True, doc_token
        else:
            return False, status
    except Exception as e:
        return False, str(e)

def _allowed_local_report_roots():
    return [KNOWLEDGEBASE_DIR.resolve(), AGRI_PIPELINE_FINAL_DIR.resolve()]


def _local_report_source(p: Path) -> str:
    try:
        rp = p.resolve()
        if KNOWLEDGEBASE_DIR.resolve() in rp.parents or rp == KNOWLEDGEBASE_DIR.resolve():
            return "knowledgebase"
        if AGRI_PIPELINE_FINAL_DIR.resolve() in rp.parents or rp == AGRI_PIPELINE_FINAL_DIR.resolve():
            return "exposure_intelligence_final"
    except Exception:
        pass
    return "unknown"


def list_local_reports():
    reports = []
    for reports_dir, source, source_label in [
        (KNOWLEDGEBASE_DIR, "knowledgebase", "飞书知识库本地报告"),
        (AGRI_PIPELINE_FINAL_DIR, "exposure_intelligence_final", "曝光情报 final 报告"),
    ]:
        if not reports_dir.exists():
            continue
        for f in reports_dir.rglob("*.md"):
            try:
                rp = f.resolve()
                if not any(root in rp.parents or rp == root for root in _allowed_local_report_roots()):
                    continue
                reports.append({
                    "name": f.name,
                    "path": str(f),
                    "mtime": f.stat().st_mtime,
                    "size": f.stat().st_size,
                    "source": source,
                    "source_label": source_label,
                    "publishable": source == "exposure_intelligence_final" or source == "knowledgebase",
                })
            except Exception:
                continue
    reports.sort(key=lambda x: x["mtime"], reverse=True)
    return reports

def read_local_report_result(file_path):
    if not file_path:
        return {"success": False, "code": "LOCAL_REPORT_PATH_REQUIRED", "message": "文件路径不能为空", "content": ""}
    try:
        p = Path(file_path).expanduser().resolve()
        if not p.exists():
            return {"success": False, "code": "LOCAL_REPORT_NOT_FOUND", "message": "文件不存在", "content": ""}
        allowed = _allowed_local_report_roots()
        if not any(root in p.parents or p == root for root in allowed):
            return {"success": False, "code": "LOCAL_REPORT_PATH_DENIED", "message": "只能读取知识库目录或曝光情报 final 目录下的报告", "content": ""}
        if p.suffix.lower() != ".md":
            return {"success": False, "code": "LOCAL_REPORT_TYPE_DENIED", "message": "只允许读取 Markdown 报告", "content": ""}
        if p.stat().st_size > MAX_LOCAL_REPORT_BYTES:
            return {"success": False, "code": "LOCAL_REPORT_TOO_LARGE", "message": "报告文件过大", "content": ""}
        return {"success": True, "content": p.read_text(encoding="utf-8")}
    except Exception as e:
        return {"success": False, "code": "LOCAL_REPORT_READ_FAILED", "message": _safe_error(e), "content": ""}

def read_local_report(file_path):
    result = read_local_report_result(file_path)
    return result.get("content") if result.get("success") else result.get("message", "读取失败")

def dispatch_bot_message(bot_id, content, title=None, msg_type="card"):
    """
    通过统一分流调度器向飞书发送专属署名消息 (Plan 1)
    """
    try:
        from feishu_dispatcher import dispatch_feishu_message
        return dispatch_feishu_message(bot_id=bot_id, content=content, title=title, msg_type=msg_type)
    except Exception as e:
        return {"success": False, "error_msg": str(e)}

