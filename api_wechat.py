import os
import re
import json
import shutil
import subprocess
import threading
import time
from pathlib import Path
from datetime import datetime, timezone

import api_resource_management

# Paths
BRIDGE_PATH = Path(__file__).parent / 'tcb_db_bridge.js'
ENV_PATH = Path.home() / ".hermes" / ".env"

# 进程内短缓存：驾驶舱并行调用销售桥+小程序列表，Node 冷启动 ~500ms+
_BRIDGE_CACHE_LOCK = threading.Lock()
_BRIDGE_CACHE = {}  # key -> {"ts": float, "value": any}
_BRIDGE_CACHE_TTL = {
    "sales_metrics": 60.0,
    "miniprogram_sync": 60.0,
    "list_customers": 45.0,
}


def _cache_get(key):
    ttl = float(_BRIDGE_CACHE_TTL.get(key, 45.0))
    with _BRIDGE_CACHE_LOCK:
        row = _BRIDGE_CACHE.get(key)
        if not row:
            return None
        if (time.time() - float(row.get("ts") or 0)) > ttl:
            return None
        return row.get("value")


def _cache_set(key, value):
    with _BRIDGE_CACHE_LOCK:
        _BRIDGE_CACHE[key] = {"ts": time.time(), "value": value}
    return value


def invalidate_wechat_bridge_cache(*keys):
    """写路径成功后可选清理缓存。keys 空 = 全清；key 按前缀匹配清除。"""
    with _BRIDGE_CACHE_LOCK:
        if not keys:
            _BRIDGE_CACHE.clear()
            return
        for k in list(_BRIDGE_CACHE.keys()):
            if any(k == key or k.startswith(key) for key in keys):
                _BRIDGE_CACHE.pop(k, None)


def _load_env_overrides():
    env = os.environ.copy()
    if ENV_PATH.exists():
        with open(ENV_PATH, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    try:
                        k, v = line.split('=', 1)
                        env[k.strip()] = v.strip().strip('"').strip("'")
                    except ValueError:
                        continue
    extra_paths = [
        str(Path.home() / ".local/bin"),
        "/opt/homebrew/bin",
        "/usr/local/bin",
        "/usr/bin",
    ]
    existing_path = env.get("PATH", "")
    env["PATH"] = os.pathsep.join(extra_paths + ([existing_path] if existing_path else []))
    return env


def resolve_node_executable(env=None):
    env = env or _load_env_overrides()
    configured = env.get("NODE_BIN") or env.get("NODE_PATH_BIN")
    candidates = [
        configured,
        shutil.which("node", path=env.get("PATH")),
        str(Path.home() / ".local/bin/node"),
        "/opt/homebrew/bin/node",
        "/usr/local/bin/node",
        "/usr/bin/node",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return ""

def run_bridge(action, *args, timeout=15):
    """
    Run the Node.js bridge script and return the parsed JSON result.
    """
    env = _load_env_overrides()
    node_bin = resolve_node_executable(env)
    if not node_bin:
        return {
            "success": False,
            "code": "NODE_NOT_FOUND",
            "error": "本地服务环境找不到 Node.js，请在 ~/.hermes/.env 配置 NODE_BIN=/opt/homebrew/bin/node 或安装 Node.js",
        }
    cmd = [node_bin, str(BRIDGE_PATH), action] + list(args)
                    
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, env=env, encoding='utf-8', timeout=timeout)
        if res.returncode != 0:
            print(f"[TCB Bridge] Command failed: {res.stderr}")
            return {"success": False, "code": "TCB_BRIDGE_FAILED", "error": res.stderr or f"Exit code {res.returncode}"}
        
        stdout_str = res.stdout.strip()
        # Find JSON boundaries just in case there are warnings or other stdout lines
        if '{' in stdout_str:
            start_idx = stdout_str.find('{')
            end_idx = stdout_str.rfind('}') + 1
            json_str = stdout_str[start_idx:end_idx]
            return json.loads(json_str)
        else:
            return {"success": False, "error": "Invalid output: " + stdout_str}
    except subprocess.TimeoutExpired:
        print("[TCB Bridge] Timeout running subprocess")
        return {"success": False, "code": "TCB_TIMEOUT", "error": "腾讯云数据库同步超时"}
    except Exception as e:
        print(f"[TCB Bridge] Exception running subprocess: {e}")
        return {"success": False, "code": "TCB_EXCEPTION", "error": str(e)}

def _mask_phone(phone):
    s = str(phone or '').strip()
    if not s:
        return ''
    if '*' in s:
        return s
    if len(s) < 7:
        return s[:2] + '***'
    return s[:3] + '****' + s[-4:]


def _mask_wechat(wechat):
    s = str(wechat or '').strip()
    if not s:
        return ''
    if '*' in s:
        return s
    if len(s) <= 4:
        return s[:1] + '***'
    return s[:2] + '****' + s[-2:]


def _fuzz_location_for_public(location_or_address):
    """Fuzz precise village, group, community, street numbers for anti-bypass protection.
    Only reveals up to District / County level (e.g. 四川省成都市青白江区, or 四川省成都市双流区).
    """
    s = str(location_or_address or '').strip()
    if not s:
        return '位置待补全'
    match_dist = re.search(r'^(.*?[区县旗])', s)
    if match_dist:
        return match_dist.group(1)
    match_city = re.search(r'^(.*?[市州])', s)
    if match_city:
        return match_city.group(1)
    return s


def _public_customer(customer):
    item = dict(customer or {})
    item['phone'] = _mask_phone(item.get('phone'))
    item['wechat'] = _mask_wechat(item.get('wechat'))
    item['contact_masked'] = True
    
    # 敏感证件彻底移除或脱敏
    item.pop('idCard', None)
    item.pop('id_card', None)
    item.pop('idCards', None)
    item.pop('originalIdCards', None)
    
    # 防跳单/防绕过：地址模糊化至区县级，彻底抹去村组门牌
    raw_loc = item.get('landLocation') or item.get('location') or item.get('address') or ''
    fuzzed_loc = _fuzz_location_for_public(raw_loc)
    item['landLocation'] = fuzzed_loc
    item['location'] = fuzzed_loc
    item['address'] = fuzzed_loc
    item['detailAddress'] = '预约带看后提供精准定位'
    item['fullAddress'] = fuzzed_loc
    item['street'] = ''
    
    # 脱敏 raw 字段，严防前端泄密
    if 'raw' in item and isinstance(item['raw'], dict):
        raw = dict(item['raw'])
        raw['ownerPhone'] = _mask_phone(raw.get('ownerPhone'))
        raw['phone'] = _mask_phone(raw.get('phone'))
        raw['wechat'] = _mask_wechat(raw.get('wechat'))
        raw.pop('idCard', None)
        raw.pop('idCards', None)
        raw.pop('originalIdCards', None)
        raw['address'] = fuzzed_loc
        raw['fullAddress'] = fuzzed_loc
        raw['detailAddress'] = '预约带看后提供精准定位'
        raw['street'] = ''
        raw.pop('latitude', None)
        raw.pop('longitude', None)
        raw.pop('lat', None)
        raw.pop('lng', None)
        item['raw'] = raw
        
    if not item.get('followup_status'):
        item['followup_status'] = '新线索'
    return item


def _is_horizontal_for_miniprogram(media):
    ratio = str((media or {}).get('aspect_ratio') or (media or {}).get('ratio') or '').lower().replace(' ', '')
    if ratio in {'16:9', '6:19', 'horizontal', '横屏'}:
        return True
    try:
        width = float((media or {}).get('width') or 0)
        height = float((media or {}).get('height') or 0)
        if width > 0 and height > 0:
            value = width / height
            return 1.70 <= value <= 1.85 or 0.30 <= value <= 0.33
    except Exception:
        pass
    return False


def list_miniprogram_public_assets():
    """Return public horizontal assets eligible for WeChat Mini Program cards."""
    assets = []
    sensitive_filtered = 0
    non_horizontal_filtered = 0
    profiles = api_resource_management.list_profiles()
    for profile in profiles:
        media_files = profile.get('media_files') if isinstance(profile.get('media_files'), list) else []
        for media in media_files:
            if not isinstance(media, dict):
                continue
            if media.get('is_sensitive') or media.get('classification') != 'business' or media.get('public_visible') is False or media.get('sync_to_public_bitable') is False:
                sensitive_filtered += 1
                continue
            if not _is_horizontal_for_miniprogram(media):
                non_horizontal_filtered += 1
                continue
            path = media.get('path') or media.get('media_path') or ''
            assets.append({
                'profile_id': profile.get('id') or profile.get('ylh_id') or '',
                'ylh_id': profile.get('ylh_id') or '',
                'resource_type': profile.get('category_label') or profile.get('category') or '',
                'path': Path(path).name if path else '',
                'name': media.get('original_filename') or Path(path).name,
                'aspect_ratio': media.get('aspect_ratio') or media.get('ratio') or '16:9',
                'classification': 'business',
                'public_visible': True,
            })
    return {
        'success': True,
        'assets': assets,
        'total_public_assets': len(assets),
        'sensitive_filtered': sensitive_filtered,
        'non_horizontal_filtered': non_horizontal_filtered,
        'updated_at': datetime.now(timezone.utc).isoformat(),
    }


def _selling_points(customer):
    points = []
    if customer.get('landArea'):
        points.append(f"约{customer.get('landArea')}亩")
    if customer.get('landType'):
        points.append(str(customer.get('landType')))
    if customer.get('landLocation'):
        points.append(str(customer.get('landLocation')))
    desc = str(customer.get('description') or '').strip()
    if desc:
        points.append(desc[:30])
    return points[:4] or ['资料待补全']


def build_miniprogram_resource_cards(customers, assets=None):
    """Build public-safe Mini Program resource cards from internal leads."""
    assets = assets or []
    by_profile = {}
    for asset in assets:
        safe_asset = {
            'media_url': asset.get('media_url', ''),
            'name': asset.get('name', ''),
            'aspect_ratio': asset.get('aspect_ratio', ''),
            'resource_type': asset.get('resource_type', ''),
        }
        for key in {asset.get('profile_id'), asset.get('ylh_id')}:
            if key:
                by_profile.setdefault(key, []).append(safe_asset)
    cards = []
    for c in customers or []:
        if c.get('type') != 'resource':
            continue
        # 已成交/已下架的资源不再对外展示（成交状态回写闭环）
        if c.get('deal_status') in _CLOSED_DEAL_STATUSES or c.get('public_visible') is False:
            continue
        area = c.get('landArea') or 0
        land_type = c.get('landType') or '农业资源'
        location = c.get('landLocation') or '位置待补全'
        business_id = c.get('ylh_id') or c.get('business_id') or str(c.get('id') or '').split(':')[-1]
        title = f"{location} · {area}亩{land_type}" if area else f"{location} · {land_type}"
        card_assets = by_profile.get(c.get('id'), []) or by_profile.get(c.get('ylh_id'), []) or by_profile.get(business_id, [])
        cards.append({
            'resource_id': c.get('id'),
            'business_id': business_id,
            'type': 'resource_card',
            'title': title,
            'address_public': location,
            'location': location,
            'area': area,
            'land_type': land_type,
            'category_label': land_type,
            'selling_points': _selling_points(c),
            'summary': str(c.get('description') or '')[:120],
            'cta': '预约看地/咨询详情',
            'crm_follow_status': c.get('followup_status') or '新线索',
            'sync_status': c.get('sync_status') or '待同步',
            'lead_score': min(100, 40 + (20 if location else 0) + (20 if area else 0) + (20 if card_assets else 0)),
            'cover_media': card_assets[0] if card_assets else {},
            'public_media_count': len(card_assets),
        })
    return cards


def get_miniprogram_sync_status():
    cached = _cache_get("miniprogram_sync")
    if cached is not None:
        out = dict(cached)
        out["cached"] = True
        return out

    customers_res = list_customers()
    assets_res = list_miniprogram_public_assets()
    customers = customers_res.get('customers', []) if customers_res.get('success') else []
    payload = {
        'success': customers_res.get('success') and assets_res.get('success'),
        'cloudbase_status': '正常' if customers_res.get('success') else '异常',
        'resource_count': len([c for c in customers if c.get('type') == 'resource']),
        'requirement_count': len([c for c in customers if c.get('type') == 'requirement']),
        'public_asset_count': assets_res.get('total_public_assets', 0),
        'sensitive_filtered': assets_res.get('sensitive_filtered', 0),
        'non_horizontal_filtered': assets_res.get('non_horizontal_filtered', 0),
        'last_synced_at': datetime.now(timezone.utc).isoformat(),
        'error': customers_res.get('error') if not customers_res.get('success') else '',
        'cached': False,
    }
    # 仅缓存成功结果，避免把失败粘住 60s
    if payload.get("success"):
        _cache_set("miniprogram_sync", payload)
    return payload


def list_customers(customer_type=None, mask=True):
    """获取所有客户列表。

    mask=True（默认）时字段 phone/wechat 会走 `_public_customer` 打码，供页面展示；
    mask=False 时返回原始 phone/wechat，仅供本地同步链路（如产业资源双向同步）使用，
    绝不能把 mask=False 的结果直接暴露给前端。
    """
    # Map customer_type
    filter_type = 'all'
    if customer_type == 'resource':
        filter_type = 'resource'
    elif customer_type == 'requirement':
        filter_type = 'requirement'

    cache_key = f"list_customers:{filter_type}:{'m' if mask else 'raw'}"
    # 仅对默认打码列表缓存（驾驶舱/台账高频）；mask=False 写链路不缓存
    if mask:
        cached = _cache_get(cache_key)
        if cached is not None:
            return cached

    res = run_bridge('list', filter_type)
    if res.get('success'):
        raw_list = res.get('list', []) or []
        customers = [_public_customer(c) for c in raw_list] if mask else [dict(c) for c in raw_list]
        out = {"success": True, "customers": customers}
        if mask:
            _cache_set(cache_key, out)
            # 兼容 get_miniprogram 共用 list 结果的 TTL 键
            _BRIDGE_CACHE_TTL.setdefault(cache_key, 45.0)
        return out
    return {"success": False, "code": res.get("code", "TCB_SYNC_FAILED"), "error": res.get('error', 'List failed'), "customers": []}

def get_customer(customer_id, mask=False):
    """获取单个客户详情。

    历史行为返回未打码的 CloudBase 原文（编辑弹窗依赖它写回真实 phone/wechat），
    这里默认 mask=False 保持向后兼容。同步链路需要打码结果时传 mask=True。
    """
    res = run_bridge('get', customer_id)
    if res.get('success'):
        customer = res.get('customer')
        if not customer:
            return None
        return _public_customer(customer) if mask else dict(customer)
    return None


def list_customers_raw(customer_type=None):
    """未打码的列表查询，仅内部同步使用。"""
    return list_customers(customer_type=customer_type, mask=False)


def get_customer_raw(customer_id):
    """未打码的单条查询，仅内部同步使用。"""
    return get_customer(customer_id, mask=False)

def add_customer(customer_data):
    """添加客户商机记录"""
    payload = json.dumps(customer_data, ensure_ascii=False)
    res = run_bridge('add', payload)
    if res.get('success'):
        # 写成功立即失效列表缓存，否则后续读取在 TTL 内拿到旧数据造成重复写入
        invalidate_wechat_bridge_cache('list_customers')
        # Query the newly added customer to return the full entity
        new_id = res.get('id')
        new_cust = get_customer(new_id)
        if new_cust:
            return {"success": True, "customer": new_cust}
        # 已经写进去了，只是回读失败：照样返回编号，避免调用方以为没建成而重复新建
        if new_id:
            return {"success": True, "customer": {"id": new_id}, "reread_failed": True}
    return {"success": False, "error": res.get('error', 'Add failed'),
            "code": res.get('code', ''), "existing_id": res.get('existing_id', '')}

def update_customer(customer_id, updates):
    """更新客户商机记录"""
    payload = json.dumps(updates, ensure_ascii=False)
    res = run_bridge('update', customer_id, payload)
    if res.get('success'):
        updated_cust = get_customer(customer_id)
        if updated_cust:
            return {"success": True, "customer": updated_cust}
    return {"success": False, "error": res.get('error', 'Update failed')}

def delete_customer(customer_id):
    """删除客户商机记录"""
    res = run_bridge('delete', customer_id)
    if res.get('success'):
        invalidate_wechat_bridge_cache('list_customers')
        return {"success": True, "deleted": True, "id": customer_id}
    return {"success": False, "error": res.get('error', 'Delete failed')}


def find_land_by_business_id(business_id):
    """按 YLH 编号查小程序里的资源记录，返回 lands:xxx，没有返回空串；查询失败返回 None。"""
    res = run_bridge('find-by-business-id', str(business_id or ''))
    if not res.get('success'):
        return None
    return res.get('id') or ''


def set_land_status(customer_id, status):
    """把资源记录改成 待审核 / 已归档（审核通过仍在小程序后台人工操作）。"""
    res = run_bridge('set-status', customer_id, status)
    if res.get('success'):
        invalidate_wechat_bridge_cache('list_customers')
    return res


def upload_miniprogram_file(local_path, cloud_path, timeout=180):
    """上传一个本地文件到小程序云存储，返回 {ok, fileID?, error?}。"""
    payload = json.dumps({"files": [{"localPath": str(local_path), "cloudPath": cloud_path}]}, ensure_ascii=False)
    res = run_bridge('upload', payload, timeout=timeout)
    if not res.get('success'):
        return {"ok": False, "error": res.get('error', 'upload failed')}
    results = res.get('results') or [{}]
    return results[0]


COMMENT_DEMAND_NAME_PREFIX = "需求客户-"


def reclassify_comment_demands_off_shelf():
    """把误写入资源货架（lands）的「需求客户-」搬到需求表，再软删除原记录。

    只认名称前缀。未命名行和真实地块不动。已有同名同描述的需求则只删货架副本。
    """
    listed = list_customers_raw()
    if not listed.get("success"):
        return {"success": False, "error": listed.get("error") or "list failed", "moved": 0, "failed": 1}
    customers = listed.get("customers") or []
    demand_keys = {
        (str(row.get("name") or ""), str(row.get("description") or ""))
        for row in customers
        if row.get("type") == "requirement"
    }
    targets = [
        row for row in customers
        if row.get("type") == "resource"
        and str(row.get("name") or "").startswith(COMMENT_DEMAND_NAME_PREFIX)
        and str(row.get("id") or "").startswith("lands:")
    ]
    moved = []
    already = []
    failed = []
    for row in targets:
        name = str(row.get("name") or "")
        description = str(row.get("description") or "")
        key = (name, description)
        new_id = ""
        if key not in demand_keys:
            payload = {
                "name": name,
                "description": description,
                "type": "requirement",
                "customer_type": "buyer",
                "source": "demand_matcher",
            }
            phone = str(row.get("phone") or "").strip()
            wechat = str(row.get("wechat") or "").strip()
            if phone:
                payload["phone"] = phone
            if wechat:
                payload["wechat"] = wechat
            add_res = add_customer(payload)
            if not add_res.get("success"):
                failed.append({"id": row.get("id"), "stage": "add"})
                continue
            new_id = str((add_res.get("customer") or {}).get("id") or "")
            demand_keys.add(key)
        else:
            already.append(row.get("id"))
        del_res = delete_customer(row.get("id"))
        if not del_res.get("success"):
            failed.append({"id": row.get("id"), "stage": "delete", "copied_to": new_id})
            continue
        moved.append({"from": row.get("id"), "to": new_id})
    return {
        "success": not failed,
        "targets": len(targets),
        "moved": len(moved),
        "already_present": len(already),
        "failed": len(failed),
        "errors": failed,
    }


def download_miniprogram_files(items):
    """通过 tcb_db_bridge 从 CloudBase 下载 cloud:// fileID 到本地。

    items: [{"fileID": "cloud://...", "savePath": "/abs/local/path"}, ...]
    返回 { success, results: [{fileID, savePath, ok, error?, size?}] }
    """
    if not items:
        return {"success": True, "results": []}
    payload = json.dumps({"files": items}, ensure_ascii=False)
    res = run_bridge('download', payload)
    if not res.get('success'):
        return {"success": False, "error": res.get('error', 'download failed'), "results": []}
    return res


# 成交状态机取值：资源类商机的生命周期终态
# 在售(默认) -> 已成交 -> 已下架（成交后不再对外展示）
DEAL_STATUS_ON_SALE = '在售'
DEAL_STATUS_CLOSED = '已成交'
DEAL_STATUS_OFF_SHELF = '已下架'
_CLOSED_DEAL_STATUSES = {DEAL_STATUS_CLOSED, DEAL_STATUS_OFF_SHELF}


def sync_deal_status(customer_id, deal_status, off_shelf=None, note=''):
    """回写资源商机的成交状态到小程序（CloudBase）。

    这是 Loop 3 客户转化闭环的最后一环：把客户库/飞书里确认的
    「已成交 / 已下架」状态同步回小程序，使成交资源自动停止对外展示。

    参数：
      customer_id : 客户/资源记录 ID
      deal_status : 目标状态，取 DEAL_STATUS_* 之一
      off_shelf   : 是否从小程序下架；None 时按状态自动推断
                    （已成交/已下架 => 下架）
      note        : 可选备注，记录成交上下文
    """
    if deal_status not in {DEAL_STATUS_ON_SALE, DEAL_STATUS_CLOSED, DEAL_STATUS_OFF_SHELF}:
        return {"success": False, "error": f"未知成交状态: {deal_status}"}

    if off_shelf is None:
        off_shelf = deal_status in _CLOSED_DEAL_STATUSES

    updates = {
        'deal_status': deal_status,
        'public_visible': not off_shelf,
        'deal_updated_at': datetime.now(timezone.utc).isoformat(),
    }
    if note:
        updates['deal_note'] = str(note)[:200]

    res = update_customer(customer_id, updates)
    # 同步回写产业资源主底账 customer_profiles.jsonl（闭合 J 边）
    profile_synced = False
    try:
        import api_resource_management as _rm
        cust = res.get('customer') if res.get('success') else get_customer(customer_id)
        lookup_key = customer_id
        if cust and isinstance(cust, dict):
            lookup_key = cust.get('ylh_id') or cust.get('name') or cust.get('phone') or customer_id
        p_res = _rm.sync_profile_deal_status(lookup_key, deal_status, off_shelf=off_shelf, note=note)
        profile_synced = bool(p_res.get('success'))
    except Exception as _pe:
        pass

    if res.get('success'):
        return {
            "success": True,
            "customer": res.get('customer'),
            "deal_status": deal_status,
            "off_shelf": off_shelf,
            "profile_synced": profile_synced,
        }
    elif profile_synced:
        return {
            "success": True,
            "deal_status": deal_status,
            "off_shelf": off_shelf,
            "profile_synced": True,
            "message": "本地产业资源底账已同步更新成交下架状态",
        }
    return {"success": False, "error": res.get('error', 'Deal status sync failed')}

def get_today_sales_metrics():
    """Call tcb_sales_bridge.js to get today's sales metrics from CloudBase."""
    cached = _cache_get("sales_metrics")
    if cached is not None:
        out = dict(cached)
        out["cached"] = True
        return out

    bridge_path = Path(__file__).parent / 'tcb_sales_bridge.js'
    env = _load_env_overrides()
    node_bin = resolve_node_executable(env) or "node"
    try:
        cmd = [node_bin, str(bridge_path)]
        result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=10)
        if result.returncode == 0:
            parsed = json.loads(result.stdout.strip())
            if parsed.get("success"):
                payload = {
                    **(parsed.get("data", {}) or {}),
                    "source_status": "healthy",
                    "error": "",
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "cached": False,
                }
                return _cache_set("sales_metrics", payload)
            error = parsed.get("error", "CloudBase 经营统计查询失败")
        else:
            error = result.stderr.strip() or f"经营统计桥退出码 {result.returncode}"
    except Exception as e:
        print(f"[api_wechat] Failed to query sales metrics: {e}")
        error = str(e)
    # 0 值保留给前端兼容，但 source_status 明确区分“真实为 0”和“查询失败”。
    return {
        "membershipRevenue": 0, "infoFeeRevenue": 0, "leadsCount": 0,
        "ordersCount": 0, "newResourcesCount": 0,
        "source_status": "error", "error": error,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "cached": False,
    }
