# -*- coding: utf-8 -*-
"""
浏览器自动发布引擎 —— 接入工作台。
封装 ~/csMVP/publish_draft.py（已实测抖音+视频号各3号6条真发成功），
替代 api_matrix_publish._publish_task 里"官方发布适配器待配置"的占位符。

原理（2026-07-23 实测）：
  - 用有头 Chrome + 已登录 profile（复用曝光/回复自动化的 6 账号登录态）
  - 抖音：先放弃旧草稿→上传→填标题话题→等 douyin CDN 视频就绪→点发布→等跳转 content/manage
  - 视频号：iframe filechooser 上传→填描述话题→短标题清洗非法字符→等 finder CDN 就绪→点发表→处理"声明原创"弹窗
  - publish_draft.py 用 Playwright 自带 page.screenshot（浏览器内截图，非系统录屏），
    不需要 TCC 录屏权限，普通 subprocess 即可跑。

用法：
  publish_video(platform, slot, video_path, title, topic, mode="publish") -> dict
  slot 是 creator 的 "1"/"2"/"3" 编号（由 _account_slot_from_matrix 解析 matrix account_id 得到）。
"""
import storage_paths
import json
import re
import os
import hashlib
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

# publish_draft.py 位置（发布引擎脚本）
PUBLISH_SCRIPT = Path.home() / "csMVP" / "publish_draft.py"
# 8899 服务本身就用这个 python，playwright 已装
PY_EXE = "/opt/miniconda3/bin/python"

# 发布记录落盘
_DATA_DIR = Path.home() / ".openclaw" / "skills" / "find-agri-info-workflow" / "data" / "matrix_publish"
BROWSER_PUBLISH_LOG = _DATA_DIR / "browser_publish_records.jsonl"

# 有效 profile slot
VALID_SLOTS = {"1", "2", "3"}
VALID_PLATFORMS = {"douyin", "wechat"}

# 单条发布超时：视频号内部最坏路径包含页面加载60s、iframe/input等待、
# 上传就绪240s、发布回执与收尾，360s会在正常边界提前杀进程。
PUBLISH_TIMEOUT = 600

# 进程内细粒度互斥架构（2026-10-19 架构加固）：
# 1. 账号级隔离锁（按 platform + slot）：同一 profile 绝对排他，彻底杜绝 Chrome SingletonLock 冲突；
# 2. 全局并发信号量：默认允许最多 2 个不同账号的 Chrome 同时运行，吞吐量提升 100%，消除跨平台相互阻塞；
# 3. 动态队列等待：默认 45 分钟，且根据等待任务数动态顺延，只要队列在消化，绝不主动超时掐断。
_PROFILE_LOCKS_MUTEX = threading.Lock()
_PROFILE_LOCKS = {}

def _get_profile_lock(platform, slot):
    key = (str(platform).strip().lower(), str(slot).strip())
    with _PROFILE_LOCKS_MUTEX:
        if key not in _PROFILE_LOCKS:
            _PROFILE_LOCKS[key] = threading.Lock()
        return _PROFILE_LOCKS[key]

_MAX_CONCURRENT_BROWSERS = int(os.environ.get("AGRI_PUBLISH_MAX_CONCURRENT", "2") or "2")
_ENGINE_SEMAPHORE = threading.Semaphore(_MAX_CONCURRENT_BROWSERS)

# 兼容旧代码引用
_ENGINE_LOCK = _get_profile_lock("douyin", "1")
ENGINE_QUEUE_WAIT_SECONDS = 45 * 60

# 排队观测字段（不用于并发控制，仅用于 UI/日志展示）
_ENGINE_QUEUE_LOCK = threading.Lock()
_ENGINE_QUEUE_STATE = {
    "waiting": 0,         # 当前正在排队等锁的调用数
    "in_flight": None,    # 当前正在跑的一条（兼容旧 UI 取单条）：{platform, slot, title, started}
    "in_flights": {},     # 运行中的任务表：run_id -> {platform, slot, title, started, ...}
    "last_wait_seconds": 0,
    "exposure_waiting": {},  # request_id -> 等待曝光释放的发布请求
}


def _queue_snapshot():
    with _ENGINE_QUEUE_LOCK:
        snapshot = {**_ENGINE_QUEUE_STATE}
        snapshot["in_flights"] = dict(_ENGINE_QUEUE_STATE.get("in_flights") or {})
        snapshot["exposure_waiting"] = list(
            (_ENGINE_QUEUE_STATE.get("exposure_waiting") or {}).values()
        )
        return snapshot


def get_engine_queue_status():
    """外部（api_matrix_publish / UI）查看当前发布队列的实时状态。"""
    return _queue_snapshot()

# 成功标志（publish_draft.py stdout 里的成功文案）
_SUCCESS_MARKERS = (
    "已提交发布（已跳转内容管理）",
    "已提交发表（已跳转列表）",
    "已提交定时发布（已跳转内容管理）",
    "已提交定时发表（已跳转列表）",
    "回执复核确认已提交（未跳转但作品列表已查到）",
)
# 点了发布但没跳转、也没查到作品：既不算成功也不算普通失败，任务记「发布结果不明」，不自动重发
_UNCERTAIN_MARKER = "PUBLISH_UNCERTAIN"
_SOFT_SUCCESS_MARKERS = ("已提交发布", "已提交发表", "已提交定时发布", "已提交定时发表")  # 兼容旧文案兜底
_FAIL_MARKERS = (
    "视频号账号未登录",
    "未找到发布 iframe",
    "未找到 video file input",
    "filechooser 上传失败",
    "240s 内未检测到上传完成信号",
    "未找到发布按钮",
    "AttributeError",
    "NameError",
    "TargetClosedError",
    "Profile",
)


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


PUBLISH_RUN_LOG_DIR = Path.home() / "csMVP" / "publish_logs"
_COVER_RESULT_RE = re.compile(r"COVER_RESULT\|(\w+)\|(\w+)\|(.*)")


def _save_run_log(platform, slot, out, err):
    """完整保留每次发布的输出。原来只留末尾 800 字，真正的原因常被截掉。"""
    try:
        PUBLISH_RUN_LOG_DIR.mkdir(parents=True, exist_ok=True)
        path = PUBLISH_RUN_LOG_DIR / f"{time.strftime('%Y%m%d_%H%M%S')}_{platform}_{slot}.log"
        path.write_text(f"--- stdout ---\n{out or ''}\n--- stderr ---\n{err or ''}\n", encoding="utf-8")
        return str(path)
    except Exception:
        return ""


def _explain_publish_failure(out, err):
    """从发布脚本输出里提炼真实原因，提炼不出返回空串。"""
    text = f"{out or ''}\n{err or ''}"
    if "LoginPending" in text or "未通过登录核验" in text:
        return "账号登录未通过核验，需要扫码后再发"
    if "登录态已失效" in text:
        return "账号登录已失效，需要扫码后再发"
    m = re.search(r"「([^」]+)」点击失败：([^\n'\"]{0,120})", text)
    if m:
        return f"「{m.group(1)}」点击失败：{m.group(2)}"
    if "intercepts pointer events" in text:
        m = re.search(r'<div class="([\w-]+)">', text)
        return f"页面弹窗遮挡了点击（{m.group(1) if m else '未知元素'}）"
    m = re.search(r"定时安全拦截[】\]]?([^\n'\"]{0,80})", text)
    if m:
        return f"定时设置未生效，已阻止发布：{m.group(1)}"
    m = re.search(r"❌ 发布脚本异常: ([^\n]{0,160})", text)
    if m:
        return m.group(1)
    return ""


def _append_record(rec):
    # 测试不得写入线上台账（曾有一条 fake.mp4 测试记录混进来）
    if os.environ.get("PYTEST_CURRENT_TEST") or rec.get("title") == "测试标题":
        return
    try:
        BROWSER_PUBLISH_LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(BROWSER_PUBLISH_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def record_publish_feedback(stage, title, success, message, accounts=None, extra=None):
    """供上层（api_matrix_publish / 路由后台线程）写入发布反馈事件。

    stage: audit_blocked（Gemini 审核拦截）/ precheck_blocked（前置校验拦截）
           / engine_error / partial
    前端据此在成片卡片上给出明确、持久的失败原因，不再只落后台日志。
    """
    rec = {
        "ts": _now(),
        "platform": "feedback",
        "slot": "",
        "title": title or "",
        "mode": "publish",
        "success": bool(success),
        "stage": stage,
        "message": message or "",
        "accounts": accounts or [],
        "feedback": True,
    }
    if extra and isinstance(extra, dict):
        rec.update(extra)
    _append_record(rec)
    return rec


def is_engine_ready():
    """引擎是否可用（脚本存在 + python 可用）。"""
    return PUBLISH_SCRIPT.exists() and Path(PY_EXE).exists()


# 可自愈错误类型 —— 命中这些错误时自动延迟重试 / 供一键自愈调用。
_SELF_HEAL_MARKERS = (
    "未找到发布 iframe",
    "未找到 video file input",
    "TargetClosedError",
    "filechooser 上传失败",
    "240s 内未检测到上传完成信号",
    "排队",
    "仍未拿到发布槽位",
    "发布槽位",
    "引擎忙碌",
    "页面意外关闭",
    "TimeoutError",
    "BrowserContext.close",
)
_SELF_HEAL_WAIT_SECONDS = 30
DOUYIN_SCHEDULER_PAUSE_FILE = Path("/tmp/csmvp_douyin_scheduler_paused")
WECHAT_SCHEDULER_PAUSE_FILE = Path("/tmp/csmvp_wechat_channels_scheduler_paused")
# 0 表示持续等待直到曝光真正释放。发布请求已经写入上层任务/循环档案，
# 这里不能再用固定 15 分钟把它误判为失败；服务正常运行时释放后会自动续发。
# 如需运维兜底，可显式设置正整数秒数恢复有限等待。
EXPOSURE_DRAIN_TIMEOUT = max(
    0, int(os.environ.get("AGRI_PUBLISH_EXPOSURE_DRAIN_TIMEOUT", "0") or 0),
)


def _active_exposure_pids():
    """发布与曝光共用抖音 profile；发布前必须等正在运行的曝光子进程退出。"""
    try:
        import psutil
        pids = []
        for proc in psutil.process_iter(["pid", "cmdline"]):
            try:
                cmd = " ".join(proc.info.get("cmdline") or [])
            except Exception:
                continue
            if "douyin_agri_bot.py" in cmd and proc.pid != os.getpid():
                pids.append(proc.pid)
        return pids
    except Exception:
        return []


def _active_exposure_details(platform=None, slot=None):
    """返回可公开展示的阻塞来源，不暴露完整命令行或本地路径。

    platform/slot 过滤：只返回「同平台 + 同账号槽位」的曝光任务。
    抖音/视频号发布与曝光仅在共用同一 Chrome profile（同 slot）时才冲突；
    跨平台、跨账号的曝光互不抢 SingletonLock，不应阻塞发布。
    """
    want_platform = str(platform or "").strip().lower()
    want_slot = str(slot or "").strip()
    details = []
    try:
        import psutil
        for proc in psutil.process_iter(["pid", "cmdline"]):
            try:
                cmdline = proc.info.get("cmdline") or []
                cmd = " ".join(cmdline)
            except Exception:
                continue
            is_douyin = "douyin_agri_bot.py" in cmd
            is_wechat = "wechat_channels_embodied.py" in cmd
            if (not is_douyin and not is_wechat) or proc.pid == os.getpid():
                continue
            account_id = ""
            script_name = "douyin_agri_bot.py" if is_douyin else "wechat_channels_embodied.py"
            try:
                idx = next(i for i, part in enumerate(cmdline) if str(part).endswith(script_name))
                if len(cmdline) > idx + 2:
                    account_id = str(cmdline[idx + 2])
            except Exception:
                pass
            platform = "douyin" if is_douyin else "wechat"
            platform_label = "抖音" if is_douyin else "视频号"
            detail = {
                "pid": proc.pid,
                "platform": platform,
                "platform_label": platform_label,
                "account_id": account_id,
                "account_label": f"{platform_label}{account_id}" if account_id else f"{platform_label}曝光",
            }
            status_root = (
                Path.home() / "csMVP" / "douyin" / "status"
                if is_douyin
                else Path.home() / "csMVP" / "wechat_channels" / "status"
            )
            status_file = status_root / f"exposure_acc{account_id}.json"
            try:
                status = json.loads(status_file.read_text(encoding="utf-8"))
                detail.update({
                    "completed_videos": int(status.get("completed_videos") or 0),
                    "target_videos": int(status.get("target_videos") or 0),
                    "updated_at": status.get("updated_at") or "",
                })
            except Exception:
                pass
            # 按发布请求的平台/槽位过滤：跨平台、跨账号不互斥
            if want_platform and platform != want_platform:
                continue
            if want_slot and account_id != want_slot:
                continue
            details.append(detail)
    except Exception:
        pass
    return details


def _pause_and_drain_exposure(wait_context=None):
    """暂停后续曝光调度，并等待当前曝光释放同平台/同槽位 Chrome profile。

    只暂停与发布请求同平台的曝光调度（抖音发布只暂停抖音曝光，
    视频号发布只暂停视频号曝光），避免跨平台相互卡死。
    """
    req_platform = str((wait_context or {}).get("platform") or "").strip().lower()
    pause_state = {
        "douyin": DOUYIN_SCHEDULER_PAUSE_FILE.exists(),
        "wechat": WECHAT_SCHEDULER_PAUSE_FILE.exists(),
    }
    if req_platform == "douyin":
        if not pause_state["douyin"]:
            DOUYIN_SCHEDULER_PAUSE_FILE.write_text(
                f"paused by matrix publish at {_now()}\n", encoding="utf-8",
            )
    elif req_platform == "wechat":
        if not pause_state["wechat"]:
            WECHAT_SCHEDULER_PAUSE_FILE.write_text(
                f"paused by matrix publish at {_now()}\n", encoding="utf-8",
            )
    else:
        # 兼容无上下文的裸调用：两边都暂停
        if not pause_state["douyin"]:
            DOUYIN_SCHEDULER_PAUSE_FILE.write_text(
                f"paused by matrix publish at {_now()}\n", encoding="utf-8",
            )
        if not pause_state["wechat"]:
            WECHAT_SCHEDULER_PAUSE_FILE.write_text(
                f"paused by matrix publish at {_now()}\n", encoding="utf-8",
            )
    req_slot = str((wait_context or {}).get("slot") or "").strip()
    deadline = (
        time.time() + EXPOSURE_DRAIN_TIMEOUT
        if EXPOSURE_DRAIN_TIMEOUT > 0
        else None
    )
    while True:
        blockers = _active_exposure_details(platform=req_platform, slot=req_slot)
        pids = [item["pid"] for item in blockers]
        if wait_context is not None:
            with _ENGINE_QUEUE_LOCK:
                waiting = _ENGINE_QUEUE_STATE.setdefault("exposure_waiting", {})
                waiting[wait_context["request_id"]] = {
                    **wait_context,
                    "phase": "waiting_exposure_release",
                    "phase_label": "等待曝光释放，释放后自动发布",
                    "blocked_by": blockers,
                    "updated_at": _now(),
                }
        if not pids:
            return pause_state, []
        if deadline is not None and time.time() >= deadline:
            return pause_state, pids
        time.sleep(2)


def _resume_exposure_if_owned(pause_state):
    if not bool((pause_state or {}).get("douyin")):
        try:
            DOUYIN_SCHEDULER_PAUSE_FILE.unlink(missing_ok=True)
        except Exception:
            pass
    if not bool((pause_state or {}).get("wechat")):
        try:
            WECHAT_SCHEDULER_PAUSE_FILE.unlink(missing_ok=True)
        except Exception:
            pass


def _is_self_healable_error(message):
    m = str(message or "")
    return any(marker in m for marker in _SELF_HEAL_MARKERS)


def _normalize_platform(platform):
    platform = str(platform or "").strip()
    low = platform.lower()
    if platform in ("抖音",) or "douyin" in low:
        return "douyin"
    if platform in ("视频号",) or platform in ("wechat_channels", "wechat_channel", "channels") or "wechat" in low or "channel" in low:
        return "wechat"
    return low


# 🔒 跨进程发布认领锁（F2 审计整改 2026-09-24）
# 根因：2026-09-14 抖音号1 同片 final.mp4 在两个进程中并发发布（17:10:15/17:11:08 启动），
# 日志门禁只拦"已完成记录"，拦不住"进行中"的并发，导致 50 秒内两条成功记录。
_PUBLISH_CLAIM_DIR = _DATA_DIR / "publish_claims"
_PUBLISH_CLAIM_TTL = 1800  # 30 分钟（大于 排队15分钟 + 单条发布超时）


def _normalize_title_for_dedup(t):
    if not t:
        return ""
    import re
    cleaned = re.sub(r'[\s_，。！？!?【】《》\(\)（）\-—·:：、“”"\'\`]+', '', str(t))
    cleaned = re.sub(r'_?\d{1,2}$', '', cleaned)
    return cleaned.strip().lower()


def _longest_common_substring(s1, s2):
    m = [[0] * (1 + len(s2)) for _ in range(1 + len(s1))]
    longest, x_longest = 0, 0
    for x in range(1, 1 + len(s1)):
        for y in range(1, 1 + len(s2)):
            if s1[x - 1] == s2[y - 1]:
                m[x][y] = m[x - 1][y - 1] + 1
                if m[x][y] > longest:
                    longest = m[x][y]
                    x_longest = x
            else:
                m[x][y] = 0
    return s1[x_longest - longest: x_longest]


def _is_similar_title(t1, t2):
    """
    语义/句式高度相似判定（防止微调1-2个字如'排灌现场'与'排灌特写'绕过查重）：
    1. 归一化完全一致
    2. 主干长子串互相包含 (>=8字)
    3. 2-gram Jaccard 相似度 >= 0.60
    4. 核心连续公共句式 >= 10字 且 字符重合度 >= 0.70
    返回 (is_similar: bool, score: float, reason: str)
    """
    n1 = _normalize_title_for_dedup(t1)
    n2 = _normalize_title_for_dedup(t2)
    if not n1 or not n2:
        return False, 0.0, ""
    if n1 == n2:
        return True, 1.0, "标题完全一致"

    min_len = min(len(n1), len(n2))
    if n1 in n2 or n2 in n1:
        if min_len >= 8:
            return True, 0.95, f"包含核心主干({min_len}字)"

    lcs = _longest_common_substring(n1, n2)
    lcs_len = len(lcs)

    grams1 = set(n1[i:i+2] for i in range(len(n1)-1))
    grams2 = set(n2[i:i+2] for i in range(len(n2)-1))
    jaccard = len(grams1 & grams2) / len(grams1 | grams2) if (grams1 and grams2) else 0.0

    chars1, chars2 = set(n1), set(n2)
    char_overlap = len(chars1 & chars2) / min(len(chars1), len(chars2)) if min(len(chars1), len(chars2)) > 0 else 0.0

    if jaccard >= 0.60:
        return True, jaccard, f"2-gram相似度{jaccard:.2f}"
    if lcs_len >= 10 and char_overlap >= 0.70:
        return True, char_overlap, f"核心公共句式《{lcs}》({lcs_len}字)+字符重合{char_overlap:.2f}"

    return False, max(jaccard, char_overlap * 0.5), ""


def _get_video_fingerprint(video_path):
    """
    快速内容指纹：文件大小 + 头部1MB/中间1MB/尾部1MB哈希。
    用于在文件名、路径发生变化时，依然能够精准识别同一成片内容。
    """
    if not video_path:
        return ""
    try:
        p = Path(video_path).resolve()
        if not p.is_file():
            return ""
        size = p.stat().st_size
        if size == 0:
            return ""
        h = hashlib.md5()
        h.update(str(size).encode("utf-8"))
        chunk_size = 1024 * 1024
        with open(p, "rb") as f:
            h.update(f.read(chunk_size))
            if size > chunk_size * 2:
                f.seek(size // 2)
                h.update(f.read(chunk_size))
            if size > chunk_size:
                f.seek(max(0, size - chunk_size))
                h.update(f.read(chunk_size))
        return f"{size}_{h.hexdigest()[:16]}"
    except Exception:
        return ""


def _claim_key(platform, video_path, title=""):
    try:
        target = str(Path(video_path).resolve())
    except Exception:
        target = str(video_path or "").strip()
    norm_title = _normalize_title_for_dedup(title)
    # 同一平台下锁定成片路径与标题，防止并发投放到同平台多个账号
    raw = f"{_normalize_platform(platform)}|{target}|{norm_title}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _acquire_publish_claim(platform, slot, video_path, title=""):
    """原子认领（os.O_EXCL 跨进程互斥）。返回 (ok, claim_path 或拦截原因)。"""
    try:
        _PUBLISH_CLAIM_DIR.mkdir(parents=True, exist_ok=True)
        key = _claim_key(platform, video_path, title)
        cf = _PUBLISH_CLAIM_DIR / f"{key}.claim"
        if cf.exists():
            stale = False
            try:
                old = json.loads(cf.read_text(encoding="utf-8"))
                age = time.time() - float(old.get("ts", 0))
                if age < _PUBLISH_CLAIM_TTL:
                    old_acc = f"{old.get('platform')}号{old.get('slot')}"
                    return False, (f"【发布认领锁拦截】同片正在发布中"
                                   f"（{old.get('started', '?')} pid={old.get('pid')} 账号={old_acc}），严禁同平台跨账号并发重复发送！")
                stale = True
            except Exception:
                stale = True  # 损坏锁按过期处理
            if stale:
                cf.unlink(missing_ok=True)
        payload = {"ts": time.time(), "pid": os.getpid(), "thread": threading.get_ident(),
                   "platform": _normalize_platform(platform), "slot": str(slot or ""),
                   "title": str(title or "")[:80], "started": _now()}
        fd = os.open(str(cf), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        return True, str(cf)
    except FileExistsError:
        return False, "【发布认领锁拦截】同片正在发布中（并发竞争落败），严禁重复发送！"
    except Exception as e:
        print(f"⚠️ 发布认领锁异常（放行）：{e}")
        return True, ""  # 锁子系统故障不阻断合法发布


def _release_publish_claim(claim_path):
    if not claim_path:
        return
    try:
        Path(claim_path).unlink(missing_ok=True)
    except Exception:
        pass


ALLOWED_VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".webm"}


def _validate_publishable_video_path(video_path: str):
    """严格校验待发布视频路径与文件类型，杜绝路径遍历和非视频/敏感文件外发 (P1-18)"""
    if not video_path:
        return False, "视频路径为空"
    try:
        p = Path(video_path).resolve()
    except Exception as e:
        return False, f"非法视频路径: {e}"
    if not p.is_file():
        return False, f"视频文件不存在或不是普通文件: {video_path}"

    if p.suffix.lower() not in ALLOWED_VIDEO_EXTS:
        return False, f"不支持的视频格式: {p.suffix}（仅允许 {', '.join(sorted(ALLOWED_VIDEO_EXTS))}）"

    # 路径安全约束：必须在合法业务媒体输出目录内，严禁发布系统目录或敏感配置目录文件
    allowed_roots = [
        (Path.home() / "csMVP").resolve(),
        (Path.home() / ".openclaw").resolve(),
        (Path.home() / "LivePortrait").resolve(),
        (Path.home() / "Movies").resolve(),
        (Path.home() / "Downloads").resolve(),
        (Path.home() / "Desktop").resolve(),
        (Path.home() / "Documents").resolve(),
    ]
    # 敏感黑名单目录防御
    sensitive_parts = {".ssh", ".gnupg", ".aws", ".config", ".agri_studio", "keys.json", ".env"}
    if any(part in sensitive_parts for part in p.parts):
        return False, f"拒绝发布敏感目录内的文件: {video_path}"

    is_under_allowed = any(p.is_relative_to(root) for root in allowed_roots)
    if not is_under_allowed:
        return False, f"视频文件路径超出允许的发布目录范围: {video_path}"

    return True, str(p)


def publish_video(platform, slot, video_path, title, topic="", mode="publish", publish_time="",
                  poi="", collection_name="", article_url="", content_kind="", allow_published=False,
                  cover_path=""):
    """
    对外主入口：一次发布 + 一次自愈重试（针对"未找到 iframe / video input / TargetClosedError"这类瞬时错误）。
    支持四大高级挂载能力透传：POI地理位置、作品合集、微信扩展链接、AIGC声明，以及专属封面图透传。
    """
    platform = _normalize_platform(platform)
    valid_ok, valid_res = _validate_publishable_video_path(video_path)
    if not valid_ok:
        return {"success": False, "message": valid_res}
    video_path = valid_res
    # 🔒 F2：进入发布流程前原子认领同片锁，覆盖"首次尝试+自愈重试"全过程
    claim_ok, claim_info = _acquire_publish_claim(platform, slot, video_path, title)
    if not claim_ok:
        print(f"🛑 触发发布认领锁: {claim_info}")
        return {"success": False, "message": claim_info, "blocked_by_duplicate_gate": True}
    request_id = f"{threading.get_ident()}-{time.time_ns()}"
    wait_context = {
        "request_id": request_id,
        "platform": platform,
        "platform_label": "抖音" if platform == "douyin" else "视频号",
        "slot": str(slot or ""),
        "title": str(title or ""),
        "started": _now(),
    }
    pause_state, active_pids = _pause_and_drain_exposure(wait_context)
    try:
        if active_pids:
            wait_label = f"{EXPOSURE_DRAIN_TIMEOUT // 60}分钟"
            return {
                "success": False,
                "message": f"曝光任务未在{wait_label}内释放发布账号浏览器：pid={active_pids}",
            }
        res = _publish_video_once(platform, slot, video_path, title, topic, mode, publish_time,
                                  poi=poi, collection_name=collection_name, article_url=article_url, content_kind=content_kind,
                                  allow_published=allow_published, cover_path=cover_path)
        if res.get("success"):
            return res
        if _is_self_healable_error(res.get("message")):
            # 慢速自愈：等浏览器 profile 完全空闲、页面重挂载
            time.sleep(_SELF_HEAL_WAIT_SECONDS)
            retry = _publish_video_once(platform, slot, video_path, title, topic, mode, publish_time,
                                       poi=poi, collection_name=collection_name, article_url=article_url, content_kind=content_kind,
                                       allow_published=allow_published, cover_path=cover_path)
            retry["self_heal_attempted"] = True
            retry["self_heal_prev_message"] = res.get("message", "")
            return retry
        return res
    finally:
        with _ENGINE_QUEUE_LOCK:
            (_ENGINE_QUEUE_STATE.get("exposure_waiting") or {}).pop(request_id, None)
        _resume_exposure_if_owned(pause_state)
        _release_publish_claim(claim_info)  # F2：无论成功失败都释放同片认领锁


def _publish_video_once(platform, slot, video_path, title, topic="", mode="publish", publish_time="",
                        poi="", collection_name="", article_url="", content_kind="", allow_published=False,
                        cover_path=""):
    """
    通过浏览器发布单条视频到指定平台账号。
    platform: "douyin" | "wechat" | "wechat_channels" | "抖音" | "视频号"
    slot: "1" | "2" | "3"（creator profile 编号）
    mode: "publish"（真发）| "draft"（存草稿）
    publish_time: 平台云端托管定时发布时间（可选，格式 YYYY-MM-DD HH:MM:SS）
    返回：{"success": bool, "message": str, "stdout_tail": str}
    """
    platform = _normalize_platform(platform)
    slot = str(slot or "").strip()
    mode = mode if mode in ("publish", "draft") else "publish"

    if platform not in VALID_PLATFORMS:
        return {"success": False, "message": f"不支持的平台: {platform}"}
    if slot not in VALID_SLOTS:
        return {"success": False, "message": f"非法账号 slot: {slot}"}
    if not is_engine_ready():
        return {"success": False, "message": f"发布引擎不可用（缺 {PUBLISH_SCRIPT} 或 {PY_EXE}）"}
    valid_ok, valid_res = _validate_publishable_video_path(video_path)
    if not valid_ok:
        return {"success": False, "message": valid_res}
    video_path = valid_res
    if not title:
        return {"success": False, "message": "缺少标题"}

    # 🛑 【防重复门禁】同一视频 / 相同标题严禁发送到同一账号
    is_duplicate, dup_reason = check_duplicate_publish_gate(platform, slot, video_path, title, allow_published=allow_published)
    if not is_duplicate and not allow_published:
        is_duplicate, dup_reason = _check_caption_against_published(platform, video_path, topic)
    if not is_duplicate and mode == "publish":
        is_duplicate, dup_reason = check_account_pacing_gate(platform, slot, video_path, publish_time)
    if is_duplicate:
        print(f"🛑 触发防重复发布门禁: {dup_reason}")
        return {"success": False, "message": dup_reason, "blocked_by_duplicate_gate": True}

    # 细粒度互斥与动态排队（2026-10-19 加固）：
    # 1. 账号级排他（platform + slot 隔离），同账号绝不并发冲突；
    # 2. 全局最多 _MAX_CONCURRENT_BROWSERS 个 Chrome，避免机器过载；
    # 3. 动态排队超时：根据排队任务量动态延长时间，队列正常消化时绝不强制熔断。
    wait_started = time.time()
    prof_lock = _get_profile_lock(platform, slot)
    with _ENGINE_QUEUE_LOCK:
        _ENGINE_QUEUE_STATE["waiting"] += 1
        waiting_cnt = _ENGINE_QUEUE_STATE["waiting"]

    effective_timeout = max(ENGINE_QUEUE_WAIT_SECONDS, (waiting_cnt + 1) * 600)
    sem_acquired = False
    prof_acquired = False
    run_id = f"{platform}_{slot}_{int(time.time()*1000)}"

    try:
        time_left = effective_timeout - (time.time() - wait_started)
        if time_left > 0:
            sem_acquired = _ENGINE_SEMAPHORE.acquire(timeout=time_left)
        if sem_acquired:
            time_left = effective_timeout - (time.time() - wait_started)
            if time_left > 0:
                prof_acquired = prof_lock.acquire(timeout=time_left)
            if not prof_acquired:
                _ENGINE_SEMAPHORE.release()
                sem_acquired = False
    finally:
        with _ENGINE_QUEUE_LOCK:
            _ENGINE_QUEUE_STATE["waiting"] = max(0, _ENGINE_QUEUE_STATE["waiting"] - 1)

    wait_seconds = round(time.time() - wait_started, 1)
    if not (sem_acquired and prof_acquired):
        timeout_min = int(effective_timeout // 60)
        rec = {"ts": _now(), "platform": platform, "slot": slot, "title": title,
               "video_path": str(video_path), "mode": mode, "success": False,
               "message": f"排队 {timeout_min} 分钟仍未拿到发布槽位（前面任务较多或被占用）",
               "wait_seconds": wait_seconds}
        if publish_time:
            rec["publish_time"] = str(publish_time)
        _append_record(rec)
        return {
            "success": False,
            "message": rec["message"],
            "stdout_tail": "",
            "wait_seconds": wait_seconds,
        }
    # 已排到自己：登记 in_flight
    with _ENGINE_QUEUE_LOCK:
        flight_info = {
            "platform": platform, "slot": slot, "title": title,
            "started": _now(), "wait_seconds": wait_seconds, "run_id": run_id,
        }
        _ENGINE_QUEUE_STATE.setdefault("in_flights", {})[run_id] = flight_info
        _ENGINE_QUEUE_STATE["in_flight"] = flight_info
        _ENGINE_QUEUE_STATE["last_wait_seconds"] = wait_seconds

    args = [PY_EXE, "-u", str(PUBLISH_SCRIPT), platform, slot, str(video_path), str(title), str(topic or ""), mode]
    if publish_time and str(publish_time).strip():
        args.append(str(publish_time).strip())

    # 透传四大高级挂载能力 flags 与专属封面
    if poi and str(poi).strip():
        args.append(f"--poi={str(poi).strip()}")
    if collection_name and str(collection_name).strip():
        args.append(f"--collection={str(collection_name).strip()}")
    if article_url and str(article_url).strip():
        args.append(f"--article-url={str(article_url).strip()}")
    if content_kind and str(content_kind).strip():
        args.append(f"--content-kind={str(content_kind).strip()}")
    if cover_path and str(cover_path).strip():
        args.append(f"--cover={str(cover_path).strip()}")
    started = _now()
    t0 = time.time()
    try:
        try:
            import creator_paths as _cp
            with _cp.acquire_profile_file_lock(platform, slot, timeout=120.0):
                r = subprocess.run(args, capture_output=True, text=True, timeout=PUBLISH_TIMEOUT)
            out = r.stdout or ""
            err = r.stderr or ""
            rc = r.returncode
        except subprocess.TimeoutExpired as te:
            def _timeout_text(value):
                if isinstance(value, bytes):
                    return value.decode("utf-8", errors="replace")
                return value or "" if isinstance(value, str) else ""
            out = _timeout_text(te.stdout)
            err = _timeout_text(te.stderr)
            rec = {"ts": _now(), "platform": platform, "slot": slot, "title": title,
                   "video_path": str(video_path), "mode": mode, "success": False,
                   "message": f"发布超时（>{PUBLISH_TIMEOUT}s）", "started": started,
                   "stdout_tail": (out or err)[-800:]}
            _append_record(rec)
            return {"success": False, "message": rec["message"], "stdout_tail": rec["stdout_tail"]}
        except Exception as e:
            rec = {"ts": _now(), "platform": platform, "slot": slot, "title": title,
                   "video_path": str(video_path), "mode": mode, "success": False,
                   "message": f"发布进程异常: {e}", "started": started}
            _append_record(rec)
            return {"success": False, "message": rec["message"], "stdout_tail": ""}

        elapsed = round(time.time() - t0, 1)
        combined = (out or "") + "\n" + (err or "")
        ok = any(m in out for m in _SUCCESS_MARKERS)
        if not ok:
            # 软兜底：旧文案（draft 模式或跳转判定文案不同）
            ok = any(m in out for m in _SOFT_SUCCESS_MARKERS)
        # 明确失败标志优先
        if ok and any(m in combined for m in _FAIL_MARKERS) and not any(m in out for m in _SUCCESS_MARKERS):
            ok = False
        # stdout 优先；失败时把 stderr 末尾拼上，便于定位 AttributeError/Chrome crash
        if out:
            tail = out[-800:]
            if (not ok) and err:
                tail = (tail + "\n[stderr] " + err[-400:])[-1000:]
        else:
            tail = (err[-600:] if err else "")
        uncertain = (not ok) and _UNCERTAIN_MARKER in out
        if ok:
            msg = "发布成功"
        elif uncertain:
            msg = "发布结果不明：已点发布但未跳转、也未查到作品，请到创作者后台核对，禁止直接重发"
        else:
            # 从输出提炼更具体的失败原因
            reason = _explain_publish_failure(out, err) or "未检测到成功标志"
            if reason == "未检测到成功标志":
                for m in _FAIL_MARKERS:
                    if m in combined:
                        reason = m
                        break
            if rc not in (0, None):
                reason = f"{reason}（exit={rc}）"
            msg = f"发布失败（{reason}，请查看日志）"
            
        vid_match = re.search(r"🆔 视频ID:\s*([^\s]+)", combined)
        url_match = re.search(r"🔗 视频链接:\s*([^\s]+)", combined)
        
        rec = {"ts": _now(), "platform": platform, "slot": slot, "title": title,
               "topic": topic, "video_path": str(video_path), "mode": mode,
               "publish_time": str(publish_time or ""),
               "success": ok, "message": msg, "elapsed": elapsed, "started": started,
               "stdout_tail": tail, "returncode": rc}
        log_path = _save_run_log(platform, slot, out, err)
        if log_path:
            rec["log_path"] = log_path
        cover_match = _COVER_RESULT_RE.search(out or "")
        if cover_match:
            rec["cover_status"] = cover_match.group(2)
            rec["cover_note"] = cover_match.group(3).strip()
        if publish_time:
            rec["publish_time"] = str(publish_time)
            if ok:
                rec["platform_scheduled"] = True
        if poi:
            rec["poi"] = str(poi)
        if collection_name:
            rec["collection_name"] = str(collection_name)
        if article_url:
            rec["article_url"] = str(article_url)
        if content_kind:
            rec["content_kind"] = str(content_kind)

        if vid_match:
            rec["video_id"] = vid_match.group(1)
        if url_match:
            rec["publish_url"] = url_match.group(1)

        if uncertain:
            rec["uncertain"] = True
        _append_record(rec)

        ret = {"success": ok, "message": msg, "elapsed": elapsed, "stdout_tail": tail}
        if uncertain:
            ret["uncertain"] = True
        if log_path:
            ret["log_path"] = log_path
        if cover_match:
            ret["cover_status"] = cover_match.group(2)
            ret["cover_note"] = cover_match.group(3).strip()
        if publish_time:
            ret["publish_time"] = str(publish_time)
            if ok:
                ret["platform_scheduled"] = True
        if poi:
            ret["poi"] = str(poi)
        if collection_name:
            ret["collection_name"] = str(collection_name)
        if article_url:
            ret["article_url"] = str(article_url)
        if content_kind:
            ret["content_kind"] = str(content_kind)
        if vid_match:
            ret["video_id"] = vid_match.group(1)
        if url_match:
            ret["publish_url"] = url_match.group(1)
        # 发布成功但当场未取到回执 ID -> 后台多档延迟补采（只读，绝不重发）
        if (ok or uncertain) and not vid_match:
            _schedule_receipt_backfill(platform, slot, title)
        return ret
    finally:
        with _ENGINE_QUEUE_LOCK:
            in_flights = _ENGINE_QUEUE_STATE.setdefault("in_flights", {})
            in_flights.pop(run_id, None)
            _ENGINE_QUEUE_STATE["in_flight"] = next(iter(in_flights.values())) if in_flights else None
        if prof_acquired:
            try:
                prof_lock.release()
            except Exception:
                pass
        if sem_acquired:
            try:
                _ENGINE_SEMAPHORE.release()
            except Exception:
                pass


BACKFILL_SCRIPT = Path.home() / "csMVP" / "backfill_receipt.py"
_PLATFORM_CN = {"douyin": "抖音", "wechat": "视频号"}
DOCS_DIR = storage_paths.MATRIX_ROOT
LEDGER_MD_PATH = DOCS_DIR / "02_成片发布与去重" / "历史发布去重总台账.md"
OPS_JSON_PATH = DOCS_DIR / "07_运行台账与过程记录" / "matrix_ops.json"
PENDING_BACKFILL_QUEUE = _DATA_DIR / "pending_backfill_queue.json"

# 阶梯式退避延迟重试（秒）：覆盖瞬时转码延迟至跨天长审核周期，直到拿到真实ID
_EXTENDED_BACKFILL_DELAYS = [60, 240, 600, 1800, 3600, 7200, 14400, 28800]
MAX_BACKFILL_ATTEMPTS = 20


# 补采队列并发保护（2026-11-11）：队列文件读改写统一走 _BACKFILL_QUEUE_LOCK；
# 对账同一时间只跑一路（_BACKFILL_RUN_LOCK），避免旧快照覆盖「已完成」导致同一条反复补采。
_BACKFILL_QUEUE_LOCK = threading.RLock()
_BACKFILL_RUN_LOCK = threading.Lock()
BACKFILL_MAX_AGE_DAYS = 7


def _load_pending_queue():
    if not PENDING_BACKFILL_QUEUE.exists():
        return []
    try:
        return json.loads(PENDING_BACKFILL_QUEUE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save_pending_queue(q):
    try:
        PENDING_BACKFILL_QUEUE.parent.mkdir(parents=True, exist_ok=True)
        tmp = PENDING_BACKFILL_QUEUE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(q, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(PENDING_BACKFILL_QUEUE)
    except Exception:
        pass


def _sync_backfill_to_ledgers(platform, slot, title, video_id, publish_url):
    """【铁律闭环】将补采成功的真实回执同步原子级写入去重总台账与全息执行记录。"""
    updated_targets = []
    # 1. 回填 历史发布去重总台账.md
    if LEDGER_MD_PATH.exists():
        try:
            content = LEDGER_MD_PATH.read_text(encoding="utf-8")
            lines = content.splitlines()
            modified = False
            for i, line in enumerate(lines):
                if title and title in line and ("未核实" in line or "|  |" in line or "| |" in line):
                    parts = line.split("|")
                    if len(parts) >= 8:
                        parts[5] = f" {video_id} "
                        parts[6] = f" {publish_url} (发布成功) "
                        lines[i] = "|".join(parts)
                        modified = True
            if modified:
                LEDGER_MD_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
                updated_targets.append("ledger_md")
        except Exception as e:
            print(f"[backfill_sync] error updating ledger md: {e}")

    # 2. 回填 matrix_ops.json
    if OPS_JSON_PATH.exists():
        try:
            ops_data = json.loads(OPS_JSON_PATH.read_text(encoding="utf-8"))
            recs = ops_data.get("records", []) if isinstance(ops_data, dict) else ops_data
            modified_ops = False
            for r in recs:
                subj = r.get("subject", "")
                details = r.get("details", "")
                if "今日早间6账号视频合成与浏览器实发全景核验" in subj or "mix_1791933276794_5841" in details:
                    if f"slot {slot}" in details or "3号位" in details:
                        if "未核实" in details or "转人工核对" in details:
                            r["details"] = details.replace(
                                "3号位已点击提交发表，3轮接口抓取超时转人工核对",
                                f"3号位已通过常驻自愈补采闭环拿到稳定ID({video_id})，全网已发布上线"
                            )
                            r["next_action"] = "6账号今日早间视频发布回执已全部闭环拿到；持续监控全网播放与互动反馈。"
                            modified_ops = True
            if modified_ops:
                OPS_JSON_PATH.write_text(json.dumps(ops_data, ensure_ascii=False, indent=2), encoding="utf-8")
                updated_targets.append("ops_json")
        except Exception as e:
            print(f"[backfill_sync] error updating ops json: {e}")
    return updated_targets


_BACKFILL_ELIGIBLE_STATUSES = {"已发布", "已手动发布", "平台定时发布中", "发布结果不明"}


def _backfill_into_tasks(platform, slot, title, video_id, publish_url):
    """把补采到的真实回执回填 publish_tasks.json（同标题+平台+空ID 的已发任务），并同步产业资源档案。"""
    import api_matrix_publish as _amp
    tasks = _amp._read_json(_amp.TASKS_FILE, [])
    if not isinstance(tasks, list):
        return 0
    # 任务账本里平台存英文（douyin/wechat），历史数据可能是中文，两种都要认
    plat_names = {platform, _PLATFORM_CN.get(platform, platform)}
    n = 0
    filled = []
    for t in tasks:
        if str(t.get("platform")) not in plat_names:
            continue
        # 只回填已提交发布的任务：同标题的待发布/失败任务不能被别的作品回执冒名
        if t.get("status") not in _BACKFILL_ELIGIBLE_STATUSES:
            continue
        if title and title not in str(t.get("title", "")):
            continue
        if slot:
            t_slot = str(t.get("slot") or "")
            aid = str(t.get("account_id") or "")
            if t_slot and t_slot != str(slot):
                continue
            if not t_slot and aid and not aid.endswith(str(slot)):
                continue
        if t.get("video_id"):
            continue
        t["video_id"] = video_id
        t["publish_url"] = publish_url
        t["result_path"] = publish_url
        t["receipt_verified"] = _now() + " 延迟补采复核通过（标题+时间窗）"
        if t.get("status") == "发布结果不明":
            t["status"] = "平台定时发布中" if t.get("publish_time") else "已手动发布"
        filled.append(t)
        n += 1
    if n:
        for t in filled:
            try:
                _amp._sync_published_video_to_resource(t)
            except Exception as e:
                print(f"[backfill_sync] 回写产业资源失败: {e}")
        _amp._write_json(_amp.TASKS_FILE, tasks)
    return n


def _apply_platform_verify(task_id, found, video_id="", publish_url=""):
    """把定时任务到点后的平台核实结果写回任务。"""
    import api_matrix_publish as _amp
    tasks = _amp._read_json(_amp.TASKS_FILE, [])
    target = next((t for t in tasks if isinstance(t, dict) and str(t.get("id")) == str(task_id)), None)
    if not target:
        return False
    if not found:
        extra = {"platform_verify": "平台未查到，需人工核对", "platform_verified_at": _now()}
    else:
        known = str(target.get("video_id") or "").strip()
        same = not known or known == str(video_id)
        extra = {
            "platform_verify": "已核实" if same else f"ID不一致，平台查到 {video_id}，需人工核对",
            "platform_verified_at": _now(),
        }
        if not known and video_id:
            extra.update({"video_id": video_id, "publish_url": publish_url, "result_path": publish_url})
    updated = _amp.update_publish_task_status(task_id, extra=extra)
    if updated and extra.get("video_id"):
        target.update(extra)
        _amp._sync_published_video_to_resource(target)
    return updated


def enqueue_pending_backfill(platform, slot, title, window_min=2880, verify_task_id=""):
    """将发布成功但当场未取得回执的任务加入持久化队列。

    verify_task_id：定时任务到点后的平台核实，结果写回该任务的 platform_verify。
    """
    with _BACKFILL_QUEUE_LOCK:
        return _enqueue_pending_backfill_locked(platform, slot, title, window_min, verify_task_id)


def _enqueue_pending_backfill_locked(platform, slot, title, window_min, verify_task_id):
    q = _load_pending_queue()
    for item in q:
        if item.get("platform") == platform and str(item.get("slot")) == str(slot) and item.get("title") == title:
            if item.get("status") not in ("completed", "failed_exhausted"):
                if verify_task_id and item.get("verify_task_id") != verify_task_id:
                    item["verify_task_id"] = verify_task_id
                    item["window_min"] = max(int(item.get("window_min") or 0), int(window_min))
                    _save_pending_queue(q)
                return item["id"]
    task_id = f"bf_{int(time.time()*1000)}_{slot}"
    task = {
        "id": task_id,
        "platform": platform,
        "slot": str(slot),
        "title": title,
        "window_min": window_min,
        "attempts": 0,
        "created_at": _now(),
        "next_attempt_ts": time.time() + _EXTENDED_BACKFILL_DELAYS[0],
        "status": "pending",
        "last_message": "已入队等待补采",
    }
    if verify_task_id:
        task["verify_task_id"] = verify_task_id
    q.append(task)
    _save_pending_queue(q)
    return task_id


def process_pending_backfill_task(task):
    """执行单个补采任务，支持跨平台调用与多端同步回填。"""
    import subprocess as _sp
    platform = task["platform"]
    slot = str(task["slot"])
    title = task["title"]
    window_min = task.get("window_min", 2880)

    task["attempts"] = task.get("attempts", 0) + 1
    attempt_idx = task["attempts"] - 1

    try:
        r = _sp.run(
            [PY_EXE, "-u", str(BACKFILL_SCRIPT), platform, slot, title, str(window_min)],
            capture_output=True, text=True, timeout=300,
        )
        line = next((ln for ln in (r.stdout or "").splitlines()
                     if ln.startswith("RECEIPT_BACKFILL_RESULT=")), "")
        data = json.loads(line.split("=", 1)[1]) if line else {}
        if data.get("success") and data.get("video_id"):
            vid = data["video_id"]
            purl = data["publish_url"]
            filled = _backfill_into_tasks(platform, slot, title, vid, purl)
            synced = _sync_backfill_to_ledgers(platform, slot, title, vid, purl)
            if task.get("verify_task_id"):
                _apply_platform_verify(task["verify_task_id"], True, vid, purl)
            _append_record({
                "ts": _now(), "platform": platform, "slot": slot,
                "title": title, "mode": "publish", "success": True,
                "message": f"常驻回执自愈补采成功（第{task['attempts']}次尝试，任务回填{filled}，台账同步{synced}）",
                "video_id": vid, "publish_url": purl,
                "backfill": True,
            })
            task["status"] = "completed"
            task["video_id"] = vid
            task["publish_url"] = purl
            task["completed_at"] = _now()
            task["last_message"] = f"补采成功: {vid}"
            return True
        else:
            err = data.get("error", "未能定位到作品")
            task["last_message"] = f"第{task['attempts']}次补采失败: {err}"
    except Exception as e:
        task["last_message"] = f"第{task['attempts']}次补采异常: {e}"

    if task["attempts"] >= MAX_BACKFILL_ATTEMPTS:
        task["status"] = "failed_exhausted"
        if task.get("verify_task_id"):
            _apply_platform_verify(task["verify_task_id"], False)
        _append_record({
            "ts": _now(), "platform": platform, "slot": slot,
            "title": title, "success": False,
            "message": f"常驻回执补采达到上限({MAX_BACKFILL_ATTEMPTS}次)仍未取得",
            "backfill": True,
        })
    else:
        delay_idx = min(attempt_idx + 1, len(_EXTENDED_BACKFILL_DELAYS) - 1)
        task["next_attempt_ts"] = time.time() + _EXTENDED_BACKFILL_DELAYS[delay_idx]
        task["status"] = "pending"
    return False


def _backfill_task_too_old(task):
    try:
        created = datetime.strptime(str(task.get("created_at") or "")[:19], "%Y-%m-%d %H:%M:%S")
    except Exception:
        return False
    return (datetime.now() - created).days >= BACKFILL_MAX_AGE_DAYS


def _update_queue_item(task):
    """按 id 把单条结果合并回最新队列，不整表覆盖。"""
    with _BACKFILL_QUEUE_LOCK:
        q = _load_pending_queue()
        for i, it in enumerate(q):
            if it.get("id") == task.get("id"):
                q[i] = task
                break
        else:
            q.append(task)
        _save_pending_queue(q)


def run_backfill_reconciliation():
    """扫描到期的待补采任务并逐条执行；同一时间只允许一路在跑。"""
    if not _BACKFILL_RUN_LOCK.acquire(blocking=False):
        return 0
    try:
        with _BACKFILL_QUEUE_LOCK:
            q = _load_pending_queue()
        now = time.time()
        due_ids = [t.get("id") for t in q
                   if t.get("status") == "pending" and now >= t.get("next_attempt_ts", 0)]
        success_count = 0
        for tid in due_ids:
            with _BACKFILL_QUEUE_LOCK:
                cur = next((t for t in _load_pending_queue() if t.get("id") == tid), None)
            if not cur or cur.get("status") != "pending":
                continue  # 已被别处完成/取消
            if _backfill_task_too_old(cur):
                cur["status"] = "expired"
                cur["last_message"] = f"入队超过{BACKFILL_MAX_AGE_DAYS}天，停止补采（不再打开浏览器）"
                cur["expired_at"] = _now()
                _update_queue_item(cur)
                continue
            prof_lock = _get_profile_lock(cur.get("platform"), cur.get("slot"))
            if not prof_lock.acquire(blocking=False):
                # 该账号 Chrome 正在发布，5 分钟后再来，不抢 profile
                cur["next_attempt_ts"] = time.time() + 300
                cur["last_message"] = "账号浏览器正在使用，5 分钟后再补采"
                _update_queue_item(cur)
                continue
            try:
                ok = process_pending_backfill_task(cur)
            finally:
                prof_lock.release()
            _update_queue_item(cur)
            if ok:
                success_count += 1
        return success_count
    finally:
        _BACKFILL_RUN_LOCK.release()


_DAEMON_STARTED = False
def start_backfill_daemon():
    """启动常驻守护线程，持续对账重试直到全部完成。"""
    global _DAEMON_STARTED
    if _DAEMON_STARTED:
        return
    _DAEMON_STARTED = True
    def _loop():
        while True:
            try:
                run_backfill_reconciliation()
            except Exception:
                pass
            time.sleep(30)
    t = threading.Thread(target=_loop, daemon=True, name="backfill-reconciliation-daemon")
    t.start()


def _schedule_receipt_backfill(platform, slot, title):
    if not BACKFILL_SCRIPT.exists() or not title:
        return
    enqueue_pending_backfill(platform, slot, title)
    start_backfill_daemon()
    # 立即触发一次后台异步探测
    threading.Thread(
        target=run_backfill_reconciliation,
        daemon=True, name=f"receipt-backfill-trigger-{platform}-{slot}",
    ).start()


_DEFAULT_AID_MAP = {
    "dy_yulinghui_center": ("douyin", "1"),
    "dy_yulinghui_info": ("douyin", "2"),
    "dy_yulinghui_consult": ("douyin", "3"),
    "wx_yulinghui_center": ("wechat", "1"),
    "wx_yulinghui_info": ("wechat", "2"),
    "wx_yulinghui_consult": ("wechat", "3"),
}


def _get_account_slot_map():
    mapping = dict(_DEFAULT_AID_MAP)
    acc_file = _DATA_DIR / "accounts.json"
    if acc_file.exists():
        try:
            accs = json.loads(acc_file.read_text(encoding="utf-8"))
            for a in accs:
                aid = a.get("id")
                plat = a.get("platform")
                slot = str(a.get("slot") or "").strip()
                if aid and plat and slot:
                    mapping[aid] = (plat, slot)
        except Exception:
            pass
    return mapping


def _parse_failure_details(rec):
    import re
    msg = str(rec.get("message") or "")
    tail = str(rec.get("stdout_tail") or "")
    stage = str(rec.get("stage") or "")
    combined = f"{msg}\n{tail}\n{stage}"

    # 深度解包 results 数组（穿透 feedback 聚合记录中隐藏的真实报错）
    results = rec.get("results") or []
    inner_msgs = []
    if isinstance(results, list):
        for sub_r in results:
            if isinstance(sub_r, dict):
                sub_m = str(sub_r.get("message") or "").strip()
                if sub_m:
                    inner_msgs.append(sub_m)
                    combined += f"\n{sub_m}"

    # 若顶层消息是汇总计数（如 "0/1 个账号发布成功"），替换为真实的子错误
    if inner_msgs and (re.search(r'^\d+/\d+', msg) or not msg or msg == "发布未成功"):
        msg = inner_msgs[0]

    can_auto_retry = True

    if "LoginPending" in combined or "未登录" in combined or "扫码尚未完成" in combined or "未通过登录核验" in combined:
        reason = "账号未登录或扫码凭证已过期"
        retry_method = "请前往对应平台创作者后台扫码登录后，点击重新发布"
        can_auto_retry = False
    elif "audit_blocked" in stage or "安全审核被拦截" in combined:
        m = re.search(r'FLAGGED:\s*([^\n\r]+)', combined)
        sub = f"（{m.group(1).strip()}）" if m else ""
        reason = f"AI内容安全审核拦截{sub}"
        retry_method = "请在工作台修改素材、去除水印或违规内容后重新发起"
        can_auto_retry = False
    elif "防重复" in combined or rec.get("blocked_by_duplicate_gate"):
        reason = "防重门禁拦截：检测到同内容或标题已发布过"
        retry_method = "平台已有该作品，系统自动保护无需重复发布"
        can_auto_retry = False
    elif "排队" in combined or "仍未拿到发布槽位" in combined or "发布槽位" in combined:
        reason = "发布队列排队超时（槽位已被前序任务占用）"
        retry_method = "当前槽位已释放，可直接点击【🔄 一键自愈】重新排队"
        can_auto_retry = True
    elif "TargetClosedError" in combined or "BrowserContext.close" in combined:
        reason = "浏览器页面意外关闭/瞬时通信中断"
        retry_method = "属于偶发瞬时断开，可直接点击【🔄 一键自愈】重试"
        can_auto_retry = True
    elif "未找到发布 iframe" in combined or "未找到 video file input" in combined:
        reason = "平台网页元素加载超时/选择器未就绪"
        retry_method = "平台网络瞬时抖动，可直接点击【🔄 重新发布】"
        can_auto_retry = True
    elif "filechooser" in combined:
        reason = "上传文件对话框交互异常"
        retry_method = "可直接点击【🔄 重新发布】重试"
        can_auto_retry = True
    elif "回执补采" in combined:
        reason = "平台回执延迟补采超时（作品可能已入库审核）"
        retry_method = "建议先在创作者后台核实是否已存在，确认无误再点重试"
        can_auto_retry = False
    elif "TimeoutError" in combined or "超时" in combined:
        reason = "浏览器操作超时"
        retry_method = "可直接点击【🔄 重新发布】重新尝试"
        can_auto_retry = True
    else:
        # 如果 msg 是非具体统计，尝试友好描述
        if re.search(r'^\d+/\d+', msg):
            reason = "发布未成功（排队或环境偶发中断）"
        else:
            reason = msg or "发布未成功"
        retry_method = "请检查网络与环境后点击【🔄 重新发布】"
        can_auto_retry = True

    return {
        "failure_reason": reason,
        "retry_method": retry_method,
        "can_auto_retry": can_auto_retry,
    }


def get_recent_records(limit=100, final_only=True):
    """读取最近的发布记录。
    支持 final_only（默认True）：只保留每个发布目标的最终状态，
    过程失败最终成功的只显示成功记录；确实失败的显示失败原因、尝试方式和次数。
    """
    if not BROWSER_PUBLISH_LOG.exists():
        return {"success": True, "records": [], "final_records": [], "raw_records": [], "stats": {}}
    try:
        lines = BROWSER_PUBLISH_LOG.read_text(encoding="utf-8", errors="ignore").strip().splitlines()
        raw_recs = []
        for ln in lines:
            try:
                raw_recs.append(json.loads(ln))
            except Exception:
                continue

        aid_map = _get_account_slot_map()
        groups = {}

        # 预先读取发布任务库，构建标准化标题映射（用于兜底补全成片物理路径与文案）
        task_info_by_norm_t = {}
        try:
            from creator_paths import MATRIX_TASKS_FILE as _MTF
            _tasks_file = _MTF if _MTF.exists() else (Path.home() / ".openclaw" / "skills" / "find-agri-info-workflow" / "data" / "matrix_publish" / "publish_tasks.json")
            if _tasks_file.exists():
                _tasks = json.loads(_tasks_file.read_text(encoding="utf-8"))
                for _t in _tasks:
                    _tt = str(_t.get("title") or "")
                    _nt = _normalize_title_for_dedup(_tt)
                    if _nt and _t.get("video_path"):
                        task_info_by_norm_t[_nt] = _t
        except Exception:
            pass

        # 兜底补充原始记录中缺失的成片路径，避免原始视图重试报错
        for r in raw_recs:
            if not r.get("video_path"):
                _nt = _normalize_title_for_dedup(r.get("title", ""))
                if _nt in task_info_by_norm_t:
                    _t = task_info_by_norm_t[_nt]
                    if _t.get("video_path"):
                        r["video_path"] = _t.get("video_path")
                    if not r.get("topic") and _t.get("topic"):
                        r["topic"] = _t.get("topic")
                    if not r.get("copywriting") and _t.get("copywriting"):
                        r["copywriting"] = _t.get("copywriting")

        for r in raw_recs:
            platform = r.get("platform", "")
            slot = str(r.get("slot") or "").strip()
            title = r.get("title", "")
            norm_t = _normalize_title_for_dedup(title)

            if platform == "feedback":
                accounts = r.get("accounts", [])
                if accounts:
                    for aid in accounts:
                        p, s = aid_map.get(aid, ("feedback", ""))
                        key = (p, s, norm_t)
                        groups.setdefault(key, []).append(r)
                else:
                    key = (platform, slot, norm_t)
                    groups.setdefault(key, []).append(r)
            else:
                key = (platform, slot, norm_t)
                groups.setdefault(key, []).append(r)

        final_records = []
        for (platform, slot, norm_t), atts in groups.items():
            success_att = None
            for a in reversed(atts):
                if a.get("success"):
                    success_att = a
                    break

            if success_att:
                rec = dict(success_att)
                # 补采行只是事后补到平台 ID：时间/耗时/次数以真正那次发布为准，ID 取补采结果（2026-11-11）
                pub_atts = [a for a in atts if not a.get("backfill")]
                if success_att.get("backfill") and pub_atts:
                    base = next((a for a in reversed(pub_atts) if a.get("success")), pub_atts[-1])
                    bf_ts = success_att.get("ts")
                    rec = dict(base)
                    rec["success"] = True
                    rec["video_id"] = success_att.get("video_id") or base.get("video_id")
                    rec["publish_url"] = success_att.get("publish_url") or base.get("publish_url")
                    rec["backfill"] = True
                    rec["backfill_ts"] = bf_ts
                    rec["message"] = f"发布成功；当时没拿到平台 ID，{str(bf_ts or '')[5:16]} 事后补采到"
                    count_atts = pub_atts
                else:
                    count_atts = pub_atts or atts
                if platform != "feedback":
                    rec["platform"] = platform
                    rec["slot"] = slot
                rec["attempts_count"] = len(count_atts)
                rec["had_failures"] = len(count_atts) > 1 and any(not a.get("success") for a in count_atts)
                rec["is_final_success"] = True
            else:
                last_att = atts[-1]
                # 优先挑选有实质报错的 attempt，而非单纯的 feedback 统计记录
                chosen_att = last_att
                for a in reversed(atts):
                    if not a.get("success"):
                        m = str(a.get("message") or "")
                        # 如果包含具体报错（非 0/1 统计），优先用它做诊断源
                        if not re.search(r'^\d+/\d+', m) and m != "发布未成功":
                            chosen_att = a
                            break

                rec = dict(last_att)
                if rec.get("platform") == "feedback" and platform != "feedback":
                    rec["platform"] = platform
                    rec["slot"] = slot
                # 如果 chosen_att 不是 last_att，合并其诊断关键字段
                if chosen_att is not last_att:
                    if chosen_att.get("stdout_tail"):
                        rec["stdout_tail"] = chosen_att.get("stdout_tail")
                    if chosen_att.get("message"):
                        rec["message"] = chosen_att.get("message")
                    if chosen_att.get("wait_seconds"):
                        rec["wait_seconds"] = chosen_att.get("wait_seconds")

                diag = _parse_failure_details(chosen_att if chosen_att is not None else last_att)
                rec["attempts_count"] = len(atts)
                rec["failure_reason"] = diag["failure_reason"]
                rec["retry_method"] = diag["retry_method"]
                rec["can_auto_retry"] = diag["can_auto_retry"]
                rec["is_final_success"] = False

            # 无论成功或失败：如果 platform 仍为 feedback，尝试从具体 attempt 中继承实际的 platform 和 slot
            if rec.get("platform") == "feedback":
                for a in reversed(atts):
                    if a.get("platform") and a.get("platform") != "feedback":
                        rec["platform"] = a.get("platform")
                        rec["slot"] = str(a.get("slot") or "").strip()
                        break

            # 关键修复：从历史 attempts 中倒序继承成片路径、文案、话题等字段（feedback 记录默认不含这些字段）
            for a in reversed(atts):
                for k in ("video_path", "topic", "copywriting", "description", "publish_time", "platform_user", "target_account_name"):
                    if not rec.get(k) and a.get(k):
                        rec[k] = a.get(k)

            # 兜底补齐：若所有 attempts 均未记录成片路径，从发布任务库匹配补全
            if not rec.get("video_path") and norm_t in task_info_by_norm_t:
                _matched_task = task_info_by_norm_t[norm_t]
                if _matched_task.get("video_path"):
                    rec["video_path"] = _matched_task.get("video_path")
                if not rec.get("topic") and _matched_task.get("topic"):
                    rec["topic"] = _matched_task.get("topic")
                if not rec.get("copywriting") and _matched_task.get("copywriting"):
                    rec["copywriting"] = _matched_task.get("copywriting")
                if not rec.get("description") and _matched_task.get("description"):
                    rec["description"] = _matched_task.get("description")

            final_records.append(rec)

        final_records.sort(key=lambda x: str(x.get("ts") or ""), reverse=True)
        raw_recs_rev = list(reversed(raw_recs[-limit:]))

        ok_cnt = sum(1 for r in final_records if r.get("success"))
        fail_cnt = len(final_records) - ok_cnt

        stats = {
            "total_targets": len(final_records),
            "ok_targets": ok_cnt,
            "fail_targets": fail_cnt,
            "raw_total": len(raw_recs),
        }

        records_to_return = final_records[:limit] if final_only else raw_recs_rev
        return {
            "success": True,
            "records": records_to_return,
            "final_records": final_records[:limit],
            "raw_records": raw_recs_rev,
            "stats": stats,
        }
    except Exception as e:
        return {"success": False, "error": str(e), "records": [], "final_records": [], "raw_records": [], "stats": {}}



# 本地队列：只是等人点浏览器发布，或本地排期，还没有平台回执。
_LOCAL_QUEUE_STATUSES = {"待发布", "排期中", "排期待发布"}
# 浏览器正在发这一条，避免再开一个 Chrome。
_IN_FLIGHT_STATUSES = {"发布中", "执行中"}
# 已经写进平台（含云端定时托管）。
_ON_PLATFORM_STATUSES = {
    "平台定时发布中", "已手动发布", "平台已发布", "发布成功", "已发布",
    "发布结果不明",  # 可能已经上了平台，人工核对前不许再发
}


def _task_has_platform_receipt(task):
    """任务上是否已有平台侧回执。本地「待发布」只有文案和排期，没有回执。"""
    if not isinstance(task, dict):
        return False
    if task.get("platform_scheduled"):
        return True
    if str(task.get("video_id") or "").strip():
        return True
    if str(task.get("publish_url") or task.get("published_url") or "").strip():
        return True
    return False


def _task_blocks_republish(task):
    """本地待发布放行；已上平台或具备真实回执的继续拦；防止本地执行中队列自锁。"""
    if not isinstance(task, dict):
        return False
    status = str(task.get("status") or "")
    if status in _ON_PLATFORM_STATUSES:
        return True
    if status in _IN_FLIGHT_STATUSES:
        return _task_has_platform_receipt(task)
    if status in _LOCAL_QUEUE_STATUSES:
        return _task_has_platform_receipt(task)
    return False


def _resource_id_of(path):
    match = re.search(r"YLH[A-Z]*\d+", str(path or ""))
    return match.group(0) if match else ""


def _check_caption_against_published(platform, video_path, caption):
    """同一资源、同一平台，已发布的另一条视频用过这段文案就拦下。换标题绕不过去。"""
    import real_shot_dedup
    resource = _resource_id_of(video_path)
    text = re.sub(r"#\S+", "", str(caption or "")).strip()
    if not resource or not text or not BROWSER_PUBLISH_LOG.exists():
        return False, ""
    target = _normalize_platform(platform)
    for line in BROWSER_PUBLISH_LOG.read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if (not isinstance(row, dict) or not row.get("success") or _normalize_platform(row.get("platform")) != target
                or _resource_id_of(row.get("video_path")) != resource):
            continue
        score = real_shot_dedup.similarity(text, row.get("topic"))
        if score >= real_shot_dedup.COPY_SIMILARITY_LIMIT:
            return True, f"【防重门禁拦截】文案与 {row.get('ts', '近期')} 已发布的《{row.get('title')}》相似度 {score:.0%}，同一资源同一平台不能重复发布相同文案"
    return False, ""


# 账号发布节奏：抖音、视频号主号都是一天最多 1 条，同一资源（YLH 编号）2 天内只发 1 次（11-10 抖音由 7 天放宽）。
# 2026-11-10 起，依据主号一周 38 条、条均约 18 播放、粉丝净减的真实后台数据。
ACCOUNT_PACING_RULES = {
    ("douyin", "1"): {"daily_max": 1, "same_resource_days": 2},
    ("wechat", "1"): {"daily_max": 1, "same_resource_days": 2},
}


def _effective_publish_day(ts, publish_time=""):
    """平台定时发布按定时日期算，否则按实际执行日期算。"""
    for raw in (publish_time, ts):
        text = str(raw or "").strip()
        try:
            return datetime.strptime(text[:10], "%Y-%m-%d").date()
        except ValueError:
            continue
    return None


def check_account_pacing_gate(platform, slot, video_path, publish_time=""):
    rule = ACCOUNT_PACING_RULES.get((_normalize_platform(platform), str(slot or "").strip()))
    if not rule or not BROWSER_PUBLISH_LOG.exists():
        return False, ""
    target_day = _effective_publish_day(_now(), publish_time)
    if target_day is None:
        return False, ""
    resource = _resource_id_of(video_path)
    same_day = 0
    target_platform = _normalize_platform(platform)
    target_slot = str(slot or "").strip()
    try:
        lines = BROWSER_PUBLISH_LOG.read_text(encoding="utf-8", errors="ignore").splitlines()[-3000:]
    except OSError:
        return False, ""
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if (not isinstance(row, dict) or not row.get("success") or row.get("mode", "publish") != "publish"
                or row.get("backfill")
                or _normalize_platform(row.get("platform")) != target_platform
                or str(row.get("slot") or "").strip() != target_slot):
            continue
        day = _effective_publish_day(row.get("ts"), row.get("publish_time"))
        if day is None:
            continue
        if day == target_day:
            same_day += 1
        days_apart = abs((target_day - day).days)
        if resource and _resource_id_of(row.get("video_path")) == resource and days_apart < rule["same_resource_days"]:
            return True, (f"【防重门禁拦截·发布节奏】资源 {resource} 已于 {row.get('ts')} 在该账号发布《{row.get('title')}》，"
                          f"同一资源 {rule['same_resource_days']} 天内只发 1 次")
    if same_day >= rule["daily_max"]:
        return True, f"【防重门禁拦截·发布节奏】该账号 {target_day} 已有 {same_day} 条发布，主号每天最多 {rule['daily_max']} 条"
    return False, ""


def check_duplicate_publish_gate(platform, slot, video_path, title="", allow_published=False):
    """
    【统帅铁律门禁】防止重复发送同一个视频或高度相似内容到同一个平台或同一个账号。
    多维严密核验：
    1. 真实物理视频路径与指纹（同一成片视频文件或相同内容指纹禁止在同一平台或同一账号重复推送）；
    2. 视频标题查重与高度相似判定（同一平台下所有账号及同一账号严禁发布相同或微调改动的同质标题）；
    数据源穿透：
    - browser_publish_records.jsonl 历史真实发布成功日志
    - publish_tasks.json 里已上平台或正在发布的任务（本地「待发布」且无平台回执不拦截）
    - 历史发布去重总台账.md 业务去重总台账
    """
    if allow_published:
        return False, ""
    target_platform = _normalize_platform(platform)
    target_slot = str(slot or "").strip()
    # 空路径不能 resolve：Path("") 会变成当前目录，只查标题时就会和路径为空的旧记录撞上。
    try:
        target_path = str(Path(video_path).resolve()) if video_path else ""
    except Exception:
        target_path = str(video_path or "").strip()

    title_clean = str(title or "").strip()
    target_fp = _get_video_fingerprint(target_path) if target_path else ""

    # 1. 核查本地发布日志 browser_publish_records.jsonl
    if BROWSER_PUBLISH_LOG.exists():
        try:
            lines = BROWSER_PUBLISH_LOG.read_text(encoding="utf-8", errors="ignore").splitlines()
            for line in reversed(lines[-2000:]):
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                if not row.get("success"):
                    continue
                r_plat = _normalize_platform(row.get("platform"))
                r_slot = str(row.get("slot") or "").strip()
                r_acc = row.get("account_name") or f"{r_plat}号{r_slot}"
                ts_str = row.get("ts", "近期")

                # 【辉哥统帅铁律】：同一平台（任何账号）或同一个账号，严禁重复发送！
                if r_plat == target_platform:
                    try:
                        row_path = str(Path(row["video_path"]).resolve()) if row.get("video_path") else ""
                    except Exception:
                        row_path = str(row.get("video_path") or "")

                    # 拦截 A1：同一成片物理视频已发布到同平台或同账号
                    if target_path and row_path and (target_path == row_path or Path(target_path).name == Path(row_path).name):
                        if r_slot == target_slot:
                            return True, f"【防重门禁拦截】同一成片视频已于 {ts_str} 成功发布到该账号（{r_plat}号{r_slot}·{r_acc}），严禁重复发送同一个账号！"
                        else:
                            return True, f"【防重门禁拦截】同一成片视频已于 {ts_str} 成功发布到同平台账号【{r_plat}号{r_slot}·{r_acc}】，同一平台严禁重复发送同一视频！"

                    # 拦截 A2：相同内容指纹已发布到同平台或同账号
                    if target_fp and row_path:
                        row_fp = _get_video_fingerprint(row_path)
                        if row_fp and row_fp == target_fp:
                            if r_slot == target_slot:
                                return True, f"【防重门禁拦截】相同视频内容指纹（{target_fp}）已于 {ts_str} 成功发布到该账号（{r_plat}号{r_slot}·{r_acc}），严禁重复发送同一个账号！"
                            else:
                                return True, f"【防重门禁拦截】相同视频内容指纹（{target_fp}）已于 {ts_str} 成功发布到同平台账号【{r_plat}号{r_slot}·{r_acc}】，同一平台严禁重复发送同一视频！"

                    # 拦截 B：相同标题或高相似度标题已在同平台或同账号发布
                    row_title = str(row.get("title") or "").strip()
                    if title_clean and row_title:
                        is_sim, score, sim_reason = _is_similar_title(title_clean, row_title)
                        if is_sim:
                            if r_slot == target_slot:
                                return True, f"【防重门禁拦截】高相似度/相同标题《{title_clean}》（与历史发布《{row_title}》{sim_reason}）已于 {ts_str} 在该账号（{r_plat}号{r_slot}·{r_acc}）发布，严禁重复发送同一个账号！"
                            else:
                                return True, f"【防重门禁拦截】高相似度/相同标题《{title_clean}》（与历史发布《{row_title}》{sim_reason}）已于 {ts_str} 在同平台账号【{r_plat}号{r_slot}·{r_acc}】发布，同一平台严禁重复发送同质视频！"
        except Exception as e:
            print(f"⚠️ 防重日志核验异常（放行）：{e}")

    # 2. 核查 publish_tasks.json。本地「待发布 / 排期中」且没有平台回执的任务
    # 只是等人点击浏览器发布，不能把自己当成已发布。已上平台或正在发布的继续拦。
    try:
        from creator_paths import MATRIX_TASKS_FILE as MATRIX_PUBLISH_TASKS_FILE
        tasks_path = MATRIX_PUBLISH_TASKS_FILE if MATRIX_PUBLISH_TASKS_FILE.exists() else (Path.home() / ".openclaw" / "skills" / "find-agri-info-workflow" / "data" / "matrix_publish" / "publish_tasks.json")
        if tasks_path.exists():
            tasks = json.loads(tasks_path.read_text(encoding="utf-8"))
            for t in reversed(tasks[-500:]):
                if not _task_blocks_republish(t):
                    continue
                st = str(t.get("status") or "")
                t_plat = _normalize_platform(t.get("platform"))
                if t_plat == target_platform:
                    t_slot = str(t.get("slot") or "").strip()
                    t_acc = t.get("account_name") or f"{t_plat}号{t_slot}"
                    try:
                        t_path = str(Path(t.get("video_path") or "").resolve()) if t.get("video_path") else ""
                    except Exception:
                        t_path = str(t.get("video_path") or "")
                    t_title = str(t.get("title") or "").strip()

                    if not _task_has_platform_receipt(t):
                        continue

                    if target_path and t_path and (target_path == t_path or Path(target_path).name == Path(t_path).name):
                        if t_slot == target_slot:
                            return True, f"【防重门禁拦截】该视频已在该账号【{t_acc}】处于「{st}」状态，严禁重复发送同一个账号！"
                        else:
                            return True, f"【防重门禁拦截】该视频已在同平台账号【{t_acc}】处于「{st}」状态，同一平台严禁重复发送！"

                    if target_fp and t_path:
                        t_fp = _get_video_fingerprint(t_path)
                        if t_fp and t_fp == target_fp:
                            if t_slot == target_slot:
                                return True, f"【防重门禁拦截】相同视频内容指纹（{target_fp}）已在该账号【{t_acc}】处于「{st}」状态，严禁重复发送！"
                            else:
                                return True, f"【防重门禁拦截】相同视频内容指纹（{target_fp}）已在同平台账号【{t_acc}】处于「{st}」状态，同一平台严禁重复发送！"

                    if title_clean and t_title:
                        is_sim, score, sim_reason = _is_similar_title(title_clean, t_title)
                        if is_sim:
                            if t_slot == target_slot:
                                return True, f"【防重门禁拦截】高相似度/相同标题《{title_clean}》（与任务台账《{t_title}》{sim_reason}）已在该账号【{t_acc}】处于「{st}」状态，严禁重复发送同一个账号！"
                            else:
                                return True, f"【防重门禁拦截】高相似度/相同标题《{title_clean}》（与任务台账《{t_title}》{sim_reason}）已在同平台账号【{t_acc}】处于「{st}」状态，同一平台严禁重复发送同质视频！"
    except Exception as te:
        print(f"⚠️ 发布任务防重核验异常（放行）：{te}")

    # 3. 核查总台账 历史发布去重总台账.md
    if LEDGER_MD_PATH.exists():
        try:
            content_md = LEDGER_MD_PATH.read_text(encoding="utf-8", errors="ignore")
            account_code = f"{target_platform}_{target_slot}"
            for line in content_md.splitlines():
                if not line.strip() or line.startswith("#"):
                    continue
                if title_clean:
                    is_sim, score, sim_reason = _is_similar_title(title_clean, line)
                    if is_sim:
                        if account_code in line or target_platform in line:
                            return True, f"【防重门禁拦截】总台账中已记录同一平台曾发布过相似标题《{title_clean}》（{sim_reason}），同一平台或同一账号严禁重复发送！"
        except Exception as e:
            print(f"⚠️ 总台账核验异常（放行）：{e}")

    return False, ""


def has_successful_publish(platform, slot, video_path):
    """持久化幂等检查：同一成片已经成功发到同一平台槽位时，刷新后也禁止重复发布。"""
    is_dup, _ = check_duplicate_publish_gate(platform, slot, video_path)
    return is_dup
    if not BROWSER_PUBLISH_LOG.exists():
        return False
    target_platform = _normalize_platform(platform)
    target_slot = str(slot or "")
    try:
        target_path = str(Path(video_path).resolve())
    except Exception:
        target_path = str(video_path or "")
    try:
        lines = BROWSER_PUBLISH_LOG.read_text(encoding="utf-8", errors="ignore").splitlines()
    except Exception:
        return False
    for line in reversed(lines[-2000:]):
        try:
            row = json.loads(line)
        except Exception:
            continue
        if not row.get("success"):
            continue
        try:
            row_path = str(Path(row.get("video_path") or "").resolve())
        except Exception:
            row_path = str(row.get("video_path") or "")
        if (
            _normalize_platform(row.get("platform")) == target_platform
            and str(row.get("slot") or "") == target_slot
            and row_path == target_path
        ):
            return True
    return False
