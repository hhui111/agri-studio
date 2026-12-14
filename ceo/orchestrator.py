"""
CEO 总控 · 调度编排器
- 心跳监控 (抖音/视频号/串行调度)
- 进程管理
- 全局状态机
- 告警总线
"""
import os, json, time, subprocess, threading
from datetime import datetime, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
STATE_DIR = BASE_DIR / ".hermes"
STATE_DIR.mkdir(parents=True, exist_ok=True)

# ── 心跳文件 ──
HEARTBEAT_DIR = STATE_DIR / "heartbeats"
HEARTBEAT_DIR.mkdir(parents=True, exist_ok=True)

DOUYIN_HEARTBEAT = HEARTBEAT_DIR / "douyin_account_{acc_id}.json"
DOUYIN_SCHEDULER = HEARTBEAT_DIR / "douyin_scheduler.json"
WECHAT_CHANNELS_ACCOUNT = HEARTBEAT_DIR / "wechat_channels_account_{acc_id}.json"
WECHAT_CHANNELS_SCHEDULER = HEARTBEAT_DIR / "wechat_channels_scheduler.json"
SERIAL_SCHEDULER = HEARTBEAT_DIR / "serial_scheduler.json"
WECHAT_CHANNELS_GLOBAL_LOCK = HEARTBEAT_DIR / "wechat_channels_global_lock.json"


class CEOOrchestrator:
    """总控调度器 - 单例"""
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._init()
        return cls._instance

    def _init(self):
        self._lock = threading.Lock()
        self._alert_queue = []

    # ── 心跳读写 ──
    @staticmethod
    def _read_json(path):
        try:
            if Path(path).exists():
                return json.loads(Path(path).read_text())
        except Exception:
            pass
        return {}

    @staticmethod
    def _write_json(path, data):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(data, ensure_ascii=False, default=str))

    @staticmethod
    def heartbeat_is_fresh(payload, max_age_sec=180):
        ts = payload.get("ts", 0)
        return (time.time() - ts) < max_age_sec

    @staticmethod
    def heartbeat_pid_alive(payload):
        pid = payload.get("pid")
        if not pid:
            return False
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    # ── 抖音心跳 ──
    def douyin_account_heartbeat(self, acc_id):
        return self._read_json(str(DOUYIN_HEARTBEAT).format(acc_id=acc_id))

    def douyin_scheduler_heartbeat(self):
        return self._read_json(str(DOUYIN_SCHEDULER))

    # ── 视频号心跳 ──
    def wechat_channels_account_heartbeat(self, acc_id):
        return self._read_json(str(WECHAT_CHANNELS_ACCOUNT).format(acc_id=acc_id))

    def wechat_channels_scheduler_heartbeat(self):
        return self._read_json(str(WECHAT_CHANNELS_SCHEDULER))

    def write_wechat_channels_account_heartbeat(self, acc_id, state="stopped", detail=""):
        self._write_json(
            str(WECHAT_CHANNELS_ACCOUNT).format(acc_id=acc_id),
            {"state": state, "detail": detail, "ts": time.time(), "pid": os.getpid()},
        )

    def write_wechat_channels_scheduler_heartbeat(self, state="stopped", detail=""):
        self._write_json(
            str(WECHAT_CHANNELS_SCHEDULER),
            {"state": state, "detail": detail, "ts": time.time(), "pid": os.getpid()},
        )

    # ── 串行调度心跳 ──
    def serial_scheduler_heartbeat(self):
        return self._read_json(str(SERIAL_SCHEDULER))

    def write_serial_scheduler_heartbeat(self, state="stopped", detail=""):
        self._write_json(
            str(SERIAL_SCHEDULER),
            {"state": state, "detail": detail, "ts": time.time(), "pid": os.getpid()},
        )

    # ── 视频号全局锁 ──
    def clear_wechat_channels_global_lock(self):
        if WECHAT_CHANNELS_GLOBAL_LOCK.exists():
            WECHAT_CHANNELS_GLOBAL_LOCK.unlink()

    def clear_stale_wechat_channels_global_lock(self):
        if WECHAT_CHANNELS_GLOBAL_LOCK.exists():
            try:
                data = json.loads(WECHAT_CHANNELS_GLOBAL_LOCK.read_text())
                if time.time() - data.get("ts", 0) > 300:
                    WECHAT_CHANNELS_GLOBAL_LOCK.unlink()
            except Exception:
                WECHAT_CHANNELS_GLOBAL_LOCK.unlink()

    # ── 进程管理 ──
    @staticmethod
    def find_processes_containing(name):
        try:
            result = subprocess.run(
                ["pgrep", "-fl", name], capture_output=True, text=True, timeout=5
            )
            lines = result.stdout.strip().split("\n") if result.stdout.strip() else []
            return [l for l in lines if l]
        except Exception:
            return []

    # ── 告警总线 ──
    def push_alert(self, level, title, detail, source=""):
        alert = {
            "id": f"ALERT_{int(time.time() * 1000)}",
            "level": level,  # info / warn / critical
            "title": title,
            "detail": detail,
            "source": source,
            "ts": time.time(),
            "ack": False,
        }
        with self._lock:
            self._alert_queue.append(alert)
            if len(self._alert_queue) > 200:
                self._alert_queue = self._alert_queue[-100:]
        return alert

    def get_alerts(self, limit=20, unacked_only=False):
        with self._lock:
            alerts = [a for a in self._alert_queue if not unacked_only or not a["ack"]]
            return alerts[-limit:]

    def ack_alert(self, alert_id):
        with self._lock:
            for a in self._alert_queue:
                if a["id"] == alert_id:
                    a["ack"] = True
                    return True
        return False

    # ── 综合状态 ──
    def get_full_status(self):
        """获取全系统状态快照"""
        return {
            "ts": time.time(),
            "douyin": {
                "scheduler": self.douyin_scheduler_heartbeat(),
                "accounts": {
                    "1": self.douyin_account_heartbeat("1"),
                    "2": self.douyin_account_heartbeat("2"),
                    "3": self.douyin_account_heartbeat("3"),
                },
            },
            "wechat_channels": {
                "scheduler": self.wechat_channels_scheduler_heartbeat(),
                "accounts": {"1": self.wechat_channels_account_heartbeat("1")},
            },
            "serial_scheduler": self.serial_scheduler_heartbeat(),
            "alerts": self.get_alerts(limit=10),
        }


# 全局单例
ceo = CEOOrchestrator()
