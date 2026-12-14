"""兼容层：账号与发布任务以 api_matrix_publish 为准。

旧 JSONL 实现已删除，避免双账本。
"""
import api_matrix_publish as matrix


def _normalize_platform(platform):
    p = str(platform or "").lower()
    if p in {"wechat_channels", "channels", "weixin"}:
        return "wechat"
    return p or "unknown"


def list_accounts():
    state = matrix.list_state() or {}
    return {"accounts": state.get("accounts") or []}


def add_account(platform, nickname, account_no="", group="默认分组"):
    platform = _normalize_platform(platform)
    if platform == "wechat_channels":
        platform = "wechat"
    return matrix.add_account(
        platform=platform,
        nickname=nickname,
        account_no=account_no,
        group=group,
    )


def delete_account(account_id):
    return matrix.delete_account(account_id)


def mark_authorized(account_id, auth_type="publish", token="", days=30):
    if hasattr(matrix, "mark_authorized"):
        return matrix.mark_authorized(account_id, auth_type=auth_type, token=token, days=days)
    return {"success": True, "account_id": account_id}


def list_publish_tasks(status=None, platform=None, limit=20, offset=0):
    state = matrix.list_state() or {}
    tasks = list(state.get("tasks") or [])
    if status:
        tasks = [t for t in tasks if t.get("status") == status]
    if platform:
        want = _normalize_platform(platform)
        tasks = [t for t in tasks if _normalize_platform(t.get("platform")) == want]
    return {"tasks": tasks[offset: offset + limit], "total": len(tasks)}


def get_publish_summary():
    tasks = (matrix.list_state() or {}).get("tasks") or []
    summary = {"total": len(tasks), "pending": 0, "published": 0, "failed": 0, "by_platform": {}}
    for t in tasks:
        st = t.get("status") or "pending"
        summary[st] = summary.get(st, 0) + 1
        plat = _normalize_platform(t.get("platform"))
        summary["by_platform"][plat] = summary["by_platform"].get(plat, 0) + 1
    return summary


def get_account_stats():
    accounts = list_accounts().get("accounts") or []
    stats = {"total": len(accounts), "authorized": 0, "by_platform": {}, "by_group": {}}
    for a in accounts:
        if a.get("authorized") or a.get("slot") or a.get("account_key"):
            stats["authorized"] += 1
        plat = _normalize_platform(a.get("platform"))
        grp = a.get("group") or "默认分组"
        stats["by_platform"][plat] = stats["by_platform"].get(plat, 0) + 1
        stats["by_group"][grp] = stats["by_group"].get(grp, 0) + 1
    return stats
