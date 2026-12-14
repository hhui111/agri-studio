
OFFICIAL_PUBLIC_LEAD_WORDS = (
    "微信", "微信号", "加微", "加v", "加V", "vx", "VX", "wx", "WX", "V信",
    "电话", "手机号", "手机", "致电", "联系方式", "留个方式", "留方式",
    "私聊加", "加我", "扫码", "快手", "小红书", "淘宝", "公众号"
)
OFFICIAL_EXTREME_WORDS = (
    "最高", "最低", "第一", "绝无仅有", "国家级", "顶级", "独家", "绝对",
    "百分百", "100%", "首选", "最好", "最佳", "稳赚", "包赚", "保本",
    "暴利", "一定成交", "包成"
)
OFFICIAL_TRADE_RISK_WORDS = (
    "定金", "转账", "付款", "先交钱", "保证金", "返利", "贷款", "融资", "投资回报"
)
OFFICIAL_AGRI_BANNED_WORDS = (
    "特效药", "神药", "根治", "包治", "绝产", "保丰收", "包产"
)
OFFICIAL_FALSE_ACTION_WORDS = (
    "已发私信", "已发您", "红线图已发右上角", "发在私信里了", "资料已发", "已私信您", "已经发您", "已经私信", "私信发您了", "已私发"
)

def audit_official_compliance(text: str, source_type: str = "评论/通知") -> tuple[bool, str, str]:
    """根据最新官方平台规范进行严格违规审查。返回 (is_compliant, violated_rule, reason)"""
    text = (text or "").strip()
    if not text:
        return False, "EMPTY", "回复内容为空"
    
    if "评论" in source_type:
        found_leads = [w for w in OFFICIAL_PUBLIC_LEAD_WORDS if w in text]
        if found_leads:
            return False, "PUBLIC_LEAD", f"公开评论涉及平台违规引流敏感词: {found_leads}"
        if re.search(r"1[3-9]\d{9}", text) or re.search(r"\d{3,4}-\d{7,8}", text):
            return False, "PHONE_NUMBER", "公开评论严禁包含手机或电话号码"
    
    found_extreme = [w for w in OFFICIAL_EXTREME_WORDS if w in text]
    if found_extreme:
        return False, "EXTREME_WORD", f"包含广告法违规极限词: {found_extreme}"
        
    found_trade = [w for w in OFFICIAL_TRADE_RISK_WORDS if w in text]
    if found_trade:
        return False, "TRADE_RISK", f"包含交易资金敏感违规词: {found_trade}"
        
    found_agri = [w for w in OFFICIAL_AGRI_BANNED_WORDS if w in text]
    if found_agri:
        return False, "AGRI_EXAGGERATED", f"包含农资违规夸大药效词: {found_agri}"
        
    found_false = [w for w in OFFICIAL_FALSE_ACTION_WORDS if w in text]
    if found_false:
        return False, "FALSE_ACTION", f"真实性拦截：尚未真实发送私信前严禁谎称已发送: {found_false}"
        
    if "嘛" in text:
        return False, "ORAL_PET_MA", "口癖拦截：包含不规范口头助词'嘛'，请用干脆口语"

    if "老师" in text:
        return False, "TITLE_NOT_BOSS", "称谓拦截：我们一般称客户为'老板'，请将'老师'修改为'老板'"
        
    return True, "", "合规通过"

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
api_social.py - 矩阵运营业务逻辑（v2.0 升级版）
管理抖音、视频号的自动化巡检任务
新增功能：抖音私信/评论自动回复 + 商机留资
"""
import os, sys, json, time, subprocess, signal, re, hashlib, datetime, random
from pathlib import Path

# ========== 配置 ==========
PYTHON_PATH = sys.executable  # 使用当前Python解释器

# 新的抖音回复脚本（v2.0）
DOUYIN_REPLY_SCRIPT = Path.home() / ".openclaw/skills/douyin-social-bot/scripts/douyin_reply_scheduler.py"
DOUYIN_REPLY_BOT = Path.home() / ".openclaw/skills/douyin-social-bot/scripts/douyin_reply_bot.py"

# 视频号自动化脚本
WECHAT_SCRIPT = Path.home() / "csMVP" / "wechat_channels" / "wechat_channels_bot.py"
WECHAT_SCHEDULER_SCRIPT = Path.home() / "csMVP" / "wechat_channels" / "wechat_channels_bot_scheduler.py"

# 物理日志文件读取偏移量记录
log_positions = {}

# 商机文件
LEADS_FILE = Path.home() / ".openclaw/skills/douyin-social-bot/scripts/leads.jsonl"
STATS_FILE = Path.home() / ".openclaw/skills/douyin-social-bot/scripts/reply_stats.json"
CANDIDATES_FILE = Path.home() / ".openclaw/skills/douyin-social-bot/scripts/reply_candidates.jsonl"
ARCHIVED_CANDIDATES_FILE = Path.home() / ".openclaw/skills/douyin-social-bot/scripts/reply_candidates_archived.jsonl"
CUSTOMER_PROFILES_FILE = Path.home() / ".openclaw/skills/douyin-social-bot/scripts/customer_profiles.json"
CHAT_HISTORY_FILE = Path.home() / ".openclaw/skills/douyin-social-bot/scripts/chat_history.jsonl"
GUARD_STATE_FILE = Path.home() / ".openclaw/skills/douyin-social-bot/scripts/reply_guard_state.json"
DOUYIN_SCHEDULER_LOG = Path.home() / ".openclaw/skills/douyin-social-bot/scripts/reply_scheduler.log"
DOUYIN_SCHEDULER_STATUS = Path.home() / ".openclaw/skills/douyin-social-bot/scripts/reply_scheduler_status.json"
DOUYIN_REPLY_PAUSE_FILE = Path("/tmp/csmvp_douyin_reply_scheduler_paused")
DOUYIN_EXPOSURE_LOG = Path.home() / "csMVP/douyin/scheduler.log"
WECHAT_SCHEDULER_LOG = Path.home() / "csMVP/wechat_channels/wechat_channels_reply.log"
WECHAT_SCHEDULER_STATUS = Path.home() / "csMVP/wechat_channels/wechat_channels_reply_status.json"
WECHAT_REPLY_PAUSE_FILE = Path("/tmp/csmvp_wechat_reply_scheduler_paused")

# 桌面版微信具身自动化的真实进程名。
# 内存 processes 字典在 Web 服务重启后会清空，启停与状态查询都必须按进程名兜底，
# 否则会出现「明明在跑却显示未启动」→ 重复拉起 → 多实例互抢鼠标。
DESKTOP_WECHAT_PROCESS_NAMES = {
    "wechat_patrol": "patrol_reply_service.py",
    "wechat_embodied": "test_v11_commercial_batch.py",
}
DOUYIN_ACCOUNT_NAMES_FILE = Path.home() / "csMVP/account_names.json"
WECHAT_ACCOUNT_NAMES_FILE = Path.home() / "csMVP/wechat_channels/channels_account_names.json"
REPLY_FEEDBACK_FILE = Path.home() / ".openclaw/skills/douyin-social-bot/scripts/reply_feedback.jsonl"
REPLY_STATUS_FILE = Path.home() / ".openclaw/skills/douyin-social-bot/scripts/reply_status.json"
REPLY_IGNORED_FILE = Path.home() / ".openclaw/skills/douyin-social-bot/scripts/reply_ignored.json"
REPLY_LEARNING_PROFILE_FILE = Path.home() / ".openclaw/skills/douyin-social-bot/scripts/reply_learning_profile.json"

# 全局运行进程池
processes = {
    "douyin": None,
    "wechat": None,
    "douyin_1": None,
    "douyin_2": None,
    "douyin_3": None,
    "wechat_1": None,
    "wechat_2": None,
    "wechat_3": None,
    "wechat_embodied": None,
    "wechat_patrol": None
}

# 内存日志缓冲区
logs_buffer = {
    "douyin": [],
    "wechat": [],
    "douyin_1": [],
    "douyin_2": [],
    "douyin_3": [],
    "wechat_1": [],
    "wechat_2": [],
    "wechat_3": [],
    "wechat_embodied": [],
    "wechat_patrol": []
}

def ensure_dirs():
    Path.home().joinpath("workspace").mkdir(parents=True, exist_ok=True)
    Path.home().joinpath(".openclaw/skills/douyin-social-bot/scripts").mkdir(parents=True, exist_ok=True)

def find_processes_containing(*needles):
    """Return PIDs for real processes whose command line contains every needle."""
    pids = []
    try:
        result = subprocess.run(['ps', 'auxwww'], capture_output=True, text=True)
        for line in result.stdout.splitlines():
            if not line.strip() or 'grep' in line or 'rg ' in line:
                continue
            parts = line.split(None, 10)
            command = parts[10] if len(parts) > 10 else ""
            first = (command.split(None, 1)[0] if command else "").rsplit("/", 1)[-1]
            real_script_process = (
                first.lower().startswith("python")
                or (first.endswith(".py") and first not in {"sh", "bash", "zsh"})
            )
            if real_script_process and all(str(needle) in command for needle in needles):
                try:
                    pids.append(int(parts[1]))
                except:
                    pass
    except Exception:
        pass

    if not pids and needles:
        try:
            r_pg = subprocess.run(["pgrep", "-fl", str(needles[0])], capture_output=True, text=True)
            for line in (r_pg.stdout or "").splitlines():
                parts = line.strip().split(None, 1)
                if not parts or not parts[0].isdigit():
                    continue
                pid = int(parts[0])
                cmd = parts[1] if len(parts) > 1 else ""
                if all(str(needle) in cmd for needle in needles) and pid not in pids:
                    pids.append(pid)
        except Exception:
            pass
    return pids


# ========================================================================
# 真实 Chrome 检测/拉起（辉哥硬要求 · 2026-08-08）
# ----------------------------------------------------------------------
# 抖音/视频号 Playwright 自动化在独立 Chromium 跑，但日常真实 Chrome（带插件 profile
# ——代理/防检测/翻译等扩展）必须一直开着，保证 bot 看到的 cookie/IP/UA 跟真人一致。
# 三个启动入口（start_exposure_scheduler / start_channels_scheduler /
# start_serial_scheduler）启动前都要先确保真实 Chrome 已开；没开就 `open -a "Google Chrome"`
# 拉起；已开则不重复拉起。
# 关闭开关：HERMES_DISABLE_USER_CHROME_GUARD=1（应急/远程 SSH 场景）
# ========================================================================

_USER_CHROME_PROCESS_NEEDLES = (
    # 真实 Chrome（带插件的那一个）的进程特征：
    # 1) 二进制名是 Google Chrome（独立自动化 Chromium 走 chrome_data/，是 spawn 的子进程，不带 Google Chrome.app）
    # 2) type 是 app 或 gpu-process（renderer/sandbox 不算，因为不持锁）
    ("Google Chrome", "app"),
)


def _user_chrome_pids():
    """
    返回「日常手动点图标打开的、带插件的真实 Chrome」主进程 PID 列表。

    判据（macOS ps auxwww 不会输出 --type 字段，所以不能照搬 Linux 的 type=app 过滤）：
    1) 必须是 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome 二进制
       （排除我们用 spawn_pwa_launcher 拉的 helper）
    2) 命令行里 **不带** --user-data-dir=  /  --remote-debugging-*  /  --disable-extensions
       这三个特征任意一个都判为"独立自动化 Chromium"，跳过
    3) 必须是 PID 最小的那条（即用户点图标拉起的那个 launcher；后续 plugin 进程是它的子进程）
       —— 防止"自动化的 chrome_data_X" 也以"Google Chrome.app/.../Google Chrome"身份被收录
    """
    try:
        result = subprocess.run(['ps', 'auxwww'], capture_output=True, text=True, timeout=5)
    except Exception:
        result = None

    candidates = []
    seen = set()
    lines = (result.stdout.splitlines() if result and result.stdout else [])
    if not lines:
        try:
            r_pg = subprocess.run(["pgrep", "-fl", "Google Chrome"], capture_output=True, text=True, timeout=5)
            lines = (r_pg.stdout or "").splitlines()
        except Exception:
            lines = []

    for line in lines:
        if 'grep' in line or 'rg ' in line:
            continue
        # 1) 二进制路径
        if '/Google Chrome.app/Contents/MacOS/Google Chrome' not in line:
            continue
        # 2) 排除自动化 Chromium：只要沾上以下任一特征就跳过
        if '--user-data-dir=' in line:
            continue
        if '--remote-debugging-port' in line or '--remote-debugging-pipe' in line:
            continue
        if 'chrome_data' in line:
            continue
        try:
            parts = line.strip().split()
            pid = int(parts[0] if parts[0].isdigit() else parts[1])
            if pid in seen:
                continue
            seen.add(pid)
            candidates.append(pid)
        except Exception:
            pass
    return candidates


def is_user_chrome_running():
    """真实 Chrome（手动打开的、带插件的那个）是否正在运行。"""
    return len(_user_chrome_pids()) > 0


def ensure_user_chrome_running(timeout=90):
    """
    确保真实 Chrome 已开；没开就用 `open -a "Google Chrome"` 拉起。
    幂等：已开不重复拉起；拉起后等子窗口出现，最多 timeout 秒。
    返回 dict: {success, running(bool), launched(bool), pids, message, error?}

    【2026-09-24 根因修复】timeout 12→90：开机冷启动后 macOS 首次 `open -a`
    需恢复会话+加载插件，实测 >12s（07:05 串行调度自动启动因此失败一次）。
    90s 覆盖冷启动；已运行时走幂等分支立即返回，不受影响。
    """
    if os.environ.get("HERMES_DISABLE_USER_CHROME_GUARD") == "1":
        return {
            "success": True,
            "running": True,
            "launched": False,
            "pids": [],
            "message": "⚠️ 用户 Chrome 守护已通过 HERMES_DISABLE_USER_CHROME_GUARD=1 关闭，跳过检测",
        }

    pids = _user_chrome_pids()
    if pids:
        return {
            "success": True,
            "running": True,
            "launched": False,
            "pids": pids,
            "message": f"✅ 真实 Chrome 已运行（PID: {pids[:3]}），无需拉起",
        }

    # 拉起真实 Chrome：绝对用 macOS `open -a`，让它从 launchd 派生出独立窗口
    # ——从 Hermes 派生会弹 TCC「Hermes.app 想要控制 Google Chrome」窗。
    try:
        subprocess.Popen(
            ['open', '-a', 'Google Chrome'],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except Exception as e:
        return {
            "success": False,
            "running": False,
            "launched": False,
            "pids": [],
            "message": "",
            "error": f"无法拉起真实 Chrome: {e}",
        }

    # 等子进程出现（最多 timeout 秒）
    deadline = time.time() + timeout
    while time.time() < deadline:
        pids = _user_chrome_pids()
        if pids:
            return {
                "success": True,
                "running": True,
                "launched": True,
                "pids": pids,
                "message": f"✅ 真实 Chrome 已自动拉起（PID: {pids[:3]}）",
            }
        time.sleep(0.5)

    return {
        "success": False,
        "running": False,
        "launched": True,
        "pids": [],
        "message": "",
        "error": f"已执行 `open -a Google Chrome`，但 {timeout}s 内未检测到真实 Chrome 主进程启动",
    }

def read_json_file(path, default=None):
    try:
        if not Path(path).exists():
            return default
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json_file(path, payload):
    try:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        pass


def write_scheduler_stopped(platform, status_path, detail="已被页面/用户手动停止"):
    write_json_file(status_path, {
        "platform": platform,
        "state": "stopped",
        "detail": detail,
        "next_run_at": None,
        "current_account": None,
        "next_account": None,
        "updated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })


def kill_matching_processes(*needles):
    stopped = []
    for pid in find_processes_containing(*needles):
        try:
            os.kill(pid, signal.SIGTERM)
            stopped.append(pid)
        except Exception:
            pass
    time.sleep(0.8)
    for pid in stopped:
        try:
            os.kill(pid, 0)
        except OSError:
            continue
        try:
            os.kill(pid, signal.SIGKILL)
        except Exception:
            pass
    return stopped

def tail_text_file(path, max_lines=180):
    try:
        path = Path(path)
        if not path.exists():
            return "等待任务启动..."
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            block_size = min(max(65536, max_lines * 512), 1024 * 1024)
            f.seek(max(0, size - block_size))
            text = f.read().decode("utf-8", errors="ignore")
        lines = text.splitlines()[-max_lines:]
        return "\n".join(lines).strip() or "暂无日志..."
    except Exception as e:
        return f"读取日志失败: {e}"

def extract_douyin_integrated_reply_logs():
    """Extract reply windows embedded in the Douyin exposure scheduler log."""
    text = tail_text_file(DOUYIN_EXPOSURE_LOG, 6000)
    if not text or text in {"等待任务启动...", "暂无日志..."}:
        return ""

    lines = text.splitlines()
    windows = []
    current = None
    context_keywords = (
        "启动抖音回复自动化",
        "开始执行抖音回复脚本",
        "抖音回复自动化执行完成",
        "回复脚本运行超时",
        "所有抖音账号均处于挂起",
        "距离曝光自动化下一次运行还剩",
        "在休眠空隙运行回复自动化",
    )
    context_lines = []

    for line in lines:
        if any(keyword in line for keyword in context_keywords):
            context_lines.append(line)

        if "开始执行抖音回复脚本" in line:
            current = [line]
            continue
        if current is not None:
            current.append(line)
            if "抖音回复自动化执行完成" in line or "回复脚本运行超时" in line:
                windows.append(current)
                current = None

    if current:
        windows.append(current)

    recent_windows = windows[-2:]
    parts = []
    if context_lines:
        parts.append("关键调度事件:\n" + "\n".join(context_lines[-20:]))
    if recent_windows:
        parts.append("最近穿插回复详情:\n" + "\n\n".join("\n".join(win[-120:]) for win in recent_windows))
    return "\n\n".join(parts).strip()

def normalize_scheduler_detail(platform, status_path):
    detail = read_json_file(status_path, {}) or {}
    return {
        "platform": platform,
        "state": detail.get("state", "unknown"),
        "current_account": detail.get("current_account"),
        "next_account": detail.get("next_account"),
        "next_run_at": detail.get("next_run_at"),
        "last_account": detail.get("last_account"),
        "last_run_at": detail.get("last_run_at"),
        "mode": detail.get("mode", ""),
        "detail": detail.get("detail", ""),
        "updated_at": detail.get("updated_at", ""),
    }

def infer_scheduler_detail(platform):
    import re
    if platform == "douyin":
        log_text = tail_text_file(DOUYIN_SCHEDULER_LOG, 120)
        exposure_log_text = tail_text_file(DOUYIN_EXPOSURE_LOG, 5000)
        next_match = list(re.finditer(r"下一轮计划于:\s*([-0-9: ]+)", log_text))
        current_pids = {
            acc: find_processes_containing("douyin_reply_bot.py", f" {acc}")
            for acc in ["1", "2", "3"]
        }
        current = next((acc for acc, pids in current_pids.items() if pids), None)
        next_run = next_match[-1].group(1).strip() if next_match else None
        if next_run and not current:
            try:
                if time.mktime(time.strptime(next_run, "%Y-%m-%d %H:%M:%S")) < time.time():
                    next_run = None
            except Exception:
                pass
        integrated_runs = list(re.finditer(r"\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\].*?开始执行抖音回复脚本，当前使用【账号\s+(\d+)", exposure_log_text))
        integrated_done = list(re.finditer(r"\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\].*?账号\s+(\d+).*?抖音回复自动化执行完成", exposure_log_text))
        exposure_next = list(re.finditer(r"下一次运行计划于:\s*([-0-9: ]+)", exposure_log_text))
        if exposure_next:
            value = exposure_next[-1].group(1).strip()
            if len(value) == 8:
                value = time.strftime("%Y-%m-%d ") + value
            next_run = value
            try:
                if time.mktime(time.strptime(next_run, "%Y-%m-%d %H:%M:%S")) < time.time():
                    next_run = None
            except Exception:
                pass
        last_account = None
        last_run_at = None
        if integrated_done:
            last_run_at = integrated_done[-1].group(1)
            last_account = integrated_done[-1].group(2)
        elif integrated_runs and not current:
            last_run_at = integrated_runs[-1].group(1)
            last_account = integrated_runs[-1].group(2)
        if current and integrated_runs:
            current = integrated_runs[-1].group(2)
        next_account = None
        if current:
            next_account = str((int(current) % 3) + 1)
        elif last_account:
            next_account = str((int(last_account) % 3) + 1)
        return {
            "platform": "douyin",
            "state": "running" if current else ("sleeping" if next_run else ("waiting" if next_account else "unknown")),
            "current_account": current,
            "next_account": next_account,
            "next_run_at": next_run,
            "last_account": last_account,
            "last_run_at": last_run_at,
            "mode": "exposure_sleep_window" if integrated_runs or integrated_done else "",
            "detail": "从曝光休眠窗口日志推断" if integrated_runs or integrated_done else ("从调度日志推断" if next_run or current else ""),
            "updated_at": "",
        }
    log_text = tail_text_file(WECHAT_SCHEDULER_LOG, 160)
    current_pids = {
        acc: find_processes_containing("wechat_channels_bot.py", f" {acc}")
        for acc in ["1", "2", "3"]
    }
    current = next((acc for acc, pids in current_pids.items() if pids), None)
    next_run = None
    next_match = list(re.finditer(r"下一次巡检计划于:\s*([-0-9: ]+)", log_text))
    if next_match:
        value = next_match[-1].group(1).strip()
        if len(value) == 8:
            value = time.strftime("%Y-%m-%d ") + value
        next_run = value
    next_account = None
    account_match = list(re.finditer(r"随机等待\\s+\\d+\\s+秒以进行账号切换冷却", log_text))
    if account_match:
        latest_start = list(re.finditer(r"视频号账号\\s+(\\d+)\\s+-.*?开始本轮巡检", log_text))
        if latest_start:
            last_acc = latest_start[-1].group(1)
            try:
                next_account = str(int(last_acc) + 1) if int(last_acc) < 3 else None
            except:
                next_account = None
    return {
        "platform": "wechat",
        "state": "running" if current else ("sleeping" if next_run else "unknown"),
        "current_account": current,
        "next_account": next_account,
        "next_run_at": next_run,
        "last_account": None,
        "last_run_at": None,
        "mode": "",
        "detail": "从调度日志推断" if next_run or current or next_account else "",
        "updated_at": "",
    }

def get_scheduler_detail(platform, status_path):
    detail = normalize_scheduler_detail(platform, status_path)
    if detail.get("state") and detail.get("state") != "unknown":
        return detail
    return infer_scheduler_detail(platform)


def resolve_python314():
    import shutil
    candidates = [
        shutil.which("python3.14"),
        "/Library/Frameworks/Python.framework/Versions/3.14/bin/python3.14",
        "/opt/homebrew/bin/python3.14",
        "/usr/local/bin/python3.14",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return sys.executable


def start_social(platform, attach=False, account_id=None, auto_comment_send=False, auto_private_send=False, allow_send=False):
    """启动自动化任务

    allow_send：微信桌面具身自动化（wechat_patrol / wechat_embodied）是否允许真实发消息。
    默认 False = 草稿/演练模式，脚本侧 capabilities_v2.tool_send_payload 会拦截并转存草稿。
    仅当前端显式勾选「允许真实发送」并二次确认后才为 True。
    """
    global processes

    if platform in ("douyin", "wechat") and is_serial_scheduler_running():
        snap = reply_schedule_snapshot()
        return {
            "success": False,
            "error": (
                "串行总控正在运行，回复按 08:00-11:00、13:00-16:00、18:00-21:00 调度。"
                f"下一窗口 {snap.get('next_window_at') or ''}。请勿手动再启动。"
            ),
        }
    
    # 如果是微信/视频号相关的自动化，启动前自动拉起 VLM 视觉服务
    if platform and platform.startswith("wechat"):
        try:
            from agri_studio import _ensure_vlm_vision_service
            _ensure_vlm_vision_service()
        except Exception as e:
            print(f"⚠️ 启动微信自动化时，尝试启动 VLM 视觉服务遇到异常 (忽略): {e}", flush=True)

    key = f"{platform}_{account_id}" if account_id else platform
    if key not in processes:
        processes[key] = None

    if not account_id:
        if platform == "douyin":
            DOUYIN_REPLY_PAUSE_FILE.unlink(missing_ok=True)
        elif platform == "wechat":
            WECHAT_REPLY_PAUSE_FILE.unlink(missing_ok=True)
        
    if processes[key] and processes[key].poll() is None:
        return {"success": True, "message": f"{key} 已在运行中"}

    if platform == "wechat" and not account_id:
        existing_pids = find_processes_containing("wechat_channels_bot_scheduler.py")
        if existing_pids:
            return {
                "success": True,
                "message": f"wechat 调度器已在运行中 (PID: {', '.join(map(str, existing_pids))})"
            }

    # 桌面版微信具身自动化：内存 processes 字典在 Web 服务重启后会丢失，
    # 必须按真实进程名兜底，否则会重复拉起多个实例互抢鼠标。
    if platform in DESKTOP_WECHAT_PROCESS_NAMES:
        existing_pids = find_processes_containing(DESKTOP_WECHAT_PROCESS_NAMES[platform])
        if existing_pids:
            return {
                "success": True,
                "message": f"{platform} 已在运行中 (PID: {', '.join(map(str, existing_pids))})"
            }
        # 物理桌面互斥：这两个模式直接操作 macOS 前台窗口与鼠标，
        # 与抖音/视频号曝光、矩阵回复并发会互抢焦点。
        # 不做 exclude —— 同平台重复启动已在上一步按进程名拦掉，
        # 这里要连「另一个桌面微信模式」也一并拦住（两者共用 wechat_patrol 分组）。
        conflict, reason = is_any_reply_or_exposure_running()
        if conflict:
            return {
                "success": False,
                "error": f"物理冲突限制无法启动桌面微信自动化：{reason} 正在占用桌面与鼠标。请先停止它。",
            }
    
    # 清除 SingletonLock 锁以保证拉起无碍
    acc = account_id or "1"
    lock_file = Path.home() / f".openclaw/chrome-profiles/{platform}_account_{acc}/SingletonLock"
    if lock_file.exists():
        try: lock_file.unlink()
        except: pass
 
    # 确定脚本路径和参数及 Python 解释器
    py_exe = sys.executable
    if platform == "douyin":
        py_exe = resolve_python314()

    if platform == "wechat_embodied":
        script_path = Path.home() / ".openclaw" / "skills" / "wechat-data-entry-automation" / "scripts" / "test_v11_commercial_batch.py"
        args = [py_exe, "-u", str(script_path)]
        cwd = str(script_path.parent)
    elif platform == "wechat_patrol":
        script_path = Path.home() / ".openclaw" / "skills" / "wechat-data-entry-automation" / "scripts" / "patrol_reply_service.py"
        # 发送模式由前端显式开关决定，不再硬编码 --send。
        # patrol_reply_service.py:378 只在 argv[1]=="--send" 时强制放行发送。
        args = [py_exe, "-u", str(script_path)]
        if allow_send:
            args.append("--send")
        cwd = str(script_path.parent)
    elif account_id:
        if platform == "douyin":
            script_path = DOUYIN_REPLY_BOT
            args = [py_exe, str(script_path), str(account_id)]
            cwd = str(script_path.parent)
        else:
            script_path = WECHAT_SCRIPT
            args = [py_exe, "-u", str(script_path), "5", str(account_id)]
            cwd = str(script_path.parent)
    else:
        if platform == "douyin":
            script_path = DOUYIN_REPLY_SCRIPT
            args = [py_exe, str(script_path)]
            cwd = str(script_path.parent)
        else:
            script_path = WECHAT_SCHEDULER_SCRIPT
            args = [py_exe, str(script_path)]
            cwd = str(script_path.parent)
    
    if not script_path.exists():
        return {"success": False, "error": f"脚本不存在: {script_path}"}
    
    # 清空该平台的缓冲区
    logs_buffer[platform] = [f"[{key.upper()}] 正在启动脚本...\n"]
    
    try:
        env = os.environ.copy()
        if platform == "douyin":
            # 开启自动发送评论和私信（分别独立控制）
            env["DOUYIN_REPLY_AUTO_COMMENT_SEND"] = "1" if auto_comment_send else "0"
            env["DOUYIN_REPLY_AUTO_PRIVATE_SEND"] = "1" if auto_private_send else "0"
            env["DOUYIN_REPLY_AUTO_SEND"] = "1" if (auto_comment_send or auto_private_send) else "0"
            
            # 保存设置到本地，供后台调度器读取
            try:
                import json
                settings_file = Path.home() / "csMVP" / "douyin" / "reply_settings.json"
                settings_file.parent.mkdir(parents=True, exist_ok=True)
                settings_data = {
                    "auto_comment_send": auto_comment_send,
                    "auto_private_send": auto_private_send
                }
                settings_file.write_text(json.dumps(settings_data), encoding="utf-8")
                print(f"💾 已保存自动回复配置: {settings_data}", flush=True)
            except Exception as se:
                print(f"⚠️ 保存自动回复配置失败: {se}", flush=True)
        elif platform == "wechat":
            # 视频号矩阵回复（Chrome 自动化）：沿用页签复选框语义并持久化配置。
            env["WECHAT_EMBODIED_ALLOW_SEND"] = "1" if (auto_comment_send or auto_private_send) else "0"
            env["WECHAT_REPLY_AUTO_COMMENT_SEND"] = "1" if auto_comment_send else "0"
            env["WECHAT_REPLY_AUTO_PRIVATE_SEND"] = "1" if auto_private_send else "0"

            # 保存微信设置到本地，供脚本和守护任务读取
            try:
                import json
                settings_file = Path.home() / "csMVP" / "wechat_channels" / "wechat_reply_settings.json"
                settings_file.parent.mkdir(parents=True, exist_ok=True)
                settings_data = {
                    "auto_comment_send": auto_comment_send,
                    "auto_private_send": auto_private_send
                }
                settings_file.write_text(json.dumps(settings_data), encoding="utf-8")
                print(f"💾 已保存微信自动回复配置: {settings_data}", flush=True)
            except Exception as se:
                print(f"⚠️ 保存微信自动回复配置失败: {se}", flush=True)
        elif platform in ("wechat_embodied", "wechat_patrol"):
            # 桌面版微信具身自动化：发送权限只认本次启动的显式开关。
            # 不再写 wechat_reply_settings.json（那是视频号页签的配置，跨页签覆盖会造成互相劫持）。
            env["WECHAT_EMBODIED_ALLOW_SEND"] = "1" if allow_send else "0"
            # 告知脚本本次已显式指定发送模式，禁止再被 wechat_reply_settings.json 反向提权。
            env["WECHAT_SEND_MODE_EXPLICIT"] = "1"
            # DRY_RUN 控制的是 platform_driver_v1.MacOSDriver 的**物理动作总闸**
            # （click / type_text / press_key 全部受它拦截），与 ALLOW_SEND 不是一回事：
            #   DRY_RUN=0  → 允许移动鼠标、点击、打字（机器人才能真正操作界面）
            #   ALLOW_SEND → 只决定最后那一下「发送」是否执行（capabilities_v2:111）
            # 该变量缺省值是 "1"（即拦截一切点击），所以必须显式置 0，
            # 否则草稿模式连界面都点不动，整个机器人空转。
            env["WECHAT_EMBODIED_DRY_RUN"] = "0"
            print(
                f"🛡️ 桌面微信自动化发送模式: {'【真实发送】' if allow_send else '【草稿/演练】'} (platform={platform})",
                flush=True,
            )
        # 将日志重定向到物理日志文件，彻底解决 PIPE 缓冲区满死锁挂起问题
        log_path = Path.home() / ".openclaw" / "skills" / "find-agri-info-workflow" / "scripts" / f"{key}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_positions[key] = 0
        
        # 每次启动以 w 模式清空并写入新日志
        log_file = open(log_path, "w", encoding="utf-8")
        log_file.close()

        # 桌面微信具身自动化必须通过已授权 TCC 的终端派生，脱离 LaunchAgent 干净环境以获取屏幕录制与辅助功能权限
        if platform in ("wechat_embodied", "wechat_patrol"):
            ret = _start_background_script_local(
                script=script_path,
                cwd=cwd,
                log_path=log_path,
                extra_env=env,
                script_args=args[2:] if len(args) > 2 else None
            )
            if ret.get("success"):
                processes[key] = None
                return {"success": True, "message": f"{key} 已通过终端安全派生启动"}

        log_file = open(log_path, "a", encoding="utf-8")
        p = subprocess.Popen(
            args,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            env=env,
            cwd=cwd
        )
        log_file.close() # 复制文件描述符后，主进程在此处即可安全关闭
        processes[key] = p
        
        return {"success": True, "message": f"{key} 启动成功"}
    except Exception as e:
        return {"success": False, "error": str(e)}

def stop_social(platform, account_id=None):
    """停止自动化任务并彻底、精确地清理相关环境锁及残留 Chrome"""
    global processes
    key = f"{platform}_{account_id}" if account_id else platform
    if not account_id:
        if platform == "douyin":
            DOUYIN_REPLY_PAUSE_FILE.write_text("paused", encoding="utf-8")
            write_scheduler_stopped("douyin", DOUYIN_SCHEDULER_STATUS)
            for needle in ("douyin_reply_scheduler.py", "douyin_reply_bot.py"):
                if needle.endswith("_bot.py"):
                    kill_matching_processes(needle)
                else:
                    kill_matching_processes(needle)
        elif platform == "wechat":
            WECHAT_REPLY_PAUSE_FILE.write_text("paused", encoding="utf-8")
            write_scheduler_stopped("wechat", WECHAT_SCHEDULER_STATUS)
            kill_matching_processes("wechat_channels_bot_scheduler.py")
            kill_matching_processes("wechat_channels_bot.py")
    
    has_stopped = False
    if key in processes and processes[key]:
        p = processes[key]
        if p.poll() is None:
            # 尝试优雅退出
            import sys, signal
            if sys.platform == "win32":
                p.terminate()
            else:
                try: os.kill(p.pid, signal.SIGTERM)
                except: p.terminate()
            time.sleep(1)
            if p.poll() is None:
                p.kill()
        processes[key] = None
        has_stopped = True

    # 桌面版微信具身自动化：按真实进程名兜底强杀。
    # Web 服务重启后 processes 字典为空，仅靠上面的分支会留下杀不掉的孤儿进程，
    # 而它仍在物理操作鼠标给农户发消息。
    if platform in DESKTOP_WECHAT_PROCESS_NAMES:
        orphan_pids = kill_matching_processes(DESKTOP_WECHAT_PROCESS_NAMES[platform])
        if orphan_pids:
            print(f"🧹 已按进程名清理 {platform} 残留进程: {orphan_pids}", flush=True)
            has_stopped = True
        
    # 无论是微信客户端自动化还是普通矩阵号自动化，统一进行物理锁清理与残留 Chrome 精确强杀
    try:
        acc_list = [account_id] if account_id else ["1", "2", "3"]
        for acc in acc_list:
            lock_file = Path.home() / f".openclaw/chrome-profiles/{platform}_account_{acc}/SingletonLock"
            if lock_file.exists():
                try: lock_file.unlink()
                except: pass
        
        result = subprocess.run(['ps', 'auxwww'], capture_output=True, text=True)
        for line in result.stdout.split('\n'):
            if 'Google Chrome' in line and ('chrome_data' in line or 'chrome-profiles' in line or 'openclaw/chrome' in line):
                if 'Helper' not in line:
                    match = False
                    if account_id:
                        if f"{platform}_account_{account_id}" in line:
                            match = True
                    else:
                        if any(f"{platform}_account_{acc}" in line for acc in acc_list):
                            match = True
                    if match:
                        try:
                            pid = int(line.split()[1])
                            subprocess.run(["kill", "-9", str(pid)], capture_output=True)
                        except:
                            pass
        time.sleep(1)
    except Exception as e:
        print(f"清理 Chrome 时警告: {e}")
    
    # 如果是微信/视频号相关的自动化，且当前没有任何其他视频号自动化在运行，则同步关闭 VLM 视觉服务
    if platform and platform.startswith("wechat"):
        try:
            time.sleep(0.5)
            from agri_studio import _any_wechat_channels_running, _stop_vlm_vision_service
            if not _any_wechat_channels_running():
                _stop_vlm_vision_service()
        except Exception as e:
            print(f"⚠️ 停止微信自动化时，尝试停止 VLM 视觉服务遇到异常 (忽略): {e}", flush=True)

    if has_stopped:
        return {"success": True, "message": f"{key} 已停止"}
    return {"success": True, "message": f"{key} 环境已重置"}

def get_social_status():
    """获取各平台/账号运行状态"""
    status = {}
    for key, p in processes.items():
        if p and p.poll() is None:
            status[key] = "running"
        else:
            status[key] = "stopped"
    
    if WECHAT_REPLY_PAUSE_FILE.exists():
        status["wechat"] = "stopped"
    elif find_processes_containing("wechat_channels_bot_scheduler.py"):
        status["wechat"] = "running"
    if DOUYIN_REPLY_PAUSE_FILE.exists():
        status["douyin"] = "stopped"
    elif find_processes_containing("douyin_reply_scheduler.py"):
        status["douyin"] = "running"

    # 桌面版微信具身自动化：按真实进程名兜底。
    # 否则 Web 服务重启后内存 processes 为空，UI 会显示「未启动」并解锁启动按钮，
    # 用户一点就拉起第二个实例，两个自动化互抢鼠标。
    for desktop_platform, proc_name in DESKTOP_WECHAT_PROCESS_NAMES.items():
        if find_processes_containing(proc_name):
            status[desktop_platform] = "running"
    for account_id in ["1", "2", "3"]:
        if find_processes_containing("wechat_channels_bot.py", f" {account_id}"):
            status[f"wechat_{account_id}"] = "running"
        if find_processes_containing("douyin_reply_bot.py", f" {account_id}"):
            status[f"douyin_{account_id}"] = "running"
    details = {
        "douyin": get_scheduler_detail("douyin", DOUYIN_SCHEDULER_STATUS),
        "wechat": get_scheduler_detail("wechat", WECHAT_SCHEDULER_STATUS),
    }
    for platform in ("douyin", "wechat"):
        detail = details.get(platform) or {}
        scheduler_running = status.get(platform) == "running"
        current_account = str(detail.get("current_account") or "")
        current_state = detail.get("state")
        if scheduler_running:
            # 调度器运行时以调度状态为准，避免上一个账号的残留子进程/旧内存状态
            # 让工作台误显示多个账号同时“巡检中”。cooldown/current_account 表示刚完成的账号。
            for account_id in ["1", "2", "3"]:
                status[f"{platform}_{account_id}"] = "stopped"
            if current_state == "running" and current_account in {"1", "2", "3"}:
                status[f"{platform}_{current_account}"] = "running"
    status["details"] = details
    status["schedule"] = reply_schedule_snapshot()
    status["login"] = today_login_evidence()
    return status

def get_social_logs(scope=None):
    """获取指定范围或所有平台的最新日志 (自适应物理日志文件增量读取)"""
    global processes, logs_buffer, log_positions
    
    if scope == "douyin":
        integrated_logs = extract_douyin_integrated_reply_logs()
        if integrated_logs:
            return (
                "===== 曝光休眠窗口穿插回复日志（当前实际运行路径） =====\n"
                + integrated_logs
            )
        return tail_text_file(DOUYIN_SCHEDULER_LOG, 80)
    if scope == "wechat":
        return tail_text_file(WECHAT_SCHEDULER_LOG)

    if scope == "wechat_desktop":
        # 桌面版微信具身自动化（巡逻 / 队列批量）的日志。
        # 注意：不能返回 WECHAT_SCHEDULER_LOG —— 那是视频号回复调度器的日志，
        # 与本页签是两个完全不同的业务，会造成「控制台显示别人的日志」。
        sections = []
        log_dir = Path.home() / ".openclaw" / "skills" / "find-agri-info-workflow" / "scripts"
        labels = {
            "wechat_patrol": "自动巡逻回复",
            "wechat_embodied": "队列批量任务",
        }
        for desktop_platform, proc_name in DESKTOP_WECHAT_PROCESS_NAMES.items():
            log_path = log_dir / f"{desktop_platform}.log"
            if not log_path.exists():
                continue
            body = tail_text_file(log_path, 200)
            if not body or body in {"等待任务启动...", "暂无日志..."}:
                continue
            running = bool(find_processes_containing(proc_name))
            flag = "🟢 运行中" if running else "⏹ 已停止"
            sections.append(
                f"===== {labels.get(desktop_platform, desktop_platform)}（{flag}） =====\n{body}"
            )
        if not sections:
            return "等待任务启动..."
        return "\n\n".join(sections)

    # 读取物理日志文件的最新增量
    for platform in list(processes.keys()):
        log_path = Path.home() / ".openclaw" / "skills" / "find-agri-info-workflow" / "scripts" / f"{platform}.log"
        if log_path.exists():
            try:
                with open(log_path, 'r', encoding='utf-8', errors='ignore') as f:
                    pos = log_positions.get(platform, 0)
                    f.seek(pos)
                    new_data = f.read()
                    log_positions[platform] = f.tell()
                    
                    if new_data:
                        logs_buffer[platform].append(new_data)
                        if len(logs_buffer[platform]) > 50:
                            logs_buffer[platform] = logs_buffer[platform][-50:]
            except Exception as e:
                print(f"⚠️ 读取日志文件失败 {platform}: {e}", flush=True)
                
    combined_logs = ""
    # 筛选待返回的平台日志
    if scope == "social":
        targets = [
            "douyin", "douyin_1", "douyin_2", "douyin_3",
            "wechat", "wechat_1", "wechat_2", "wechat_3"
        ]
    else:
        targets = list(logs_buffer.keys())
        
    for target in targets:
        if target in logs_buffer:
            combined_logs += "".join(logs_buffer[target])
    
    if scope == "social" and not combined_logs:
        combined_logs = (
            "===== 抖音回复自动化 =====\n"
            + tail_text_file(DOUYIN_SCHEDULER_LOG, 80)
            + "\n\n===== 视频号回复自动化 =====\n"
            + tail_text_file(WECHAT_SCHEDULER_LOG, 80)
        )
    return combined_logs if combined_logs else "等待任务启动..."

def get_reply_stats():
    """获取今日回复统计"""
    today = time.strftime("%Y-%m-%d")
    stats = {
        "douyin": {
            "private_messages": 0,
            "comments": 0,
            "leads": 0,
            "patrol_rounds": 0,
            "new_drafts": 0,
            "pending_human": 0,
            "sent": 0,
            "blocked": 0,
        },
        "wechat": {
            "private_messages": 0,
            "comments": 0,
            "leads": 0,
            "patrol_rounds": 0,
            "new_drafts": 0,
            "pending_human": 0,
            "sent": 0,
            "blocked": 0,
        }
    }
    
    # 从统计文件读取
    if STATS_FILE.exists():
        try:
            with open(STATS_FILE, "r", encoding="utf-8") as f:
                all_stats = json.load(f)
                if today in all_stats:
                    day_stats = all_stats[today]
                    for acc_id, acc in day_stats.items():
                        stats["douyin"]["private_messages"] += acc.get("private_messages", 0)
                        stats["douyin"]["comments"] += acc.get("comments", 0)
        except:
            pass
    
    # 如果回复统计文件没有写入有效值，用今日真实已发送记录做展示兜底，避免矩阵运营面板长期全 0。
    def bump_from_item(item):
        ts = str(item.get("timestamp") or item.get("time") or item.get("created_at") or "")
        if not ts.startswith(today):
            return
        # 仅统计已实际发送的记录，未发送的草稿不计入“已回复”
        if item.get("sent") is not True and item.get("status") != "sent":
            return
        platform_text = str(item.get("platform") or "抖音")
        source_type = str(item.get("source_type") or "")
        target = "wechat" if ("微信" in platform_text or "视频号" in platform_text or "wechat" in platform_text.lower() or "channels" in platform_text.lower()) else "douyin"
        if source_type in {"私信", "打招呼消息"}:
            stats[target]["private_messages"] += 1
        elif "评论" in source_type or "通知" in source_type:
            stats[target]["comments"] += 1

    try:
        for path in (CANDIDATES_FILE, CHAT_HISTORY_FILE):
            if not path.exists():
                continue
            with open(path, "r", encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        bump_from_item(json.loads(line))
                    except Exception:
                        continue
    except Exception:
        pass

    def _platform_bucket(item):
        platform_text = str(item.get("platform") or "抖音")
        if "微信" in platform_text or "视频号" in platform_text or "wechat" in platform_text.lower() or "channels" in platform_text.lower():
            return stats["wechat"]
        return stats["douyin"]

    if CANDIDATES_FILE.exists():
        try:
            full_history = load_full_chat_history()
            history_cache = load_chat_history_cache()
            profile_cache = load_customer_profiles_cache()
            with open(CANDIDATES_FILE, "r", encoding="utf-8") as f:
                for line in f:
                    if not line.strip() or today not in line[:32]:
                        continue
                    try:
                        item = json.loads(line)
                    except Exception:
                        continue
                    if not str(item.get("timestamp") or item.get("time") or "").startswith(today):
                        continue
                    item = normalize_reply_item(dict(item), history_cache=history_cache, profile_cache=profile_cache, full_history=full_history)
                    bucket = _platform_bucket(item)
                    if _is_hard_blocked_reply(item):
                        bucket["blocked"] += 1
                        continue
                    if item.get("sent") is True or item.get("status") == "sent":
                        continue
                    if str(item.get("draft_reply") or "").strip():
                        bucket["new_drafts"] += 1
                    if "人工" in str(item.get("next_action") or "") and item.get("should_reply") is not False:
                        bucket["pending_human"] += 1
        except Exception:
            pass

    douyin_tail = tail_text_file(DOUYIN_SCHEDULER_LOG, 800)
    wechat_tail = tail_text_file(WECHAT_SCHEDULER_LOG, 1200)
    stats["douyin"]["patrol_rounds"] = len(_today_account_marks(douyin_tail, (re.compile(r"账号\s+(\d+)\s+巡检完成"),)))
    stats["wechat"]["patrol_rounds"] = len(_today_account_marks(wechat_tail, (re.compile(r"视频号账号\s+(\d+).*本轮巡检成功完成"),)))

    # 统计今日商机数并分类
    try:
        leads = get_leads(limit=1000)
        for lead in leads:
            if lead.get("archived") or lead.get("followup"):
                continue
            if lead.get("time", "").startswith(today):
                platform = lead.get("platform", "抖音")
                if "微信" in platform or "wechat" in platform.lower() or "video" in platform.lower() or "channels" in platform.lower():
                    stats["wechat"]["leads"] += 1
                else:
                    stats["douyin"]["leads"] += 1
    except:
        pass
        
    # 读取当前各平台的自动发送开关状态
    douyin_settings_file = Path.home() / "csMVP" / "douyin" / "reply_settings.json"
    wechat_settings_file = Path.home() / "csMVP" / "wechat_channels" / "wechat_reply_settings.json"
    settings = {
        "douyin": {"auto_comment_send": False, "auto_private_send": False},
        "wechat": {"auto_comment_send": False, "auto_private_send": False}
    }
    if douyin_settings_file.exists():
        try:
            settings["douyin"] = json.loads(douyin_settings_file.read_text(encoding="utf-8"))
        except Exception:
            pass
    if wechat_settings_file.exists():
        try:
            settings["wechat"] = json.loads(wechat_settings_file.read_text(encoding="utf-8"))
        except Exception:
            pass
    stats["settings"] = settings
    stats["douyin"]["sent"] = stats["douyin"]["private_messages"] + stats["douyin"]["comments"]
    stats["wechat"]["sent"] = stats["wechat"]["private_messages"] + stats["wechat"]["comments"]
    # 统计抖音网页版被平台遮挡、需在 App 查看的私信数量（不混入待回复草稿池）
    masked_count = 0
    dm_inbox_file = CANDIDATES_FILE.parent / "dm_inbox_queue.json"
    if dm_inbox_file.exists():
        try:
            inbox_data = json.loads(dm_inbox_file.read_text(encoding="utf-8")) or {}
            for _acc, info in inbox_data.items():
                if isinstance(info, dict):
                    masked_count += sum(1 for c in (info.get("conversations") or []) if isinstance(c, dict) and c.get("masked"))
        except Exception:
            pass
    stats["douyin"]["masked_app_check"] = masked_count
    stats["schedule"] = reply_schedule_snapshot()

    return stats

def get_leads(platform_filter=None, limit=100):
    """获取商机列表，默认获取全平台统一商机，支持 platform_filter='douyin'/'wechat'"""
    return get_unified_leads(platform_filter=platform_filter, limit=limit)

def load_account_names(platform):
    if platform in ("微信", "微信客户端", "微信桌面端"):
        return {"桌面客户端": "官方macOS客户端", "1": "官方macOS客户端"}
    path = WECHAT_ACCOUNT_NAMES_FILE if platform == "视频号" else DOUYIN_ACCOUNT_NAMES_FILE
    data = read_json_file(path, {}) or {}
    return {str(k): str(v) for k, v in data.items()}

def account_name_for(platform, account):
    names = load_account_names(platform)
    return names.get(str(account), "")

def make_candidate_key(platform, account, source_type, nickname, time_value, message):
    raw = "|".join([str(platform), str(account), str(source_type), str(nickname), str(time_value), str(message or "")[:160]])
    return hashlib.sha1(raw.encode("utf-8", errors="ignore")).hexdigest()[:16]

def today_date():
    return time.strftime("%Y-%m-%d")

def load_reply_ignored_state():
    """读取跨天持久化的永久忽略/核销名单（key 为 candidate_key 或 dedupe_key）。"""
    data = read_json_file(REPLY_IGNORED_FILE, {}) or {}
    return data if isinstance(data, dict) else {}


def _save_reply_ignored_state(data):
    REPLY_IGNORED_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = REPLY_IGNORED_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(REPLY_IGNORED_FILE)


def load_reply_status_state():
    state = read_json_file(REPLY_STATUS_FILE, {}) or {}
    # 回复状态按天隔离。旧实现无条件复用历史 items，导致“已发送”在新一天仍被
    # 重新显示为待回复，或旧状态反向污染今日队列。
    if str(state.get("date") or "") != today_date():
        return {}
    items = state.get("items") if isinstance(state.get("items"), dict) else {}
    return items

def mark_reply_status(candidate_key, item=None):
    if not candidate_key and not item:
        return
    items = load_reply_status_state()
    now_ts = time.strftime("%Y-%m-%d %H:%M:%S")
    entry = {
        "status": "已回复",
        "replied_at": now_ts,
        "platform": (item or {}).get("platform"),
        "account": (item or {}).get("account"),
        "nickname": (item or {}).get("nickname"),
    }
    if candidate_key:
        items[candidate_key] = entry
    if item:
        dkey = reply_dedupe_key(item)
        if dkey:
            items[dkey] = entry
        nick_key = f"{item.get('platform', '')}|{item.get('account', '')}|{item.get('nickname', '')}"
        if item.get("nickname"):
            items[nick_key] = entry
    REPLY_STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(REPLY_STATUS_FILE, "w", encoding="utf-8") as f:
        json.dump({"date": today_date(), "items": items}, f, ensure_ascii=False, indent=2)

def mark_candidate_sent(candidate_key, item=None, reply_text=""):
    """
    当单条回复物理发送成功后：
    1. 在 CANDIDATES_FILE (reply_candidates.jsonl) 中将对应条目标记为 sent=True，避免刷新时因缓存重新显示为待回复。
    2. 在 CHAT_HISTORY_FILE (chat_history.jsonl) 中追加一条我方已发送的消息记录，保证后续多轮互动的历史上下文连贯。
    3. 同步累加 STATS_FILE 中的发送统计。
    """
    if not candidate_key and not item:
        return

    item = item or {}
    platform = item.get("platform", "抖音")
    account = str(item.get("account", "-"))
    nickname = item.get("nickname", "-")
    message = item.get("message", "")
    now_ts = time.strftime("%Y-%m-%d %H:%M:%S")

    # 1. 回写 CANDIDATES_FILE
    try:
        updated = False
        lines = []
        if CANDIDATES_FILE.exists():
            with open(CANDIDATES_FILE, "r", encoding="utf-8") as f:
                for line in f:
                    raw_line = line.strip()
                    if not raw_line:
                        continue
                    try:
                        row = json.loads(raw_line)
                        row_key = row.get("candidate_key")
                        if not row_key:
                            row_key = make_candidate_key(
                                row.get("platform", "抖音"),
                                row.get("account", "-"),
                                row.get("source_type", "-"),
                                row.get("nickname", "-"),
                                row.get("timestamp") or row.get("time", "-"),
                                row.get("message", "")
                            )
                        # 匹配 candidate_key 或关键特征
                        is_match = False
                        if candidate_key and row_key == candidate_key:
                            is_match = True
                        elif (
                            row.get("platform") == platform
                            and str(row.get("account", "-")) == account
                            and row.get("nickname") == nickname
                            and (row.get("message") == message or (message and message in str(row.get("message", ""))))
                        ):
                            is_match = True

                        if is_match:
                            row["sent"] = True
                            row["sent_at"] = now_ts
                            if reply_text:
                                row["actual_reply"] = reply_text
                                row["draft_reply"] = reply_text
                            lines.append(json.dumps(row, ensure_ascii=False))
                            updated = True
                        else:
                            lines.append(raw_line)
                    except Exception:
                        lines.append(raw_line)

        # 若原文件内未找到（例如从视频号日志临时提取），则作为已发送记录追加一条
        if not updated:
            new_row = {
                "platform": platform,
                "account": account,
                "source_type": item.get("source_type", "评论/通知"),
                "nickname": nickname,
                "message": message,
                "candidate_key": candidate_key or make_candidate_key(platform, account, item.get("source_type", ""), nickname, now_ts, message),
                "draft_reply": reply_text or item.get("draft_reply", ""),
                "actual_reply": reply_text,
                "timestamp": item.get("time") or now_ts,
                "sent": True,
                "sent_at": now_ts,
                "auto_send": False,
            }
            lines.append(json.dumps(new_row, ensure_ascii=False))

        # 原子安全写回
        CANDIDATES_FILE.parent.mkdir(parents=True, exist_ok=True)
        temp_cand = CANDIDATES_FILE.with_suffix(".tmp")
        with open(temp_cand, "w", encoding="utf-8") as f:
            for l in lines:
                f.write(l + "\n")
        temp_cand.replace(CANDIDATES_FILE)
    except Exception as e:
        print(f"⚠️ 回写候选池 sent 状态异常: {e}")

    # 2. 追加到 CHAT_HISTORY_FILE，确保二次互动上下文连贯
    if reply_text and nickname and nickname != "-":
        try:
            chat_entry = {
                "platform": platform,
                "account": account,
                "nickname": nickname,
                "message": reply_text,
                "direction": "outgoing",
                "timestamp": now_ts,
                "sent": True,
                "draft_reply": reply_text
            }
            CHAT_HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(CHAT_HISTORY_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps(chat_entry, ensure_ascii=False) + "\n")
        except Exception as e:
            print(f"⚠️ 追加已发送记录至对话流失败: {e}")

    # 3. 同步累加 STATS_FILE
    try:
        today = today_date()
        st_data = {}
        if STATS_FILE.exists():
            with open(STATS_FILE, "r", encoding="utf-8") as f:
                st_data = json.load(f)
        day_st = st_data.setdefault(today, {})
        acc_st = day_st.setdefault(str(account), {"private_messages": 0, "comments": 0})
        src_t = (item.get("source_type") or "").strip()
        if "私信" in src_t:
            acc_st["private_messages"] = acc_st.get("private_messages", 0) + 1
        else:
            acc_st["comments"] = acc_st.get("comments", 0) + 1
        with open(STATS_FILE, "w", encoding="utf-8") as f:
            json.dump(st_data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"⚠️ 更新统计文件异常: {e}")

def archive_sent_candidates(days_threshold=7):
    """
    将已发送 (sent=True) 且时间超过 days_threshold 天的候选记录安全归档至 reply_candidates_archived.jsonl，
    保持活跃候选池 reply_candidates.jsonl 体积精简和加载高效。
    """
    if not CANDIDATES_FILE.exists():
        return {"success": True, "archived_count": 0, "remaining_count": 0}

    cutoff_time = datetime.datetime.now() - datetime.timedelta(days=days_threshold)
    to_archive = []
    to_keep = []

    try:
        with open(CANDIDATES_FILE, "r", encoding="utf-8") as f:
            for line in f:
                raw_line = line.strip()
                if not raw_line:
                    continue
                try:
                    row = json.loads(raw_line)
                    is_done = (row.get("sent") is True) or (row.get("ignored") is True)
                    t_str = row.get("sent_at") or row.get("timestamp") or row.get("time") or ""
                    is_old = False
                    if t_str and len(t_str) >= 10:
                        try:
                            row_dt = datetime.datetime.strptime(t_str[:10], "%Y-%m-%d")
                            if row_dt < cutoff_time:
                                is_old = True
                        except Exception:
                            pass

                    if is_done and is_old:
                        to_archive.append(raw_line)
                    else:
                        to_keep.append(raw_line)
                except Exception:
                    to_keep.append(raw_line)

        if to_archive:
            ARCHIVED_CANDIDATES_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(ARCHIVED_CANDIDATES_FILE, "a", encoding="utf-8") as f:
                for item in to_archive:
                    f.write(item + "\n")

            temp_cand = CANDIDATES_FILE.with_suffix(".tmp")
            with open(temp_cand, "w", encoding="utf-8") as f:
                for item in to_keep:
                    f.write(item + "\n")
            temp_cand.replace(CANDIDATES_FILE)

        return {
            "success": True,
            "archived_count": len(to_archive),
            "remaining_count": len(to_keep)
        }
    except Exception as e:
        print(f"⚠️ 归档候选记录异常: {e}")
        return {"success": False, "error": str(e)}

def recent_messages_from_text(*values, limit=3):
    messages = []
    for value in values:
        if not value:
            continue
        if isinstance(value, list):
            parts = value
        else:
            parts = re.split(r"[\r\n]+", str(value))
        for part in parts:
            text = str(part).strip(" '\"\t\r\n")
            if not text or re.fullmatch(r"\d{4}/\d{2}/\d{2}\s+\d{2}:\d{2}", text):
                continue
            messages.append(text)
    deduped = []
    for text in messages:
        if text not in deduped:
            deduped.append(text)
    return deduped[-limit:] or ["-"]

def clean_comment_ui_text(text):
    """去掉评论正文首尾混入的相对时间和界面按钮字（「1天前 … 展开1条回复」「… 发送 取消」）。"""
    t = str(text or "").strip()
    for _ in range(3):
        before = t
        t = re.sub(r"^(\d+(分钟|小时|天|周|个月)前|刚刚|昨天|前天|今天)\s*", "", t)
        t = re.sub(r"\s*(展开\s*\d*\s*条回复|展开回复|展开更多回复|收起回复|发送\s*取消|回复\s*删除|作者赞过)$", "", t)
        t = re.sub(r"\s+(收起|删除)$", "", t)
        t = t.strip()
        if t == before:
            break
    return t


def normalize_dedupe_text(value):
    text = re.sub(r'[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u034f]', '', str(value or "")).strip().lower()
    text = re.sub(r'^(客户|用户|作者|提问)[:：\s]*', '', text)
    # 私信列表卡片上的身份标签（如「粉丝 您好…」）不是客户原话，去重时要去掉，否则同一句话会被当成两句
    text = re.sub(r'^(粉丝|互关|朋友|陌生人|置顶|已读|未读)\s+', '', text)
    text = re.sub(r"\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?", "", text)
    text = re.sub(r"\b\d{1,2}-\d{1,2}\b", "", text)
    text = re.sub(r"(今天|昨天|前天|星期[一二三四五六日天]|周[一二三四五六日天]|\d+天前|\d+小时前|\d+分钟前|刚刚)", "", text)
    text = re.sub(r"\d{1,2}:\d{2}(?::\d{2})?", "", text)
    # 评论区/私信界面按钮文字（展开N条回复、收起、发送 取消、回复 删除等）不是客户原话
    text = re.sub(r"(展开\s*\d+\s*条回复|展开更多回复|收起回复|收起|查看\s*\d+\s*条回复)", "", text)
    text = re.sub(r"(发送\s*取消|回复\s*删除|回复\s*分享|作者赞过|作者回复过)\s*$", "", text)
    text = re.sub(r"\s+(回复|删除|举报|分享|赞)\s*$", "", text)
    text = re.sub(r"\s+", "", text)
    text = re.sub(r"[，。！？、,.!?;；:'\"“”‘’\[\]（）()【】#·…]+", "", text)
    return text[:120]

def reply_dedupe_key(item):
    messages = [m for m in (item.get("recent_messages") or []) if str(m).strip() and str(m).strip() != "-"]
    source_type = str(item.get("source_type") or "")
    source_family = "private" if source_type in {"私信", "打招呼消息"} else "comment"
    if source_family == "private":
        core_message = item.get("message") or item.get("customer_message") or (messages[-1] if messages else "")
    else:
        core_message = messages[-1] if messages else (item.get("message") or item.get("customer_message") or "")
    normalized_message = normalize_dedupe_text(core_message)
    if not normalized_message:
        normalized_message = normalize_dedupe_text(item.get("draft_reply", ""))
    return "|".join([
        str(item.get("platform", "")),
        str(item.get("account", "")),
        source_family,
        normalize_dedupe_text(item.get("nickname", "")),
        normalized_message,
    ])

def derive_reply_category(item):
    source_type = item.get("source_type", "")
    if source_type in {"私信", "打招呼消息"}:
        return "私信沟通详情"
    if source_type in {"评论/通知", "评论"}:
        notif_cat = item.get("notification_category", "")
        if notif_cat:
            return notif_cat
        draft = item.get("draft_reply", "") or item.get("message", "")
        if any(k in draft for k in ["私信", "明细", "发您", "发你", "补充", "方便"]):
            return "引导私信"
    return "一般互动"

def draft_basis_for_item(item):
    parts = [
        item.get("strategy_reason", ""),
        item.get("professional_angle", ""),
        item.get("reply_goal", ""),
        "；".join(item.get("risk_reasons") or []),
    ]
    basis = "；".join([str(p).strip() for p in parts if str(p).strip()])
    return basis or "依据用户最近消息、账号沟通策略和当前回复目标生成。"

def learning_text_for_item(item):
    messages = item.get("recent_messages") or []
    return " ".join([
        str(item.get("message", "")),
        " ".join(str(m) for m in messages),
        str(item.get("draft_reply", "")),
        str(item.get("draft_basis", "")),
        str(item.get("customer_type", "")),
        str(item.get("reply_category", "")),
    ])

def tokenize_learning_text(text):
    text = str(text or "").lower()
    tokens = set()
    for token in re.split(r"[\s，。！？、,.!?;；:'\"“”‘’\[\]（）()【】#·…/\\|]+", text):
        token = token.strip()
        if len(token) >= 2:
            tokens.add(token[:24])
    phrase_patterns = [
        "赚一半", "赚差价", "差价", "中介费", "吃租金", "吃差价", "你们赚",
        "价格", "多少钱", "租金", "费用", "预算", "可以谈",
        "微信", "电话", "联系", "私信", "明细", "地址", "位置", "面积",
        "老板", "诚心", "合适", "合作", "资源", "棚", "猪场", "农场",
    ]
    for phrase in phrase_patterns:
        if phrase in text:
            tokens.add(phrase)
    for match in re.finditer(r"[\u4e00-\u9fff]{2,6}", text):
        value = match.group(0)
        if len(value) >= 2:
            tokens.add(value)
    return sorted(tokens)[:80]

def detect_learning_rule_key(text):
    text = str(text or "")
    # 1. 自家矩阵号/内部运营群
    if any(k in text for k in ["芋灵辉", "矩阵营销全员群", "彩蛋福袋", "进群审批"]):
        return "internal_matrix"
    # 2. 外部推销、代运营、厂房租售、栏目组
    if any(k in text for k in ["代运营", "同城曝光", "引流", "免费送 2 条", "送 2 条", "送2条", "栏目组", "编导", "厂房出售", "水肥机", "托盘"]):
        return "promo_agency"
    # 3. 客户参数与概念歧义核实（如海拔XX亩、混淆单位、语焉不详的歧义）
    if any(k in text for k in ["海拔1500亩", "歧义", "核实需求"]) or (re.search(r"海拔\s*\d+\s*亩", text) or re.search(r"海拔.*亩", text)):
        return "ambiguity_verification"
    # 4. 客户质疑中介差价/提成
    if any(k in text for k in ["赚一半", "赚差价", "差价", "中介费", "吃租金", "吃差价", "你们赚"]):
        return "price_margin_doubt"
    # 5. 土地性质/用途直击
    if any(k in text for k in ["林地？", "林地", "园地", "土地性质", "地类", "建棚", "大棚", "种植果树", "种果树", "种植"]):
        return "land_nature_query"
    # 6. 价格与租金咨询
    if any(k in text for k in ["多少钱", "价格", "租金", "费用", "预算", "贵不贵", "多少米一亩", "有哪些费用"]):
        return "price_inquiry"
    # 7. 联系方式承接
    if any(k in text for k in ["微信", "电话", "联系方式", "怎么联系", "联系你", "私信", "留方式", "加我"]):
        return "contact_or_private"
    # 8. 位置区域询问
    if any(k in text for k in ["地址", "位置", "在哪里", "哪个地方", "区域", "哪里呢", "在哪个地方"]):
        return "location_inquiry"
    # 9. 面积规模询问
    if any(k in text for k in ["面积", "多少亩", "多大", "规模", "大块地", "分租"]):
        return "area_inquiry"
    return "general_interaction"

def read_reply_feedback_records(limit=500):
    records = []
    if not REPLY_FEEDBACK_FILE.exists():
        return records
    try:
        with open(REPLY_FEEDBACK_FILE, "r", encoding="utf-8") as f:
            lines = [line.strip() for line in f if line.strip()]
        for line in lines[-limit:]:
            try:
                data = json.loads(line)
            except Exception:
                continue
            if data.get("human_reply") and data.get("human_basis"):
                records.append(data)
    except Exception as e:
        print(f"Error reading reply feedback: {e}")
    return records

def compact_learning_example(record):
    recent_messages = record.get("recent_messages") or []
    text = " ".join([
        " ".join(str(m) for m in recent_messages),
        str(record.get("original_draft", "")),
        str(record.get("human_basis", "")),
        str(record.get("human_reply", "")),
    ])
    tokens = tokenize_learning_text(text)
    return {
        "timestamp": record.get("timestamp", ""),
        "platform": record.get("platform", ""),
        "account": str(record.get("account", "")),
        "account_name": record.get("account_name", ""),
        "source_type": record.get("source_type", ""),
        "nickname": record.get("nickname", ""),
        "reply_category": record.get("reply_category", "") or "",
        "recent_messages": recent_messages[-3:],
        "message_signature": normalize_dedupe_text(" ".join(str(m) for m in recent_messages))[:80],
        "human_reply": record.get("human_reply", ""),
        "human_basis": record.get("human_basis", ""),
        "original_draft": record.get("original_draft", ""),
        "tokens": tokens,
        "rule_key": detect_learning_rule_key(text),
    }

def rebuild_reply_learning_profile():
    records = read_reply_feedback_records()
    examples = [compact_learning_example(record) for record in records]
    rule_map = {}
    phrase_counts = {}
    for example in examples:
        rule_key = example.get("rule_key") or "general_interaction"
        bucket = rule_map.setdefault(rule_key, {"count": 0, "examples": [], "preferred_replies": [], "basis_points": []})
        bucket["count"] += 1
        bucket["examples"].append(example)
        bucket["preferred_replies"].append(example.get("human_reply", ""))
        bucket["basis_points"].append(example.get("human_basis", ""))
        for token in example.get("tokens") or []:
            phrase_counts[token] = phrase_counts.get(token, 0) + 1

    rules = {}
    rule_names = {
        "ambiguity_verification": "参数与概念歧义核实",
        "price_margin_doubt": "客户质疑差价/中介收益",
        "land_nature_query": "土地性质/用途直问",
        "price_inquiry": "客户询价/预算沟通",
        "contact_or_private": "联系方式或私信承接",
        "location_inquiry": "位置区域询问",
        "area_inquiry": "面积规模询问",
        "promo_agency": "推广代运营礼貌应付",
        "internal_matrix": "自家矩阵/运营群不扰动",
        "general_interaction": "一般互动/常态沟通",
    }
    for key, bucket in rule_map.items():
        latest = bucket["examples"][-1] if bucket["examples"] else {}
        rules[key] = {
            "name": rule_names.get(key, key),
            "sample_count": bucket["count"],
            "latest_reply": latest.get("human_reply", ""),
            "latest_basis": latest.get("human_basis", ""),
            "preferred_tone": infer_preferred_tone(bucket["preferred_replies"]),
            "keywords": sorted(
                {token for example in bucket["examples"][-8:] for token in (example.get("tokens") or [])},
                key=lambda token: phrase_counts.get(token, 0),
                reverse=True,
            )[:18],
        }

    profile = {
        "version": time.strftime("%Y%m%d%H%M%S"),
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "sample_count": len(examples),
        "rules": rules,
        "examples": examples[-220:],
        "top_keywords": sorted(phrase_counts, key=phrase_counts.get, reverse=True)[:40],
        "source_file": str(REPLY_FEEDBACK_FILE),
    }
    try:
        REPLY_LEARNING_PROFILE_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(REPLY_LEARNING_PROFILE_FILE, "w", encoding="utf-8") as f:
            json.dump(profile, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Error writing reply learning profile: {e}")
    return profile

def infer_preferred_tone(replies):
    joined = " ".join(str(reply) for reply in replies if reply)
    tones = []
    if any(k in joined for k in ["老板", "哈", "哦", "啦", "呀"]):
        tones.append("口语化、亲近")
    if any(k in joined for k in ["诚心", "可以谈", "合适"]):
        tones.append("强调诚意和可谈空间")
    if any(k in joined for k in ["微信", "电话", "私信"]):
        tones.append("自然承接联系方式/私信")
    return "；".join(tones) or "自然、简短、贴近人工表达"

def load_reply_learning_profile():
    try:
        if not REPLY_LEARNING_PROFILE_FILE.exists():
            return rebuild_reply_learning_profile()
        if REPLY_FEEDBACK_FILE.exists() and REPLY_FEEDBACK_FILE.stat().st_mtime > REPLY_LEARNING_PROFILE_FILE.stat().st_mtime:
            return rebuild_reply_learning_profile()
        return read_json_file(REPLY_LEARNING_PROFILE_FILE, {}) or {}
    except Exception:
        return rebuild_reply_learning_profile()

def score_learning_example(item, example, item_tokens):
    example_tokens = set(example.get("tokens") or [])
    if not example_tokens:
        return 0.0
    overlap = len(item_tokens & example_tokens)
    union = len(item_tokens | example_tokens) or 1
    score = overlap / union
    if item.get("platform") == example.get("platform"):
        score += 0.08
    if str(item.get("account", "")) == str(example.get("account", "")):
        score += 0.04
    if item.get("source_type") == example.get("source_type"):
        score += 0.05
    if detect_learning_rule_key(learning_text_for_item(item)) == example.get("rule_key"):
        score += 0.18
    if normalize_dedupe_text(" ".join(item.get("recent_messages") or [])) == example.get("message_signature"):
        score += 0.25
    return min(score, 0.98)

def find_reply_learning_guidance(item):
    profile = load_reply_learning_profile()
    if not profile.get("sample_count"):
        return None
    text = learning_text_for_item(item)
    item_tokens = set(tokenize_learning_text(text))
    rule_key = detect_learning_rule_key(text)
    best = None
    best_score = 0.0
    for example in profile.get("examples", []):
        score = score_learning_example(item, example, item_tokens)
        if score > best_score:
            best = example
            best_score = score

    rule = (profile.get("rules") or {}).get(rule_key)
    if rule and rule.get("sample_count"):
        best_score = max(best_score, 0.58 if rule_key != "general_interaction" else 0.42)

    if not best and not rule:
        return None
    if best_score < 0.38:
        return None
    return {
        "profile_version": profile.get("version", ""),
        "sample_count": profile.get("sample_count", 0),
        "rule_key": rule_key,
        "rule": rule or {},
        "best_example": best or {},
        "confidence": round(min(best_score, 0.98), 2),
    }

def find_top_matching_feedback_examples(item_or_message, limit=2):
    """
    从真实的人工纠偏沉淀库中检索 Top N 个最相关的辉哥真实范例（包含思考依据、改后回复）。
    """
    profile = load_reply_learning_profile()
    examples = profile.get("examples") or []
    if not examples:
        return []

    if isinstance(item_or_message, dict):
        item = item_or_message
        text = learning_text_for_item(item)
    else:
        text = str(item_or_message or "")
        item = {"message": text}

    item_tokens = set(tokenize_learning_text(text))
    target_rule_key = detect_learning_rule_key(text)

    scored = []
    for ex in examples:
        score = score_learning_example(item, ex, item_tokens)
        if ex.get("rule_key") == target_rule_key:
            score += 0.22
        basis = ex.get("human_basis", "")
        if len(basis) > 5 and "人工确认草稿" not in basis:
            score += 0.08
        scored.append((score, ex))

    scored.sort(key=lambda x: x[0], reverse=True)
    results = []
    seen_replies = set()
    for sc, ex in scored:
        reply = ex.get("human_reply", "").strip()
        if not reply or reply in seen_replies:
            continue
        seen_replies.add(reply)
        results.append(ex)
        if len(results) >= limit:
            break
    return results

def get_huige_thinking_playbook(rule_key, platform="视频号", source_type="私信"):
    """
    辉哥业务思维体系与决策心法库：
    根据当前识别到的业务场景，提炼出辉哥的业务判断逻辑、语气人设与承接策略。
    """
    is_wechat = any(k in str(platform) for k in ["微信", "视频号"])
    is_private = source_type in {"私信", "打招呼消息"}

    common_style = (
        "- 【人设与口吻】常年在成都周边一线跑土地流转的懂行实干老哥（老王/辉哥）。爽快、热心、接地气，像在地头抽根烟聊天一样口语自然，绝不打官腔！\n"
        "- 【称谓铁律】统一称呼客户为“老板”（如“老板好”），严禁使用“老师/您好/亲/尊敬的客户”等外行或客服称呼！\n"
        "- 【口癖禁令】说话干脆利落，绝对少用或不用“嘛”字。\n"
        "- 【杜绝AI客服套话】坚决不出现“竭诚为您服务”、“为您建立档案”、“详实资料”、“为您提供对接”等死板官话！"
    )

    if is_wechat and is_private:
        channel_lead = "- 【微信生态私域铁律】微信视频号私信对私域完全开放。反问或承接后，可直接提供微信电话（微信电话同号 13800000004）方便客户联系。"
    elif not is_wechat and is_private:
        channel_lead = "- 【抖音私信合规铁律】严禁出现“微信/电话/联系方式/加微/手机号”等敏感词！必须合规引导：“方便留个方式我联系您”、“留个方式发您具体位置和现场视频”。"
    else:
        channel_lead = "- 【公开评论区风控铁律】严禁在公开评论区留联系方式或引导违规引流，一律统一简短引导：“直接私信我！”或“私信我！”。"

    playbooks = {
        "ambiguity_verification": (
            "【辉哥核心心法：歧义先核实，借机拉长线上对话增活跃】\n"
            "客户表述出现单位混淆（如将“海拔”与“亩数”连写，如“海拔1500亩”/“海拔800亩”）或需求要素不明确时：\n"
            "1. 坚决不盲目顺承吹嘘有地！\n"
            "2. 必须先像懂行老手一样反问核实清楚（“老板您是指海拔XX米还是需要XX亩呀？”）。\n"
            "3. 核心商业价值：既展现懂行业务专业度，又能促使客户再次回复，大幅拉长线上互动对话轮次，增加账号在平台的活跃度与推送权重！"
        ),
        "price_margin_doubt": (
            "【辉哥核心心法：差价中介疑虑，坦诚豁达降维化解】\n"
            "客户质疑“你们赚差价/赚一半/中介费贵”时：\n"
            "1. 绝不生硬辩解、争吵或回避！\n"
            "2. 语气豁达随和、坦诚大气：“哪有哦老板，价格都是帮老板们实打实谈出来的，只要您觉得地块合适、价格划算，随时都能谈！咱随时去看地当面聊！”\n"
            "3. 顺理成章引导留联看地。"
        ),
        "land_nature_query": (
            "【辉哥核心心法：属性直问，精准干脆直击重点】\n"
            "客户问地块属性（如“林地？”、“能建棚不？”、“能不能种果树？”）时：\n"
            "1. 绝不讲大段政策空话，直接爽快给出定性答案（如“园地哈，具体私信我！”、“水电全通，可以建棚，私信发您实拍！”）。\n"
            "2. 简短有力，快速承接。"
        ),
        "location_inquiry": (
            "【辉哥核心心法：问位置是问具体资源，报乡镇村组】\n"
            "客户问“哪里呢/在哪个地方”不是问行政区划，而是问具体地块资源：\n"
            "1. 直接报出具体乡镇/平坝好地（如“在城厢镇平坝好地”/“在新繁镇”）。\n"
            "2. 引导留方式发具体定位和无人机航拍全景。"
        ),
        "area_inquiry": (
            "【辉哥核心心法：大块地自信承接，反问规模】\n"
            "客户问面积大小或觉得地小：\n"
            "1. 自信承接：“老板想要多少亩？我手头百八十亩连片大块地多得很，随时去看地！”\n"
            "2. 引导留方式看实勘全景。"
        ),
        "price_inquiry": (
            "【辉哥核心心法：租金实打实，突出可谈空间与付款方式】\n"
            "客户问价格或嫌贵：\n"
            "1. 报出实勘区间并强调付款灵活（“挂牌价XX一亩一年还支持半年付，诚心要价格都能谈！”）。\n"
            "2. 引导看地当面聊。"
        ),
        "promo_agency": (
            "【辉哥核心心法：外部推销代运营，极简礼貌对应】\n"
            "对于同城曝光、短视频剪辑、代运营、培训、卖厂房等：\n"
            "1. 极简礼貌回复：“了解了，有需要我们联系您。” 或 “好的，感谢”。\n"
            "2. 绝不浪费精力展开深入探讨。"
        ),
        "internal_matrix": (
            "【辉哥核心心法：矩阵自营号与运营群，不扰动】\n"
            "自家号互动或全员群信息，输出“👍”或不回复。"
        ),
        "contact_or_private": (
            "【辉哥核心心法：私域转化，爽快利落】\n"
            "客户询问怎么联系或表达意向：\n"
            "1. 爽快邀请看现场，微信直接给微信电话，抖音合规引导“老板您留个方式我联系您发定位”。"
        ),
        "general_interaction": (
            "【辉哥核心心法：懂行实干老哥，随和接地气】\n"
            "根据客户话题实事求是互动，口语随和，紧扣土地流转与农业实操，自然引导看地。"
        ),
    }

    mental_guide = playbooks.get(rule_key, playbooks["general_interaction"])
    return f"{mental_guide}\n{channel_lead}\n{common_style}"

def adapt_reply_from_learning(item, guidance):
    original = item.get("draft_reply", "") or item.get("message", "")
    example = guidance.get("best_example") or {}
    rule = guidance.get("rule") or {}
    learned = example.get("human_reply") or rule.get("latest_reply") or original
    source_type = item.get("source_type", "")
    if source_type not in {"私信", "打招呼消息"} and "微信电话同号" in learned:
        learned = re.sub(r"，?微信电话同号[:：]?\s*[\d\-+. ]+\.?", "，具体可以私信聊哈。", learned).strip()
    if learned == original and rule.get("latest_reply"):
        learned = rule.get("latest_reply")
    return learned or original

def _learned_reply_has_fact_issue(item, learned):
    """历史人工话术不一定适用当前资源，覆盖草稿前也要过事实校验。校验不可用时不覆盖。"""
    try:
        scripts_dir = str(REPLY_LEARNING_PROFILE_FILE.parent)
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import reply_facts
        attribution = (item.get("decision") or {}).get("attribution") or {
            "status": item.get("attribution_status") or reply_facts.UNMATCHED
        }
        return not reply_facts.check_reply_facts(item.get("message", ""), learned, attribution)["passed"]
    except Exception as exc:
        print(f"[reply_learning] 事实校验不可用，保留原草稿: {exc}")
        return True

def apply_reply_learning(item):
    if _is_hard_blocked_reply(item):
        item["draft_reply"] = ""
        item["learning_action"] = "跳过"
        item["learning_confidence"] = 0
        item["learning_rule"] = ""
        item["learning_basis"] = "硬拦截，不套用历史话术"
        return item

    message = str(item.get("message") or item.get("raw_text") or "")
    rule_key = detect_learning_rule_key(message)
    rule_names = {
        "ambiguity_verification": "参数与概念歧义核实",
        "price_margin_doubt": "客户质疑差价/中介收益",
        "land_nature_query": "土地性质/用途直问",
        "price_inquiry": "客户询价/预算沟通",
        "contact_or_private": "联系方式或私信承接",
        "location_inquiry": "位置区域询问",
        "area_inquiry": "面积规模询问",
        "promo_agency": "推广代运营礼貌应付",
        "internal_matrix": "自家矩阵/运营群不扰动",
        "general_interaction": "一般互动/常态沟通",
    }
    matched_rule_name = rule_names.get(rule_key, "常态业务沟通")

    guidance = find_reply_learning_guidance(item)
    confidence = guidance.get("confidence", 0.60) if guidance else 0.60
    example = guidance.get("best_example", {}) if guidance else {}
    rule = guidance.get("rule", {}) if guidance else {}

    current_draft = str(item.get("draft_reply") or "").strip()

    # 1. 如果当前草稿已经经过大模型结合辉哥业务思维和案例完成消化生成
    if item.get("digested_by_learning"):
        item["learning_action"] = "思维内化生成"
        item["learning_rule"] = matched_rule_name
        item["learning_confidence"] = max(confidence, 0.88)
        basis_point = example.get("human_basis") or rule.get("latest_basis") or ""
        if rule_key == "ambiguity_verification" and "歧义" not in basis_point:
            basis_point = "有歧义先核实客户需求，可以适当多在线上沟通增加账号活跃度！"
        elif rule_key == "price_margin_doubt" and "差价" not in basis_point:
            basis_point = "客气随和回复，价格都是谈出来的，只要客户觉得价格合适，其他的不重要！"
        elif rule_key == "land_nature_query" and "土地性质" not in basis_point:
            basis_point = "问地类属性直接爽快回答性质，不长篇大论，直接引导私信！"
        item["learning_basis"] = basis_point or "已深度学习辉哥业务思维模型"
        item["learning_notes"] = [
            f"命中思维规则：{item['learning_rule']}",
            f"思维内化置信度：{int(float(item['learning_confidence']) * 100)}% (已自适应动态生成)",
            f"吸收思考依据：{item['learning_basis']}",
        ]
        if guidance:
            item["learning_profile_version"] = guidance.get("profile_version", "")
        return item

    # 2. 如果草稿尚未经过大模型消化（例如老台账残留或爬虫机械模板）：
    is_boilerplate = (
        not current_draft
        or "随时能去看" in current_draft
        or (rule_key in {"ambiguity_verification", "price_margin_doubt", "land_nature_query"}
            and "您是指" not in current_draft and "哪有哦" not in current_draft and "园地" not in current_draft)
    )
    if is_boilerplate and len(message) > 1 and "请求" not in message:
        synthesized_draft = _gemini_smart_reply(
            message=message,
            intent=str(item.get("intents", [])),
            context=item.get("context_text", ""),
            account=item.get("account_name", ""),
            source_type=item.get("source_type", "评论"),
            platform=item.get("platform", "视频号"),
            item=item
        )
        if synthesized_draft:
            item["ai_draft_before_learning"] = current_draft
            item["draft_reply"] = synthesized_draft
            item["digested_by_learning"] = True
            item["learning_action"] = "思维内化生成"
            item["learning_rule"] = matched_rule_name
            item["learning_confidence"] = max(confidence, 0.88)
            basis_point = example.get("human_basis") or rule.get("latest_basis") or ""
            if rule_key == "ambiguity_verification" and "歧义" not in basis_point:
                basis_point = "有歧义先核实客户需求，可以适当多在线上沟通增加账号活跃度！"
            elif rule_key == "price_margin_doubt" and "差价" not in basis_point:
                basis_point = "客气随和回复，价格都是谈出来的，只要客户觉得价格合适，其他的不重要！"
            elif rule_key == "land_nature_query" and "土地性质" not in basis_point:
                basis_point = "问地类属性直接爽快回答性质，不长篇大论，直接引导私信！"
            item["learning_basis"] = basis_point or "已深度学习辉哥业务思维模型"
            item["learning_notes"] = [
                f"命中思维规则：{item['learning_rule']}",
                f"思维内化置信度：{int(float(item['learning_confidence']) * 100)}% (已自适应动态生成)",
                f"吸收思考依据：{item['learning_basis']}",
            ]
            if guidance:
                item["learning_profile_version"] = guidance.get("profile_version", "")
            return item

    # 3. 兜底标记
    item["learning_confidence"] = confidence
    item["learning_rule"] = matched_rule_name
    item["learning_basis"] = example.get("human_basis") or rule.get("latest_basis", "常态沟通")
    item["learning_action"] = "参考"
    item["learning_notes"] = [
        f"命中学习规则：{item['learning_rule']}",
        f"案例置信度：{int(float(item['learning_confidence']) * 100)}%",
        f"参考思考依据：{item['learning_basis']}",
    ]
    if guidance:
        item["learning_profile_version"] = guidance.get("profile_version", "")
    return item

_CHAT_HISTORY_CACHE = None
_CHAT_HISTORY_MTIME = 0
_CHAT_HISTORY_SIZE = 0


def _normalize_session_nickname(value):
    raw_nick = re.sub(r'[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u034f]', '', str(value or "")).strip()
    if "\n" in raw_nick:
        raw_nick = raw_nick.splitlines()[0].strip()
    raw_nick = re.sub(
        r"(刚刚|昨天|前天|今天|星期[一二三四五六日天]|周[一二三四五六日天]|\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?|\d{1,2}-\d{1,2}|\d{1,2}:\d{2}|\d{1,2}月\d{1,2}日)",
        "",
        raw_nick,
    ).strip()
    return raw_nick


def load_chat_history_cache():
    global _CHAT_HISTORY_CACHE, _CHAT_HISTORY_MTIME, _CHAT_HISTORY_SIZE
    if not CHAT_HISTORY_FILE.exists():
        return {}
    try:
        stat = CHAT_HISTORY_FILE.stat()
        if _CHAT_HISTORY_CACHE is not None and stat.st_mtime == _CHAT_HISTORY_MTIME and stat.st_size == _CHAT_HISTORY_SIZE:
            return _CHAT_HISTORY_CACHE
        current_mtime = stat.st_mtime
        current_size = stat.st_size
    except Exception:
        current_mtime = 0
        current_size = 0

    cache = {}
    try:
        with open(CHAT_HISTORY_FILE, "r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                    p = row.get("platform", "抖音")
                    acc = str(row.get("account", "-"))
                    nick = _normalize_session_nickname(row.get("nickname"))
                    if not nick:
                        continue
                    key = (p, acc, nick)
                    msg_list = cache.setdefault(key, [])
                    msg = row.get("message") or row.get("raw_text")
                    if msg:
                        direction = "客户" if row.get("direction", "incoming") == "incoming" else "我方"
                        if not msg.startswith("我方：") and not msg.startswith("客户：") and not msg.startswith("作者回复："):
                            msg = f"{direction}：{msg}"
                        msg_list.append(msg)
                        if row.get("sent") and row.get("draft_reply") and row.get("direction", "incoming") == "incoming":
                            msg_list.append(f"作者回复：{row.get('draft_reply')}")
                except:
                    continue
        _CHAT_HISTORY_CACHE = cache
        _CHAT_HISTORY_MTIME = current_mtime
        _CHAT_HISTORY_SIZE = current_size
    except Exception as e:
        print(f"Error loading chat history cache: {e}")
        return cache
    return cache

_CUSTOMER_PROFILES_CACHE = None
_CUSTOMER_PROFILES_MTIME = 0
_CUSTOMER_PROFILES_SIZE = 0

def load_customer_profiles_cache():
    global _CUSTOMER_PROFILES_CACHE, _CUSTOMER_PROFILES_MTIME, _CUSTOMER_PROFILES_SIZE
    if not CUSTOMER_PROFILES_FILE.exists():
        return {}
    try:
        stat = CUSTOMER_PROFILES_FILE.stat()
        if _CUSTOMER_PROFILES_CACHE is not None and stat.st_mtime == _CUSTOMER_PROFILES_MTIME and stat.st_size == _CUSTOMER_PROFILES_SIZE:
            return _CUSTOMER_PROFILES_CACHE
        current_mtime = stat.st_mtime
        current_size = stat.st_size
    except Exception:
        current_mtime = 0
        current_size = 0

    cache = {}
    try:
        with open(CUSTOMER_PROFILES_FILE, "r", encoding="utf-8") as f:
            raw = json.load(f)
            for profile in (raw or {}).values():
                nick = profile.get("nickname")
                p = profile.get("platform") or "抖音"
                acc = str(profile.get("account", "-"))
                if not nick:
                    continue
                records = profile.get("conversation_records") or []
                if records:
                    formatted_records = []
                    for r in records:
                        msg = r.get("message") or r.get("raw_text")
                        if msg:
                            dir_label = "客户" if r.get("direction", "incoming") == "incoming" else "我方"
                            if not msg.startswith("我方：") and not msg.startswith("客户：") and not msg.startswith("作者回复："):
                                msg = f"{dir_label}：{msg}"
                            formatted_records.append(msg)
                    cache[(p, acc, nick)] = formatted_records
        _CUSTOMER_PROFILES_CACHE = cache
        _CUSTOMER_PROFILES_MTIME = current_mtime
        _CUSTOMER_PROFILES_SIZE = current_size
    except Exception as e:
        print(f"Error loading customer profiles cache: {e}")
        return cache
    return cache

def parse_comments_for_user(context_text, user_nickname):
    if not context_text:
        return []
    norm_user = normalize_dedupe_text(user_nickname)
    norm_ours = ["芋灵辉", "农业信息", "作者"]
    pattern = re.compile(
        r"(?P<nickname>[\u4e00-\u9fa5A-Za-z0-9_·（）()｜丨\-\s]{1,36})"
        r"(?:\s+(?:作者|互相关注|粉丝|认证徽章))*\s*\.\.\.\s*"
        r"(?P<message>.{1,120}?)\s+"
        r"(?P<time>(?:刚刚|今天|昨天|\d+分钟前|\d+小时前|[12]天前|\d{1,2}月\d{1,2}日|\d{4}年\d{1,2}月\d{1,2}日)[^ ]{0,16})"
        r"\s+\d+\s+分享\s+回复"
    )
    user_comments = []
    for match in pattern.finditer(context_text):
        nick = re.sub(r"\s+", "", match.group("nickname")).strip()
        nick_clean = re.sub(r"(作者|互相关注|粉丝|认证徽章)$", "", nick).strip()
        msg = match.group("message").strip(" .。")
        norm_nick = normalize_dedupe_text(nick_clean)
        is_user = (norm_nick == norm_user)
        is_ours = any(o in nick_clean for o in norm_ours)
        if is_user or is_ours:
            prefix = "作者回复：" if is_ours else "客户："
            user_comments.append(f"{prefix}{msg}")
    return user_comments


_FULL_CHAT_HISTORY_CACHE = None
_FULL_CHAT_HISTORY_MTIME = 0
_FULL_CHAT_HISTORY_SIZE = 0
_FULL_CHAT_CANDIDATES_MTIME = 0
_FULL_CHAT_CANDIDATES_SIZE = 0

def load_full_chat_history():
    """加载完整历史对话，保留时间戳与消息方向，并自动合并候选台账中的历史多轮记录。"""
    global _FULL_CHAT_HISTORY_CACHE, _FULL_CHAT_HISTORY_MTIME, _FULL_CHAT_HISTORY_SIZE
    global _FULL_CHAT_CANDIDATES_MTIME, _FULL_CHAT_CANDIDATES_SIZE
    if not CHAT_HISTORY_FILE.exists() and not CANDIDATES_FILE.exists():
        return {}
    try:
        stat = CHAT_HISTORY_FILE.stat() if CHAT_HISTORY_FILE.exists() else None
        c_stat = CANDIDATES_FILE.stat() if CANDIDATES_FILE.exists() else None
        current_mtime = stat.st_mtime if stat else 0
        current_size = stat.st_size if stat else 0
        cand_mtime = c_stat.st_mtime if c_stat else 0
        cand_size = c_stat.st_size if c_stat else 0
        if (
            _FULL_CHAT_HISTORY_CACHE is not None
            and current_mtime == _FULL_CHAT_HISTORY_MTIME
            and current_size == _FULL_CHAT_HISTORY_SIZE
            and cand_mtime == _FULL_CHAT_CANDIDATES_MTIME
            and cand_size == _FULL_CHAT_CANDIDATES_SIZE
        ):
            return _FULL_CHAT_HISTORY_CACHE
    except Exception:
        current_mtime = 0
        current_size = 0
        cand_mtime = 0
        cand_size = 0

    history = {}
    try:
        if CHAT_HISTORY_FILE.exists():
            with open(CHAT_HISTORY_FILE, "r", encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        row = json.loads(line)
                        p = row.get("platform", "抖音")
                        acc = str(row.get("account", "-"))
                        nick = _normalize_session_nickname(row.get("nickname"))
                        if not nick:
                            continue
                        row_copy = dict(row)
                        row_copy["nickname"] = nick
                        history.setdefault((p, acc, nick), []).append(row_copy)
                    except Exception:
                        continue

        # 合并 reply_candidates.jsonl 中的历史客户提问与已发送回复（补齐视频号/打招呼未入 chat_history 的轮次）
        if CANDIDATES_FILE.exists():
            with open(CANDIDATES_FILE, "r", encoding="utf-8") as cf:
                for line in cf:
                    if not line.strip():
                        continue
                    try:
                        cand = json.loads(line)
                        p = cand.get("platform", "抖音")
                        acc = str(cand.get("account", "-"))
                        nick = _normalize_session_nickname(cand.get("nickname"))
                        if not nick:
                            continue
                        msg = str(cand.get("message") or "").strip()
                        ts = str(cand.get("timestamp") or "")
                        bucket = history.setdefault((p, acc, nick), [])
                        if msg:
                            bucket.append({
                                "platform": p,
                                "account": acc,
                                "nickname": nick,
                                "message": msg,
                                "direction": "incoming",
                                "timestamp": ts,
                                "sent": False,
                            })
                        if cand.get("sent") is True:
                            out_msg = str(cand.get("actual_reply") or cand.get("draft_reply") or "").strip()
                            out_ts = str(cand.get("sent_at") or cand.get("replied_at") or ts)
                            if out_msg:
                                bucket.append({
                                    "platform": p,
                                    "account": acc,
                                    "nickname": nick,
                                    "message": out_msg,
                                    "direction": "outgoing",
                                    "timestamp": out_ts,
                                    "sent": True,
                                })
                    except Exception:
                        continue

        _FULL_CHAT_HISTORY_CACHE = history
        _FULL_CHAT_HISTORY_MTIME = current_mtime
        _FULL_CHAT_HISTORY_SIZE = current_size
        _FULL_CHAT_CANDIDATES_MTIME = cand_mtime
        _FULL_CHAT_CANDIDATES_SIZE = cand_size
    except Exception as e:
        print(f"Error loading full chat history: {e}")
        return history
    return history

def get_conversation_timeline(item, full_history=None):
    """
    根据历史对话台账和当前条目，计算出严格按时间正序排列的会话流，
    并精确研判会话最新状态：
    1. 客户回复了我方回复了，但客户未二次回复：严禁重复采集为待回复（杜绝自己回复自己）；
    2. 客户沉默 3-5 天：判定是否具备二次激活（降价/条件变更）资格。
    """
    platform = item.get("platform", "抖音")
    account = str(item.get("account", "-"))
    nickname = _normalize_session_nickname(item.get("nickname"))
    key = (platform, account, nickname)
    
    if full_history is None:
        full_history = load_full_chat_history()

    raw_events = []
    for r in full_history.get(key, []):
        ts = str(r.get("timestamp") or "")
        is_out = (r.get("direction") == "outgoing" or r.get("sent") is True)
        msg = r.get("message") or r.get("raw_text") or r.get("draft_reply") or ""
        clean_r_msg = re.sub(r"^(客户|我方|作者回复)[:：]\s*", "", str(msg)).strip()
        if clean_r_msg:
            raw_events.append({
                "timestamp": ts,
                "direction": "outgoing" if is_out else "incoming",
                "speaker": "our_side" if is_out else "customer",
                "text": clean_r_msg
            })

    item_ts = str(item.get("time") or item.get("timestamp") or "")
    item_msg = str(item.get("message") or item.get("raw_text") or "")
    clean_msg = re.sub(r"^(客户|我方|作者回复)[:：]\s*", "", item_msg).strip()
    if clean_msg:
        raw_events.append({
            "timestamp": item_ts,
            "direction": "incoming",
            "speaker": "customer",
            "text": clean_msg,
            "is_item": True,
        })

    def sort_key(e):
        return str(e.get("timestamp") or "").replace("T", " ")
    raw_events.sort(key=sort_key)

    # 折叠连续重复抓取的相同发言（例如未回复私信/评论在多次巡检中被重复记录），保留真实多轮对话流
    def same_text(a, b):
        # 完全相同，或一条是另一条的截断（列表预览只显示前半句）
        if a == b:
            return True
        short, long_ = (a, b) if len(a) <= len(b) else (b, a)
        return len(short) >= 12 and long_.startswith(short)

    events = []
    answered_customer_texts = set()
    seen_our_texts = set()
    item_is_recapture = False
    for e in raw_events:
        norm_t = normalize_dedupe_text(e["text"])
        if not norm_t:
            continue
        # 同一发言人这一轮连续发言里出现过相同内容（多次巡检重复抓到、带不带「粉丝」标签交替出现），
        # 只保留一条并更新为最新时间戳，不重复占满 3 条历史槽位
        dup = None
        for prev in reversed(events):
            if prev["speaker"] != e["speaker"]:
                break
            if same_text(normalize_dedupe_text(prev["text"]), norm_t):
                dup = prev
                break
        if dup is not None:
            if sort_key(e) > sort_key(dup):
                dup["timestamp"] = e["timestamp"]
            if len(normalize_dedupe_text(e["text"])) > len(normalize_dedupe_text(dup["text"])):
                dup["text"] = e["text"]
            continue
        # 我方更早发过的长句（非短表情/礼貌词）若因会话顶部气泡重抓在后续时间点重复出现，
        # 属于历史气泡回写污染，跳过以免把后续客户新留言误判为已回复
        if e["speaker"] == "our_side" and len(norm_t) >= 6 and any(
            same_text(t, norm_t) for t in seen_our_texts
        ):
            continue
        # 抖音/视频号左侧私信列表预览常显示「我方最后一条已发送回复」，巡检误抓成客户发言时，
        # 若与我方已发长句高度一致，属于我方消息误抓，不能当成客户新发言，也不应放进待处理队列
        if e["speaker"] == "customer" and len(norm_t) >= 8 and any(
            same_text(t, norm_t) for t in seen_our_texts
        ):
            if e.get("is_item"):
                item_is_recapture = True
            continue
        # 客户这句话在我方回复之前就出现过（已被我方接住），后面巡检又重新抓到旧话，
        # 不能当成客户的新发言，否则会把「已回复」翻回「待回复」
        if e["speaker"] == "customer" and any(
            same_text(t, norm_t) for t in answered_customer_texts
        ):
            if e.get("is_item"):
                item_is_recapture = True
            continue
        if e["speaker"] == "our_side":
            if len(norm_t) >= 6:
                seen_our_texts.add(norm_t)
            for prev in events:
                if prev["speaker"] == "customer":
                    answered_customer_texts.add(normalize_dedupe_text(prev["text"]))
        events.append(e)

    recent_msgs = []
    for e in events[-3:]:
        prefix = "我方：" if e["speaker"] == "our_side" else "客户："
        c_text = re.sub(r"^(客户|我方|作者回复)[:：]\s*", "", e["text"]).strip()
        recent_msgs.append(f"{prefix}{c_text}")

    last_event = events[-1] if events else None
    last_speaker = last_event["speaker"] if last_event else "customer"

    our_events = [e for e in events if e["speaker"] == "our_side"]
    cust_events = [e for e in events if e["speaker"] == "customer"]
    last_our_time = our_events[-1]["timestamp"] if our_events else ""

    cust_secondary_replied = bool(our_events and cust_events and sort_key(cust_events[-1]) > sort_key(our_events[-1]))

    today = datetime.date.today()
    silence_days = 0
    if last_our_time:
        try:
            d = datetime.datetime.strptime(last_our_time[:10], "%Y-%m-%d").date()
            silence_days = (today - d).days
        except:
            pass

    # 铁律：只有最后一条消息是客户发送的，才需要我方回复！
    # 如果最后一条是我方回复，且客户没有二次追评，说明我们已经接住过了，绝不自言自语再次回复！
    needs_reply = (last_speaker == "customer")
    qualifies_reactivation = (last_speaker == "our_side" and not cust_secondary_replied and (3 <= silence_days <= 10))

    return {
        "events": events,
        "recent_messages": recent_msgs,
        "last_speaker": last_speaker,
        "last_our_time": last_our_time,
        "needs_reply": needs_reply,
        "item_is_recapture": item_is_recapture,
        "cust_secondary_replied": cust_secondary_replied,
        "silence_days": silence_days,
        "qualifies_reactivation": qualifies_reactivation
    }

def generate_reactivation_draft(item):
    """
    针对 3-5 天沉默的意向客户，生成二次激活 / 降价与条件变更追访草稿。
    """
    message = str(item.get("message") or item.get("raw_text") or "")
    recent = "\n".join(item.get("recent_messages") or [])
    silence_days = item.get("silence_days", 3)
    
    prompt = f"""你是一个常年在成都周边一线跑土地流转的懂行实干老哥。
我们之前和这位客户沟通后，我方已回复，但客户【沉默了 {silence_days} 天没有二次回复】。
因为客户之前表达过明确需求/核心关切，现在我们通过主动释放【降价利好、免租期、付款方式放宽或配套升级】来激活客户！

客户之前核心关切与会话：
{recent or message}

要求：
1. 称对方为“老板”；
2. 绝对少用或不用“嘛”字；
3. 绝不打官腔套话，像实干老哥地头聊天一样随和爽快；
4. 直面他的核心关切抛出实质利好变动（例如：租金刚降了、新增免租期半年支持半年付、隔壁连片大块地刚退出来、进出水泥大路通车了等）；
5. 统一引导为“直接私信我！”或“私信我！”；
6. 严格符合官方合规，绝不留微信/电话，直接输出回复内容本身（20-40字以内）。"""

    import api_agri
    try:
        reply = api_agri.call_llm(prompt, clean=True, max_tokens=100, cache=True)
        return reply.strip()
    except Exception:
        return "老板好，之前聊的那块地房东刚调价了，还新加了半年免租期支持半年付！想看直接私信我，随时带你去看现场！"


def get_recent_messages_for_item(item, history_cache=None, profile_cache=None, full_history=None):
    # 使用时序引擎计算真正的先后对话流，杜绝我方回复在前的时序颠倒
    timeline = get_conversation_timeline(item, full_history=full_history)
    if timeline.get("recent_messages"):
        return timeline["recent_messages"]
    msg = item.get("message") or item.get("raw_text") or "-"
    c_msg = re.sub(r"^(客户|我方|作者回复)[:：]\s*", "", str(msg)).strip()
    return [f"客户：{c_msg}"]


def _is_hard_blocked_reply(item):
    """广告代运营等硬拦截不得进入可发布队列，也不得再生成推销草稿。"""
    if not isinstance(item, dict):
        return False
    issues = item.get("compliance_issues") or []
    if any("硬拦截" in str(issue) for issue in issues):
        return True
    customer_type = str(item.get("customer_type") or "")
    if item.get("should_reply") is False and "广告" in customer_type:
        return True
    if item.get("compliance_passed") is False and "广告" in customer_type:
        return True
    return False


def _reply_item_day(item):
    return str((item or {}).get("time") or (item or {}).get("timestamp") or "")[:10]


def _queue_item_is_fresh(item, today=None):
    """待处理队列：近两天消息全量保留；未发送的高意向或私信/打招呼客户只要未回复持续保留，绝不丢单。"""
    today = today or datetime.date.today()
    day_text = _reply_item_day(item)
    try:
        day = datetime.datetime.strptime(day_text, "%Y-%m-%d").date()
    except Exception:
        return False
    age = (today - day).days
    if age < 0:
        return False
    if age <= 2:
        return True
    # 私信/打招呼以及高意向客户：若我方尚未回复且需要回复，不限天数持续保留在工单待办中
    is_private_or_high = (
        item.get("source_type") in {"私信", "打招呼消息"}
        or str(item.get("intent_level") or "") == "高"
    )
    if is_private_or_high and item.get("needs_reply", True) and not item.get("sent", False):
        return True
    return age <= 7 and str(item.get("intent_level") or "") == "高"


REPLY_WINDOW_DEFS = (
    ("morning", 7.5, 9.5, "07:30-09:30"),
    ("noon", 11.5, 13.5, "11:30-13:30"),
    ("afternoon", 14.5, 16.0, "14:30-16:00"),
    ("dinner", 17.0, 19.0, "17:00-19:00"),
    ("night", 20.0, 23.0, "20:00-23:00"),
)
STAGE_MAX_WINDOW_RUNS = {
    "douyin_reply": 1,
    "wechat_reply": 1,
}
SERIAL_STATE_FILE = Path.home() / "csMVP" / "serial_state.json"
SERIAL_HEARTBEAT_FILE = Path.home() / "csMVP" / "serial_main" / "heartbeat.json"


def _reply_opened_stamps(value):
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    if isinstance(value, dict):
        return [str(item).strip() for item in (value.get("opened_runs") or []) if str(item).strip()]
    return []


def _reply_current_label(now):
    hour_val = now.hour + now.minute / 60.0
    for label, start, end, _text in REPLY_WINDOW_DEFS:
        if start <= hour_val < end:
            return label
    return ""


def _fmt_hour_float(h):
    hr = int(h)
    mn = int(round((h - hr) * 60))
    return f"{hr:02d}:{mn:02d}"


def _reply_window_progress(stamps, now, end_hour, stage="douyin_reply"):
    """返回 (本窗口是否已结束, 若还要等第二轮则给一句说明)。"""
    max_runs = STAGE_MAX_WINDOW_RUNS.get(stage, 2)
    if len(stamps) >= max_runs:
        return True, ""
    if len(stamps) != 1:
        return False, ""
    try:
        first = datetime.datetime.strptime(stamps[0][:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return True, ""
    first_val = first.hour + first.minute / 60.0
    now_val = now.hour + now.minute / 60.0
    if first_val >= end_hour - 1.0:
        return True, ""
    if now_val >= end_hour:
        return True, ""
    elapsed_min = (now - first).total_seconds() / 60.0
    if now_val >= end_hour - 1.0 and elapsed_min >= 90:
        return False, ""
    slot_time = _fmt_hour_float(end_hour - 1.0)
    return False, f"首轮已打开收件页，需间隔≥90分钟且在 {slot_time} 后再跑第二轮"


def reply_schedule_snapshot(now=None):
    """回复窗口与串行总控心跳。页面用它解释「为什么现在没在回复」。"""
    now = now or datetime.datetime.now()
    today = now.strftime("%Y-%m-%d")
    state = read_json_file(SERIAL_STATE_FILE, {}) or {}
    heartbeat = read_json_file(SERIAL_HEARTBEAT_FILE, {}) or {}
    done = {}
    round_wait = {}
    for stage in ("douyin_reply", "wechat_reply"):
        runs = ((state.get(f"{stage}_window_runs") or {}).get(today) or {})
        done[stage] = {}
        note = ""
        for label, _start, end, _text in REPLY_WINDOW_DEFS:
            stamps = _reply_opened_stamps(runs.get(label))
            finished, pending = _reply_window_progress(stamps, now, end, stage=stage)
            done[stage][label] = finished
            if label == _reply_current_label(now) and pending:
                note = pending
        round_wait[stage] = note

    current_label = None
    current_text = ""
    next_label = None
    next_text = ""
    next_at = ""
    hour_val = now.hour + now.minute / 60.0
    for label, start, end, text in REPLY_WINDOW_DEFS:
        if start <= hour_val < end:
            current_label = label
            current_text = text
            break
    for label, start, _end, text in REPLY_WINDOW_DEFS:
        start_hr = int(start)
        start_mn = int(round((start - start_hr) * 60))
        start_at = now.replace(hour=start_hr, minute=start_mn, second=0, microsecond=0)
        if start_at > now:
            next_label = label
            next_text = text
            next_at = start_at.strftime("%Y-%m-%d %H:%M")
            break
    if not next_at:
        tomorrow = (now + datetime.timedelta(days=1)).strftime("%Y-%m-%d")
        next_label = "morning"
        next_text = "07:30-09:30"
        next_at = f"{tomorrow} 07:30"

    serial_running = bool(find_processes_containing("serial_scheduler.py"))
    in_operating_hours = 7.0 <= hour_val <= 23.5
    serial_offline_alert = in_operating_hours and not serial_running
    serial_alert_msg = (
        "🚨 串行总控离线！当前处于工作时段（07:00-23:30），自动化回复与获客完全停摆，请立即拉起自愈！"
        if serial_offline_alert else ""
    )
    return {
        "windows": [text for _label, _start, _end, text in REPLY_WINDOW_DEFS],
        "current_window": current_label or "",
        "current_window_text": current_text,
        "next_window": next_label,
        "next_window_text": next_text,
        "next_window_at": next_at,
        "window_done": done,
        "round_wait": round_wait,
        "in_operating_hours": in_operating_hours,
        "serial_running": serial_running,
        "serial_offline_alert": serial_offline_alert,
        "serial_alert_msg": serial_alert_msg,
        "serial_stage": str(heartbeat.get("current_stage") or ""),
        "serial_detail": str(heartbeat.get("detail") or ""),
        "serial_updated_at": str(heartbeat.get("updated_at") or ""),
    }


def _today_account_marks(text, patterns):
    """从日志尾部提取今日已完成巡检的账号编号。"""
    today = time.strftime("%Y-%m-%d")
    found = set()
    for line in str(text or "").splitlines():
        if today not in line[:32] and today not in line[:40]:
            continue
        for pattern in patterns:
            match = pattern.search(line)
            if match:
                found.add(match.group(1))
    return found


def today_login_evidence():
    """登录勾以当天巡检核对为准，昵称表只说明预设名字还在。"""
    douyin_text = tail_text_file(DOUYIN_SCHEDULER_LOG, 800)
    wechat_text = tail_text_file(WECHAT_SCHEDULER_LOG, 1200)
    douyin_done = _today_account_marks(douyin_text, (
        re.compile(r"账号\s+(\d+)\s+巡检完成"),
    ))
    wechat_done = _today_account_marks(wechat_text, (
        re.compile(r"视频号账号\s+(\d+).*(?:本轮巡检成功完成|核对昵称)"),
        re.compile(r"\[Acc\s+(\d+)\].*核对昵称"),
    ))
    return {
        "douyin": {account_id: ("verified" if account_id in douyin_done else "unverified") for account_id in ("1", "2", "3")},
        "wechat": {account_id: ("verified" if account_id in wechat_done else "unverified") for account_id in ("1", "2", "3")},
    }


def lookup_resource_or_published_video(message_text: str) -> dict:
    """SOP 第一步：首先去已发布视频库或底层产业资源库内查找是否有相关资源。
    确实没找到时返回 found: False，再执行 SOP 第二步（默认手头有资源并引导私域）。
    """
    text = str(message_text or "").strip()
    if not text:
        return {"found": False}

    loc_candidates = [
        "青白江", "城厢", "崇州", "新津", "双流", "彭州", "大邑",
        "金堂", "温江", "郫都", "邛崃", "蒲江", "都江堰", "简阳", "成都"
    ]
    matched_locs = [loc for loc in loc_candidates if loc in text]
    nums = re.findall(r"\d+", text)

    # 1. 优先检索已发布视频知识库与矩阵发布台账
    kb_files = [
        Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/matrix_video_knowledge_base.json"),
        Path("/path/to/home/csMVP/agri_studio/pinned_videos_summary.json"),
        Path("/path/to/home/.openclaw/skills/douyin-social-bot/scripts/matrix_video_knowledge_base.json")
    ]
    for kbf in kb_files:
        if not kbf.exists():
            continue
        try:
            data = json.loads(kbf.read_text(encoding="utf-8"))
            videos = []
            if isinstance(data, dict):
                if "videos" in data:
                    videos = list(data["videos"].values())
                elif "pinned_videos" in data:
                    videos = data["pinned_videos"]
                else:
                    videos = list(data.values())
            elif isinstance(data, list):
                videos = data

            for v in videos:
                if not isinstance(v, dict):
                    continue
                v_str = json.dumps(v, ensure_ascii=False)
                loc_hit = any(loc in v_str for loc in matched_locs)
                if matched_locs and not loc_hit:
                    continue
                num_hit = any(num in v_str for num in nums)
                if nums and num_hit and loc_hit:
                    title = v.get("title") or v.get("name") or "已发布短视频资源"
                    location = v.get("location") or v.get("address") or v.get("poi") or "成都市青白江区城厢镇"
                    desc = v.get("description") or v.get("copywriting") or v.get("first_comment") or ""
                    return {
                        "found": True,
                        "source": "published_video",
                        "title": title,
                        "location": location,
                        "raw_info": f"【已发布视频档案】标题: {title}，地点: {location}，视频台账说明: {desc[:120]}"
                    }
        except Exception:
            pass

    # 2. 检索全量真实产业资源库 (customer_profiles.jsonl)
    profile_path = Path.home() / ".openclaw" / "workspace" / "resource_management" / "customer_profiles.jsonl"
    if profile_path.exists():
        try:
            with open(profile_path, "r", encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    p = json.loads(line)
                    p_str = json.dumps(p, ensure_ascii=False)
                    loc_hit = any(loc in p_str for loc in matched_locs)
                    num_hit = any(num in p_str for num in nums)
                    if loc_hit and num_hit:
                        return {
                            "found": True,
                            "source": "resource_profile",
                            "title": p.get("title") or "确权资产",
                            "location": p.get("address") or "成都周边",
                            "price": p.get("price") or "",
                            "raw_info": f"【底层资产库档案】{p.get('title')}，位置: {p.get('address')}，面积: {p.get('area')}，参考租金: {p.get('price')}"
                        }
        except Exception:
            pass

    return {"found": False}


def _gemini_smart_reply(message, intent, context, account, source_type="评论", platform="视频号", item=None):
    # 利用辉哥业务思维心法 + 动态真实纠偏案例 Few-Shot 生成
    import api_agri
    is_private = source_type in {"私信", "打招呼消息"}
    is_wechat = any(k in str(platform) for k in ["微信", "视频号"])
    is_douyin = "抖音" in str(platform)

    # 1. 首先去资源库或已发布视频内查找是否有相关真实资源
    search_res = lookup_resource_or_published_video(message)
    found_resource = search_res.get("found", False)

    if found_resource:
        raw_info = search_res.get("raw_info", "")
        resource_instruction = (
            f"- 【真实资源档案依据】系统已在底层档案中查出该作品/地块记录：{raw_info}\n"
            f"  请严格依据查到的真实信息作答（如指出是视频中发布的平坝好田、租金800一亩一年支持半年付等），\n"
            f"  说明随时方便实勘看地，并顺理成章按照平台规范引导看地。"
        )
    else:
        resource_instruction = (
            "- 【商业承接基本盘】客户提到了具体地方和面积，说明是通过我们作品看到的！默认手头有资源，绝不拆台说没有！\n"
            "  爽快肯定回答有地、随时可以看现场，并积极引导私域留联看地！"
        )

    # 2. 识别辉哥业务思维规则并生成心法决策
    rule_key = detect_learning_rule_key(message)
    huige_playbook = get_huige_thinking_playbook(rule_key, platform=platform, source_type=source_type)

    # 3. 动态检索 Top 2 辉哥真实纠偏案例示范（Few-Shot）
    mock_item = item or {
        "message": message,
        "platform": platform,
        "source_type": source_type,
        "account": account,
        "context_text": context,
    }
    matched_examples = find_top_matching_feedback_examples(mock_item, limit=2)
    few_shot_text = ""
    if matched_examples:
        example_blocks = []
        for idx, ex in enumerate(matched_examples, 1):
            q_text = (ex.get("recent_messages") or [ex.get("nickname") or ""])[-1]
            h_basis = ex.get("human_basis") or "人工确认"
            h_reply = ex.get("human_reply") or ""
            example_blocks.append(
                f"【辉哥真实示范 {idx}】\n"
                f"  客户留言：{q_text}\n"
                f"  辉哥思考依据：{h_basis}\n"
                f"  辉哥真实回复：{h_reply}\n"
                f"  -> 核心领会：学习辉哥的思考逻辑与语气口吻，根据当前客户的具体地点、数字和要求自适应重构，严禁机械套用死数字！"
            )
        few_shot_text = "【辉哥真实纠偏案例示范（请深度领会其思考逻辑与语气，按当前客户参数自适应）】：\n" + "\n\n".join(example_blocks)

    length_guide = "控制在 25-55 字以内，干脆利落，直奔看地与转化。"

    prompt = f"""你是一个常年在成都周边一线跑土地流转、实打实做农业的实干老哥（老王/辉哥）。
你的特点是：懂行情、爽快、热心、接地气。你和粉丝客户说话就像两个农业人在地头抽根烟聊天一样，口语自然，绝不打官腔，彻底去AI味，去客服套话！

平台类型：{'【微信视频号】' if is_wechat else '【抖音】'}
场景类型：{'【私信/打招呼消息】' if is_private else '【公开视频评论】'}
客户留言：{message}
客户意图：{intent}
上下文/原视频内容：{context}
使用的账号角色：{account}

【业务心法与平台承接铁律】：
{huige_playbook}

SOP 支撑：
{resource_instruction}

{few_shot_text}

【输出绝对要求】：
1. 深入运用辉哥业务思维（有歧义先核实拉长会话促活跃、差价疑虑豁达化解、性质直击要害）。
2. 参数与地名必须针对当前客户自适应（当前是哪个地方、几亩/几米，就提哪个），严禁机械照搬旧案例里的无关数字。
3. 严格遵守当前平台的合规要求（微信留联系方式，抖音私信合规引导留方式，评论区引导私信）。
4. 直接输出回复文本本身，严禁包含任何前缀、解释、引号或说明，字数 {length_guide}。"""

    try:
        reply = api_agri.call_llm(prompt, clean=True, max_tokens=150, cache=False)
        return (reply or "").strip()
    except Exception as exc:
        print(f"Error in _gemini_smart_reply: {exc}")
        return ""

QUEUE_INVALID_NICKNAMES = {
    "互动消息", "私信", "通知", "全部消息", "作品评论", "私信消息", "评论管理",
    "私信管理", "互动管理", "作品发布", "内容管理", "数据中心", "收入变现", "创作服务",
    "首页", "全部", "朋友私信", "陌生人私信", "群消息", "昨天", "前天", "今天", "刚刚",
    "星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日", "星期天",
    "视频号助手", "视频号助手 · 私信", "视频号助手 · 打招呼", "打招呼消息", "微信用户",
}
QUEUE_AD_SPAM_KEYWORDS = (
    "代运营", "引流视频", "剪辑", "拍摄素材", "无偿给您做", "免费帮您出", "供应链直播",
    "矩阵号", "AI商务", "智能员工", "解决线上拓客", "全员群", "开课", "引流", "短视频",
    "做两条", "给您做两条", "给您做", "激发到店", "提升咨询量", "到店冲动", "增加咨询",
    "提升曝光", "打消客户顾虑", "茅台", "顶级复刻", "过nfc", "调酒师", "高仿", "刷单", "兼职",
    "源头生产厂家", "生产厂家", "进我们主页", "了解到您对", "育苗托盘", "牛津布",
    "性价比超高", "产线稳定", "欢迎了解咨询", "厂家直销", "批发定制", "源头工厂",
)
QUEUE_NON_REPLY_MARKERS = (
    "消息已撤回", "撤回了一条消息", "欢迎您的咨询，我们竭诚为您服务", "竭诚为您服务",
    "评论管理", "全部评论", "搜索你想看的评论", "诺奖新知课",
)


def _clean_invisible(text):
    return re.sub(r'[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u034f]', '', str(text or "")).strip()


def _is_date_time_only(text):
    t = _clean_invisible(text)
    if not t:
        return True
    stripped = re.sub(
        r"(刚刚|昨天|前天|今天|星期[一二三四五六日天]|周[一二三四五六日天]|\d{4}-\d{1,2}-\d{1,2}|\d{1,2}-\d{1,2}|\d{1,2}:\d{2}|\d{1,2}月\d{1,2}日)",
        "",
        t,
    )
    visible = re.sub(r"[^\w\u4e00-\u9fa5]", "", stripped)
    return len(visible) < 2


_SICHUAN_LOCATION_KEYWORDS = (
    "位置", "区域", "哪里", "地址", "县", "镇", "村", "一带", "周边",
    "成都", "青白江", "蒲江", "崇州", "大邑", "邛崃", "金堂", "彭州", "都江堰", "简阳", "新津", "双流", "温江", "郫都", "龙泉驿", "新都",
    "绵阳", "北川", "安州", "江油", "三台", "梓潼", "盐亭", "平武",
    "南充", "仪陇", "南部", "阆中", "西充", "营山", "蓬安",
    "德阳", "广汉", "什邡", "绵竹", "中江", "罗江",
    "眉山", "仁寿", "彭山", "洪雅", "丹棱", "青神",
    "乐山", "雅安", "资阳", "遂宁", "广元", "巴中", "达州", "宜宾", "泸州", "自贡", "内江", "凉山", "阿坝", "甘孜",
    "四川", "重庆", "云南", "贵州", "陕西",
)


def _sync_private_collection_progress(item):
    """为私信/打招呼会话动态计算采集进度、已采字段与待追问目标（解决视频号及重分类后进度为0%的问题）。"""
    source_type = str(item.get("source_type") or "")
    if source_type not in {"私信", "打招呼消息"}:
        return item

    # 仅汇总客户侧发言来判断已采集到的线索字段（排除我方发出的话术和本方手机号13800000004）
    cust_lines = []
    for m in (item.get("recent_messages") or []):
        m_str = str(m).strip()
        if m_str.startswith("我方：") or m_str.startswith("作者回复："):
            continue
        cust_lines.append(re.sub(r"^客户[:：]\s*", "", m_str))
    if item.get("message"):
        cust_lines.append(str(item.get("message")))
    cust_text = "\n".join(cust_lines)

    # 提取客户联系方式（剔除我方固定电话 13800000004）
    try:
        import sys as _sys
        _scripts = str(Path.home() / ".openclaw/skills/douyin-social-bot/scripts")
        if _scripts not in _sys.path:
            _sys.path.insert(0, _scripts)
        import contact_extract
        _c = contact_extract.extract_contacts(cust_text)
        found_phones, found_wechats = _c["phones"], list(_c["wechat_ids"])
    except Exception:
        found_phones = [p for p in re.findall(r"1[3-9]\d{9}", cust_text) if p != "13800000004"]
        found_wechats = re.findall(r"(?:微信|微|vx|VX|V信)[号是:：\s]*([a-zA-Z][a-zA-Z0-9_-]{5,19})", cust_text)
    for line in cust_lines:
        clean_l = line.strip()
        if re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{5,19}", clean_l) and any(ch.isdigit() for ch in clean_l):
            if clean_l not in found_wechats:
                found_wechats.append(clean_l)
    if found_phones:
        item["phones"] = sorted(set(list(item.get("phones") or []) + found_phones))
    if found_wechats:
        item["wechat_ids"] = sorted(set(list(item.get("wechat_ids") or []) + found_wechats))

    customer_type = str(item.get("customer_type") or "待判断")
    if customer_type == "待判断" and any(k in cust_text for k in ("需要", "求租", "想租", "找地", "有北川", "有没有", "出租不")):
        customer_type = "需求方"
        item["customer_type"] = customer_type

    # 剔除“海拔1500亩”这类海拔高度歧义后再判断真实面积是否已采集
    text_no_altitude_ambiguity = re.sub(r"海拔\s*\d+\s*亩?", "", cust_text)
    has_area = bool(re.search(r"\d+\s*(?:亩|平|平方|平米|公顷)", text_no_altitude_ambiguity))

    if customer_type == "需求方":
        field_checks = [
            ("期望区域", any(k in cust_text for k in _SICHUAN_LOCATION_KEYWORDS)),
            ("需求资源类型", any(k in cust_text for k in ("地", "土地", "农田", "水田", "旱地", "林地", "园地", "果园", "桑园", "鱼塘", "大棚", "农场", "厂房"))),
            ("环境条件要求", any(k in cust_text for k in ("海拔", "平坝", "山地", "丘陵", "水源", "向阳", "环境", "交通", "高速"))),
            ("合作模式", any(k in cust_text for k in ("租", "出租", "流转", "承包", "合作", "转让", "买"))),
            ("需求面积/规模", has_area),
            ("计划用途", any(k in cust_text for k in ("种", "养", "放牛", "牛", "羊", "猪", "药材", "果树", "蔬菜", "大棚", "项目", "农家乐"))),
            ("预算范围", any(k in cust_text for k in ("预算", "多少钱", "价格", "租金", "一亩", "元/亩"))),
            ("需使用年限", any(k in cust_text for k in ("年限", "几年", "年", "长期"))),
        ]
    elif customer_type == "资源方":
        field_checks = [
            ("所在省市区县乡镇", any(k in cust_text for k in _SICHUAN_LOCATION_KEYWORDS)),
            ("资源类型", any(k in cust_text for k in ("地", "土地", "农田", "水田", "旱地", "林地", "园地", "果园", "桑园", "鱼塘", "大棚", "农场", "厂房"))),
            ("资源面积/规模", has_area),
            ("流转/交易方式", any(k in cust_text for k in ("出租", "转让", "流转", "合作", "入股", "托管"))),
            ("价格或租金", any(k in cust_text for k in ("价格", "租金", "转让费", "一亩", "元/亩", "万"))),
            ("可流转年限", any(k in cust_text for k in ("年限", "几年", "剩余", "合同"))),
            ("当前状态", any(k in cust_text for k in ("在种", "闲置", "荒", "净地", "盛产", "在用"))),
            ("水电路配套", any(k in cust_text for k in ("水", "电", "路", "机耕道", "大车", "排灌", "大棚"))),
        ]
    else:
        return item

    expected = [f for f, _ in field_checks]
    collected = [f for f, ok in field_checks if ok]
    if item.get("phones") or item.get("wechat_ids"):
        expected.append("联系方式")
        collected.append("联系方式")
    missing = [f for f in expected if f not in collected]
    percent = int(round((len(collected) / len(expected)) * 100)) if expected else 0

    existing_prog = item.get("collection_progress") or {}
    if percent >= int(existing_prog.get("completion_percent") or 0):
        item["collection_progress"] = {
            "resource_category": item.get("resource_category") or ("需求信息" if customer_type == "需求方" else "农业资源"),
            "expected_fields": expected,
            "collected_fields": collected,
            "missing_fields": missing,
            "completion_percent": percent,
            "updated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        }
        item["collected_fields"] = collected
        item["missing_fields"] = missing[:4]
        item["priority_fields"] = missing[:2]
        if collected:
            item["collection_guide"] = f"已采集：{'、'.join(collected)}；待补齐：{'、'.join(missing[:3])}。"
    return item


def normalize_reply_item(item, history_cache=None, profile_cache=None, full_history=None):
    platform = item.get("platform") or "抖音"
    account = str(item.get("account", "-"))
    item["platform"] = platform
    item["account"] = account
    item["account_name"] = item.get("account_name") or account_name_for(platform, account)

    # 先清洗零宽隐形字符与昵称中的换行/日期时间戳，确保去查历史会话时 key 完全一致
    raw_nick = _normalize_session_nickname(item.get("nickname", ""))
    raw_msg = _clean_invisible(item.get("message", ""))
    raw_text_full = _clean_invisible(item.get("raw_text", ""))

    # 针对抖音「陌生人消息」聚合折叠行，尝试从内容提取冒号前的真实发送人昵称
    if raw_nick in {"陌生人消息", "陌生人私信"}:
        real_sender = ""
        for line in (raw_text_full or raw_msg).splitlines():
            line_s = line.strip()
            if not line_s or line_s in {"陌生人消息", "陌生人私信"} or _is_date_time_only(line_s):
                continue
            m_sender = re.match(r"^([^:：\n]{2,30})[:：]\s*(.*)$", line_s)
            if m_sender and m_sender.group(1).strip() not in QUEUE_INVALID_NICKNAMES:
                real_sender = m_sender.group(1).strip()
                break
        if real_sender:
            raw_nick = real_sender[:40]
            raw_msg = re.sub(rf"^.*?{re.escape(real_sender)}[:：]\s*", "", raw_msg).strip() or raw_msg
            item["in_stranger_box"] = True

    item["nickname"] = raw_nick or "-"
    if item.get("source_type") == "评论/通知":
        raw_msg = clean_comment_ui_text(raw_msg) or raw_msg
    item["message"] = raw_msg
    item["raw_text"] = raw_text_full

    # 时序校验：研判最后发言方与二次回复状态（此时 nickname 已归一化，可准确串联历史记录）
    timeline = get_conversation_timeline(item, full_history=full_history)
    item["recent_messages"] = timeline["recent_messages"]
    item["last_speaker"] = timeline["last_speaker"]
    item["needs_reply"] = timeline["needs_reply"]
    item["item_is_recapture"] = timeline.get("item_is_recapture", False)
    item["silence_days"] = timeline["silence_days"]
    item["qualifies_reactivation"] = timeline["qualifies_reactivation"]
    item["cust_secondary_replied"] = timeline["cust_secondary_replied"]

    if not timeline["needs_reply"]:
        # 我方已回复，客户未二次回复：标记为已回复/待客户二次回复，绝不重复生成自我回复
        item["sent"] = True
        item["should_reply"] = False
        item["reply_status"] = "已回复/待客户二次回复"
        item["next_action"] = "待客户回复"

    # 重新校验硬拦截规则（过滤历史台账中的伪造UI节点、撤回消息、自动欢迎语、零宽字符广告、B2B厂家推销）
    combined_check = f"{raw_msg}\n{raw_text_full}"
    is_invalid_nick = (
        raw_nick in QUEUE_INVALID_NICKNAMES
        or any(bad in raw_nick for bad in ("视频号助手", "私信管理", "打招呼消息", "全部消息", "暂无消息"))
        or _is_date_time_only(raw_nick)
        or raw_nick in {"陌生人消息", "陌生人私信"}
    )
    is_non_reply = (
        is_invalid_nick
        or _is_date_time_only(raw_msg)
        or any(m in combined_check for m in QUEUE_NON_REPLY_MARKERS)
    )
    is_ad_spam = any(k in combined_check for k in QUEUE_AD_SPAM_KEYWORDS)

    if is_non_reply or is_ad_spam:
        item["customer_type"] = "广告/代运营" if is_ad_spam else "系统通知/无效会话"
        item["intent_level"] = "低"
        item["should_reply"] = False
        item["compliance_passed"] = False
        issues = list(item.get("compliance_issues") or [])
        block_msg = "硬拦截：广告/B2B推销话术，不自动回复" if is_ad_spam else "硬拦截：非真实客户留言（撤回/自动欢迎语/导航UI伪卡片），不进入队列"
        if not any("硬拦截" in str(i) for i in issues):
            issues.append(block_msg)
        item["compliance_issues"] = issues

    if history_cache is None:
        history_cache = load_chat_history_cache()
    if profile_cache is None:
        profile_cache = load_customer_profiles_cache()
        
    item["context_text"] = strip_platform_boilerplate(item.get("context_text", ""))
    item["recent_messages"] = item.get("recent_messages") or get_recent_messages_for_item(item, history_cache, profile_cache)
    item["recent_messages"] = [
        cleaned for cleaned in (strip_platform_boilerplate(value) for value in item["recent_messages"])
        if cleaned
    ][-3:] or ([str(item.get("message") or "").strip()] if item.get("message") else ["-"])
    item["reply_category"] = item.get("reply_category") or derive_reply_category(item)
    _sync_private_collection_progress(item)
    item["draft_basis"] = item.get("draft_basis") or draft_basis_for_item(item)
    
    # 硬拦截、明确不回复、合规未通过的条目不再调用模型补草稿。
    original_draft = str(item.get("draft_reply", "")).strip()
    blocked = (
        _is_hard_blocked_reply(item)
        or item.get("should_reply") is False
        or item.get("compliance_passed") is False
    )
    if blocked:
        if _is_hard_blocked_reply(item):
            item["draft_reply"] = ""
            item["next_action"] = "已拦截"
    elif not _queue_item_is_fresh(item):
        pass
    else:
        is_private_msg = item.get("source_type") in {"私信", "打招呼消息"}
        lead_banned_words = [
            "已发您", "已发私信", "已私信您", "已经发您", "已经私信", "已发右上角", "发在私信里了", "资料已发"
        ]
        if not is_private_msg:
            # 公开评论严禁导流词，私信则放行并鼓励留联系方式
            lead_banned_words.extend(["留个方式", "微信号", "加微", "加v", "加V", "vx", "wx"])

        rule_key = detect_learning_rule_key(str(item.get("message", "")))
        is_boilerplate_draft = (
            "随时能去看" in original_draft
            or "随时可以看现场" in original_draft
            or (rule_key in {"ambiguity_verification", "price_margin_doubt", "land_nature_query"}
                and not any(w in original_draft for w in ["您是指", "哪有哦", "园地", "林地", "具体私信", "需要多少亩"]))
        )
        needs_regen = (
            not original_draft
            or is_boilerplate_draft
            or "抱歉" in original_draft
            or "客服" in original_draft
            or "嘛" in original_draft
            or "老师" in original_draft
            or any(w in original_draft for w in lead_banned_words)
        )
        if needs_regen:
            message = str(item.get("message", ""))
            # 仅对真实的咨询或留言生成智能回复
            if len(message) > 1 and "请求" not in message:
                smart_reply = _gemini_smart_reply(
                    message=message, 
                    intent=str(item.get("intents", [])), 
                    context=item.get("context_text", ""), 
                    account=item.get("account_name", ""),
                    source_type=item.get("source_type", "评论"),
                    platform=platform,
                    item=item
                )
                if smart_reply:
                    item["draft_reply"] = smart_reply
                    item["digested_by_learning"] = True
                    item["reply_goal"] = "实事求是合规转化（已内化业务思维）"

    item["candidate_key"] = item.get("candidate_key") or make_candidate_key(
        platform, account, item.get("source_type", ""), item.get("nickname", ""), item.get("time", ""), item.get("message", "")
    )
    return item



PLATFORM_BOILERPLATE_MARKERS = (
    "互联网宗教信息服务许可证", "药品医疗器械网络信息服务备案",
    "互联网新闻信息服务许可证", "网络谣言曝光台", "违法和不良信息举报",
    "算法推荐专项举报", "体育饭圈专项举报", "用户服务协议", "隐私政策",
    "账号找回", "营业执照", "站点地图", "下载抖音",
    "增值电信业务", "京公网安备", "网络文化经营", "网络视听节目许可证",
    "中国互联网举报中心", "中央网信办", "不良信息举报电话", "ICP备", "ICP证",
    "折叠的群聊", "对方三次请求你回关", "系统通知", "规则中心",
    "诺奖新知课", "搜索你想看的评论",
)
NAV_SIDEBAR_ITEMS = {
    "首页", "作品发布", "内容管理", "数据中心", "收入变现", "创作服务",
    "互动管理", "私信管理", "评论管理", "高清发布", "全部", "朋友私信", "陌生人私信", "群消息",
}


def strip_platform_boilerplate(value):
    """移除抖音页面页脚/备案文本及左侧菜单栏伪上下文，防止被当成客户上下文进入意图判断。"""
    kept = []
    for line in str(value or "").splitlines():
        clean = _clean_invisible(re.sub(r"^(客户|我方|作者回复)\s*[:：]\s*", "", line))
        if not clean or clean in NAV_SIDEBAR_ITEMS or any(marker in clean for marker in PLATFORM_BOILERPLATE_MARKERS):
            continue
        line = _clean_invisible(line)
        # 历史上下文/最近消息里残留的「展开N条回复」「发送 取消」等按钮字，只去行尾
        for _ in range(3):
            stripped = re.sub(r"\s*(展开\s*\d*\s*条回复|展开回复|展开更多回复|收起回复|发送\s*取消|回复\s*删除|作者赞过)$", "", line).rstrip()
            if stripped == line:
                break
            line = stripped
        if not re.sub(r"^.*?(客户|我方|作者回复)\s*[:：]\s*", "", line).strip():
            continue
        kept.append(line)
    return "\n".join(kept).strip()


def is_platform_boilerplate_candidate(item):
    nick = str((item or {}).get("nickname") or "").strip()
    if any(marker in nick for marker in ("视频号助手", "私信管理", "打招呼消息", "微信用户", "全部消息", "暂无")):
        return True
    message = str((item or {}).get("message") or "").strip()
    return bool(message) and not strip_platform_boilerplate(message)

def get_reply_candidates(limit=80, history_cache=None, profile_cache=None, full_history=None, include_old_private=False):
    """获取最新回复候选与草稿。include_old_private=True 时，更早的私信/打招呼也读进来（待处理队列用，未回复私信不能因为行数限制丢单）。"""
    candidates = []
    if not CANDIDATES_FILE.exists():
        return candidates

    if history_cache is None:
        history_cache = load_chat_history_cache()
    if profile_cache is None:
        profile_cache = load_customer_profiles_cache()
    if full_history is None:
        full_history = load_full_chat_history()

    try:
        with open(CANDIDATES_FILE, "r", encoding="utf-8") as f:
            lines = [line.strip() for line in f if line.strip()]
        selected = lines[-limit:]
        if include_old_private and len(lines) > limit:
            # 只补近 14 天的私信/打招呼；更早的老记录多是广告或误识别，放进来会挤掉当天的新消息
            cutoff = (datetime.date.today() - datetime.timedelta(days=14)).isoformat()
            older_private = [
                line for line in lines[:-limit]
                if ('"source_type": "私信"' in line or '"source_type": "打招呼消息"' in line)
                and (re.search(r'"timestamp":\s*"(\d{4}-\d{2}-\d{2})', line) or [None, ""])[1] >= cutoff
            ]
            selected = older_private + selected
        for line in selected:
            try:
                data = json.loads(line)
                source_type = data.get("source_type", "-")
                # 评论里带「作者」标记的是我方账号自己的评论，不进待回复队列
                if source_type == "评论/通知":
                    _head = [l.strip() for l in str(data.get("raw_text") or "").split("\n") if l.strip()][:3]
                    if data.get("nickname") in ("作者", "我") or "作者" in _head:
                        continue
                intents = data.get("intents", [])
                customer_type = data.get("customer_type") or infer_customer_type(data.get("message", ""), intents)
                intent_level = data.get("intent_level") or infer_intent_level(customer_type, data)
                risk_level = data.get("risk_level") or ("中" if source_type == "评论/通知" else "低")
                reply_goal = data.get("reply_goal") or ("引导私信补充详情" if source_type == "评论/通知" else "补问关键资料")
                strategy = derive_reply_strategy_for_legacy(data, source_type, customer_type, intent_level)
                compliance = data.get("compliance") or {}
                candidates.append(normalize_reply_item({
                    "platform": data.get("platform", "抖音"),
                    "time": data.get("timestamp", "-"),
                    "account": data.get("account", "-"),
                    "account_name": account_name_for(data.get("platform", "抖音"), data.get("account", "-")),
                    "source_type": source_type,
                    "nickname": data.get("nickname", "-"),
                    "message": data.get("message", ""),
                    "raw_text": data.get("raw_text", ""),
                    "context_source": data.get("context_source", ""),
                    "context_text": data.get("context_text", ""),
                    # 确认发布时要靠作品标题切到评论所在作品
                    "video_title": data.get("video_title", ""),
                    "object_identity": data.get("object_identity", {}),
                    "object_lock": data.get("object_lock", {}),
                    "draft_reply": data.get("draft_reply", ""),
                    "customer_profile_id": data.get("customer_profile_id", ""),
                    "intents": intents,
                    "phones": data.get("phones", []),
                    "wechat_ids": data.get("wechat_ids", []),
                    "customer_type": customer_type,
                    "resource_category": data.get("resource_category", "待判断"),
                    "intent_level": intent_level,
                    "risk_level": risk_level,
                    "reply_goal": reply_goal,
                    "collection_guide": data.get("collection_guide", ""),
                    "missing_fields": data.get("missing_fields", []),
                    "collection_progress": data.get("collection_progress", {}),
                    "reply_strategy": strategy["reply_strategy"],
                    "strategy_stage": strategy["strategy_stage"],
                    "strategy_reason": strategy["strategy_reason"],
                    "priority_fields": strategy["priority_fields"],
                    "professional_angle": strategy["professional_angle"],
                    "next_action": data.get("next_action", "人工确认"),
                    "risk_reasons": data.get("risk_reasons", ["公开评论需人工确认"] if source_type == "评论/通知" else []),
                    "should_reply": data.get("should_reply", True),
                    "compliance_passed": data.get("compliance_passed", compliance.get("passed", True)),
                    "compliance_issues": data.get("compliance_issues", compliance.get("issues", [])),
                    "auto_send_allowed": bool(data.get("auto_send_allowed")),
                    "auto_send": bool(data.get("auto_send")),
                    "sent": bool(data.get("sent")),
                    "ignored": bool(data.get("ignored")),
                }, history_cache=history_cache, profile_cache=profile_cache, full_history=full_history))
            except:
                continue
    except Exception as e:
        print(f"Error parsing reply candidates: {e}")

    candidates.reverse()
    return candidates

def infer_customer_type(message, intents):
    text = message or ""
    if any(k in text for k in ["代运营", "引流视频", "剪辑", "拍摄素材", "免费帮您出"]):
        return "广告/代运营"
    if any(k in text for k in ["同行", "中介", "同为中介"]):
        return "同行/中介"
    if any(k in text for k in ["黄叶", "病虫害", "喷什么药", "叶子"]):
        return "农技咨询"
    if "资源需求/咨询" in intents:
        return "需求方"
    if "资源出租/转让" in intents:
        return "资源方"
    return "待判断"

def infer_intent_level(customer_type, data):
    if data.get("phones") or data.get("wechat_ids"):
        return "高"
    if customer_type in {"资源方", "需求方"}:
        return "中"
    return "低"

def derive_reply_strategy_for_legacy(data, source_type, customer_type, intent_level):
    """兼容旧候选记录，让页面也能显示当前沟通策略。"""
    if data.get("strategy_stage") or data.get("reply_strategy"):
        return {
            "reply_strategy": data.get("reply_strategy", {}),
            "strategy_stage": data.get("strategy_stage", ""),
            "strategy_reason": data.get("strategy_reason", ""),
            "priority_fields": data.get("priority_fields", []),
            "professional_angle": data.get("professional_angle", ""),
        }
    if source_type == "评论/通知":
        stage = "公开引导私信"
        reason = "旧记录兼容推断：公开评论只做私信承接，不采集联系方式。"
        priority = []
        angle = "评论区轻量判断，私信后再建档采集。"
    elif customer_type == "需求方":
        stage = "先收集最重要信息"
        reason = "旧记录兼容推断：需求信息不足，先收核心筛选条件。"
        priority = ["目标区域", "需求面积"]
        angle = "需求先按区域、面积、用途、预算和设施条件筛选。"
    elif customer_type == "资源方":
        stage = "先收集最重要信息"
        reason = "旧记录兼容推断：资源信息不足，先收核心资源条件。"
        priority = ["所在区域", "资源面积"]
        angle = "资源先核实位置、面积、类型、价格、年限和当前状态。"
    elif customer_type == "农技咨询":
        stage = "专业判断前置"
        reason = "旧记录兼容推断：农技问题先补现场信息，避免确定性药方。"
        priority = ["现场图片/症状", "作物阶段"]
        angle = "先看症状、环境、作物阶段，再判断可能方向。"
    elif customer_type == "同行/中介":
        stage = "建立同行关系"
        reason = "旧记录兼容推断：同行先保持关系，避免过度承诺。"
        priority = []
        angle = "围绕区域、资源类型和合作边界沟通。"
    else:
        stage = "继续判断意向"
        reason = "旧记录兼容推断：客户意向未明确，先轻量确认。"
        priority = []
        angle = "先确认对方是有资源出租，还是有找地需求。"
    return {
        "reply_strategy": {
            "stage": stage,
            "reason": reason,
            "priority_fields": priority,
            "professional_angle": angle,
        },
        "strategy_stage": stage,
        "strategy_reason": reason,
        "priority_fields": priority,
        "professional_angle": angle,
    }

def get_wechat_reply_candidates(limit=80, history_cache=None, profile_cache=None, full_history=None):
    """从视频号巡检日志中提取可人工复核的回复草稿。"""
    if not WECHAT_SCHEDULER_LOG.exists():
        return []
        
    if history_cache is None:
        history_cache = load_chat_history_cache()
    if profile_cache is None:
        profile_cache = load_customer_profiles_cache()
    if full_history is None:
        full_history = load_full_chat_history()
        
    text = tail_text_file(WECHAT_SCHEDULER_LOG, 5000)
    lines = text.splitlines()
    candidates = []
    pending = None
    account_names = load_account_names("视频号")
    line_re = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]\[Acc (\d+)\]\s*(.*)$")
    ask_re = re.compile(r"成功选中用户 ['\"]?(.+?)['\"]? 的提问并点击回复，提问内容:\s*['\"](.+)")
    draft_re = re.compile(r"大模型生成作者回复成功:\s*[\"“](.+?)[\"”]\s*$")
    demo_re = re.compile(r"跳过回复发送步骤:\s*['\"](.+?)['\"]\s*$")
    # 机器人本地追溯到的作品标题，后面做事实校验要用
    video_re = re.compile(r"追溯到视频\s*['\"](.+?)['\"]\s*的基本资源信息")
    tab_source = {}

    for line in lines:
        # 追溯行记在 [Acc System] 下，不符合 line_re，要先单独处理
        traced = video_re.search(line)
        if traced:
            if pending and not pending.get("video_title"):
                pending["video_title"] = traced.group(1).strip()
            continue
        matched = line_re.match(line)
        if not matched:
            if pending:
                extra = line.strip().rstrip("'\"")
                if (
                    extra
                    and not extra.startswith("[")
                    and not re.fullmatch(r"\d{4}/\d{2}/\d{2}\s+\d{2}:\d{2}", extra)
                ):
                    pending["recent_messages"] = get_recent_messages_for_item(pending, history_cache, profile_cache)
                    pending["message"] = pending["recent_messages"][-1]
            continue
        time_value, account, body = matched.groups()
        if "正在切换并巡检标签页: '私信'" in body:
            tab_source[account] = "私信"
        elif "正在切换并巡检标签页: '打招呼消息'" in body:
            tab_source[account] = "打招呼消息"
        elif "Navigating to Comment Management" in body or "未读评论的视频" in body:
            tab_source[account] = "评论/通知"

        ask = ask_re.search(body)
        if ask:
            nickname = ask.group(1).strip()
            message = ask.group(2).strip().rstrip("'\"")
            recent = get_recent_messages_for_item({
                "platform": "视频号",
                "account": account,
                "nickname": nickname,
                "source_type": tab_source.get(account) or "评论/通知",
                "context_text": "",
                "message": message
            }, history_cache, profile_cache, full_history=full_history)
            pending = {
                "platform": "视频号",
                "time": time_value,
                "account": account,
                "account_name": account_names.get(str(account), ""),
                "source_type": tab_source.get(account) or "评论/通知",
                "nickname": nickname,
                "message": recent[-1] if recent else message,
                "recent_messages": recent,
                "draft_reply": "",
                "customer_type": "待判断",
                "resource_category": "待判断",
                "intent_level": "中",
                "risk_level": "低",
                "reply_goal": "根据最近信息回复并尽量引导私信补充详情",
                "collection_guide": "",
                "missing_fields": [],
                "collection_progress": {},
                "strategy_stage": "评论承接",
                "strategy_reason": "从视频号巡检日志提取：用户评论被选中，系统已生成作者回复草稿。",
                "priority_fields": [],
                "professional_angle": "先回答当前问题，再用自然方式承接到私信明细沟通。",
                "next_action": "人工确认",
                "risk_reasons": [],
                "should_reply": True,
                "compliance_passed": True,
                "compliance_issues": [],
                "auto_send_allowed": False,
                "auto_send": False,
                "sent": False,
            }
            continue

        draft = draft_re.search(body) or demo_re.search(body)
        if draft and pending and pending.get("account") == account:
            pending["draft_reply"] = draft.group(1).strip()
            pending["time"] = time_value
            candidates.append(normalize_reply_item(dict(pending), history_cache=history_cache, profile_cache=profile_cache))
            pending = None

    candidates.reverse()
    return candidates[:limit]

_SYSTEM_NOISE_MARKERS = ("暂不支持该消息类型", "对方转移了账号主体", "你收到一条新类型消息")
_ONLINE_STATUS_RE = re.compile(
    r"^(?:(?:今天|昨天|前天|周[一二三四五六日天]|\d{1,2}-\d{1,2})\s*)?(?:\d{1,2}:\d{2}\s*)?"
    r"(?:\d+\s*分钟内在线|\d+\s*小时内在线|昨天在线|刚刚在线|在线)$"
)


_SHARE_CARD_PLACEHOLDER_RE = re.compile(
    r"^(?:分享\[(?:图文|视频|链接|名片)\]|\[(?:动画表情|表情|图片|语音|视频|贴纸)\]|分享视频无法查看.*)$"
)
_TEST_PHONE_NUMBERS = {"13800138000", "13800000000"}
_NON_BUSINESS_NICK_KEYWORDS = ("工作助手", "舆情公关", "全球信息", "官方客服", "营销助手", "推广合作", "代运营")


def _is_system_noise_message(item):
    """平台系统提示和在线状态不是客户说的话，不进待回复队列。"""
    message = re.sub(r"\s+", " ", str((item or {}).get("message") or "")).strip()
    if not message:
        return False
    if any(marker in message for marker in _SYSTEM_NOISE_MARKERS):
        return True
    return bool(_ONLINE_STATUS_RE.match(message))


def _is_non_business_noise_candidate(item):
    """过滤测试数据与无实际业务诉求的分享卡片/表情占位。"""
    if not isinstance(item, dict):
        return False
    nick = str(item.get("nickname") or "").strip()
    msg = re.sub(r"\s+", " ", str(item.get("message") or "")).strip()
    contacts = item.get("contacts") or {}
    phones = [str(p).strip() for p in (item.get("phones") or contacts.get("phones") or []) if str(p).strip()]
    if "_测试" in nick or nick.endswith("测试") or any(p in _TEST_PHONE_NUMBERS for p in phones):
        return True
    if _SHARE_CARD_PLACEHOLDER_RE.match(msg) and not phones and not (contacts.get("wechats") or item.get("wechats")):
        ctx = str(item.get("context_text") or "")
        # 若上下文里也没有真实业务询问（仅分享卡片/平台提示），视为无效占位
        if not any(w in ctx for w in ("亩", "地", "租", "包地", "转让", "电话", "微信", "多少钱", "哪里")):
            return True
    if any(k in nick for k in _NON_BUSINESS_NICK_KEYWORDS) and _SHARE_CARD_PLACEHOLDER_RE.match(msg):
        return True
    return False


def _load_reply_facts():
    scripts_dir = str(REPLY_LEARNING_PROFILE_FILE.parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import reply_facts
    return reply_facts


def _load_reply_classify():
    scripts_dir = str(REPLY_LEARNING_PROFILE_FILE.parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import reply_classify
    return reply_classify


_KEEP_CUSTOMER_TYPES = {"广告/代运营", "同行/中介", "系统通知/无效会话", "沉默高意向客户"}


def _reclassify_by_customer_words(item, rc=None):
    """旧记录是拿“客户原话+视频文案+历史”一起判的意向，评论地块视频的人都会变成高意向。
    这里只按客户原话重判；类型变了就标出来，草稿是按旧分类写的，需要人工核对。"""
    try:
        rc = rc or _load_reply_classify()
    except Exception:
        return item
    old_type = str(item.get("customer_type") or "待判断")
    if old_type in _KEEP_CUSTOMER_TYPES:
        return item
    message = item.get("message") or ""
    if rc.is_promo_message(message):
        item["customer_type"] = rc.PROMO_TYPE
        item["intent_level"] = "低"
        item["reply_goal"] = "礼貌回复，不展开"
        item["next_action"] = "推广消息，礼貌回复或跳过"
        return item
    text = rc.customer_intent_text(message, item.get("context_text") or "", item.get("source_type") or "")
    if item.get("source_type") in {"私信", "打招呼消息"} and item.get("recent_messages"):
        cust_hist = [
            re.sub(r"^客户[:：]\s*", "", str(m))
            for m in (item.get("recent_messages") or [])
            if str(m).startswith("客户：") or str(m).startswith("客户:")
        ]
        if cust_hist:
            text = "\n".join(cust_hist + [text])
    new_type, new_level, intents = rc.classify_by_customer_words(text)
    old_level = str(item.get("intent_level") or "")
    if new_type == old_type and new_level == old_level:
        _sync_private_collection_progress(item)
        return item
    item["customer_type"] = new_type
    item["intent_level"] = new_level
    item["intents"] = intents
    _sync_private_collection_progress(item)
    if new_type != old_type:
        reasons = list(item.get("risk_reasons") or [])
        note = f"分类已更正：{old_type}→{new_type}，原草稿按旧分类写的，请核对"
        if note not in reasons:
            reasons.append(note)
        item["risk_reasons"] = reasons
        if "事实校验" not in str(item.get("next_action") or ""):
            item["next_action"] = "分类更正，人工确认"
    return item


_GENERIC_ASK_DRAFTS = {
    "老板想找哪个区域、多大面积？我帮你留意留意。",
    "老板想找哪个区域、多大面积？直接私信我，我帮你留意！",
}


def _refresh_generic_ask(item):
    """草稿是“想找哪个区域、多大面积”的通用反问，但客户已经说了区域/面积，就换成复述版。"""
    draft = str(item.get("draft_reply") or "").strip()
    if draft not in _GENERIC_ASK_DRAFTS:
        return item
    try:
        rf = _load_reply_facts()
        better = rf.safe_reply(item.get("source_type") or "", item.get("message") or "", {"status": rf.UNMATCHED})
    except Exception:
        return item
    if better and better not in _GENERIC_ASK_DRAFTS:
        item["draft_reply"] = better
    return item


def _apply_promo_reply(item, rc=None):
    """推广/供应商：固定礼貌回复，原草稿留作参考。"""
    try:
        rc = rc or _load_reply_classify()
    except Exception:
        return item
    if item.get("customer_type") != rc.PROMO_TYPE:
        return item
    draft = str(item.get("draft_reply") or "").strip()
    if draft and draft != rc.PROMO_REPLY and not item.get("original_draft"):
        item["original_draft"] = draft
    item["draft_reply"] = rc.PROMO_REPLY
    return item


def _wechat_fact_guard(item, reply_facts=None):
    """视频号草稿直接从日志抓取，机器人那边没做事实校验。这里补一道：说法对不上台账就换成保守回复。"""
    if item.get("platform") != "视频号":
        return item
    draft = str(item.get("draft_reply") or "").strip()
    if not draft:
        return item
    try:
        reply_facts = reply_facts or _load_reply_facts()
        source_type = item.get("source_type") or ""
        if source_type in {"私信", "打招呼消息"}:
            att = reply_facts.resolve_private_attribution(
                item.get("message", ""), account=item.get("account", ""), nickname=item.get("nickname", ""))
        else:
            title = str(item.get("video_title") or "").strip()
            if not title:
                # 视频号机器人写台账时只把标题放在 context_text 里
                m = re.search(r"视频标题:\s*(.+)", str(item.get("context_text") or ""))
                if m and not m.group(1).startswith("私信/打招呼"):
                    title = m.group(1).strip()
            att = reply_facts.resolve_comment_attribution(title, platform="视频号")
        check = reply_facts.check_reply_facts(item.get("message", ""), draft, att)
    except Exception as exc:
        print(f"[reply_queue] 视频号事实校验不可用: {exc}")
        item["fact_issues"] = ["事实校验不可用，请人工核对"]
        return item
    item["attribution_status"] = att.get("status", "")
    if att.get("ylh_id"):
        item["ylh_id"] = att["ylh_id"]
    if check["passed"]:
        return item
    item["fact_issues"] = check["issues"]
    item["original_draft"] = draft
    item["draft_reply"] = reply_facts.safe_reply(source_type, item.get("message", ""), att)
    item["next_action"] = "事实校验改写，人工确认"
    reasons = list(item.get("risk_reasons") or [])
    reasons.append("原草稿" + "；".join(check["issues"]))
    item["risk_reasons"] = reasons
    return item


_PRIVATE_DOMAIN_CACHE = {"mtime": None, "index": None}


def load_private_domain_index():
    """商机账本里已加微信 / 已有人工跟进的客户：已经承接到私域，平台上不再回复。"""
    try:
        mtime = LEADS_FILE.stat().st_mtime if LEADS_FILE.exists() else 0
    except Exception:
        mtime = 0
    if _PRIVATE_DOMAIN_CACHE["mtime"] == mtime and _PRIVATE_DOMAIN_CACHE["index"] is not None:
        return _PRIVATE_DOMAIN_CACHE["index"]
    index = {"sessions": {}, "contacts": {}}
    if LEADS_FILE.exists():
        with open(LEADS_FILE, "r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                status = ""
                if row.get("followup_status"):
                    status = str(row.get("followup_status"))
                elif row.get("wechat_added") is True:
                    status = "已加微信"
                if not status:
                    continue
                nick = _normalize_session_nickname(row.get("nickname"))
                if nick:
                    index["sessions"][(str(row.get("platform") or "抖音"), nick)] = status
                phones, wechats = _lead_contacts(row)
                for c in phones + wechats:
                    index["contacts"][c] = status
    _PRIVATE_DOMAIN_CACHE["mtime"] = mtime
    _PRIVATE_DOMAIN_CACHE["index"] = index
    return index


def private_domain_status(item, index=None):
    """返回该客户在账本里的私域承接状态（如「已加微信」），没有则返回空串。微信渠道本身不拦。"""
    if str(item.get("platform") or "") in {"微信", "企业微信"}:
        return ""
    if index is None:
        index = load_private_domain_index()
    nick = _normalize_session_nickname(item.get("nickname"))
    status = index["sessions"].get((str(item.get("platform") or "抖音"), nick)) if nick else ""
    if status:
        return status
    for c in list(item.get("phones") or []) + list(item.get("wechat_ids") or []):
        c = str(c or "").strip()
        if c and c in index["contacts"]:
            return index["contacts"][c]
    profile_id = str(item.get("customer_profile_id") or "")
    if profile_id.startswith(("phone:", "wechat:")):
        c = profile_id.split(":", 1)[1]
        if c in index["contacts"]:
            return index["contacts"][c]
    return ""


def get_reply_work_queue(limit=80):
    """获取需要人工查看或重点跟进的回复队列。"""
    queue = []
    reply_status_items = load_reply_status_state()
    reply_ignored_items = load_reply_ignored_state()
    history_cache = load_chat_history_cache()
    profile_cache = load_customer_profiles_cache()
    full_history = load_full_chat_history()
    private_index = load_private_domain_index()
    structured_items = get_reply_candidates(limit=limit * 2, history_cache=history_cache, profile_cache=profile_cache, full_history=full_history, include_old_private=True)
    structured_wechat_keys = {
        (str(it.get("account_id") or "1"), str(it.get("nickname") or "").strip())
        for it in structured_items
        if it.get("platform") == "视频号"
    }
    wechat_log_items = [
        it for it in get_wechat_reply_candidates(limit=limit * 2, history_cache=history_cache, profile_cache=profile_cache)
        if (str(it.get("account_id") or "1"), str(it.get("nickname") or "").strip()) not in structured_wechat_keys
    ]
    all_items = structured_items + wechat_log_items
    fresh_today = datetime.date.today()
    try:
        reply_classify = _load_reply_classify()
    except Exception:
        reply_classify = None
    for item in all_items:
        normalized = normalize_reply_item(item, history_cache=history_cache, profile_cache=profile_cache, full_history=full_history)
        # 人工确认不需要处理的记录（广告、采集残缺或平台已无会话的旧记录），长期不再进待处理队列
        if normalized.get("ignored") is True:
            continue
        _ig_dkey = reply_dedupe_key(normalized)
        if normalized.get("candidate_key") in reply_ignored_items or (_ig_dkey and _ig_dkey in reply_ignored_items):
            continue
        if is_platform_boilerplate_candidate(normalized):
            continue
        if _is_system_noise_message(normalized):
            continue
        if _is_non_business_noise_candidate(normalized):
            continue
        if _is_hard_blocked_reply(normalized):
            continue
        if not _queue_item_is_fresh(normalized, fresh_today):
            continue
        # 机器人已真实发送或我方已回复但客户未二次回复的，绝不进入“待回复”
        if normalized.get("sent") is True or normalized.get("needs_reply") is False:
            continue
        # 这一条本身是我方已经回过的旧话被重新抓到，真正的新发言会以自己的条目出现
        if normalized.get("item_is_recapture") is True:
            continue
        # 已在商机账本里加微信 / 人工跟进的客户：
        # 公开评论，或平台上我方已完成最后一句回复收尾的，不再进入队列；
        # 若私信/打招呼中最后发言人仍是客户（尚未做最后回复收尾），则保留在队列中提醒礼貌收尾。
        p_domain_status = private_domain_status(normalized, private_index)
        if p_domain_status:
            if normalized.get("source_type") not in {"私信", "打招呼消息"} or not normalized.get("needs_reply", True):
                continue
            normalized["private_domain_status"] = p_domain_status
        d_key = reply_dedupe_key(normalized)
        nick_key = f"{normalized.get('platform')}|{normalized.get('account')}|{normalized.get('nickname')}"
        status = reply_status_items.get(normalized.get("candidate_key")) or reply_status_items.get(d_key) or reply_status_items.get(nick_key) or {}
        if status.get("status") == "已回复":
            continue
        needs_review = (
            normalized.get("platform") in ("视频号", "微信", "微信客户端")
            or normalized.get("source_type") == "评论/通知"
            or normalized.get("risk_level") in {"中", "高"}
            or normalized.get("intent_level") == "高"
            or bool(normalized.get("phones") or normalized.get("wechat_ids"))
            or normalized.get("next_action") == "人工确认"
            or not normalized.get("should_reply", True)
        )
        if not needs_review:
            continue
        _reclassify_by_customer_words(normalized, reply_classify)
        priority = 1
        if normalized.get("intent_level") == "高" or normalized.get("phones") or normalized.get("wechat_ids"):
            priority = 3
        elif normalized.get("risk_level") == "高":
            priority = 3
        elif normalized.get("risk_level") == "中" or normalized.get("source_type") == "评论/通知":
            priority = 2
        if reply_classify and normalized.get("customer_type") == reply_classify.PROMO_TYPE:
            priority = 0
        normalized["priority"] = priority
        if status.get("status") == "已回复":
            normalized["reply_status"] = "已回复"
            normalized["replied_at"] = status.get("replied_at", "")
        else:
            normalized["reply_status"] = "待回复"
            normalized["replied_at"] = ""
        apply_reply_learning(normalized)
        _wechat_fact_guard(normalized)
        _apply_promo_reply(normalized, reply_classify)
        _refresh_generic_ask(normalized)
        if normalized.get("private_domain_status"):
            p_st = normalized["private_domain_status"]
            normalized["reply_status"] = f"待收尾({p_st})"
            normalized["strategy_stage"] = f"私域{p_st}·待礼貌收尾"
            normalized["reply_goal"] = f"私域{p_st}，平台最后回复收尾"
            normalized["next_action"] = f"{p_st}·确认收尾"
            normalized["draft_reply"] = "好的老板，电话记下了，咱们微信上细聊！"
            normalized["fact_issues"] = []
            reasons = [r for r in (normalized.get("risk_reasons") or []) if not str(r).startswith("原草稿")]
            closing_note = f"商机账本状态：{p_st}（平台会话尚未收尾，发出最后回复后自动归档）"
            if closing_note not in reasons:
                reasons.append(closing_note)
            normalized["risk_reasons"] = reasons
        queue.append(normalized)

    today_text = today_date()
    queue.sort(
        key=lambda x: (
            1 if _reply_item_day(x) == today_text else 0,
            int(x.get("priority") or 1),
            str(x.get("time", "")).replace("T", " "),
        ),
        reverse=True,
    )
    deduped = []
    seen = set()
    for item in queue:
        key = reply_dedupe_key(item)
        if key in seen:
            continue
        seen.add(key)
        item["dedupe_key"] = key
        deduped.append(item)
    return deduped[:limit]


def get_reactivation_candidates(limit=50):
    """
    获取符合【3-5天降价与条件变更追访激活】的高意向沉默客户池。
    条件：
    1. 我方已回复；
    2. 客户沉默 3~10 天且未二次回复；
    3. 曾有明确意向（询价/嫌贵/大户/看地/设施等）；
    4. 针对其核心痛点生成定向降价与条件变更激活草稿。
    """
    candidates = []
    full_history = load_full_chat_history()
    today = datetime.date.today()
    
    seen = set()
    for (platform, account, nickname), records in full_history.items():
        if not nickname or nickname in QUEUE_INVALID_NICKNAMES:
            continue
        key = f"{platform}|{account}|{nickname}"
        if key in seen:
            continue
        
        dummy_item = {"platform": platform, "account": account, "nickname": nickname}
        timeline = get_conversation_timeline(dummy_item, full_history=full_history)
        
        if timeline["qualifies_reactivation"]:
            seen.add(key)
            item = {
                "platform": platform,
                "account": account,
                "account_name": account_name_for(platform, account),
                "nickname": nickname,
                "source_type": "沉默激活池",
                "time": timeline["last_our_time"],
                "silence_days": timeline["silence_days"],
                "recent_messages": timeline["recent_messages"],
                "message": timeline["recent_messages"][-1] if timeline["recent_messages"] else "",
                "intent_level": "高",
                "customer_type": "沉默高意向客户",
                "strategy_stage": "3-5天降价追访激活",
                "strategy_reason": f"客户已沉默 {timeline['silence_days']} 天未二次回复。主动抛出降价/免租期/新政策利好进行激活。",
                "reply_goal": "释放降价与免租期利好促成看地",
                "next_action": "追访激活确认",
                "reply_status": f"沉默{timeline['silence_days']}天待激活",
                "should_reply": True,
                "compliance_passed": True,
                "compliance_issues": [],
            }
            # 生成专属降价/条件变更激活草稿
            draft = generate_reactivation_draft(item)
            item["draft_reply"] = draft
            candidates.append(item)
            
    candidates.sort(key=lambda x: (x.get("silence_days", 0), str(x.get("time", ""))), reverse=True)
    return candidates[:limit]


def submit_reply_feedback(body):
    """保存人工纠正和依据，并生成一版用于继续优化的新草稿。"""
    item = body.get("item") or {}
    human_reply = (body.get("human_reply") or "").strip()
    human_basis = (body.get("human_basis") or "").strip()
    original_draft = item.get("draft_reply", "")
    original_basis = item.get("draft_basis", "")
    
    # 1. 调整为非必填：若为空，则采用默认值
    if not human_reply:
        human_reply = original_draft or "👍"
    if not human_basis:
        human_basis = "人工确认草稿"
        
    # 2. 如果回复依据注明草稿很好，则以原草稿内容作为人工回复进行学习
    if any(k in human_basis for k in ["草稿内容很好", "非常好", "草稿很好", "很棒", "完美"]):
        human_reply = original_draft or human_reply
    original_basis = item.get("draft_basis", "")
    human_keywords = [w for w in re.split(r"[，。；、,\s]+", human_reply) if len(w) >= 2][:8]
    basis_keywords = [w for w in re.split(r"[，。；、,\s]+", human_basis) if len(w) >= 2][:8]
    learning_notes = [
        f"人工回复长度 {len(human_reply)}，原草稿长度 {len(original_draft or '')}",
        "人工回复关键词: " + ("、".join(human_keywords) or "-"),
        "人工依据关键词: " + ("、".join(basis_keywords) or "-"),
        "已纳入长期学习画像，后续相似场景会自动改写草稿。",
    ]
    new_draft = human_reply
    record = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "platform": item.get("platform"),
        "account": item.get("account"),
        "account_name": item.get("account_name"),
        "source_type": item.get("source_type"),
        "nickname": item.get("nickname"),
        "candidate_key": item.get("candidate_key"),
        "reply_category": item.get("reply_category"),
        "recent_messages": item.get("recent_messages") or [],
        "original_draft": original_draft,
        "original_basis": original_basis,
        "human_reply": human_reply,
        "human_basis": human_basis,
        "new_draft": new_draft,
        "learning_notes": learning_notes,
    }
    try:
        REPLY_FEEDBACK_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(REPLY_FEEDBACK_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        learning_profile = rebuild_reply_learning_profile()
        mark_reply_status(item.get("candidate_key"), item)
    except Exception as e:
        return {"success": False, "error": f"保存学习记录失败: {e}"}
    replay_item = normalize_reply_item(dict(item))
    replay_item["draft_reply"] = original_draft
    apply_reply_learning(replay_item)
    if replay_item.get("draft_reply") and replay_item.get("draft_reply") != original_draft:
        new_draft = replay_item["draft_reply"]
    learning_notes = list(dict.fromkeys(learning_notes + (replay_item.get("learning_notes") or [])))
    return {
        "success": True,
        "new_draft": new_draft,
        "learning_notes": learning_notes,
        "learning_confidence": replay_item.get("learning_confidence", 0),
        "learning_rule": replay_item.get("learning_rule", ""),
        "learning_basis": replay_item.get("learning_basis", ""),
        "learning_profile": {
            "file": str(REPLY_LEARNING_PROFILE_FILE),
            "version": learning_profile.get("version", ""),
            "sample_count": learning_profile.get("sample_count", 0),
            "updated_at": learning_profile.get("updated_at", ""),
        },
        "reply_status": "已回复",
        "replied_at": record["timestamp"],
        "feedback_file": str(REPLY_FEEDBACK_FILE),
    }


def ignore_reply_candidate(body):
    """永久忽略/核销一条待处理候选（同时回写 reply_candidates.jsonl 的 ignored=True 与持久化 reply_ignored.json）。"""
    item = body.get("item") or body or {}
    reason = str(body.get("reason") or "人工忽略/永久归档").strip()[:120]
    platform = str(item.get("platform") or "").strip()
    account = str(item.get("account") or "").strip()
    nickname = str(item.get("nickname") or "").strip()
    message = str(item.get("message") or "").strip()
    cand_key = str(item.get("candidate_key") or "").strip()
    dedupe_key = reply_dedupe_key(item) if item else ""
    now_ts = time.strftime("%Y-%m-%d %H:%M:%S")

    if not any((cand_key, dedupe_key, nickname)):
        return {"success": False, "error": "缺少待核销条目信息"}

    updated = 0
    norm_msg = normalize_dedupe_text(message)
    norm_nick = _normalize_session_nickname(nickname)

    if CANDIDATES_FILE.exists():
        try:
            out_lines = []
            with open(CANDIDATES_FILE, "r", encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        row = json.loads(line)
                    except Exception:
                        out_lines.append(line)
                        continue
                    r_plat = str(row.get("platform") or "抖音").strip()
                    r_acc = str(row.get("account") or "").strip()
                    r_nick = _normalize_session_nickname(row.get("nickname") or "")
                    r_msg = normalize_dedupe_text(row.get("message") or "")
                    r_ts = str(row.get("timestamp") or row.get("time") or "")
                    r_key = make_candidate_key(r_plat, r_acc or "1", row.get("source_type") or "私信", row.get("nickname") or "", r_ts, row.get("message") or "")
                    hit = False
                    if cand_key and r_key == cand_key:
                        hit = True
                    elif norm_nick and r_nick == norm_nick and (not platform or r_plat == platform) and (not account or account == "-" or r_acc == account):
                        if not norm_msg or r_msg == norm_msg or norm_msg in r_msg or r_msg in norm_msg:
                            hit = True
                    if hit and not row.get("ignored"):
                        row["ignored"] = True
                        row["ignored_at"] = now_ts
                        row["ignored_reason"] = reason
                        updated += 1
                    out_lines.append(json.dumps(row, ensure_ascii=False) + "\n")
            if updated > 0:
                tmp = CANDIDATES_FILE.with_suffix(".tmp")
                tmp.write_text("".join(out_lines), encoding="utf-8")
                tmp.replace(CANDIDATES_FILE)
        except Exception as e:
            return {"success": False, "error": f"回写候选台账失败: {e}"}

    try:
        ignored_map = load_reply_ignored_state()
        entry = {
            "ignored_at": now_ts,
            "reason": reason,
            "platform": platform,
            "account": account,
            "nickname": nickname,
            "message": message[:120],
        }
        if cand_key:
            ignored_map[cand_key] = entry
        if dedupe_key:
            ignored_map[dedupe_key] = entry
        _save_reply_ignored_state(ignored_map)
        mark_reply_status(cand_key, item)
    except Exception as e:
        return {"success": False, "error": f"保存永久忽略状态失败: {e}"}

    return {"success": True, "updated": updated, "message": f"已永久核销【{nickname or cand_key}】，后续不再重复出现"}

import threading as _pub_threading
_last_publish_time_by_account = {}
_publish_locks_by_account = {}
_publish_locks_guard = _pub_threading.Lock()


def _get_account_publish_lock(acc_key: str):
    with _publish_locks_guard:
        lk = _publish_locks_by_account.get(acc_key)
        if lk is None:
            lk = _pub_threading.Lock()
            _publish_locks_by_account[acc_key] = lk
        return lk

def publish_reply(body):
    """
    人工在工作台点击「确认发布」后执行。
    1. 官方规范最终安全审查（一票否决违规词）
    2. 记录人工反馈与学习画像
    3. 调用 Playwright 脚本执行针对该用户的真实自动发布
    4. 更新 candidate 状态与统计，并返回结果
    """
    item = body.get("item") or {}
    reply_text = (body.get("reply_text") or "").strip()
    if not reply_text:
        reply_text = (item.get("draft_reply") or "").strip()
    if not reply_text:
        return {"success": False, "error": "回复内容为空，无法发布"}
    if _is_hard_blocked_reply(item):
        return {"success": False, "error": "该条已被硬拦截（广告/代运营或不允许回复），不能发布。"}

    # 官方规范最终安全审查（一票否决水闸）
    source_type = str(item.get("source_type") or "评论/通知")
    banned_leads = ["微信", "微信号", "加微", "加v", "加V", "vx", "VX", "wx", "WX", "V信", "电话", "手机号", "手机", "致电", "联系方式", "留个方式", "留方式", "加我", "扫码"]
    banned_extreme = ["最高", "最低", "第一", "绝无仅有", "国家级", "顶级", "独家", "绝对", "百分百", "100%", "稳赚", "包赚", "保本", "暴利"]
    banned_false = ["已发私信", "已发您", "已私信您", "已经发您", "已经私信", "私信发您了", "已私发", "红线图已发右上角", "发在私信里了", "资料已发"]
    if "嘛" in reply_text:
        return {"success": False, "error": "口癖拦截：回复内容包含'嘛'字，请修改为干脆利落的口语表达。"}
    if "老师" in reply_text:
        return {"success": False, "error": "称谓拦截：我们一般称客户为'老板'，请将'老师'修改为'老板'。"}
    
    if "评论" in source_type:
        found = [w for w in banned_leads if w in reply_text]
        if found:
            return {"success": False, "error": f"触发官方平台公开区引流违规红线，禁止包含敏感词: {found}。请修改为引导'直接私信我！'"}
        import re
        if re.search(r"1[3-9]\d{9}", reply_text):
            return {"success": False, "error": "触发官方平台违规红线：公开评论严禁包含手机号码！"}
            
    found_ext = [w for w in banned_extreme if w in reply_text]
    if found_ext:
        return {"success": False, "error": f"触发广告法违规极限词拦截: {found_ext}"}
        
    found_fl = [w for w in banned_false if w in reply_text]
    if found_fl:
        return {"success": False, "error": f"触发真实性红线拦截：尚未真正发送私信前，严禁谎称已发送: {found_fl}"}

    human_basis = (body.get("human_basis") or "人工确认直接发布").strip()

    # 1. 保存学习画像
    try:
        submit_reply_feedback({
            "item": item,
            "human_reply": reply_text,
            "human_basis": human_basis
        })
    except Exception as e:
        print(f"⚠️ 记录学习画像波动: {e}")

    # 2. 调用单条发布脚本（微信桌面客户端使用专属具身驱动执行器）
    target_platform = item.get("platform", "抖音")
    if target_platform in ("微信", "微信客户端", "微信桌面端"):
        script_path = Path("/path/to/home/csMVP/agri_studio/scripts/send_single_wechat_desktop.py")
    else:
        script_path = Path("/path/to/home/csMVP/agri_studio/scripts/send_single_reply.py")
    if not script_path.exists():
        return {"success": False, "error": f"发布脚本不存在: {script_path}"}

    payload = {
        "platform": item.get("platform", "抖音"),
        "account": str(item.get("account") or "1"),
        "source_type": item.get("source_type", "私信"),
        "nickname": item.get("nickname", ""),
        "message": item.get("message", ""),
        "reply_text": reply_text,
        "candidate_key": item.get("candidate_key", ""),
        "video_title": item.get("video_title") or "",
        "raw_text": item.get("raw_text") or "",
        "context_text": item.get("context_text") or "",
    }

    # 账号级互斥锁 + 防风控安全间隔抖动：防止同一账号连续点击多条时后一条启动清理掉前一条的 Chrome 窗口
    acc_key = f"{item.get('platform', '抖音')}_{str(item.get('account') or '1')}"
    acc_lock = _get_account_publish_lock(acc_key)

    import tempfile
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as tf:
        json.dump(payload, tf, ensure_ascii=False)
        temp_file = tf.name

    try:
        with acc_lock:
            last_pub = _last_publish_time_by_account.get(acc_key, 0)
            now_time = time.time()
            elapsed = now_time - last_pub
            if elapsed < 3.0:
                sleep_needed = (3.0 - elapsed) + random.uniform(0.5, 1.5)
                print(f"🛡️ [账号防风控] 账号 {acc_key} 两次发布间隔过近（{elapsed:.1f}s），自动施加安全抖动延迟 {sleep_needed:.2f}s...")
                time.sleep(sleep_needed)

            py_exe = resolve_python314()
            # 私信列表常要几十秒才加载完，评论还要切作品、滚动查找，85 秒不够
            res = subprocess.run([py_exe, str(script_path), temp_file], capture_output=True, text=True, timeout=200)
            _last_publish_time_by_account[acc_key] = time.time()
        stdout = (res.stdout or "").strip()
        stderr = (res.stderr or "").strip()

        # 落盘每一次人工确认发布的详细日志便于审计排查
        try:
            pub_log = Path("/path/to/home/csMVP/agri_studio/manual_publish.log")
            with open(pub_log, "a", encoding="utf-8") as lf:
                ts_now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                lf.write(f"\n=== [{ts_now}] {payload.get('platform')} | {payload.get('nickname')} | rc={res.returncode} ===\n")
                if stdout:
                    lf.write(f"[STDOUT]\n{stdout}\n")
                if stderr:
                    lf.write(f"[STDERR]\n{stderr}\n")
        except Exception:
            pass

        result_data = None
        for line in reversed(stdout.splitlines()):
            line_s = line.strip()
            if line_s.startswith("{") and line_s.endswith("}"):
                try:
                    parsed = json.loads(line_s)
                    if isinstance(parsed, dict) and "success" in parsed:
                        result_data = parsed
                        break
                except Exception:
                    continue

        if not result_data:
            err_tail = stderr.splitlines()[-1] if stderr.splitlines() else (stdout.splitlines()[-1] if stdout.splitlines() else f"子进程退出码 {res.returncode}")
            result_data = {
                "success": False,
                "output": stdout,
                "error": err_tail or "浏览器自动化执行中断，请重试"
            }
        elif not result_data.get("success") and not result_data.get("error"):
            err_tail = stderr.splitlines()[-1] if stderr.splitlines() else (stdout.splitlines()[-1] if stdout.splitlines() else "未能完成页面交互")
            result_data["error"] = err_tail

        if result_data.get("success"):
            mark_reply_status(item.get("candidate_key"), item)
            mark_candidate_sent(item.get("candidate_key"), item=item, reply_text=reply_text)
            now_dt = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            result_data["replied_at"] = now_dt

        return result_data
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "发布操作超时（200秒），请重试"}
    except Exception as e:
        return {"success": False, "error": f"发布异常: {e}"}
    finally:
        try:
            os.unlink(temp_file)
        except Exception:
            pass

def analyze_guard_events(state):
    events = list(state.get("events") or [])
    recent = events[-30:]
    reason_counts = {}
    account_counts = {}
    for event in recent:
        reason = str(event.get("reason") or "未知异常").splitlines()[0]
        reason_counts[reason] = reason_counts.get(reason, 0) + 1
        account = str(event.get("account") or "-")
        account_counts[account] = account_counts.get(account, 0) + 1
    if not recent:
        return {
            "summary": "暂无异常样本，系统保持当前策略。",
            "root_cause": "无",
            "optimization": "继续观察自动化入口稳定性。",
        }

    top_reason = max(reason_counts, key=reason_counts.get)
    top_account = max(account_counts, key=account_counts.get)
    if "私信浮窗未打开" in top_reason:
        root = "私信入口或浮窗打开失败，常见原因是页面加载慢、入口位置变化、账号登录态/网络波动。"
        opt = "已优化为过期暂停自动解除；后续巡检应优先重试入口文字和图标区域，并把私信巡检失败与评论巡检解耦。"
    elif "通知浮窗未打开" in top_reason or "未能点击通知入口" in top_reason:
        root = "通知入口定位不稳定或页面未完成加载，导致评论/通知浮窗无法打开。"
        opt = "建议继续强化入口定位：文字、图标、可见浮窗校验三段式重试；失败只暂停对应入口，不暂停整个账号。"
    elif "Timeout" in top_reason or "ERR_NETWORK" in top_reason:
        root = "页面网络加载超时或网络切换，属于运行环境波动。"
        opt = "建议加入短等待后重载页面、保留账号状态并延后重试，避免直接累计为严重失败。"
    else:
        root = f"最近异常集中在：{top_reason}"
        opt = "已保留最近事件用于观察；后续可把相同异常归类到专门恢复动作。"
    return {
        "summary": f"最近 {len(recent)} 条事件中，账号 {top_account} 出现较多；高频原因 {reason_counts[top_reason]} 次。",
        "root_cause": root,
        "optimization": opt,
    }

def get_wechat_guard_accounts(default_limits):
    names = load_account_names("视频号")
    log_text = tail_text_file(WECHAT_SCHEDULER_LOG, 2000)
    today = time.strftime("%Y-%m-%d")
    this_hour = time.strftime("%Y-%m-%d %H")
    wechat_hourly_limit = int(os.getenv("WECHAT_REPLY_HOURLY_LIMIT", "4"))
    wechat_daily_limit = int(os.getenv("WECHAT_REPLY_DAILY_LIMIT", "15"))
    accounts = []
    for account_id in ["1", "2", "3"]:
        account_lines = [
            line for line in log_text.splitlines()
            if f"[Acc {account_id}]" in line or f"视频号账号 {account_id}" in line
        ]
        today_lines = [line for line in account_lines if today in line[:32]]
        source_lines = today_lines or account_lines[-20:]
        recent_text = "\n".join(source_lines)
        running = bool(find_processes_containing("wechat_channels_bot.py", f" {account_id}"))
        # 仅统计最后一次成功完成巡检之后的未恢复致命失败，避免把探测可选节点时的常规 bbox 提示误判为账号连续异常
        last_success_idx = -1
        for idx, line in enumerate(source_lines):
            if "本轮巡检成功完成" in line or "Finished all video tasks" in line:
                last_success_idx = idx
        trailing_lines = source_lines[last_success_idx + 1:] if last_success_idx >= 0 else source_lines
        trailing_text = "\n".join(trailing_lines)
        fatal_failures = (
            trailing_text.count("本轮巡检失败")
            + trailing_text.count("发送回复失败")
            + trailing_text.count("Automation encountered an error")
        )
        day_sent = sum("成功回复用户" in line or "成功发送消息回复给用户" in line for line in today_lines)
        hour_sent = sum(("成功回复用户" in line or "成功发送消息回复给用户" in line) and this_hour in line[:15] for line in today_lines)
        if running:
            status = "running"
        elif fatal_failures > 0:
            status = "warning"
        else:
            status = "healthy"
        last_error = ""
        for line in reversed(trailing_lines):
            if "本轮巡检失败" in line or "发送回复失败" in line or "Automation encountered an error" in line:
                last_error = re.sub(r"^\[[^\]]+\](?:\[Acc \d+\])?\s*", "", line).strip()
                break
        accounts.append({
            "platform": "视频号",
            "account": account_id,
            "account_name": names.get(account_id, f"视频号账号 {account_id}"),
            "display_account": f"视频号{account_id}（{names.get(account_id, '-')}）",
            "status": status,
            "day_sent": day_sent,
            "hour_sent": hour_sent,
            "consecutive_failures": fatal_failures,
            "suspended_until": "-",
            "last_error": last_error or "-",
            "last_error_at": today if last_error and today_lines else "",
            "last_send_at": "",
            "hourly_limit": wechat_hourly_limit,
            "daily_limit": wechat_daily_limit,
        })
    return accounts

def get_reply_guard_health():
    """读取抖音与视频号回复风控健康状态。"""
    default_limits = {
        "hourly_limit": int(os.getenv("DOUYIN_REPLY_HOURLY_LIMIT", "6")),
        "daily_limit": int(os.getenv("DOUYIN_REPLY_DAILY_LIMIT", "24")),
        "customer_cooldown_minutes": int(os.getenv("DOUYIN_REPLY_CUSTOMER_COOLDOWN", "2700")) // 60,
        "max_consecutive_failures": int(os.getenv("DOUYIN_REPLY_MAX_FAILURES", "3")),
    }
    state = {"accounts": {}, "customers": {}, "events": []}
    if GUARD_STATE_FILE.exists():
        try:
            with open(GUARD_STATE_FILE, "r", encoding="utf-8") as f:
                raw = json.load(f)
                if isinstance(raw, dict):
                    state.update(raw)
        except Exception as e:
            print(f"Error parsing reply guard state: {e}")

    changed = False
    accounts = []
    douyin_names = load_account_names("抖音")
    for account_id in ["1", "2", "3"]:
        acc = (state.get("accounts") or {}).get(account_id, {})
        suspended_until = acc.get("suspended_until", "")
        status = acc.get("status") or "healthy"
        suspension_active = False
        if suspended_until:
            try:
                if time.strptime(suspended_until[:19], "%Y-%m-%dT%H:%M:%S") > time.localtime():
                    status = "suspended"
                    suspension_active = True
                else:
                    suspended_until = ""
                    if status == "suspended":
                        status = "healthy"
                    acc["suspended_until"] = ""
                    acc["status"] = status
                    acc["consecutive_failures"] = 0
                    changed = True
            except:
                pass
        if not suspension_active and status == "suspended":
            status = "healthy"
            acc["status"] = status
            acc["suspended_until"] = ""
            acc["consecutive_failures"] = 0
            suspended_until = ""
            changed = True
        # 历史 blocked 状态在失败计数已清零、且没有有效暂停期限时属于僵尸熔断。
        # 自动恢复健康，避免账号永久停摆；真实连续失败仍由 max_consecutive_failures 拦截。
        failure_count = int(acc.get("consecutive_failures", 0) or 0)
        if (
            not suspension_active
            and status == "blocked"
            and failure_count < default_limits["max_consecutive_failures"]
        ):
            status = "healthy"
            acc["status"] = status
            acc["last_error"] = ""
            changed = True
        accounts.append({
            "platform": "抖音",
            "account": account_id,
            "account_name": douyin_names.get(account_id, f"抖音账号 {account_id}"),
            "display_account": f"抖音{account_id}（{douyin_names.get(account_id, '-')}）",
            "status": status,
            "day_sent": acc.get("day_sent", 0),
            "hour_sent": acc.get("hour_sent", 0),
            "consecutive_failures": acc.get("consecutive_failures", 0),
            "suspended_until": suspended_until or "-",
            "last_error": acc.get("last_error", ""),
            "last_send_at": acc.get("last_send_at", ""),
            "hourly_limit": default_limits["hourly_limit"],
            "daily_limit": default_limits["daily_limit"],
        })
        latest_event_at = ""
        if str(acc.get("last_error") or "").strip():
            for event in reversed(list(state.get("events") or [])):
                if str(event.get("account") or "") == account_id:
                    latest_event_at = str(event.get("timestamp") or "")
                    break
        accounts[-1]["last_error_at"] = latest_event_at

    accounts.extend(get_wechat_guard_accounts(default_limits))

    if changed:
        try:
            GUARD_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(GUARD_STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"Error writing reply guard state: {e}")

    events = list(state.get("events") or [])[-5:]
    events.reverse()
    analysis = analyze_guard_events(state)
    newest = str((events[0] or {}).get("timestamp") or "") if events else ""
    stale = True
    if newest:
        try:
            event_at = datetime.datetime.strptime(newest[:19], "%Y-%m-%dT%H:%M:%S")
            stale = (datetime.datetime.now() - event_at).total_seconds() > 86400
        except Exception:
            stale = True
    analysis["stale"] = stale
    analysis["newest_event_at"] = newest
    if stale and newest:
        analysis["summary"] = f"最近一条事件停在 {newest[:19]}，不是本轮新异常。" + str(analysis.get("summary") or "")
    return {
        "limits": default_limits,
        "accounts": accounts,
        "events": events,
        "analysis": analysis,
        "tracked_customers": len(state.get("customers") or {}),
    }

NON_LEAD_CUSTOMER_TYPES = ("广告/代运营", "同行/中介", "推广/供应商")


def _non_lead_contacts(cand_rows=None):
    """推销/广告/同行留下的号码：账本里手动移出过、候选里点过忽略、或被判为推销的。"""
    bad = set()
    try:
        scripts_dir = str(LEADS_FILE.parent)
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import contact_extract as _ce
        import reply_classify as _rc
        for ledger in LEADS_FILE.parent.glob("leads_removed_*.jsonl"):
            _p, _w = _ce.ledger_known_contacts(ledger)
            bad |= _p | _w
        if cand_rows is None:
            cand_rows = []
            if CANDIDATES_FILE.exists():
                with open(CANDIDATES_FILE, "r", encoding="utf-8") as f:
                    for line in f:
                        if '"phones"' not in line and '"wechat_ids"' not in line:
                            continue
                        try:
                            cand_rows.append(json.loads(line))
                        except Exception:
                            continue
        for row in cand_rows:
            if (row.get("ignored") or row.get("customer_type") in NON_LEAD_CUSTOMER_TYPES
                    or _rc.is_promo_message(str(row.get("message") or ""))):
                bad |= {str(x).strip() for x in row.get("phones") or []}
                bad |= {str(x).strip().lower() for x in row.get("wechat_ids") or []}
    except Exception as e:
        print(f"推销号码名单计算失败: {e}")
    return bad


def _is_non_lead_profile(profile, bad_contacts):
    if profile.get("customer_type") in NON_LEAD_CUSTOMER_TYPES:
        return True
    try:
        import reply_classify as _rc
        if _rc.is_promo_message(str(profile.get("last_message") or "")):
            return True
    except Exception:
        pass
    contacts = {str(x).strip() for x in profile.get("phones") or []} | {str(x).strip().lower() for x in profile.get("wechat_ids") or []}
    return bool(contacts) and contacts <= bad_contacts


def get_customer_profiles(limit=100):
    """获取抖音客户档案。"""
    if not CUSTOMER_PROFILES_FILE.exists():
        return []

    try:
        with open(CUSTOMER_PROFILES_FILE, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except Exception as e:
        print(f"Error parsing customer profiles: {e}")
        return []

    # Pre-load chat history mapping: (account, nickname) -> list of private message records
    history_map = {}
    latest_meta = {}
    if CHAT_HISTORY_FILE.exists():
        try:
            with open(CHAT_HISTORY_FILE, "r", encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        row = json.loads(line)
                    except:
                        continue
                    if row.get("source_type") != "私信":
                        continue
                    account = str(row.get("account", ""))
                    nickname = row.get("nickname", "")
                    # 「陌生人消息」是抖音把多个陌生人折叠在一起的占位名，按它聚合会把不同的人串成一份
                    if not nickname or nickname in ("陌生人消息", "陌生人私信", "未知用户", "系统消息"):
                        continue
                    key = (account, nickname)
                    if key not in history_map:
                        history_map[key] = []
                    record = {
                        "timestamp": row.get("timestamp", ""),
                        "direction": row.get("direction", "incoming"),
                        "message": row.get("message", ""),
                        "raw_text": row.get("raw_text", ""),
                        "draft_reply": row.get("draft_reply", ""),
                        "sent": bool(row.get("sent")),
                    }
                    history_map[key].append(record)
                    prev = latest_meta.get(key)
                    if prev and str(prev.get("timestamp") or "") > str(record["timestamp"] or ""):
                        continue
                    decision = row.get("decision") if isinstance(row.get("decision"), dict) else {}
                    if not decision and isinstance(row.get("decision"), str) and row.get("decision", "").startswith("{"):
                        try:
                            import ast
                            parsed = ast.literal_eval(row.get("decision"))
                            decision = parsed if isinstance(parsed, dict) else {}
                        except Exception:
                            decision = {}
                    latest_meta[key] = {
                        "timestamp": record["timestamp"],
                        "message": record["message"],
                        "phones": row.get("phones") or [],
                        "wechat_ids": row.get("wechat_ids") or [],
                        "intent_level": str(decision.get("intent_level") or ""),
                        "customer_type": str(decision.get("customer_type") or "待判断"),
                    }
        except Exception as e:
            print(f"Error building chat history map: {e}")

    def backfill_private_records(profile):
        records = list(profile.get("conversation_records") or [])
        if records:
            return records
        account = str(profile.get("account", ""))
        nickname = profile.get("nickname", "")
        key = (account, nickname)
        records = list(history_map.get(key, []))
        records.sort(key=lambda r: r.get("timestamp", ""))
        return records[-80:]

    profiles = []
    bad_contacts = _non_lead_contacts()
    for profile in (raw or {}).values():
        has_contact = bool(profile.get("phones") or profile.get("wechat_ids"))
        is_high_intent = profile.get("intent_level") in ["高", "中"] or int(profile.get("message_count", 0)) >= 2
        # 展示已留资客户，以及高意向/多轮互动的活跃潜客
        if not has_contact and not is_high_intent:
            continue
        conversation_records = backfill_private_records(profile)
        profiles.append({
            "id": profile.get("id", ""),
            "last_seen_at": profile.get("last_seen_at", profile.get("created_at", "-")),
            "account": profile.get("account", "-"),
            "nickname": profile.get("nickname", "未知用户"),
            "status": "推广/不跟进" if _is_non_lead_profile(profile, bad_contacts) else (
                f"人工跟进：{(profile.get('manual_followup') or {}).get('status')}"
                if (profile.get("manual_followup") or {}).get("status") else profile.get("status", "待判断")
            ),
            "manual_followup": profile.get("manual_followup") or {},
            "manual_followup_log": profile.get("manual_followup_log") or [],
            "customer_type": profile.get("customer_type", "待判断"),
            "resource_category": profile.get("resource_category", "待判断"),
            "intent_level": profile.get("intent_level", "低"),
            "missing_fields": profile.get("missing_fields", []),
            "collection_progress": profile.get("collection_progress", {}),
            "collected_fields": profile.get("collected_fields", []),
            "pending_fields": profile.get("pending_fields", []),
            "collection_completion_percent": profile.get("collection_completion_percent", 0),
            "reply_strategy": profile.get("reply_strategy", {}),
            "strategy_stage": profile.get("strategy_stage", ""),
            "strategy_reason": profile.get("strategy_reason", ""),
            "priority_fields": profile.get("priority_fields", []),
            "professional_angle": profile.get("professional_angle", ""),
            "next_action": profile.get("next_action", ""),
            "intents": profile.get("intents", []),
            "phones": profile.get("phones", []),
            "wechat_ids": profile.get("wechat_ids", []),
            "channels": profile.get("channels", []),
            "message_count": profile.get("message_count", 0),
            "conversation_records": conversation_records,
            "conversation_count": len(conversation_records),
            "last_message": profile.get("last_message", ""),
            "summary": profile.get("summary", ""),
        })

    seen_profiles = {(str(profile.get("account")), profile.get("nickname")) for profile in profiles}
    for profile in profiles:
        meta = latest_meta.get((str(profile.get("account")), profile.get("nickname")))
        if not meta:
            continue
        if str(meta.get("timestamp") or "") > str(profile.get("last_seen_at") or ""):
            profile["last_seen_at"] = meta.get("timestamp") or profile.get("last_seen_at")
            if meta.get("message"):
                profile["last_message"] = meta["message"]
            profile["from_chat"] = True

    today_text = time.strftime("%Y-%m-%d")
    for key, meta in latest_meta.items():
        if key in seen_profiles:
            continue
        if not str(meta.get("timestamp") or "").startswith(today_text):
            continue
        if meta.get("intent_level") not in {"高", "中"} and not meta.get("phones") and not meta.get("wechat_ids"):
            continue
        account, nickname = key
        records = list(history_map.get(key) or [])
        records.sort(key=lambda r: r.get("timestamp", ""))
        profiles.append({
            "id": "",
            "last_seen_at": meta.get("timestamp") or today_text,
            "account": account,
            "nickname": nickname,
            "status": "今日互动未入档",
            "customer_type": meta.get("customer_type") or "待判断",
            "resource_category": "待判断",
            "intent_level": meta.get("intent_level") or "低",
            "missing_fields": [],
            "collection_progress": {},
            "collected_fields": [],
            "pending_fields": [],
            "collection_completion_percent": 0,
            "reply_strategy": {},
            "strategy_stage": "",
            "strategy_reason": "",
            "priority_fields": [],
            "professional_angle": "",
            "next_action": "人工确认",
            "intents": [],
            "phones": meta.get("phones") or [],
            "wechat_ids": meta.get("wechat_ids") or [],
            "channels": [],
            "message_count": len(records),
            "conversation_records": records[-80:],
            "conversation_count": len(records[-80:]),
            "last_message": meta.get("message") or "",
            "summary": "",
            "from_chat": True,
        })

    profiles.sort(key=lambda x: x.get("last_seen_at", ""), reverse=True)
    return profiles[:limit]

def get_old_leads(file_path, limit=100):
    """兼容旧的商机格式"""
    leads = []
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            for line in f:
                if not line.strip(): continue
                data = json.loads(line)
                intent = f"[{data.get('intent', '土地流转')}] {data.get('location', '')} {data.get('area', '')} {data.get('price', '')}".strip()
                leads.append({
                    "time": data.get("timestamp", "-"),
                    "platform": data.get("platform", "微信/外部"),
                    "account": "-",
                    "source_type": data.get("intent", "土地流转"),
                    "nickname": data.get("nickname", "未知用户"),
                    "phone": data.get("phone", "-"),
                    "wechat": "-",
                    "message": intent,
                    "customer_message": intent,
                    "intent": intent
                })
    except Exception as e:
        print(f"Error parsing old leads: {e}")
    
    leads.reverse()
    return leads[:limit]

def export_leads():
    """导出商机为 Excel (.xlsx)"""
    return export_unified_leads(platform_filter="douyin")

WECHAT_ADDED_HIDE_DAYS = 3  # 标记「已加微信」满 3 天后，商机账本不再显示


def _parse_lead_time(value):
    text = str(value or "").strip().replace("T", " ")[:19]
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(text[:len(datetime.datetime.now().strftime(fmt))], fmt)
        except Exception:
            continue
    return None


def _lead_sort_ts(value):
    dt = _parse_lead_time(value)
    if dt is not None:
        return dt.timestamp()
    return 0.0


_VALID_CN_MOBILE_RE = re.compile(r"^1(?:3\d|4[5-9]|5[0-35-9]|6[2567]|7[0-8]|8\d|9[0-35-9])\d{8}$")
_VALID_WECHAT_ID_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_\-]{5,19}$")


def _same_lead_timestamp(ts_a, ts_b):
    a = str(ts_a or "").strip().replace("T", " ")
    b = str(ts_b or "").strip().replace("T", " ")
    if not a and b == "-":
        return True
    return a == b


def mark_wechat_added(timestamp, wechat_added=True, lead_id=None, nickname=None):
    """标记商机是否已添加微信；记下标记时间，满 WECHAT_ADDED_HIDE_DAYS 天后自动隐藏"""
    if not LEADS_FILE.exists():
        return {"success": False, "error": "商机文件不存在"}
        
    temp_file = LEADS_FILE.with_suffix(".tmp")
    found = False
    try:
        with open(LEADS_FILE, "r", encoding="utf-8") as f_in, \
             open(temp_file, "w", encoding="utf-8") as f_out:
            for line in f_in:
                if not line.strip():
                    f_out.write(line)
                    continue
                try:
                    data = json.loads(line)
                    row_time = data.get("timestamp") or data.get("time")
                    if lead_id and lead_id != "-":
                        hit = data.get("id") == lead_id
                    else:
                        hit = _same_lead_timestamp(row_time, timestamp) and (not nickname or nickname in {
                            re.sub(r"['\"\\\n\r]", "", str(v or ""))
                            for v in (data.get("nickname"), _normalize_session_nickname(data.get("nickname", "")))
                        })
                    if hit:
                        data["wechat_added"] = wechat_added
                        if wechat_added:
                            data["wechat_added_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        else:
                            data.pop("wechat_added_at", None)
                        found = True
                    f_out.write(json.dumps(data, ensure_ascii=False) + "\n")
                except Exception as e:
                    f_out.write(line)
        if found:
            temp_file.replace(LEADS_FILE)
            return {"success": True}
        else:
            if temp_file.exists():
                temp_file.unlink()
            return {"success": False, "error": f"找不到时间戳为 {timestamp} 的商机记录"}
    except Exception as e:
        if temp_file.exists():
            temp_file.unlink()
        return {"success": False, "error": str(e)}

FOLLOWUP_RESULTS = (
    "已打电话", "未接通", "已私信回复", "已加微信",
    "已约看地/面谈", "已报价/发资料", "已成交", "无意向/空号",
)
FOLLOWUP_CLOSED = {"已成交", "无意向/空号"}
# 这些结果满 WECHAT_ADDED_HIDE_DAYS 天后账本不再显示（导出 Excel 仍保留）
FOLLOWUP_HIDE_AFTER = FOLLOWUP_CLOSED | {"已加微信"}


def _lead_contacts(row):
    phones = [str(x).strip() for x in (row.get("phones") or ([row.get("phone")] if row.get("phone") else [])) if str(x or "").strip()]
    wechats = [str(x).strip() for x in (row.get("wechat_ids") or ([row.get("wechat")] if row.get("wechat") else [])) if str(x or "").strip()]
    return phones, wechats


def _apply_followup(data, entry):
    """把一次跟进写到账本行里，并刷新当前状态。"""
    data.setdefault("followups", []).append(entry)
    _refresh_followup_state(data)


def _refresh_followup_state(data):
    logs = data.get("followups") or []
    last = logs[-1] if logs else None
    if not last:
        for k in ("followup_status", "followup_at", "next_followup_date", "followup_note"):
            data.pop(k, None)
        return
    # 若最近一条是纯备注（未选结果），沿用最近一次非空结果，避免覆盖已有跟进状态
    data["followup_status"] = next((x.get("result", "") for x in reversed(logs) if x.get("result")), "")
    data["followup_at"] = last.get("at", "")
    data["next_followup_date"] = last.get("next_date", "")
    data["followup_note"] = last.get("note", "")
    # 与原「已加微信」字段保持兼容
    added = next((x for x in logs if x.get("result") == "已加微信"), None)
    if added:
        data["wechat_added"] = True
        data["wechat_added_at"] = data.get("wechat_added_at") or added.get("at", "")


def _sync_profile_followup(phones, wechats, account, nickname, data):
    """把人工跟进结果同步到客户档案，回复机器人据此知道已经聊到哪一步。"""
    if not CUSTOMER_PROFILES_FILE.exists():
        return False
    try:
        profiles = json.loads(CUSTOMER_PROFILES_FILE.read_text(encoding="utf-8"))
    except Exception:
        return False
    if not isinstance(profiles, dict):
        return False
    keys = [f"phone:{p}" for p in phones] + [f"wechat:{w}" for w in wechats]
    hit = next((k for k in keys if k in profiles), None)
    if not hit:
        nick = _normalize_session_nickname(nickname or "")
        for k, p in profiles.items():
            if (set(p.get("phones") or []) & set(phones)) or (set(p.get("wechat_ids") or []) & set(wechats)):
                hit = k
                break
            if nick and str(p.get("account", "")) == str(account or "") and p.get("nickname") == nick:
                hit = k
    if not hit:
        return False
    prof = profiles[hit]
    logs = data.get("followups") or []
    prof["manual_followup_log"] = logs[-20:]
    if logs:
        last = logs[-1]
        prof["manual_followup"] = {
            "status": data.get("followup_status", "") or last.get("result", ""),
            "note": last.get("note", ""),
            "at": last.get("at", ""),
            "next_date": last.get("next_date", ""),
        }
    else:
        prof.pop("manual_followup", None)
    tmp = CUSTOMER_PROFILES_FILE.with_suffix(".followup.tmp")
    tmp.write_text(json.dumps(profiles, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(CUSTOMER_PROFILES_FILE)
    return True


def _rewrite_leads(match_fn, update_fn):
    """逐行改写账本；返回被命中的那一行（改写后）。"""
    if not LEADS_FILE.exists():
        return None
    temp_file = LEADS_FILE.with_suffix(".tmp")
    hit_row = None
    with open(LEADS_FILE, "r", encoding="utf-8") as f_in, open(temp_file, "w", encoding="utf-8") as f_out:
        for line in f_in:
            if not line.strip():
                f_out.write(line)
                continue
            try:
                data = json.loads(line)
            except Exception:
                f_out.write(line)
                continue
            if hit_row is None and match_fn(data):
                update_fn(data)
                hit_row = data
            f_out.write(json.dumps(data, ensure_ascii=False) + "\n")
    if hit_row is not None:
        temp_file.replace(LEADS_FILE)
    elif temp_file.exists():
        temp_file.unlink()
    return hit_row


def _lead_matcher(lead_id, timestamp, nickname):
    def match(data):
        if lead_id and lead_id != "-":
            return data.get("id") == lead_id
        row_time = data.get("timestamp") or data.get("time") or ""
        ts_ok = _same_lead_timestamp(row_time, timestamp)
        return ts_ok and (not nickname or nickname in {
            re.sub(r"['\"\\\n\r]", "", str(v or ""))
            for v in (data.get("nickname"), _normalize_session_nickname(data.get("nickname", "")))
        })
    return match


def add_lead_followup(lead_id=None, timestamp="", nickname="", result="", note="", next_date=""):
    """记录一次跟进。账本里没有的「待跟进」条目会先转入账本。"""
    result = str(result or "").strip()
    note = str(note or "").strip()[:300]
    next_date = str(next_date or "").strip()[:10]
    if result and result not in FOLLOWUP_RESULTS:
        return {"success": False, "error": f"不认识的跟进结果：{result}"}
    if next_date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", next_date):
        return {"success": False, "error": "下次跟进日期格式应为 YYYY-MM-DD"}
    if not result and not note and not next_date:
        return {"success": False, "error": "请至少选择跟进结果或填写备注"}
    if result in FOLLOWUP_CLOSED:
        next_date = ""
    entry = {
        "at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "result": result,
        "note": note,
        "next_date": next_date,
    }
    try:
        row = _rewrite_leads(_lead_matcher(lead_id, timestamp, nickname), lambda d: _apply_followup(d, entry))
        promoted = False
        if row is None:
            # 「待跟进」条目来自回复候选，先转入账本（历史候选可能没有 id，回退用时间戳+昵称匹配）
            cand = None
            matcher = _lead_matcher(lead_id, timestamp, nickname)
            if CANDIDATES_FILE.exists() and ((lead_id and lead_id != "-") or timestamp or nickname):
                with open(CANDIDATES_FILE, "r", encoding="utf-8") as f:
                    for line in f:
                        if not line.strip():
                            continue
                        try:
                            c = json.loads(line)
                        except Exception:
                            continue
                        if matcher(c) and (cand is None or c.get("phones") or c.get("wechat_ids")):
                            cand = c
            if not cand:
                return {"success": False, "error": "找不到这条商机"}
            phones, wechats = _lead_contacts(cand)
            row = {
                "id": cand.get("id") or f"cand_{int(time.time() * 1000)}",
                "timestamp": cand.get("timestamp") or entry["at"],
                "platform": cand.get("platform") or "抖音",
                "account": cand.get("account", "-"),
                "source_type": cand.get("source_type") or "私信",
                "nickname": cand.get("nickname") or "未知用户",
                "message": cand.get("message", ""),
                "phones": phones,
                "wechat_ids": wechats,
                "from_followup_candidate": True,
            }
            _apply_followup(row, entry)
            with open(LEADS_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            promoted = True
        phones, wechats = _lead_contacts(row)
        synced = _sync_profile_followup(phones, wechats, row.get("account"), row.get("nickname"), row)
        return {"success": True, "promoted": promoted, "profile_synced": synced, "status": row.get("followup_status")}
    except Exception as e:
        return {"success": False, "error": str(e)}


def undo_lead_followup(lead_id=None, timestamp="", nickname=""):
    """撤销最近一次跟进记录。"""
    def undo(d):
        logs = d.get("followups") or []
        if not logs:
            return
        removed = logs.pop()
        if removed.get("result") == "已加微信" and not any(x.get("result") == "已加微信" for x in logs):
            d["wechat_added"] = False
            d.pop("wechat_added_at", None)
        _refresh_followup_state(d)
    try:
        row = _rewrite_leads(_lead_matcher(lead_id, timestamp, nickname), undo)
        if row is None:
            return {"success": False, "error": "找不到这条商机"}
        phones, wechats = _lead_contacts(row)
        _sync_profile_followup(phones, wechats, row.get("account"), row.get("nickname"), row)
        return {"success": True, "status": row.get("followup_status", "")}
    except Exception as e:
        return {"success": False, "error": str(e)}


def open_leads_file():
    """打开商机文件"""
    if LEADS_FILE.exists():
        subprocess.Popen(["open", str(LEADS_FILE)])
        return True
    return False

def restart_browser():
    """清理 Chrome 进程以重置环境"""
    try:
        subprocess.run(["pkill", "-f", "Google Chrome.*chrome-profiles"], capture_output=True)
        subprocess.run(["pkill", "-f", "playwright"], capture_output=True)
        return True
    except:
        return False

def get_wechat_leads(limit=100):
    """获取微信商机列表（结合已录入和未录入）"""
    return get_unified_leads(platform_filter="wechat", limit=limit)

def export_wechat_leads():
    """导出微信商机为 Excel (.xlsx)"""
    return export_unified_leads(platform_filter="wechat")

def open_wechat_leads_folder():
    """打开微信线索所在文件夹（与导出目录一致）"""
    leads_dir = Path.home() / "leads"
    try:
        # 首次使用时目录可能还不存在，直接建好再打开，避免按钮「点了没反应」
        leads_dir.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["open", str(leads_dir)])
        return True
    except Exception as e:
        print(f"打开线索文件夹失败: {e}")
        return False

def get_wechat_mission_queue():
    """读取合规私域客服任务队列"""
    queue_path = Path.home() / ".openclaw" / "skills" / "wechat-auto" / "resources" / "MISSION_QUEUE.json"
    if not queue_path.exists():
        queue_path.parent.mkdir(parents=True, exist_ok=True)
        with open(queue_path, "w", encoding="utf-8") as f:
            json.dump([], f)
    try:
        with open(queue_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        return []

def _normalize_wechat_mission(item, index=0):
    """标准化授权客服任务。旧字段会保留，但执行端只信任合规字段。

    注意：approved + autopilot_enabled 的组合意味着「无人值守直接给农户发消息」，
    不能由新建任务的默认值一步到位。未显式声明审批人的任务一律降级为 pending_review。
    """
    target = str(item.get("target") or "").strip()
    goal = str(item.get("goal") or "").strip()
    approval_status = str(item.get("approval_status") or "draft").strip() or "draft"
    allowed_status = {"draft", "pending_review", "approved", "rejected"}
    if approval_status not in allowed_status:
        approval_status = "draft"
    # 用 `or ""` 而不是 dict 默认值：None/0/False 经 str() 会变成 "None"/"0"/"False"，
    # 那样非空字符串会被当成有效审批人署名，直接绕过下面的降级闸。
    approved_by = str(item.get("approved_by") or "").strip()
    approved_at = str(item.get("approved_at") or "").strip()
    # 审批留痕闸：声称 approved 但没有审批人署名 → 降级为待复核，
    # 阻断「前端硬编码 approved 即自动过审」的绕过路径。
    if approval_status == "approved" and not approved_by:
        approval_status = "pending_review"
    autopilot_enabled = bool(item.get("autopilot_enabled", False))
    if approval_status != "approved":
        autopilot_enabled = False
    return {
        "target": target,
        "goal": goal,
        "task_type": str(item.get("task_type") or ("resource_collect" if goal.startswith("采集客户资源") else "ooda_chat")).strip(),
        "priority": int(item.get("priority", index + 1) or index + 1),
        "consent_source": str(item.get("consent_source") or "").strip(),
        "approval_status": approval_status,
        "approved_by": approved_by,
        "approved_at": approved_at,
        "do_not_contact": bool(item.get("do_not_contact", False)),
        "channel": item.get("channel") or "wechat",
        "autopilot_enabled": autopilot_enabled,
        "touch_type": str(item.get("touch_type") or "service_followup").strip(),
        "reply_mode": str(item.get("reply_mode") or "reactive_continuous").strip(),
        "template_id": str(item.get("template_id") or "").strip(),
        "max_touches_per_day": int(
            item.get(
                "max_touches_per_day",
                20 if str(item.get("reply_mode") or "reactive_continuous").strip() == "reactive_continuous" else 1,
            ) or (20 if str(item.get("reply_mode") or "reactive_continuous").strip() == "reactive_continuous" else 1)
        ),
        "cooldown_hours": int(
            item.get("cooldown_hours")
            if item.get("cooldown_hours") is not None
            else (0 if str(item.get("reply_mode") or "reactive_continuous").strip() == "reactive_continuous" else 24)
        ),
        "last_touch_at": str(item.get("last_touch_at") or "").strip(),
        "notes": item.get("notes") or "",
    }

def _validate_wechat_mission(item, index=0):
    errors = []
    row = index + 1
    allowed_touch_types = {"service_followup", "appointment_reminder", "document_request", "transactional_notice"}
    allowed_reply_modes = {"reactive_continuous", "proactive_followup"}
    allowed_consent_sources = {
        "inbound_inquiry",      # 老乡主动私信咨询
        "offline_signed",       # 线下见面/签约时留的联系方式
        "phone_verified",       # 电话中口头确认可加微信联系
        "referral_consented",   # 熟人转介并已征得同意
    }
    if not item.get("target"):
        errors.append(f"第 {row} 条缺少 target")
    if not item.get("goal"):
        errors.append(f"第 {row} 条缺少 goal")
    if not item.get("consent_source"):
        errors.append(f"第 {row} 条缺少 consent_source")
    elif item.get("consent_source") not in allowed_consent_sources:
        errors.append(
            f"第 {row} 条 consent_source「{item.get('consent_source')}」不是可追溯的授权来源，"
            f"只能是 {'/'.join(sorted(allowed_consent_sources))}"
        )
    if item.get("reply_mode") not in allowed_reply_modes:
        errors.append(f"第 {row} 条 reply_mode 只能是 reactive_continuous 或 proactive_followup")
    if item.get("approval_status") == "approved" and item.get("do_not_contact"):
        errors.append(f"第 {row} 条已标记 do_not_contact，不能设为 approved")
    if item.get("autopilot_enabled"):
        if item.get("approval_status") != "approved":
            errors.append(f"第 {row} 条开启 autopilot 前必须先 approved")
        if item.get("touch_type") not in allowed_touch_types:
            errors.append(f"第 {row} 条 touch_type 只能是合规服务触达类型")
        if not item.get("template_id"):
            errors.append(f"第 {row} 条开启 autopilot 时必须指定 template_id")
        if item.get("reply_mode") == "proactive_followup":
            if item.get("max_touches_per_day", 0) > 1:
                errors.append(f"第 {row} 条主动触达模式 max_touches_per_day 不能超过 1")
            if item.get("cooldown_hours", 0) < 24:
                errors.append(f"第 {row} 条主动触达模式 cooldown_hours 不能小于 24")
        else:
            if item.get("max_touches_per_day", 0) > 50:
                errors.append(f"第 {row} 条持续跟进模式 max_touches_per_day 不能超过 50")
            if item.get("cooldown_hours", 0) < 0:
                errors.append(f"第 {row} 条 cooldown_hours 不能为负数")
    return errors

def save_wechat_mission_queue(queue_list):
    """保存合规私域客服任务队列

    返回 {"success": bool, "errors": [...], "queue": [...]}，
    让前端能把具体哪一条哪个字段不合规回显给用户，而不是只给一句「保存失败」。
    """
    queue_path = Path.home() / ".openclaw" / "skills" / "wechat-auto" / "resources" / "MISSION_QUEUE.json"
    try:
        if not isinstance(queue_list, list):
            return {"success": False, "errors": ["队列必须是数组"], "queue": []}
        normalized = [_normalize_wechat_mission(item, idx) for idx, item in enumerate(queue_list)]
        errors = []
        for idx, item in enumerate(normalized):
            errors.extend(_validate_wechat_mission(item, idx))
        if errors:
            print("微信客服任务队列校验失败: " + "；".join(errors))
            return {"success": False, "errors": errors, "queue": normalized}
        queue_path.parent.mkdir(parents=True, exist_ok=True)
        with open(queue_path, "w", encoding="utf-8") as f:
            json.dump(normalized, f, ensure_ascii=False, indent=2)
        return {"success": True, "errors": [], "queue": normalized}
    except Exception as e:
        print(f"保存微信客服任务队列失败: {e}")
        return {"success": False, "errors": [f"保存异常: {e}"], "queue": []}

def reset_reply_guard():
    """重置所有账号的失败计数与锁定状态。"""
    if GUARD_STATE_FILE.exists():
        try:
            with open(GUARD_STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            if "accounts" in data:
                for acc_id in data["accounts"]:
                    data["accounts"][acc_id].update({
                        "status": "normal",
                        "consecutive_failures": 0,
                        "suspended_until": "",
                        "last_error": ""
                    })
            
            with open(GUARD_STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}
    return {"success": False, "error": "配置文件不存在"}


# =====================================================================
# 🍠 芋灵辉 · 物理 RPA 独占锁与状态机集中调度控制（P1 重构）
# =====================================================================

EXPOSURE_ROOT = Path.home() / "csMVP"
DOUYIN_EXPOSURE_DIR = EXPOSURE_ROOT / "douyin"
DOUYIN_EXPOSURE_STATUS_DIR = DOUYIN_EXPOSURE_DIR / "status"
DOUYIN_EXPOSURE_SCHEDULER = DOUYIN_EXPOSURE_DIR / "douyin_scheduler.py"
DOUYIN_EXPOSURE_PAUSE_FILE = Path("/tmp/csmvp_douyin_scheduler_paused")
DOUYIN_EXPOSURE_FORCE_FILE = Path("/tmp/csmvp_douyin_force_once")

CHANNELS_EXPOSURE_DIR = EXPOSURE_ROOT / "wechat_channels"
CHANNELS_EXPOSURE_STATUS_DIR = CHANNELS_EXPOSURE_DIR / "status"
CHANNELS_EXPOSURE_SCHEDULER = CHANNELS_EXPOSURE_DIR / "wechat_channels_scheduler.py"
CHANNELS_EXPOSURE_BOT = CHANNELS_EXPOSURE_DIR / "wechat_channels_embodied.py"
CHANNELS_EXPOSURE_LOG = CHANNELS_EXPOSURE_DIR / "wechat_channels.log"
CHANNELS_EXPOSURE_HEARTBEAT = CHANNELS_EXPOSURE_DIR / "scheduler_heartbeat.json"
CHANNELS_EXPOSURE_PAUSE_FILE = Path("/tmp/csmvp_wechat_channels_scheduler_paused")
CHANNELS_EXPOSURE_GLOBAL_LOCK = CHANNELS_EXPOSURE_DIR / "wechat_channels_global.lock"

VLM_VISION_SERVICE_SCRIPT = Path.home() / ".openclaw" / "vision_http_server.py"
VLM_VISION_SERVICE_LOG = CHANNELS_EXPOSURE_DIR / "vlm_vision_service.log"

SERIAL_MAIN_PAUSE_FILE = EXPOSURE_ROOT / "serial_main" / "pause"
SERIAL_CHANNELS_EXPOSURE_GUARD = EXPOSURE_ROOT / "serial_main" / "paused_by_wechat_channels_exposure.json"
DOUYIN_LAUNCH_AGENT = Path.home() / "Library/LaunchAgents/com.csmvp.douyin.scheduler.plist"

SERIAL_SCHEDULER_SCRIPT = EXPOSURE_ROOT / "serial_main" / "serial_scheduler.py"


def is_serial_scheduler_running():
    """检测串行总调度是否在运行"""
    return bool(find_processes_containing("serial_scheduler.py"))


def is_any_reply_or_exposure_running(exclude_platform=None):
    """检测当前是否有其它独立物理自动化在运行，用来做互斥拦截。"""
    p_names = {
        "douyin_exposure": ["douyin_scheduler.py", "douyin_agri_bot.py"],
        "wechat_exposure": ["wechat_channels_scheduler.py", "wechat_channels_embodied.py"],
        "douyin_reply": ["douyin_reply_scheduler.py", "douyin_reply_bot.py"],
        "wechat_reply": ["wechat_channels_bot_scheduler.py", "wechat_channels_bot.py"],
        "wechat_patrol": ["patrol_reply_service.py", "test_v11_commercial_batch.py"]
    }
    
    for key, needles in p_names.items():
        if exclude_platform and exclude_platform == key:
            continue
        for needle in needles:
            if find_processes_containing(needle):
                return True, f"{key} ({needle})"
    return False, ""


def _disable_douyin_launch_agent():
    if not DOUYIN_LAUNCH_AGENT.exists():
        return
    try:
        subprocess.run(
            ["launchctl", "bootout", f"gui/{os.getuid()}", str(DOUYIN_LAUNCH_AGENT)],
            capture_output=True,
            text=True,
            timeout=8,
        )
    except:
        pass


def _exposure_write_stopped_local(path, platform, detail="已手动停止"):
    try:
        now_text = datetime.datetime.now().isoformat(timespec="seconds")
        payload = {
            "platform": platform,
            "pid": None,
            "state": "stopped",
            "detail": detail,
            "updated_at": now_text,
        }
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(path).with_suffix(Path(path).suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except Exception as e:
        print(f"写入停止状态失败 {path}: {e}")


def _start_background_script_local(script, cwd, log_path, extra_env=None, script_args=None):
    if not Path(script).exists():
        return {"success": False, "error": f"脚本不存在: {script}"}
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    Path(log_path).parent.mkdir(parents=True, exist_ok=True)

    py_exe = sys.executable
    # 【2026-08-02】只有抖音自动化脚本（曝光/回复/调度）才需要 python3.14。
    # 不能按「路径含 douyin」判断——douyin-creator-cn 目录下的采集脚本
    # (dashboard_scrapper.py / run_all_accounts.py) 路径也含 douyin，但依赖
    # miniconda 的 playwright，误用 3.14 会缺依赖崩溃。
    if Path(script).name.startswith(("douyin_scheduler", "douyin_reply", "douyin_exposure")):
        py_exe = resolve_python314()

    args = [py_exe, "-u", str(script)] + [str(arg) for arg in (script_args or [])]

    # 【辉哥硬要求】视频号/抖音的 Playwright 必须由「已授权录屏的终端.app」派生，
    # 而不是从 Hermes.app 派生。Hermes.app 是 adhoc 签名，每次升级 TCC 权限失效；
    # 终端.app 是 Apple 官方签名，权限一次授权永久有效。
    # 通过 osascript 让 Terminal 打开一个新窗口执行脚本，从而继承终端的录屏权限。
    script_str = str(script)
    is_screen_capture_task = any(k in script_str for k in ["wechat_channels", "douyin", "exposure", "reply", "vision_http_server", "vlm_vision", "demand_pool", "patrol", "wechat"])
    launch_via_terminal = is_screen_capture_task and os.getenv("HERMES_DISABLE_TERMINAL_LAUNCH") != "1"

    if launch_via_terminal:
        # 拼装 shell 命令：cd 到工作目录 → export 环境变量 → 跑 python → 日志重定向
        env_exports = " && ".join([f"export {shlex_quote_key(k)}={shlex_quote_val(v)}" for k, v in env.items() if k in _ENV_ALLOWLIST or k.startswith(("ARK_", "HERMES_", "WECHAT_", "DOUYIN_", "AGRI_", "PATH", "HOME"))])
        cmd_str = f"cd {shlex_quote_val(str(cwd))} && {env_exports} && {shlex_quote_val(py_exe)} -u {shlex_quote_val(str(script))}"
        if script_args:
            cmd_str += " " + " ".join(shlex_quote_val(str(a)) for a in script_args)
        cmd_str += f" >> {shlex_quote_val(str(log_path))} 2>&1"

        # 【重要】通过 .command 文件 + `open -a Terminal` 派生，而不是 osascript AppleEvent。
        # macOS TCC 有 responsible process attribution：AppleEvent 派生的子进程权限
        # 归因到发起者（Hermes.app），所以 osascript 方式依然会弹 Hermes 权限。
        # 用 open -a 是通过 LaunchServices → launchd 拉起 Terminal，Terminal 直接从
        # launchd 派生，跟 Hermes 完全脱离血统，权限归因到 Terminal.app。
        try:
            import tempfile
            script_dir = Path.home() / ".openclaw" / "terminal_launch"
            script_dir.mkdir(parents=True, exist_ok=True)
            try:
                script_dir.chmod(0o700)
            except Exception:
                pass

            # P1-6: 历史残留启动脚本定时清理（清理超过 2 小时的历史 .command）
            now_ts = time.time()
            for old_cmd in script_dir.glob("launch_*.command"):
                try:
                    if now_ts - old_cmd.stat().st_mtime > 7200:
                        old_cmd.unlink(missing_ok=True)
                except Exception:
                    pass

            launcher_path = script_dir / f"launch_{Path(script).stem}_{int(time.time())}.command"
            launcher_content = f"""#!/bin/bash
# 由 8899 服务生成的一次性启动脚本 - 让 Terminal 通过 launchd 派生 Playwright
# 从而继承终端的 TCC 录屏权限，与 Hermes.app 完全脱钩
# P1-6 安全防线：0o700 私有权限 + 退出自毁 (trap)
trap 'rm -f "$0"' EXIT INT TERM
echo "🚀 启动 {Path(script).name}"
echo "═══════════════════════════════════════"
{cmd_str}
"""
            launcher_path.write_text(launcher_content, encoding="utf-8")
            launcher_path.chmod(0o700)
            # 通过 launchd 拉起 Terminal.app
            r = subprocess.run(["/usr/bin/open", "-a", "Terminal", str(launcher_path)],
                               capture_output=True, text=True, timeout=10)
            if r.returncode == 0:
                Path(log_path).touch(exist_ok=True)
                return {"success": True, "pid": 0,
                        "message": f"✅ 已通过终端派生（脱离 Hermes 血统，继承终端录屏权限）\n📄 启动脚本: {launcher_path}",
                        "via_terminal": True, "launcher": str(launcher_path)}
            else:
                print(f"[start_background] open -a Terminal 失败，回退 Popen: {r.stderr}", flush=True)
        except Exception as e:
            print(f"[start_background] 终端派生异常，回退 Popen: {e}", flush=True)

    # 常规 Popen（Hermes 派生，非录屏类任务或用户禁用了终端派生）
    log_file = open(log_path, "a", encoding="utf-8")
    proc = subprocess.Popen(args, cwd=str(cwd), stdout=log_file, stderr=subprocess.STDOUT, env=env, close_fds=True, start_new_session=True)
    log_file.close()
    return {"success": True, "pid": proc.pid, "message": "✅ 后台任务已启动"}


# 环境变量白名单：只把 Hermes 的关键变量传给终端子进程
_ENV_ALLOWLIST = {"LANG", "LC_ALL", "TERM", "USER", "SHELL", "TMPDIR"}


def shlex_quote_val(v):
    import shlex
    return shlex.quote(str(v))


def shlex_quote_key(k):
    # env var name 只能是 [A-Za-z_][A-Za-z0-9_]*, 直接返回
    return str(k)


def _pause_serial_for_channels_exposure():
    try:
        SERIAL_MAIN_PAUSE_FILE.parent.mkdir(parents=True, exist_ok=True)
        already_paused = SERIAL_MAIN_PAUSE_FILE.exists()
        
        existing_guard = {}
        if SERIAL_CHANNELS_EXPOSURE_GUARD.exists():
            try:
                existing_guard = json.loads(SERIAL_CHANNELS_EXPOSURE_GUARD.read_text(encoding="utf-8"))
            except:
                pass
                
        resume_after_stop = existing_guard.get("resume_after_stop")
        if resume_after_stop is None:
            resume_after_stop = not already_paused
            
        SERIAL_MAIN_PAUSE_FILE.write_text("paused by wechat channels exposure\n", encoding="utf-8")
        
        guard_data = {
            "resume_after_stop": bool(resume_after_stop),
            "reason": "wechat_channels_exposure_running",
            "updated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        SERIAL_CHANNELS_EXPOSURE_GUARD.write_text(json.dumps(guard_data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"暂停串行总控失败: {e}")


def _resume_serial_after_channels_exposure_local(force=False):
    try:
        channels_running = bool(
            find_processes_containing("wechat_channels_scheduler.py") or
            find_processes_containing("wechat_channels_embodied.py")
        )
        if channels_running and not force:
            return
            
        guard = {}
        if SERIAL_CHANNELS_EXPOSURE_GUARD.exists():
            try:
                guard = json.loads(SERIAL_CHANNELS_EXPOSURE_GUARD.read_text(encoding="utf-8"))
            except:
                pass
                
        if guard.get("resume_after_stop") and SERIAL_MAIN_PAUSE_FILE.exists():
            try:
                SERIAL_MAIN_PAUSE_FILE.unlink()
            except:
                pass
        try:
            SERIAL_CHANNELS_EXPOSURE_GUARD.unlink(missing_ok=True)
        except:
            pass
    except Exception as e:
        print(f"恢复串行总控失败: {e}")


def _ensure_vlm_vision_service_local():
    running_pids = find_processes_containing("vision_http_server.py")
    if running_pids:
        return {"success": True, "started": False, "pids": running_pids}

    if not VLM_VISION_SERVICE_SCRIPT.exists():
        return {"success": False, "error": f"VLM 服务脚本不存在: {VLM_VISION_SERVICE_SCRIPT}"}

    # 【辉哥硬要求】VLM 服务本身虽然不直接录屏，但被视频号/抖音脚本调用做视觉分析。
    # 为保持整条链路都脱离 Hermes 血统，也通过终端派生。
    py_exe = sys.executable
    try:
        if os.getenv("HERMES_DISABLE_TERMINAL_LAUNCH") != "1":
            script_dir = Path.home() / ".openclaw" / "terminal_launch"
            script_dir.mkdir(parents=True, exist_ok=True)
            try:
                script_dir.chmod(0o700)
            except Exception:
                pass

            # P1-6: 历史残留启动脚本定时清理
            now_ts = time.time()
            for old_cmd in script_dir.glob("launch_vlm_vision_*.command"):
                try:
                    if now_ts - old_cmd.stat().st_mtime > 7200:
                        old_cmd.unlink(missing_ok=True)
                except Exception:
                    pass

            launcher_path = script_dir / f"launch_vlm_vision_{int(time.time())}.command"
            path_env = os.environ.get("PATH", "/usr/bin:/bin")
            ark_key = os.environ.get("ARK_API_KEY", "")
            ark_base = os.environ.get("ARK_CODING_BASE_URL", "http://127.0.0.1:18889/v1")

            # P1-6 安全防线：0o700 私有权限 + trap 自毁 + 优先从 ~/.hermes/.env 动态载入
            env_source_block = ""
            if ark_key:
                env_source_block = f"export ARK_API_KEY={shlex_quote_val(ark_key)}\n"
            else:
                env_source_block = 'if [ -f "$HOME/.hermes/.env" ]; then set -a; source "$HOME/.hermes/.env" 2>/dev/null; set +a; fi\n'

            launcher_content = f"""#!/bin/bash
# P1-6 退出即销毁该 .command 文件，防止明文遗留
trap 'rm -f "$0"' EXIT INT TERM
export PATH={shlex_quote_val(path_env)}
{env_source_block}export ARK_CODING_BASE_URL={shlex_quote_val(ark_base)}
echo "🚀 启动 VLM 视觉服务 (18990)"
{shlex_quote_val(py_exe)} -u {shlex_quote_val(str(VLM_VISION_SERVICE_SCRIPT))} >> {shlex_quote_val(str(VLM_VISION_SERVICE_LOG))} 2>&1
"""
            launcher_path.write_text(launcher_content, encoding="utf-8")
            launcher_path.chmod(0o700)
            subprocess.run(["/usr/bin/open", "-a", "Terminal", str(launcher_path)],
                           capture_output=True, text=True, timeout=10)

            import urllib.request
            for _ in range(20):
                time.sleep(0.5)
                try:
                    req = urllib.request.Request("http://127.0.0.1:18990/health", method="GET")
                    with urllib.request.urlopen(req, timeout=1.0) as response:
                        if response.status == 200:
                            pids = find_processes_containing("vision_http_server.py")
                            return {"success": True, "started": True, "pids": pids, "via_terminal": True}
                except Exception:
                    pass
            return {"success": True, "started": True, "warning": "服务通过终端派生，健康检查超时（可能仍在启动）", "via_terminal": True}
    except Exception as e:
        print(f"[VLM] 终端派生失败回退 Popen: {e}", flush=True)

    # 回退：Popen 派生
    log_file = open(VLM_VISION_SERVICE_LOG, "a", encoding="utf-8")
    try:
        proc = subprocess.Popen(
            [py_exe, "-u", str(VLM_VISION_SERVICE_SCRIPT)],
            stdout=log_file,
            stderr=subprocess.STDOUT,
            close_fds=True,
            start_new_session=True
        )
        log_file.close()

        import urllib.request
        for _ in range(8):
            time.sleep(0.5)
            try:
                req = urllib.request.Request("http://127.0.0.1:18990/health", method="GET")
                with urllib.request.urlopen(req, timeout=1.0) as response:
                    if response.status == 200:
                        return {"success": True, "started": True, "pid": proc.pid}
            except Exception:
                pass
        return {"success": True, "started": True, "pid": proc.pid, "warning": "服务启动，但健康检查超时"}
    except Exception as ex:
        log_file.close()
        return {"success": False, "error": str(ex)}


def _stop_vlm_vision_service_local():
    pids = find_processes_containing("vision_http_server.py")
    stopped = []
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
            stopped.append(pid)
        except:
            pass
    return {"success": True, "stopped_pids": stopped}


def _any_wechat_channels_running_local():
    return bool(
        find_processes_containing("wechat_channels_scheduler.py") or
        find_processes_containing("wechat_channels_embodied.py") or
        find_processes_containing("wechat_channels_bot_scheduler.py") or
        find_processes_containing("wechat_channels_bot.py") or
        find_processes_containing("patrol_reply_service.py")
    )


def start_exposure_scheduler():
    """启动抖音独立曝光调度器"""
    return {
        "success": False,
        "stopped": True,
        "error": "曝光自动化功能已停止，系统已转为纯数据监控看板，不再启动后台模拟刷流与互动进程。"
    }


def stop_exposure_scheduler():
    DOUYIN_EXPOSURE_PAUSE_FILE.write_text("paused", encoding="utf-8")
    _disable_douyin_launch_agent()
    _exposure_write_stopped_local(DOUYIN_EXPOSURE_STATUS_DIR / "scheduler_heartbeat.json", "douyin")
    kill_matching_processes("douyin_scheduler.py")
    kill_matching_processes("douyin_agri_bot.py")
    for acc in ("1", "2", "3"):
        _exposure_write_stopped_local(DOUYIN_EXPOSURE_STATUS_DIR / f"exposure_acc{acc}.json", "douyin", "已随调度器手动停止")
    return {"success": True, "message": "⏹️ 抖音曝光调度器已停止"}


def start_channels_scheduler():
    """启动视频号独立曝光调度器"""
    return {
        "success": False,
        "stopped": True,
        "error": "曝光自动化功能已停止，系统已转为纯数据监控看板，不再启动后台模拟刷流与互动进程。"
    }
    if res.get("success"):
        vlm_suffix = "；VLM 视觉服务已同步启动" if vlm_result.get("started") else "；VLM 视觉服务已就绪"
        res["message"] = f"✅ 视频号曝光调度器已启动；串行调度已自动暂停{vlm_suffix}"
    else:
        if vlm_result.get("started"):
            _stop_vlm_vision_service_local()
    return res


def stop_channels_scheduler():
    CHANNELS_EXPOSURE_PAUSE_FILE.write_text("paused", encoding="utf-8")
    _exposure_write_stopped_local(CHANNELS_EXPOSURE_HEARTBEAT, "wechat_channels")
    kill_matching_processes("wechat_channels_scheduler.py")
    kill_matching_processes("wechat_channels_embodied.py")
    try:
        CHANNELS_EXPOSURE_GLOBAL_LOCK.unlink(missing_ok=True)
    except Exception:
        pass
        
    _resume_serial_after_channels_exposure_local(force=True)
    
    time.sleep(0.5)
    if not _any_wechat_channels_running_local():
        vlm_stop = _stop_vlm_vision_service_local()
        vlm_suffix = f"；VLM 视觉服务已同步停止({len(vlm_stop.get('stopped_pids', []))} 个进程)" if vlm_stop.get("success") else "；VLM 视觉服务停止失败"
    else:
        vlm_suffix = "；有其他视频号自动化在运行，VLM 视觉服务保持运行"
    return {"success": True, "message": f"⏹️ 视频号曝光调度器已停止；串行调度已恢复{vlm_suffix}"}


def start_serial_scheduler():
    """启动全链路串行调度器"""
    # 辉哥硬要求 · 2026-08-08：真实 Chrome（带插件的）必须先开着
    chrome_guard = ensure_user_chrome_running()
    if not chrome_guard.get("success"):
        return {"success": False, "error": f"真实 Chrome 守护失败，串行调度未启动：{chrome_guard.get('error', chrome_guard.get('message', ''))}"}

    # 冲突检查：不能有任何其他的独立 rpa 物理控制程序正在跑
    conflict, reason = is_any_reply_or_exposure_running()
    if conflict:
        return {"success": False, "error": f"物理冲突限制无法启动串行调度：{reason} 正在独立占用桌面。请先手动停止它们。"}
        
    import subprocess
    py_exe = sys.executable
    _disable_douyin_launch_agent()
    
    subprocess.run([py_exe, str(SERIAL_SCHEDULER_SCRIPT), "stop"], capture_output=True)
    
    channels_running = bool(
        find_processes_containing("wechat_channels_scheduler.py") or
        find_processes_containing("wechat_channels_embodied.py")
    )
    
    kill_matching_processes("douyin_scheduler.py")
    kill_matching_processes("douyin_agri_bot.py")
    kill_matching_processes("douyin_reply_scheduler.py")
    kill_matching_processes("douyin_reply_bot.py")
    kill_matching_processes("wechat_channels_bot_scheduler.py")
    kill_matching_processes("wechat_channels_bot.py")
    
    # 抖音曝光已废除，常驻保持暂停标记
    DOUYIN_EXPOSURE_PAUSE_FILE.write_text("paused", encoding="utf-8")
    
    if channels_running:
        _pause_serial_for_channels_exposure()
    else:
        SERIAL_MAIN_PAUSE_FILE.unlink(missing_ok=True)
        SERIAL_CHANNELS_EXPOSURE_GUARD.unlink(missing_ok=True)
        
    env = os.environ.copy()
    if channels_running:
        env["CSMVP_SERIAL_START_PAUSED"] = "1"
    # 阶段冷却对齐防封控节奏：25-40 分钟，杜绝机器高频轮询指纹
    env.setdefault("CSMVP_SERIAL_STAGE_COOLDOWN_MIN", "25")
    env.setdefault("CSMVP_SERIAL_STAGE_COOLDOWN_MAX", "40")
    # 回复模型优先走已实测可用的本地 Ark 代理，避免先直连失效 key 反复 401。
    env["ARK_CODING_BASE_URL"] = os.getenv("REPLY_ARK_CODING_BASE_URL", "http://127.0.0.1:18889/v1")
    env["ARK_POOL_URL"] = os.getenv("REPLY_ARK_POOL_URL", "http://127.0.0.1:18889/v1/chat/completions")
    env["ARK_CODE_MODEL"] = os.getenv("REPLY_ARK_CODE_MODEL", "ark-code-latest")
        
    subprocess.Popen(
        [py_exe, "-u", str(SERIAL_SCHEDULER_SCRIPT), "start"],
        cwd=str(SERIAL_SCHEDULER_SCRIPT.parent),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        start_new_session=True
    )
    
    return {
        "success": True,
        "message": (
            "✅ 串行调度已启动；检测到视频号曝光正在运行，已先暂停串行避免抢桌面"
            if channels_running else
            "✅ 串行调度已启动，顺序: 抖音回复 → 视频号回复；曝光自动化已停用"
        )
    }


def stop_serial_scheduler():
    import subprocess
    py_exe = sys.executable
    _disable_douyin_launch_agent()
    DOUYIN_EXPOSURE_PAUSE_FILE.write_text("paused", encoding="utf-8")
    subprocess.run([py_exe, str(SERIAL_SCHEDULER_SCRIPT), "stop"], capture_output=True)
    return {
        "success": True,
        "message": "🛑 串行调度已停止；视频号曝光独立运行，不随串行停止"
    }


def get_serial_scheduler_status_local():
    import subprocess
    py_exe = sys.executable
    
    channels_running = bool(
        find_processes_containing("wechat_channels_scheduler.py") or
        find_processes_containing("wechat_channels_embodied.py")
    )
    if not channels_running:
        _resume_serial_after_channels_exposure_local()
        
    result = subprocess.run([py_exe, str(SERIAL_SCHEDULER_SCRIPT), "status"], capture_output=True, text=True)
    status_text = result.stdout
    
    def _augment_serial_status(payload):
        if not isinstance(payload, dict):
            return payload
        stage = str(payload.get("current_stage") or "")
        normalized_stage = re.sub(r"^(SKIPPED_|SWITCHING_PAUSED_|SWITCHING_|PAUSED_)", "", stage)
        payload["normalized_stage"] = normalized_stage
        _stage_zh = {
            "douyin_exposure": "抖音曝光",
            "douyin_reply": "抖音回复",
            "wechat_exposure": "视频号曝光",
            "wechat_reply": "视频号回复",
            "SLEEPING": "非运行时段休眠",
        }
        _base_label = _stage_zh.get(normalized_stage, normalized_stage or stage)
        # 冷却/暂停/跳过状态明确标注，避免和"正在运行"混淆
        if stage.startswith("SWITCHING_PAUSED_"):
            payload["stage_label"] = f"⏸ 切换暂停中 → {_base_label}"
        elif stage.startswith("SWITCHING_"):
            payload["stage_label"] = f"⏳ 冷却中 → 下一阶段 {_base_label}"
        elif stage.startswith("PAUSED_"):
            payload["stage_label"] = f"⏸ 已暂停（{_base_label}）"
        elif stage.startswith("SKIPPED_"):
            payload["stage_label"] = f"⏭ 已跳过 {_base_label}（不在时间窗口）"
        else:
            payload["stage_label"] = _base_label

        active_account = None
        active_detail = ""
        child_pid = None
        account_label_prefix = "账号"
        account_names = {}
        if normalized_stage == "douyin_exposure":
            account_names = load_account_names("抖音") if "load_account_names" in globals() or "load_account_names" in locals() else {}
            # 从本地读取 heartbeat.json
            heartbeat = {}
            h_path = DOUYIN_EXPOSURE_STATUS_DIR / "scheduler_heartbeat.json"
            if h_path.exists():
                try: heartbeat = json.loads(h_path.read_text(encoding="utf-8"))
                except: pass
            active_account = heartbeat.get("current_account")
            active_detail = heartbeat.get("detail", "")
            if active_account:
                acc_state = {}
                a_path = DOUYIN_EXPOSURE_STATUS_DIR / f"exposure_acc{active_account}.json"
                if a_path.exists():
                    try: acc_state = json.loads(a_path.read_text(encoding="utf-8"))
                    except: pass
                child_pid = acc_state.get("pid")
                if acc_state.get("state") != "stopped":
                    active_detail = acc_state.get("detail") or active_detail
                payload["account_progress"] = {
                    "completed_videos": acc_state.get("completed_videos"),
                    "target_videos": acc_state.get("target_videos"),
                    "attempt_count": acc_state.get("attempt_count"),
                    "channel": acc_state.get("channel"),
                }
        elif normalized_stage == "wechat_exposure":
            account_names = load_account_names("视频号") if "load_account_names" in globals() or "load_account_names" in locals() else {}
            heartbeat = {}
            h_path = CHANNELS_EXPOSURE_HEARTBEAT
            if h_path.exists():
                try: heartbeat = json.loads(h_path.read_text(encoding="utf-8"))
                except: pass
            active_account = heartbeat.get("current_account") or "1"
            active_detail = heartbeat.get("detail", "")
            if active_account:
                acc_state = {}
                a_path = CHANNELS_EXPOSURE_STATUS_DIR / f"exposure_acc{active_account}.json"
                if a_path.exists():
                    try: acc_state = json.loads(a_path.read_text(encoding="utf-8"))
                    except: pass
                child_pid = acc_state.get("pid")
                if acc_state.get("state") != "stopped":
                    active_detail = acc_state.get("detail") or active_detail
                payload["account_progress"] = {
                    "completed_videos": acc_state.get("completed_videos"),
                    "target_videos": acc_state.get("target_videos"),
                    "attempt_count": acc_state.get("attempt_count"),
                    "channel": acc_state.get("channel"),
                }
        active_account_str = str(active_account) if active_account else ""
        active_account_name = account_names.get(active_account_str, "") if active_account_str else ""
        payload["active_account"] = active_account_str
        payload["active_account_name"] = active_account_name
        payload["active_account_label"] = active_account_name or (f"{account_label_prefix} {active_account}" if active_account else "")
        payload["active_detail"] = active_detail
        payload["child_pid"] = child_pid
        return payload
        
    try:
        data = json.loads(status_text)
        data = _augment_serial_status(data)
        serial_running = bool(find_processes_containing("serial_scheduler.py"))
        now_dt = datetime.datetime.now()
        in_operating_hours = 7.0 <= (now_dt.hour + now_dt.minute / 60.0) <= 23.5
        offline_alert = in_operating_hours and not serial_running
        if not serial_running:
            data.update({
                "current_stage": "stopped",
                "normalized_stage": "stopped",
                "stage_label": "🚨 离线（工作时段停摆）" if in_operating_hours else "未运行（非工作时段）",
                "detail": "串行调度未运行" + ("，处于工作时段需自愈拉起" if in_operating_hours else ""),
                "active_account": "",
                "active_account_name": "",
                "active_account_label": "",
                "active_detail": "",
                "child_pid": None,
                "offline_alert": offline_alert,
                "in_operating_hours": in_operating_hours,
            })
        else:
            data["offline_alert"] = False
            data["in_operating_hours"] = in_operating_hours
        return {
            "success": True,
            "running": serial_running,
            "offline_alert": offline_alert,
            "in_operating_hours": in_operating_hours,
            "status": data
        }
    except Exception:
        now_dt = datetime.datetime.now()
        in_operating_hours = 7.0 <= (now_dt.hour + now_dt.minute / 60.0) <= 23.5
        serial_running = bool(find_processes_containing("serial_scheduler.py"))
        offline_alert = in_operating_hours and not serial_running
        return {
            "success": True,
            "running": serial_running,
            "offline_alert": offline_alert,
            "in_operating_hours": in_operating_hours,
            "raw_status": status_text
        }


# =====================================================================
# 🍠 芋灵辉 · 统一 Leads 线索库与 Excel 条件格式导出（P2 重构）
# =====================================================================


# ── 商机账本：来源 / 需求 / 关注资源 / 沟通摘要 ─────────────────────
_LEAD_NOISE_RE = re.compile(r"你收到一条新类型消息|请打开抖音app查看|只能发送一条文字消息|自律公约|^\[?(图片|表情|语音|视频|动画表情)\]?$")
_LEAD_SOURCE_LABEL = {"评论/通知": "视频评论", "私信": "私信", "打招呼消息": "打招呼"}


def _lead_clean_msg(text):
    t = clean_comment_ui_text(_clean_invisible(str(text or "")).replace("\n", " ")).strip()
    m = re.search(r"对方已填写留资卡\s*手机号[:：]\s*(\d{11})", t)
    if m:
        return f"填写了留资卡（电话 {m.group(1)}）"
    if not t or _LEAD_NOISE_RE.search(t):
        return ""
    t = re.sub(r"^\d{1,2}:\d{2}\s+", "", t)
    if not re.sub(r"\[[^\]]{1,6}\]|\s", "", t):
        return ""  # 只有 [赞][捂脸] 之类表情
    return t


def _lead_real_video(title):
    title = str(title or "").strip()
    return title if title and not title.startswith("私信/打招呼") and title not in ("-", "私信", "打招呼消息") else ""


def _load_lead_context_index():
    """一次读入聊天记录、候选、画像，按 平台+昵称 归组。"""
    hist, cands, profiles = {}, {}, {}
    def key(platform, nick):
        plat = "视频号" if any(k in str(platform or "") for k in ("视频号", "微信", "wechat", "Channels")) else "抖音"
        return (plat, _normalize_session_nickname(nick))
    try:
        with open(CHAT_HISTORY_FILE, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                hist.setdefault(key(r.get("platform"), r.get("nickname")), []).append(r)
    except Exception:
        pass
    try:
        with open(CANDIDATES_FILE, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                cands.setdefault(key(r.get("platform"), r.get("nickname")), []).append(r)
    except Exception:
        pass
    try:
        data = json.loads(CUSTOMER_PROFILES_FILE.read_text(encoding="utf-8"))
        for pid, prof in (data.items() if isinstance(data, dict) else []):
            if isinstance(prof, dict):
                profiles.setdefault(key(prof.get("platform"), prof.get("nickname")), []).append(prof)
                for c in list(prof.get("phones") or []) + list(prof.get("wechat_ids") or []):
                    profiles.setdefault(("contact", str(c).strip().lower()), []).append(prof)
    except Exception:
        pass
    return {"key": key, "hist": hist, "cands": cands, "profiles": profiles}


def _lead_context(lead, index, contacts=()):
    """给账本行补上：来源明细、需求、关注资源、沟通摘要。只读，不改账本文件。"""
    if not index:
        return {}
    k = index["key"](lead.get("platform"), lead.get("nickname"))
    hist = sorted(index["hist"].get(k, []), key=lambda r: str(r.get("timestamp") or "").replace("T", " "))
    cands = index["cands"].get(k, [])
    profs = list(index["profiles"].get(k, []))
    for c in contacts:
        for prof in index["profiles"].get(("contact", str(c).strip().lower()), []):
            if prof not in profs:
                profs.append(prof)

    # 关注的视频与资源
    videos, resources, channels = [], [], []
    for r in hist + cands:
        st = str(r.get("source_type") or "")
        if st and st not in channels:
            channels.append(st)
        title = _lead_real_video(r.get("video_title"))
        if title and title not in videos:
            videos.append(title)
        rid = str(r.get("ylh_id") or r.get("resource_id") or "").strip()
        if rid and rid not in [x["id"] for x in resources]:
            resources.append({"id": rid, "video": title})
        elif rid and title:
            for x in resources:
                if x["id"] == rid and not x["video"]:
                    x["video"] = title
    # ylh_id 与 resource_id 指同一资源时只留编号更规范的一个
    ylh = {str(r.get("resource_id")): str(r.get("ylh_id")) for r in cands if r.get("resource_id") and r.get("ylh_id")}
    resources = [x for x in resources if x["id"] not in ylh or ylh[x["id"]] not in [y["id"] for y in resources]]

    source_type = str(lead.get("source_type") or "")
    if source_type and source_type not in channels:
        channels.insert(0, source_type)
    channel_text = " + ".join(_LEAD_SOURCE_LABEL.get(c, c) for c in channels if c) or "-"
    acc = str(lead.get("account") or "-")
    acc_name = account_name_for("视频号" if k[0] == "视频号" else "抖音", acc) if acc not in ("-", "") else ""
    source = f"{lead.get('platform') or k[0]} · 账号{acc}{('（' + acc_name + '）') if acc_name else ''} · {channel_text}"

    # 沟通记录：聊天记录 + 采集到的客户原话（聊天记录有漏记的情况），清洗、去重（同一方说的同一句只留第一次）
    rows = list(hist)
    for r in cands:
        rows.append({"timestamp": r.get("timestamp"), "direction": "incoming",
                     "message": r.get("message"), "video_title": r.get("video_title")})
    if lead.get("message") and not lead.get("followup"):
        rows.append({"timestamp": lead.get("time"), "direction": "incoming", "message": lead.get("message")})
    rows.sort(key=lambda r: str(r.get("timestamp") or "").replace("T", " "))
    timeline, seen = [], set()
    for r in rows:
        txt = _lead_clean_msg(r.get("message"))
        if not txt:
            continue
        who = "我方" if r.get("direction") == "outgoing" else "客户"
        sig = (who, normalize_dedupe_text(txt))
        if sig in seen:
            continue
        seen.add(sig)
        timeline.append({
            "at": str(r.get("timestamp") or "").replace("T", " ")[:16],
            "who": who,
            "text": txt,
            "video": _lead_real_video(r.get("video_title")),
        })
    if not timeline:
        txt = _lead_clean_msg(lead.get("message"))
        if txt:
            timeline.append({"at": str(lead.get("time") or "")[:16].replace("T", " "), "who": "客户", "text": txt, "video": ""})

    # 客户类型与需求
    ctype = ""
    for prof in profs:
        if prof.get("customer_type") and prof.get("customer_type") != "待判断":
            ctype = prof["customer_type"]
    if not ctype:
        for r in cands:
            if r.get("customer_type") and r.get("customer_type") != "待判断":
                ctype = r["customer_type"]
    customer_said = [x["text"] for x in timeline if x["who"] == "客户" and not x["text"].startswith("填写了留资卡")]
    norm_said = [normalize_dedupe_text(x) for x in customer_said]
    customer_said = [x for i, x in enumerate(customer_said)
                     if not any(j != i and norm_said[i] and norm_said[i] in norm_said[j] and len(norm_said[j]) > len(norm_said[i])
                                for j in range(len(customer_said)))]
    need = "；".join(customer_said)
    if len(need) > 140:
        need = need[:140] + "…"
    intents = []
    for prof in profs:
        for it in prof.get("intents") or []:
            if it and it not in intents and it != "已留联系方式":
                intents.append(it)

    return {
        "source_detail": source,
        "source_videos": videos[:5],
        "customer_type": ctype or "待判断",
        "need_summary": need or "-",
        "intent_tags": intents[:4],
        "resources": resources[:5],
        "conversation": timeline[-30:],
        "conversation_count": len(timeline),
    }


def get_unified_leads(platform_filter=None, limit=100):
    """获取统一商机列表，支持 platform_filter='douyin'/'wechat' 过滤"""
    leads = []
    today_str = datetime.datetime.now().strftime("%Y-%m-%d")
    try:
        lead_ctx_index = _load_lead_context_index()
    except Exception as e:
        print(f"商机上下文索引失败: {e}")
        lead_ctx_index = None
    
    # 1. 提取主商机文件 Leads (支持抖音/视频号/全平台)
    if not platform_filter or platform_filter in ("douyin", "wechat"):
        if LEADS_FILE.exists():
            try:
                with open(LEADS_FILE, "r", encoding="utf-8") as f:
                    for line in f:
                        if not line.strip():
                            continue
                        try:
                            data = json.loads(line)
                            platform_raw = data.get("platform", "抖音")
                            if platform_filter == "douyin" and "抖音" not in platform_raw:
                                continue
                            if platform_filter == "wechat" and "抖音" in platform_raw and not any(k in platform_raw for k in ["微信", "视频号", "Channels", "wechat"]):
                                continue
                            wechat_added = bool(data.get("wechat_added", False))
                            timestamp = str(data.get("timestamp") or data.get("time") or "")
                            # 已加微信满 N 天才隐藏；按标记时间算，老数据没有标记时间就按入账时间算
                            followup_status = data.get("followup_status") or ""
                            if followup_status:
                                # 有跟进记录时按最近一次结果判断：成交、无意向、已加微信满 3 天隐藏
                                done_at = _parse_lead_time(data.get("followup_at"))
                                archived = bool(
                                    followup_status in FOLLOWUP_HIDE_AFTER and done_at
                                    and (datetime.datetime.now() - done_at).days >= WECHAT_ADDED_HIDE_DAYS
                                )
                            else:
                                added_at = _parse_lead_time(data.get("wechat_added_at") or timestamp)
                                archived = bool(
                                    wechat_added and added_at
                                    and (datetime.datetime.now() - added_at).days >= WECHAT_ADDED_HIDE_DAYS
                                )
                            next_date = str(data.get("next_followup_date") or "")
                            due = bool(next_date and next_date <= today_str and not archived
                                       and followup_status not in FOLLOWUP_CLOSED)
                            if followup_status:
                                status_text = followup_status
                            elif data.get("followups"):
                                status_text = "🟢 已加微信" if wechat_added else "📝 已备注"
                            else:
                                status_text = "🟢 已加微信" if wechat_added else "⏳ 未加微信"

                            message = data.get("message", "")
                            source_type = data.get("source_type", "私信")
                            phones_list = data.get("phones") or ([data.get("phone")] if data.get("phone") else [])
                            wechats_list = data.get("wechat_ids") or ([data.get("wechat")] if data.get("wechat") else [])
                            leads.append({
                                "id": data.get("id", "-"),
                                "time": timestamp or "-",
                                "platform": platform_raw,
                                "account": data.get("account", "-"),
                                "source_type": source_type,
                                "nickname": _normalize_session_nickname(data.get("nickname", "未知用户")) or "未知用户",
                                "phone": ", ".join(str(x) for x in phones_list if x) if phones_list else "-",
                                "wechat": ", ".join(str(x) for x in wechats_list if x) if wechats_list else "-",
                                "id_card": "-",
                                "message": message,
                                "customer_message": message,
                                "intent": f"[{source_type}] {message[:80]}",
                                "wechat_added": wechat_added,
                                "archived": archived,
                                "followup": False,
                                "status": status_text,
                                "followup_status": followup_status,
                                "followup_at": data.get("followup_at", ""),
                                "followup_note": data.get("followup_note", ""),
                                "next_followup_date": next_date,
                                "followup_due": due,
                                "followups": data.get("followups") or [],
                            })
                            try:
                                leads[-1].update(_lead_context(leads[-1], lead_ctx_index,
                                                               [x for x in list(phones_list) + list(wechats_list) if x]))
                            except Exception as e:
                                print(f"商机上下文补充失败 {data.get('nickname')}: {e}")
                        except:
                            continue
            except Exception as e:
                print(f"Error parsing douyin leads: {e}")

    # 2. 提取微信 Leads (待补全)
    if not platform_filter or platform_filter == "wechat":
        wechat_raw_file = Path.home() / "leads" / "wechat_leads.jsonl"
        if wechat_raw_file.exists():
            try:
                with open(wechat_raw_file, "r", encoding="utf-8") as f:
                    for line in f:
                        if not line.strip(): continue
                        try:
                            data = json.loads(line)
                            leads.append({
                                "id": data.get("id", "-"),
                                "time": data.get("create_time", "-"),
                                "platform": "微信网页版(待补全)",
                                "account": "-",
                                "source_type": "微信私域",
                                "nickname": data.get("user_nick", "未知用户"),
                                "phone": data.get("contact_info", "-") or "-",
                                "wechat": "-",
                                "id_card": "-",
                                "message": data.get("content", ""),
                                "customer_message": data.get("content", ""),
                                "intent": data.get("content", ""),
                                "wechat_added": False,
                                "archived": False,
                                "followup": False,
                                "status": "⏳ 待补全"
                            })
                        except: continue
            except Exception as e:
                print(f"Error reading wechat_leads.jsonl: {e}")

        # 3. 提取微信已同步多维表格镜像
        wechat_bitable_file = Path.home() / "leads" / "wechat_data_entry_bitable.jsonl"
        if wechat_bitable_file.exists():
            try:
                with open(wechat_bitable_file, "r", encoding="utf-8") as f:
                    for line in f:
                        if not line.strip(): continue
                        try:
                            data = json.loads(line)
                            leads.append({
                                "id": data.get("id", "-"),
                                "time": data.get("create_time", "-"),
                                "platform": "微信多维表格",
                                "account": "-",
                                "source_type": "微信私域",
                                "nickname": data.get("name", "未知用户"),
                                "phone": data.get("phone", "-"),
                                "wechat": "-",
                                "id_card": data.get("id_card", "-"),
                                "message": data.get("title", ""),
                                "customer_message": data.get("title", ""),
                                "intent": f"【{data.get('category_zh', '土地')}】{data.get('title', '')} ({data.get('area', '')} {data.get('area_unit', '')})",
                                "wechat_added": True,
                                "archived": today_str not in str(data.get("create_time") or ""),
                                "followup": False,
                                "status": "🟢 已录入"
                            })
                        except: continue
            except Exception as e:
                print(f"Error reading wechat_data_entry_bitable.jsonl: {e}")

    known_names = {str(item.get("nickname") or "") for item in leads if item.get("nickname")}
    followups_added = 0
    if CANDIDATES_FILE.exists() and (not platform_filter or platform_filter in ("douyin", "wechat")):
        try:
            cand_rows = []
            with open(CANDIDATES_FILE, "r", encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    if '"phones"' not in line and '"wechat_ids"' not in line:
                        continue
                    try:
                        cand_rows.append(json.loads(line))
                    except Exception:
                        continue
            # 不该进待跟进的号码：账本里已有、手动移出过、点过忽略、或任意一次被判为广告/同行/推销
            bad_contacts = _non_lead_contacts(cand_rows)
            try:
                import contact_extract as _ce
                _p, _w = _ce.ledger_known_contacts(LEADS_FILE)
                bad_contacts |= _p | _w
            except Exception:
                pass
            for data in cand_rows:
                    if data.get("ignored"):
                        continue
                    # 微信桌面客户端已是私域好友会话，不应作为「未入账本/尚未发送」待加微商机混入账本
                    p_raw = str(data.get("platform") or "抖音")
                    acc_raw = str(data.get("account") or "")
                    if p_raw in ("微信", "微信客户端", "微信桌面端") or acc_raw == "桌面客户端" or data.get("context_source") == "wechat_desktop_vlm":
                        continue
                    _contacts = {str(x).strip() for x in data.get("phones") or []} | {str(x).strip().lower() for x in data.get("wechat_ids") or []}
                    if _contacts & bad_contacts:
                        continue
                    if platform_filter == "douyin" and "抖音" not in p_raw:
                        continue
                    if platform_filter == "wechat" and "抖音" in p_raw and "视频号" not in p_raw and "微信" not in p_raw:
                        continue
                    if data.get("sent") is True:
                        continue
                    blob_check = f"{data.get('raw_text') or ''}\n{data.get('context_text') or ''}"
                    phones = []
                    for p in (data.get("phones") or []):
                        ps = str(p).strip()
                        if not _VALID_CN_MOBILE_RE.fullmatch(ps):
                            continue
                        # 剔除从抖音默认数字昵称（如 用户7114243899531）截出的伪手机号
                        if blob_check and ps not in str(data.get("message") or ""):
                            if re.search(r"\d" + re.escape(ps) + r"|" + re.escape(ps) + r"\d", blob_check):
                                continue
                        phones.append(ps)
                    wechats = [
                        str(w).strip() for w in (data.get("wechat_ids") or [])
                        if _VALID_WECHAT_ID_RE.fullmatch(str(w).strip()) or _VALID_CN_MOBILE_RE.fullmatch(str(w).strip())
                    ]
                    if not phones and not wechats:
                        continue
                    nickname = str(data.get("nickname") or "未知用户")
                    if nickname in known_names:
                        continue
                    known_names.add(nickname)
                    followups_added += 1
                    leads.append({
                        "id": data.get("id", "-"),
                        "time": data.get("timestamp", "-"),
                        "platform": data.get("platform") or "抖音",
                        "account": data.get("account", "-"),
                        "source_type": data.get("source_type") or "未发送候选",
                        "nickname": nickname,
                        "phone": ", ".join(phones) if phones else "-",
                        "wechat": ", ".join(wechats) if wechats else "-",
                        "id_card": "-",
                        "message": data.get("message", ""),
                        "customer_message": data.get("message", ""),
                        "intent": "有联系方式，尚未发送回复",
                        "wechat_added": False,
                        "archived": False,
                        "followup": True,
                        "status": "📌 待跟进",
                    })
                    try:
                        leads[-1].update(_lead_context(leads[-1], lead_ctx_index, phones + wechats))
                    except Exception:
                        pass
        except Exception as e:
            print(f"Error reading follow-up candidates: {e}")

    if followups_added > 30:
        followups = [item for item in leads if item.get("followup")]
        followups.sort(key=lambda item: _lead_sort_ts(item.get("time")))
        drop_ids = {id(item) for item in followups[:-30]}
        leads = [item for item in leads if id(item) not in drop_ids]

    for item in leads:
        item["sort_ts"] = _lead_sort_ts(item.get("time"))

    # 默认按真实时间严格倒序（最新在前），仅将已归档历史置于末尾，避免跨月旧候选插队导致时间列乱序。
    leads.sort(
        key=lambda x: (
            0 if x.get("archived") else 1,
            x.get("sort_ts", 0.0),
        ),
        reverse=True,
    )
    return leads[:limit]


def export_unified_leads(platform_filter=None):
    """导出统一商机为 Excel，带已添加/已录入灰色格式，和待补全黄色高亮"""
    leads = get_unified_leads(platform_filter=platform_filter, limit=1000)
    if not leads:
        return {"success": False, "error": "暂无商机数据可供导出"}
        
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    
    file_prefix = "抖音" if platform_filter == "douyin" else ("微信" if platform_filter == "wechat" else "统一")
    # 与「本地线索夹」按钮打开的目录保持一致（api_social.open_wechat_leads_folder → ~/leads），
    # 否则导出成功后用户点开文件夹会找不到文件。
    export_dir = Path.home() / "leads"
    export_dir.mkdir(parents=True, exist_ok=True)
    export_path = export_dir / f"{file_prefix}商机导出_{int(time.time())}.xlsx"
    
    try:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "商机列表"
        
        headers = ["时间", "平台", "账号/来源", "状态", "昵称", "电话", "微信/身份证", "意向内容", "跟进记录", "下次跟进",
                   "客户来源", "来源视频", "客户类型", "需求", "关注资源", "沟通摘要"]
        ws.append(headers)
        
        gray_font = Font(color="808080")
        yellow_fill = PatternFill(start_color="FFFFCC", end_color="FFFFCC", fill_type="solid")
        
        for lead in leads:
            row_data = [
                lead.get("time"),
                lead.get("platform"),
                lead.get("account") if lead.get("account") != "-" else lead.get("source_type"),
                lead.get("status"),
                lead.get("nickname"),
                lead.get("phone"),
                lead.get("wechat") if lead.get("wechat") != "-" else lead.get("id_card"),
                lead.get("intent"),
                "\n".join(
                    f"{x.get('at', '')} {x.get('result') or '仅备注'}"
                    + (f"：{x.get('note')}" if x.get("note") else "")
                    + (f"（下次 {x.get('next_date')}）" if x.get("next_date") else "")
                    for x in (lead.get("followups") or [])
                ),
                lead.get("next_followup_date") or "",
                lead.get("source_detail") or "",
                "\n".join(lead.get("source_videos") or []),
                lead.get("customer_type") or "",
                lead.get("need_summary") or "",
                "\n".join(f"{x.get('id')} {x.get('video') or ''}".strip() for x in (lead.get("resources") or [])),
                "\n".join(f"{x.get('at')} {x.get('who')}：{x.get('text')}" for x in (lead.get("conversation") or [])[-10:]),
            ]
            ws.append(row_data)
            row_idx = ws.max_row
            
            # 条件样式渲染
            if lead.get("wechat_added") or "已录入" in lead.get("status") or "已加" in lead.get("status"):
                for col_idx in range(1, len(row_data) + 1):
                    ws.cell(row=row_idx, column=col_idx).font = gray_font
            elif "待补全" in lead.get("status"):
                ws.cell(row=row_idx, column=4).fill = yellow_fill
                
        wb.save(str(export_path))
        return {"success": True, "file_path": str(export_path)}
    except Exception as e:
        return {"success": False, "error": str(e)}


# ─────────────────────────────────────────────────────────────
# 🛡️ 串行调度总控常驻守护 Watchdog 线程 (8899 进程内看门狗)
# ─────────────────────────────────────────────────────────────
_SERIAL_WATCHDOG_STARTED = False
_SERIAL_OFFLINE_SINCE = None


def _serial_scheduler_watchdog_loop():
    global _SERIAL_OFFLINE_SINCE
    while True:
        try:
            time.sleep(30)
            now_dt = datetime.datetime.now()
            in_operating_hours = 7.0 <= (now_dt.hour + now_dt.minute / 60.0) <= 23.5
            if not in_operating_hours:
                _SERIAL_OFFLINE_SINCE = None
                continue

            running = is_serial_scheduler_running()
            if running:
                _SERIAL_OFFLINE_SINCE = None
                continue

            now_ts = time.time()
            if _SERIAL_OFFLINE_SINCE is None:
                _SERIAL_OFFLINE_SINCE = now_ts
                continue

            offline_duration = now_ts - _SERIAL_OFFLINE_SINCE
            # 工作时段内掉线达 5 分钟 (300 秒)，自动清理死锁 pause 并自愈重启
            if offline_duration >= 300:
                print(f"[Watchdog] 🚨 检测到工作时段内串行总控掉线持续 {int(offline_duration)}s (>=300s)，触发自愈拉起...", flush=True)
                SERIAL_MAIN_PAUSE_FILE.unlink(missing_ok=True)
                try:
                    Path("/tmp/csmvp_douyin_reply_scheduler_paused").unlink(missing_ok=True)
                    Path("/tmp/csmvp_wechat_reply_scheduler_paused").unlink(missing_ok=True)
                except Exception:
                    pass
                res = start_serial_scheduler()
                print(f"[Watchdog] 串行总控自愈拉起结果: {res}", flush=True)
                _SERIAL_OFFLINE_SINCE = None
        except Exception as exc:
            print(f"[Watchdog Error] {exc}", flush=True)


def ensure_serial_watchdog_started():
    global _SERIAL_WATCHDOG_STARTED
    if _SERIAL_WATCHDOG_STARTED:
        return
    _SERIAL_WATCHDOG_STARTED = True
    t = threading.Thread(target=_serial_scheduler_watchdog_loop, name="serial-scheduler-watchdog", daemon=True)
    t.start()


# 模块加载时自启 Watchdog 守护线程
try:
    ensure_serial_watchdog_started()
except Exception:
    pass


def get_wechat_reply_drafts(limit=50):
    """专门为微信客户维护 (CC) 提供的微信待复核回复草稿列表。"""
    try:
        full_queue = get_reply_work_queue(limit=limit * 3)
        wechat_items = [item for item in full_queue if item.get("platform") in ("微信", "微信客户端")]
        return wechat_items[:limit]
    except Exception as e:
        print(f"⚠️ 获取微信草稿列表异常: {e}")
        return []

def preview_ooda_reply(target_name, goal):
    """为 OODA 任务快捷编辑器提供即时话术预演生成"""
    try:
        import sys
        sys.path.insert(0, "/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts")
        from call_deepseek import call_deepseek
        prompt = (
            f"目标客户: {target_name or '老乡'}\n"
            f"主动触达业务目标: {goal or '询问合作意向'}\n"
            "要求：写一句极其口语化、温和接地气、没有任何AI腔调的农业顾问沟通话术，40字以内。"
        )
        res = call_deepseek(prompt)
        text = str(res or "").strip().strip('"').strip("'").strip('“').strip('”')
        return {"success": True, "preview_reply": text}
    except Exception as e:
        return {"success": False, "error": str(e)}


def trigger_immediate_social_sync(platform="all", account=""):
    """
    重新登录成功或人工点击「全网抓取同步」时即时触发。
    异步启动对应平台的巡检机器人，不阻塞当前 HTTP 请求，完成私信与评论的实时抓取。
    """
    try:
        plat = str(platform or "all").lower()
        acc = str(account or "").strip()
        py_exe = resolve_python314()
        started = []

        if plat in ("douyin", "all"):
            dy_bot = Path("/path/to/home/.openclaw/skills/douyin-social-bot/scripts/douyin_reply_bot.py")
            dy_sched = Path("/path/to/home/.openclaw/skills/douyin-social-bot/scripts/douyin_reply_scheduler.py")
            running = bool(find_processes_containing("douyin_reply_bot.py") or find_processes_containing("douyin_reply_scheduler.py"))
            if not running:
                log_file = Path("/path/to/home/.openclaw/skills/douyin-social-bot/scripts/reply_scheduler.log")
                if acc and dy_bot.exists():
                    cmd = f"nohup '{py_exe}' '{dy_bot}' '{acc}' >> '{log_file}' 2>&1 &"
                elif dy_sched.exists():
                    cmd = f"nohup '{py_exe}' '{dy_sched}' >> '{log_file}' 2>&1 &"
                else:
                    cmd = ""
                if cmd:
                    os.system(cmd)
                    started.append("douyin")
            else:
                started.append("douyin(已有巡检在运行)")

        if plat in ("wechat", "channels", "all"):
            wc_bot = Path("/path/to/home/csMVP/wechat_channels/wechat_channels_bot.py")
            wc_sched = Path("/path/to/home/csMVP/wechat_channels/wechat_channels_bot_scheduler.py")
            running = bool(find_processes_containing("wechat_channels_bot.py") or find_processes_containing("wechat_channels_bot_scheduler.py"))
            if not running:
                log_file = Path("/path/to/home/csMVP/wechat_channels/wechat_channels_reply.log")
                if acc and wc_bot.exists():
                    cmd = f"nohup '{py_exe}' '{wc_bot}' '{acc}' >> '{log_file}' 2>&1 &"
                elif wc_sched.exists():
                    cmd = f"nohup '{py_exe}' '{wc_sched}' >> '{log_file}' 2>&1 &"
                else:
                    cmd = ""
                if cmd:
                    os.system(cmd)
                    started.append("wechat")
            else:
                started.append("wechat(已有巡检在运行)")

        return {
            "success": True,
            "message": f"已触发即时同步: {', '.join(started) if started else '无任务启动'}",
            "started": started
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


