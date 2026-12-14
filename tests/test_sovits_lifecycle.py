"""GPT-SoVITS 一次性推理：出声后必须关掉进程组，不能把模型留在内存里。"""
import os
import sys
import threading
import time
from pathlib import Path

import api_local_voice_engines as engines


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def test_run_and_release_stops_after_success(tmp_path):
    child = tmp_path / "child.py"
    child.write_text(
        "import os, sys, time, pathlib\n"
        "pathlib.Path(sys.argv[1]).write_text(str(os.getpid()))\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    leader = tmp_path / "leader.py"
    leader.write_text(
        "import sys, time, pathlib, subprocess\n"
        "out, pidfile, child = sys.argv[1:]\n"
        "subprocess.Popen([sys.executable, child, pidfile])\n"
        "for _ in range(50):\n"
        "    if pathlib.Path(pidfile).exists():\n"
        "        break\n"
        "    time.sleep(0.05)\n"
        "pathlib.Path(out).write_bytes(b'z' * 2000)\n"
        "print('SUCCESS: done', flush=True)\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    out = tmp_path / "out.wav"
    pidfile = tmp_path / "child.pid"
    started = time.time()
    ok = engines._run_and_release(
        [sys.executable, "-u", str(leader), str(out), str(pidfile), str(child)],
        out,
        timeout=5,
    )
    elapsed = time.time() - started
    assert ok, "SUCCESS 后应判定合成成功"
    assert elapsed < 3, f"出声后应立刻停进程，实际等了 {elapsed:.1f}s"
    assert out.stat().st_size > 1000
    child_pid = int(pidfile.read_text(encoding="utf-8"))
    assert not _alive(child_pid), "模型子进程在完成后仍占内存"


def test_run_and_release_kills_on_timeout(tmp_path):
    script = tmp_path / "sleep.py"
    script.write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
    out = tmp_path / "missing.wav"
    started = time.time()
    ok = engines._run_and_release(
        [sys.executable, "-u", str(script)],
        out,
        timeout=1,
    )
    elapsed = time.time() - started
    assert not ok
    assert elapsed < 4, f"超时后应马上停进程，实际等了 {elapsed:.1f}s"
    assert not out.exists()


def _reset_worker_state():
    engines._stop_sovits_worker()
    engines._sovits_holds = 0
    engines._sovits_worker = None
    engines._sovits_worker_requests = 0
    engines._sovits_device_override = ""


def test_held_worker_reuses_one_process(tmp_path, monkeypatch):
    script = tmp_path / "fake_serve.py"
    script.write_text(
        "import json, os, sys, time, pathlib\n"
        "print('STAGE loading', flush=True)\n"
        "time.sleep(0.15)\n"
        "print('RESULT READY device=cpu', flush=True)\n"
        "for raw in sys.stdin:\n"
        "    raw = raw.strip()\n"
        "    if not raw:\n"
        "        continue\n"
        "    job = json.loads(raw)\n"
        "    if job.get('cmd') == 'stop':\n"
        "        break\n"
        "    if job.get('text') == 'boom':\n"
        "        print('RESULT ERROR bad ref', flush=True)\n"
        "        continue\n"
        "    pathlib.Path(job['output']).write_bytes(b'x' * 2000)\n"
        "    pathlib.Path(str(job['output']) + '.pid').write_text(str(os.getpid()))\n"
        "    print('RESULT SUCCESS 2000 ' + job['output'], flush=True)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(engines, "_worker_command", lambda: [sys.executable, "-u", str(script)])
    monkeypatch.setattr(engines, "_reap_orphan_direct_infer", lambda: None)
    monkeypatch.setattr(engines, "release_sovits_after_use", lambda: None)
    _reset_worker_state()
    out1 = tmp_path / "a.wav"
    out2 = tmp_path / "b.wav"
    engines.hold_sovits()
    pid = None
    try:
        assert engines._sovits_worker_request({"output": str(out1), "text": "一句"}, timeout=5)
        pid = int(Path(str(out1) + ".pid").read_text(encoding="utf-8"))
        assert _alive(pid)
        engines._finish_sovits_call()
        assert _alive(pid), "混剪会话未结束时，一句合成完不能关掉模型"
        assert engines._sovits_worker_request({"output": str(out2), "text": "二句"}, timeout=5)
        pid2 = int(Path(str(out2) + ".pid").read_text(encoding="utf-8"))
        assert pid == pid2, "同一轮里的两句必须复用同一个推理进程"
        assert engines._sovits_worker_request({"output": str(tmp_path / "c.wav"), "text": "boom"}, timeout=5) is False
        assert _alive(pid), "单句失败应保留已加载模型"
        assert engines._sovits_worker is not None
    finally:
        engines.release_sovits_hold()
    assert engines._sovits_holds == 0
    assert pid is not None
    assert not _alive(pid), "整轮结束后推理进程必须退出"


def test_small_ram_defaults_to_cpu():
    gib = 1024 ** 3
    assert engines.choose_sovits_device("", mps_available=True, ram_bytes=16 * gib) == "cpu"
    assert engines.choose_sovits_device("mps", mps_available=True, ram_bytes=16 * gib) == "mps"
    assert engines.choose_sovits_device("", mps_available=True, ram_bytes=32 * gib) == "mps"
    assert engines.choose_sovits_device("", mps_available=False, ram_bytes=32 * gib) == "cpu"
    assert engines.choose_sovits_device("cpu", mps_available=True, ram_bytes=64 * gib) == "cpu"


def test_worker_env_uses_cpu_on_16gb(monkeypatch):
    monkeypatch.delenv("AGRI_SOVITS_DEVICE", raising=False)
    monkeypatch.setattr(engines, "_host_ram_bytes", lambda: 16 * 1024 ** 3)
    engines._sovits_device_override = ""
    assert engines._worker_env().get("AGRI_SOVITS_DEVICE") == "cpu"


def _fake_worker(tmp_path, monkeypatch):
    script = tmp_path / "fake_idle_serve.py"
    script.write_text(
        "import json, os, sys, pathlib\n"
        "print('RESULT READY device=cpu', flush=True)\n"
        "for raw in sys.stdin:\n"
        "    job = json.loads(raw)\n"
        "    pathlib.Path(job['output']).write_bytes(b'x' * 2000)\n"
        "    pathlib.Path(str(job['output']) + '.pid').write_text(str(os.getpid()))\n"
        "    print('RESULT SUCCESS 2000 ' + job['output'], flush=True)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(engines, "_worker_command", lambda: [sys.executable, "-u", str(script)])
    monkeypatch.setattr(engines, "_reap_orphan_direct_infer", lambda: None)
    monkeypatch.setattr(engines, "release_sovits_after_use", lambda: None)
    monkeypatch.setattr(engines, "_start_sovits_idle_watch", lambda: None)
    monkeypatch.setattr(engines, "_SOVITS_IDLE_SECONDS", 600.0)
    _reset_worker_state()


def _speak(tmp_path, name):
    out = tmp_path / name
    assert engines._sovits_worker_request({"output": str(out), "text": "一句"}, timeout=5)
    return int(Path(str(out) + ".pid").read_text(encoding="utf-8"))


def test_idle_worker_unloads_inside_hold_and_reloads(tmp_path, monkeypatch):
    _fake_worker(tmp_path, monkeypatch)
    engines.hold_sovits()
    try:
        pid = _speak(tmp_path, "a.wav")
        assert engines._stop_idle_sovits_worker(now=time.time() + 601)
        assert engines._sovits_worker is None
        for _ in range(50):
            if not _alive(pid):
                break
            time.sleep(0.05)
        assert not _alive(pid), "空闲超时后模型进程必须退出"
        assert engines._sovits_holds == 1, "空闲卸载不能结束这一轮混剪"
        pid2 = _speak(tmp_path, "b.wav")
        assert pid2 != pid, "下一句应自动重新加载"
    finally:
        engines.release_sovits_hold()


def test_recently_used_worker_is_kept(tmp_path, monkeypatch):
    _fake_worker(tmp_path, monkeypatch)
    pid = _speak(tmp_path, "a.wav")
    try:
        assert not engines._stop_idle_sovits_worker(now=time.time() + 599)
        assert _alive(pid)
        monkeypatch.setattr(engines, "_SOVITS_IDLE_SECONDS", 0.0)
        assert not engines._stop_idle_sovits_worker(now=time.time() + 99999), "设为 0 时不应卸载"
        assert _alive(pid)
    finally:
        _reset_worker_state()


def test_idle_check_skips_while_request_holds_lock(tmp_path, monkeypatch):
    _fake_worker(tmp_path, monkeypatch)
    pid = _speak(tmp_path, "a.wav")
    entered = threading.Event()
    leave = threading.Event()

    def _busy():
        with engines._sovits_worker_lock:
            entered.set()
            leave.wait(5)

    busy = threading.Thread(target=_busy)
    busy.start()
    entered.wait(5)
    try:
        assert not engines._stop_idle_sovits_worker(now=time.time() + 99999), "合成中不能卸载"
        assert _alive(pid)
    finally:
        leave.set()
        busy.join()
        _reset_worker_state()
