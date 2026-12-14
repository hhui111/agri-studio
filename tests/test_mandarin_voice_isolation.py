"""四川话改动不得进入未指定方言的普通话口播。"""
import random

import api_local_voice_engines
import api_voice_roles


def _library():
    return list(api_voice_roles.VOICE_ROLE_LIBRARY)


def test_unknown_role_falls_back_to_mandarin_edge():
    role = api_voice_roles.get_voice_role("zh-CN-YunyangNeural")
    assert role["accent"] == "mandarin"
    assert not role.get("use_sovits")
    assert role["id"] == "mandarin_male_expert"


def test_named_mandarin_and_sichuan_roles_stay_distinct():
    mandarin = api_voice_roles.get_voice_role("mandarin_male_sales")
    sichuan = api_voice_roles.get_voice_role("sichuan_real_master")
    assert mandarin["accent"] == "mandarin"
    assert mandarin["edge_voice"] == "zh-CN-YunxiNeural"
    assert not mandarin.get("use_sovits")
    assert sichuan["accent"] == "sichuan"
    assert sichuan.get("use_sovits") is True


def test_plain_random_never_picks_sichuan(monkeypatch):
    roles = _library()
    monkeypatch.setattr(api_voice_roles, "get_available_voice_ids", lambda: [r["id"] for r in roles])
    monkeypatch.setattr(api_voice_roles, "list_voice_roles", lambda group=None: roles)
    seen = set()
    for seed in range(40):
        random.seed(seed)
        seen.add(api_voice_roles.pick_random_voice_role("random"))
    sichuan_ids = {r["id"] for r in roles if r.get("accent") == "sichuan"}
    assert seen.isdisjoint(sichuan_ids)
    assert "doubao_sichuan_female" not in seen
    assert "mandarin_male_sales" in seen


def test_explicit_sichuan_group_still_locks_sichuan(monkeypatch):
    roles = _library()
    mandarin_ids = [r["id"] for r in roles if r.get("accent") == "mandarin"]
    monkeypatch.setattr(api_voice_roles, "get_available_voice_ids", lambda: mandarin_ids)
    monkeypatch.setattr(api_voice_roles, "list_voice_roles", lambda group=None: roles)
    random.seed(1)
    picked = api_voice_roles.pick_random_voice_role("group:四川纯正方言")
    role = api_voice_roles.get_voice_role(picked)
    assert role["accent"] == "sichuan"
    assert role["group"] == "四川纯正方言"


def test_mandarin_role_does_not_enter_sovits_or_sichuan_accent():
    role = api_voice_roles.get_voice_role("mandarin_female_host")
    assert api_local_voice_engines.should_try_sovits(role) is False
    assert (role.get("accent") == "sichuan") is False


def test_worker_env_drops_leftover_sichuan_accent(monkeypatch):
    monkeypatch.setenv("AGRI_SOVITS_ACCENT", "sichuan")
    monkeypatch.delenv("AGRI_SOVITS_DEVICE", raising=False)
    env = api_local_voice_engines._worker_env()
    assert "AGRI_SOVITS_ACCENT" not in env
