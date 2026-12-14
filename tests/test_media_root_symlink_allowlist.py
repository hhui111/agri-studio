"""8899 /media 全站 404 修复的隔离回归测试（软链业务目录 + 白名单不放宽）。

只用临时目录与打桩，不读写线上注册表、不动线上台账。
运行：/opt/miniconda3/bin/python -m pytest tests/test_media_root_symlink_allowlist.py -q
"""
import json
import os
import sys
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

import api_matrix_publish as m  # noqa: E402


def _build(tmp_path):
    """造一个和线上同构的目录：Documents/业务目录 -> MacDisk/Workbenches/8899/业务目录，
    另加一个指向整盘的扇子链（Desktop/Windows磁盘 -> MacDisk）。"""
    disk = tmp_path / "MacDisk"
    biz_target = disk / "Workbenches" / "8899" / "账号管理与视频分发（Agri Matrix）"
    (biz_target / "04_成片与矩阵发布").mkdir(parents=True)
    video = biz_target / "04_成片与矩阵发布" / "R07.mp4"
    video.write_bytes(b"video-bytes")

    documents = tmp_path / "Documents"
    documents.mkdir()
    link = documents / "账号管理与视频分发（Agri Matrix）"
    link.symlink_to(biz_target, target_is_directory=True)

    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    (desktop / "Windows磁盘").symlink_to(disk, target_is_directory=True)
    return disk, biz_target, video, documents, desktop


def test_lexical_path_under_business_root_still_allowed(tmp_path):
    """登记路径字面就在 Documents 下时，即使解链后跳到 MacDisk 也必须放行。"""
    _disk, _biz, video, documents, _desktop = _build(tmp_path)
    registered = documents / "账号管理与视频分发（Agri Matrix）" / "04_成片与矩阵发布" / "R07.mp4"
    assert m._is_under_root(registered, [documents]) is True
    # 解链后的真实路径不在 Documents 下（这正是原缺陷成因）
    assert m._is_under_root(video, [documents]) is False


def test_whole_disk_is_never_whitelisted(tmp_path):
    """目录白名单绝不能把整盘或 home 放进来。"""
    disk, biz_target, video, documents, desktop = _build(tmp_path)
    assert m._is_under_root(disk, [documents]) is False
    assert m._is_under_root(video, [documents]) is False
    assert m._is_under_root(disk / "别的地方" / "x.mp4", [documents]) is False


def test_alias_scan_keeps_business_dir_and_drops_disk_root(tmp_path, monkeypatch):
    """软链别名只保留业务目录本身，指向整盘的扇子链必须剔除。"""
    disk, biz_target, _video, documents, desktop = _build(tmp_path)
    monkeypatch.setattr(m, "_MEDIA_ROOT_ALIAS_CACHE", {"at": 0.0, "roots": []})
    aliases = m._symlinked_business_aliases([documents, desktop])
    assert biz_target in aliases
    assert disk not in aliases
    assert m._is_under_root(disk, aliases) is False


def test_resolve_media_id_through_symlink(tmp_path, monkeypatch):
    """注册表里存 Documents 路径或已解链的 MacDisk 路径，都应能解析出可播放文件。"""
    _disk, biz_target, video, documents, _desktop = _build(tmp_path)
    registry = {}
    raw_path = str(documents / "账号管理与视频分发（Agri Matrix）" / "04_成片与矩阵发布" / "R07.mp4")
    for mid in ("media_docs_path", "media_disk_path"):
        registry[mid] = {"media_id": mid, "path": raw_path, "is_sensitive": False}
    registry["media_disk_path"]["path"] = str(video)

    reg_file = tmp_path / "media_registry.json"
    reg_file.write_text(json.dumps(registry), encoding="utf-8")
    monkeypatch.setattr(m, "MEDIA_REGISTRY_FILE", reg_file)
    monkeypatch.setattr(m, "_MEDIA_REGISTRY_CACHE", None)
    monkeypatch.setattr(m, "_MEDIA_REGISTRY_MTIME", 0)
    roots = [documents, biz_target]  # 业务根 + 软链目标（等价于 media_roots 修好后的结果）
    monkeypatch.setattr(m, "media_roots", lambda: roots)

    assert m.resolve_media_id("media_docs_path") is not None
    assert m.resolve_media_id("media_disk_path") is not None


def test_sensitive_and_private_still_blocked(tmp_path, monkeypatch):
    """放行软链不等于放宽隔离：敏感标记与私密目录依旧拦。"""
    _disk, biz_target, video, documents, _desktop = _build(tmp_path)
    registry = {
        "media_sensitive": {"media_id": "media_sensitive", "path": str(video), "is_sensitive": True},
    }
    reg_file = tmp_path / "media_registry.json"
    reg_file.write_text(json.dumps(registry), encoding="utf-8")
    monkeypatch.setattr(m, "MEDIA_REGISTRY_FILE", reg_file)
    monkeypatch.setattr(m, "_MEDIA_REGISTRY_CACHE", None)
    monkeypatch.setattr(m, "_MEDIA_REGISTRY_MTIME", 0)
    monkeypatch.setattr(m, "media_roots", lambda: [documents, biz_target])
    assert m.resolve_media_id("media_sensitive") is None
    assert m.resolve_media_id("media_sensitive", allow_sensitive=True) is not None

    # 隐私禁区不受白名单影响
    assert m._is_under_root(Path.home() / ".ssh" / "id_rsa", m.media_roots()) is False
    assert m._is_under_root(Path(str(documents) + "/../.ssh/id_rsa"), [documents]) is False
