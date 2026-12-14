# -*- coding: utf-8 -*-
"""短视频账号管理 / 矩阵发布 路径常量集中导出。

所有路径支持通过环境变量覆盖，方便容器/CI/测试隔离。
- AGRI_STUDIO_HOME  覆盖 ~/.openclaw （影响 CREATOR_DIR / CREATOR_PROFILE_ROOT / MATRIX_PUBLISH_DATA_DIR）
- AGRI_CREATOR_DIR 单独覆盖 CREATOR_DIR
- AGRI_CREATOR_PROFILE_ROOT 单独覆盖 chrome-profiles
- AGRI_MATRIX_PUBLISH_DATA_DIR 单独覆盖 matrix_publish 数据目录
- AGRI_MATRIX_PUBLISH_OUTPUT_ROOT 单独覆盖混剪产物根

fallback 顺序：环境变量 > Path.home()/.openclaw > 项目内 data/（仅测试场景）
"""
import os
from pathlib import Path


def _env_or_home(env_name: str, *suffix: str) -> Path:
    val = os.environ.get(env_name, "").strip()
    if val:
        return Path(val).expanduser().resolve() / Path(*suffix) if suffix else Path(val).expanduser().resolve()
    return Path.home() / ".openclaw" / Path(*suffix) if suffix else Path.home() / ".openclaw"


# ========== 账号管理（creator） ==========
CREATOR_DIR = Path(os.environ.get("AGRI_CREATOR_DIR", "").strip() or str(_env_or_home("AGRI_STUDIO_HOME", "skills", "douyin-creator-cn")))
CREATOR_OUTPUT_DIR = CREATOR_DIR / "output"
CREATOR_DATA_DIR = CREATOR_OUTPUT_DIR / "data"
CREATOR_ARCHIVE_DIR = CREATOR_OUTPUT_DIR / "archive"
CREATOR_SCREENSHOT_DIR = CREATOR_OUTPUT_DIR / "screenshots"
CREATOR_JOBS_DIR = CREATOR_OUTPUT_DIR / "jobs"
CREATOR_CURRENT_JOB_FILE = CREATOR_JOBS_DIR / "current.json"
CREATOR_LEARNING_FILE = CREATOR_OUTPUT_DIR / "learning" / "creator_learning.json"
CREATOR_PUSH_CYCLE_FILE = CREATOR_OUTPUT_DIR / "push_cycle" / "push_cycle_state.json"
CREATOR_PUSH_MECHANISM_FILE = CREATOR_OUTPUT_DIR / "push_mechanism" / "mechanism_state.json"

# ========== 账号医生与自愈修复（Account Doctor） ==========
CREATOR_DOCTOR_DIR = CREATOR_OUTPUT_DIR / "doctor"
CREATOR_DOCTOR_DATA_DIR = CREATOR_DOCTOR_DIR / "data"
CREATOR_DOCTOR_APPEALS_DIR = CREATOR_DOCTOR_DIR / "appeals"
CREATOR_DOCTOR_REPORTS_DIR = CREATOR_DOCTOR_DIR / "reports"
CREATOR_DOCTOR_STATE_FILE = CREATOR_DOCTOR_DIR / "doctor_state.json"

CREATOR_PROFILE_ROOT = Path(os.environ.get("AGRI_CREATOR_PROFILE_ROOT", "").strip() or str(_env_or_home("AGRI_STUDIO_HOME", "chrome-profiles")))

# 抓取脚本路径
CREATOR_SCRIPTS_DIR = CREATOR_DIR / "scripts"
CREATOR_SCRAPER_SCRIPT = CREATOR_SCRIPTS_DIR / "dashboard_scrapper.py"
CREATOR_RUN_ALL_SCRIPT = CREATOR_SCRIPTS_DIR / "run_all_accounts.py"

# ========== 矩阵发布（matrix_publish） ==========
MATRIX_PUBLISH_DATA_DIR = Path(
    os.environ.get("AGRI_MATRIX_PUBLISH_DATA_DIR", "").strip()
    or str(_env_or_home("AGRI_STUDIO_HOME", "skills", "find-agri-info-workflow", "data", "matrix_publish"))
)
MATRIX_ACCOUNTS_FILE = MATRIX_PUBLISH_DATA_DIR / "accounts.json"
MATRIX_MATERIALS_FILE = MATRIX_PUBLISH_DATA_DIR / "materials.json"
MATRIX_TASKS_FILE = MATRIX_PUBLISH_DATA_DIR / "publish_tasks.json"
MATRIX_LOG_FILE = MATRIX_PUBLISH_DATA_DIR / "publish.log"
MATRIX_OAUTH_STATES_FILE = MATRIX_PUBLISH_DATA_DIR / "oauth_states.json"
MATRIX_MEDIA_REGISTRY_FILE = MATRIX_PUBLISH_DATA_DIR / "media_registry.json"
MATRIX_MIX_JOBS_FILE = MATRIX_PUBLISH_DATA_DIR / "mix_jobs.json"
MATRIX_AI_MATERIAL_WRITEOFF_FILE = MATRIX_PUBLISH_DATA_DIR / "ai_material_writeoff.json"
MATRIX_DISQUALIFIED_MATERIALS_FILE = MATRIX_PUBLISH_DATA_DIR / "disqualified_materials.json"
MATRIX_MIX_SETTINGS_FILE = MATRIX_PUBLISH_DATA_DIR / "mix_settings.json"
MATRIX_SLOT_MAP_FILE = MATRIX_PUBLISH_DATA_DIR / "matrix_slot_map.json"
MATRIX_BROWSER_RECORDS_FILE = MATRIX_PUBLISH_DATA_DIR / "browser_publish_records.jsonl"

# Fernet 密钥存储（access_token 加密用）
CREATOR_FERNET_KEY_FILE = Path(
    os.environ.get("AGRI_CREATOR_FERNET_KEY_FILE", "").strip()
    or str(_env_or_home("AGRI_STUDIO_HOME", ".creator_key"))
)

# ========== 通用 ==========
LEAST_PRIVILEGED_DIR_MODE = 0o700


def harden_dir_permissions(path: Path) -> bool:
    """把目录权限收紧到 0o700；返回是否成功。

    用于保护含浏览器登录态的 chrome-profiles 目录。
    """
    try:
        p = Path(path)
        if not p.exists():
            return False
        p.chmod(LEAST_PRIVILEGED_DIR_MODE)
        return True
    except Exception:
        return False


def harden_creator_paths() -> dict:
    """启动时调用一次，给所有敏感目录设 0o700。"""
    return {
        "CREATOR_PROFILE_ROOT": harden_dir_permissions(CREATOR_PROFILE_ROOT),
        "CREATOR_DIR": harden_dir_permissions(CREATOR_DIR),
        "CREATOR_OUTPUT_DIR": harden_dir_permissions(CREATOR_OUTPUT_DIR),
        "CREATOR_DATA_DIR": harden_dir_permissions(CREATOR_DATA_DIR),
        "CREATOR_DOCTOR_DIR": harden_dir_permissions(CREATOR_DOCTOR_DIR),
        "MATRIX_PUBLISH_DATA_DIR": harden_dir_permissions(MATRIX_PUBLISH_DATA_DIR),
    }


def ensure_creator_output_dirs() -> dict:
    """创建账号采集必需目录；失败时返回原因，不阻断 8899 启动。"""
    results = {}
    for name, path in {
        "data": CREATOR_DATA_DIR,
        "archive": CREATOR_ARCHIVE_DIR,
        "jobs": CREATOR_JOBS_DIR,
        "doctor": CREATOR_DOCTOR_DIR,
        "doctor_data": CREATOR_DOCTOR_DATA_DIR,
        "doctor_appeals": CREATOR_DOCTOR_APPEALS_DIR,
        "doctor_reports": CREATOR_DOCTOR_REPORTS_DIR,
    }.items():
        try:
            path.mkdir(parents=True, exist_ok=True)
            path.chmod(LEAST_PRIVILEGED_DIR_MODE)
            results[name] = {"success": True, "path": str(path)}
        except Exception as exc:
            results[name] = {"success": False, "path": str(path), "error": str(exc)}
    return results


# 标准 6 个短视频矩阵账号元数据定义（Single Source of Truth）
STANDARD_MATRIX_ACCOUNTS = {
    "douyin": {
        "1": {"nickname": "芋灵辉·农业信息咨询中心", "platform_id": "Ylh.nyxx", "slot": "1"},
        "2": {"nickname": "芋灵辉:农业信息", "platform_id": "Yulinghui.02", "slot": "2"},
        "3": {"nickname": "芋灵辉·农业信息咨询", "platform_id": "Ylh.nyxx02", "slot": "3"},
    },
    "wechat": {
        "1": {"nickname": "芋灵辉.农业信息咨询中心", "platform_id": "sphl77HzCwaazdl", "slot": "1"},
        "2": {"nickname": "芋灵辉农业信息", "platform_id": "sphNRLOjFxBT2fN", "slot": "2"},
        "3": {"nickname": "芋灵辉.农业信息咨询", "platform_id": "sphVnMyeuyGvtX4", "slot": "3"},
    },
}


def ensure_matrix_slot_map() -> dict:
    """确保 MATRIX_SLOT_MAP_FILE 与 VO assistant 下的映射文件同步且包含 6 个标准账号映射。"""
    import json
    from datetime import datetime
    map_path = MATRIX_SLOT_MAP_FILE
    map_path.parent.mkdir(parents=True, exist_ok=True)
    vo_map_path = CREATOR_OUTPUT_DIR / "assistant" / "matrix_slot_map.json"

    data = {}
    if map_path.exists():
        try:
            data = json.loads(map_path.read_text(encoding="utf-8")) or {}
        except Exception:
            data = {}

    default_mapping = {
        "dy_yulinghui_center": {"platform": "douyin", "slot": "1", "nickname": STANDARD_MATRIX_ACCOUNTS["douyin"]["1"]["nickname"]},
        "dy_yulinghui_info": {"platform": "douyin", "slot": "2", "nickname": STANDARD_MATRIX_ACCOUNTS["douyin"]["2"]["nickname"]},
        "dy_yulinghui_consult": {"platform": "douyin", "slot": "3", "nickname": STANDARD_MATRIX_ACCOUNTS["douyin"]["3"]["nickname"]},
        "wx_yulinghui_center": {"platform": "wechat", "slot": "1", "nickname": STANDARD_MATRIX_ACCOUNTS["wechat"]["1"]["nickname"]},
        "wx_yulinghui_info": {"platform": "wechat", "slot": "2", "nickname": STANDARD_MATRIX_ACCOUNTS["wechat"]["2"]["nickname"]},
        "wx_yulinghui_consult": {"platform": "wechat", "slot": "3", "nickname": STANDARD_MATRIX_ACCOUNTS["wechat"]["3"]["nickname"]},
    }
    mapping = data.get("mapping") if isinstance(data.get("mapping"), dict) else {}
    for k, v in default_mapping.items():
        mapping.setdefault(k, v)
    data["mapping"] = mapping

    creator_names = data.get("creator_names") if isinstance(data.get("creator_names"), dict) else {}
    # 填充或刷新 6 个标准账号名称
    creator_names["douyin_1"] = STANDARD_MATRIX_ACCOUNTS["douyin"]["1"]["nickname"]
    creator_names["douyin_2"] = STANDARD_MATRIX_ACCOUNTS["douyin"]["2"]["nickname"]
    creator_names["douyin_3"] = STANDARD_MATRIX_ACCOUNTS["douyin"]["3"]["nickname"]
    creator_names["wechat_1"] = STANDARD_MATRIX_ACCOUNTS["wechat"]["1"]["nickname"]
    creator_names["wechat_2"] = STANDARD_MATRIX_ACCOUNTS["wechat"]["2"]["nickname"]
    creator_names["wechat_3"] = STANDARD_MATRIX_ACCOUNTS["wechat"]["3"]["nickname"]
    data["creator_names"] = creator_names
    data["standard_accounts"] = STANDARD_MATRIX_ACCOUNTS
    data["_synced_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    payload_text = json.dumps(data, ensure_ascii=False, indent=2)
    for target in (map_path, vo_map_path):
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(payload_text, encoding="utf-8")
        except Exception:
            pass
    return data


def normalize_account_key(raw_key: str = "", platform: str = "", slot: str = "") -> str:
    """将各种历史槽位标识（如 '抖音_1', 'dy_yulinghui_center', 'wechat_channels_2'）统一归一化为 'douyin_1'..'wechat_3'。"""
    rk = str(raw_key or "").strip()
    id_map = {
        "dy_yulinghui_center": "douyin_1",
        "dy_yulinghui_info": "douyin_2",
        "dy_yulinghui_consult": "douyin_3",
        "wx_yulinghui_center": "wechat_1",
        "wx_yulinghui_info": "wechat_2",
        "wx_yulinghui_consult": "wechat_3",
    }
    if rk in id_map:
        return id_map[rk]
    for mid, std_key in id_map.items():
        if mid in rk:
            return std_key

    plat_str = f"{platform} {rk}".lower()
    is_wx = any(x in plat_str for x in ("wechat", "channels", "视频号", "wx_"))
    norm_plat = "wechat" if is_wx else "douyin"

    sl = str(slot or "").strip()
    if sl not in {"1", "2", "3"}:
        for d in ("1", "2", "3"):
            if rk.endswith(f"_{d}") or rk == d:
                sl = d
                break
    if sl not in {"1", "2", "3"}:
        sl = "1"
    return f"{norm_plat}_{sl}"


from contextlib import contextmanager
import fcntl
import time as _time

PROFILE_LOCKS_DIR = CREATOR_PROFILE_ROOT / ".locks"


@contextmanager
def acquire_profile_file_lock(platform: str, slot: str, timeout: float = 45.0):
    """跨进程 OS 文件锁（fcntl.flock），防止采集、发布、置顶首评与社媒巡检同时抢占同一 Chrome Profile。"""
    norm_key = normalize_account_key("", platform=platform, slot=slot)
    PROFILE_LOCKS_DIR.mkdir(parents=True, exist_ok=True)
    lock_file = PROFILE_LOCKS_DIR / f"{norm_key}.lock"
    fd = os.open(str(lock_file), os.O_CREAT | os.O_RDWR, 0o600)
    deadline = _time.time() + max(1.0, float(timeout))
    acquired = False
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                os.ftruncate(fd, 0)
                os.write(fd, f"{os.getpid()}:{int(_time.time())}\n".encode("utf-8"))
                break
            except (BlockingIOError, OSError):
                if _time.time() >= deadline:
                    break
                _time.sleep(0.5)
        yield acquired
    finally:
        if acquired:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except Exception:
                pass
        try:
            os.close(fd)
        except Exception:
            pass


