"""路径A文案防重回归测试。只用临时台账和临时数据目录，不读写线上数据、不调模型、不连平台。"""
import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT.parent)]

import api_browser_publish  # noqa: E402
import real_shot_dedup as d  # noqa: E402

YLH = "YLHTD2026000001"
OLD_COPY = "想在南充仪陇做蚕桑产业的老板看过来，这块桑园带三座蚕棚，丝厂保底收购，转让费只要五万。"


def _spec(n, title=None, copy_text=None, clauses=None, hook=None):
    return {
        "title": title or f"第{n}号全新角度标题{'甲乙丙丁'[n]}{'春夏秋冬'[n]}{n}",
        "copywriting": copy_text or {0: "水源路网全部通达雨季不怕涝", 1: "老桑树根系稳产叶量足够喂蚕", 2: "地租从茧款里扣减轻现金压力", 3: "业主愿意带一季技术陪跑指导"}[n],
        "clauses": clauses or [f"这是第{n}条{'东南西北'[n]}专用的口播内容{'一二三四'[n]}{'金木水火'[n]}"],
        "hook_line1": hook or {0: "雨季不涝的好地", 1: "稳产老桑", 2: "茧款抵地租", 3: "技术陪跑"}[n],
        "topic": " ".join(f"#标签{n}{i}" for i in range(5)),
    }


def _media(tmp_path, count=4):
    out = []
    for i in range(count):
        p = tmp_path / f"{YLH}_现场图_{i}.jpg"
        p.write_bytes(f"img{i}".encode())
        out.append(p)
    return out


@pytest.fixture
def env(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    return tmp_path / "ledger.json", data


def _publish_row(path=f"/x/{YLH}_x/a.mp4", title="南充仪陇246亩盛产桑园", copy_text=OLD_COPY, platform="wechat", success=True):
    return {"platform": platform, "slot": "1", "title": title, "topic": f"{copy_text}\n\n#旧话题 #芋灵辉农业",
            "video_path": path, "mode": "publish", "success": success, "ts": "2026-11-03 22:34:00"}


def _write_log(data, *rows):
    (data / "browser_publish_records.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), "utf-8")


def test_published_copy_with_new_title_is_blocked(env):
    """上午的情况：任务已归档，只有发布记录留着文案。换了标题也必须拦下。"""
    ledger, data = env
    _write_log(data, _publish_row())
    history = d.collect_history(YLH, ledger, data)
    conflicts = d.check_specs([_spec(0, title="完全不同的新标题", copy_text=OLD_COPY)], history)
    assert any(c["field"] == "copywriting" for c in conflicts)
    assert "旧话题" in history["records"][0]["tags"]


def test_other_resource_publish_record_is_ignored(env):
    ledger, data = env
    _write_log(data, _publish_row(path="/x/YLHTD2026999999_y/a.mp4"))
    assert d.collect_history(YLH, ledger, data)["records"] == []


def test_same_title_different_copy_both_kept(env):
    ledger, data = env
    other = "这段是后来重写的另一版文案，和前面那版一个字都不一样，讲的是水源和路网条件。"
    _write_log(data, _publish_row(), _publish_row(copy_text=other))
    history = d.collect_history(YLH, ledger, data)
    assert len(history["records"]) == 2
    assert any(c["field"] == "copywriting" for c in d.check_specs([_spec(0, copy_text=other)], history))


def test_merge_fills_gaps_and_unions_tags():
    merged = d._merge_records([
        d._history_record("同一标题", "文案", "", "#甲"),
        d._history_record("同一标题", "", "口播内容", "#乙"),
    ])
    assert len(merged) == 1
    assert merged[0]["script"] == "口播内容" and set(merged[0]["tags"]) == {"甲", "乙"}


def test_reused_sentence_is_blocked_even_if_rest_differs(env):
    ledger, data = env
    _write_log(data, _publish_row(copy_text="丝厂保底收购不愁销路。" + "前面那版讲的全是别的内容" * 6))
    history = d.collect_history(YLH, ledger, data)
    spec = _spec(0, copy_text="丝厂保底收购不愁销路。" + "这一版讲的是完全另外的角度和事情" * 6)
    assert any("整句" in c["message"] for c in d.check_specs([spec], history))


def test_reused_clause_inside_one_batch_is_blocked():
    a, b = _spec(0, clauses=["这句口播两条视频都在用的", "第一条其他内容"]), _spec(1, clauses=["这句口播两条视频都在用的", "第二条别的说法"])
    assert any("整句" in c["message"] for c in d.check_specs([a, b], {"records": []}))


def test_own_copy_may_repeat_own_script():
    s = _spec(0, copy_text="这句话文案和口播都有的内容。", clauses=["这句话文案和口播都有的内容"])
    assert not [c for c in d.check_specs([s], {"records": []}) if c["field"] != "topic"]


def test_same_hook_is_blocked():
    a, b = _spec(0, hook="天然U型半岛好风水"), _spec(1, hook="天然U型半岛好风水")
    assert any(c["field"] == "hook" for c in d.check_specs([a, b], {"records": []}))


def test_second_run_of_same_specs_blocked_and_nothing_reserved(env, tmp_path):
    ledger, data = env
    specs = [_spec(i) for i in range(4)]
    plan = d.plan_run(YLH, json.loads(json.dumps(specs)), _media(tmp_path), ledger=ledger, data_dir=data)
    assert plan["run_no"] == 1
    with pytest.raises(d.DedupError) as err:
        d.plan_run(YLH, json.loads(json.dumps(specs)), _media(tmp_path), ledger=ledger, data_dir=data)
    fields = {c["field"] for c in err.value.conflicts}
    assert {"title", "copywriting", "script", "hook"} <= fields
    assert "material" not in fields  # 第一次只生成没核销，素材不算用过
    assert len(d.list_runs(YLH, ledger)) == 1


# ---------------------------------------------------------------- 素材按发布状态分档

def _run_once(ledger, data, media, start=0):
    specs = [_spec(i) for i in range(4)]
    plan = d.plan_run(YLH, specs, media, ledger=ledger, data_dir=data)
    for i in range(4):
        d.mark_video_rendered(YLH, plan["run_id"], i + 1, f"/out/{YLH}_b{start}_{i + 1}.mp4", ledger=ledger)
    return plan, specs


def _tasks(data, *rows):
    (data / "publish_tasks.json").write_text(json.dumps(list(rows), ensure_ascii=False), "utf-8")


_SECOND = [
    ("鱼塘边上的果园带冷库", "冷库容量够放三千斤鲜果，采摘季不用愁压价", "冷库就在果园门口装车方便", "冷库直通"),
    ("山脚茶园缓坡好采摘", "坡度平缓采茶工好招，春茶头采能卖上好价钱", "缓坡茶园雇人采摘成本低", "缓坡好采"),
    ("河谷稻田灌溉渠自流", "引水渠自流进田不用抽水，电费一年省下好几千", "自流灌溉省掉了抽水电费", "自流灌溉"),
    ("村口大棚带育苗车间", "育苗车间恒温恒湿，一年能出四茬菜苗供周边", "恒温育苗一年四茬供应", "四茬育苗"),
]


def _second_specs():
    return [_spec(i, title=t, copy_text=c, clauses=[k], hook=h) | {"topic": " ".join(f"#二批{i}{n}" for n in range(5))}
            for i, (t, c, k, h) in enumerate(_SECOND)]


def test_published_video_materials_are_blocked(env, tmp_path):
    ledger, data = env
    media = _media(tmp_path)
    plan, specs = _run_once(ledger, data, media)
    _tasks(data, {"id": f"pub_{YLH.lower()}_1", "ylh_id": YLH, "status": "已发布",
                  "video_path": f"/out/{YLH}_b0_1.mp4", "title": specs[0]["title"]})
    fresh, blocked = d.classify_materials(media, d.collect_history(YLH, ledger, data))
    used = {m["name"] for m in plan["groups"][0]}
    assert {m["name"] for m in blocked} == used and all("已发布" in m["reason"] for m in blocked)
    assert used.isdisjoint(m["name"] for m in fresh)


def test_verified_unpublished_materials_only_warn(env, tmp_path):
    ledger, data = env
    media = _media(tmp_path)
    plan, specs = _run_once(ledger, data, media)
    _tasks(data, *[{"id": f"pub_{YLH.lower()}_{i}", "ylh_id": YLH, "status": "待发布", "quality_confirmed": True,
                    "video_path": f"/out/{YLH}_b0_{i + 1}.mp4", "title": specs[i]["title"]} for i in range(4)])
    plan2 = d.plan_run(YLH, _second_specs(), media, ledger=ledger, data_dir=data)
    assert len(plan2["material_warnings"]) == 4
    assert all("已核销，还没发布" in w["message"] for w in plan2["material_warnings"])


def test_draft_and_voided_videos_free_their_materials(env, tmp_path):
    ledger, data = env
    media = _media(tmp_path)
    _plan, specs = _run_once(ledger, data, media)
    _tasks(data, {"id": f"pub_{YLH.lower()}_1", "ylh_id": YLH, "status": "放弃发布",
                  "video_path": f"/out/{YLH}_b0_1.mp4", "title": specs[0]["title"]})
    plan2 = d.plan_run(YLH, _second_specs(), media, ledger=ledger, data_dir=data)
    assert plan2["material_warnings"] == [] and len([m for g in plan2["groups"] for m in g]) == 4


def test_other_module_tasks_do_not_occupy_materials(env, tmp_path):
    ledger, data = env
    media = _media(tmp_path)
    _tasks(data, {"id": f"pub_kb_{YLH.lower()}_1", "ylh_id": YLH, "status": "已发布", "video_id": "v1",
                  "job_id": f"job_kb_{YLH}_1", "title": "知识视频", "video_path": f"/kb/{YLH}_k.mp4",
                  "selected_materials": [str(m) for m in media]})
    fresh, blocked = d.classify_materials(media, d.collect_history(YLH, ledger, data))
    assert blocked == [] and len(fresh) == 4


def test_unused_materials_are_picked_before_draft_ones(env, tmp_path):
    ledger, data = env
    first = _media(tmp_path)
    plan, _ = _run_once(ledger, data, first)
    extra = []
    for i in range(4, 8):
        p = tmp_path / f"{YLH}_现场图_{i}.jpg"
        p.write_bytes(f"img{i}".encode())
        extra.append(p)
    plan2 = d.plan_run(YLH, _second_specs(), first + extra, ledger=ledger, data_dir=data)
    # 每条先拿没用过的，只生成过的排在后面补位
    assert {g[0]["name"] for g in plan2["groups"]} == {p.name for p in extra}
    assert all(m.get("rank", 0) == 1 for g in plan2["groups"] for m in g[1:])


def test_four_materials_each_used_once(env, tmp_path):
    ledger, data = env
    plan = d.plan_run(YLH, [_spec(i) for i in range(4)], _media(tmp_path), ledger=ledger, data_dir=data)
    names = [m["name"] for group in plan["groups"] for m in group]
    assert len(names) == len(set(names)) == 4


def test_interrupted_run_keeps_rendered_video_only(env, tmp_path):
    """中断时：已出片的继续占用，没出片的归还。"""
    ledger, data = env
    specs = [_spec(i) for i in range(4)]
    plan = d.plan_run(YLH, json.loads(json.dumps(specs)), _media(tmp_path), ledger=ledger, data_dir=data)
    d.mark_video_rendered(YLH, plan["run_id"], 1, "/out/1.mp4", ledger=ledger)
    d.release_run(YLH, plan["run_id"], "中断", ledger=ledger)
    assert d.list_runs(YLH, ledger)[0]["status"] == "partial"
    history = d.collect_history(YLH, ledger, data)
    assert [r["title"] for r in history["records"]] == [specs[0]["title"]]
    assert len({m["name"] for m in history["materials"]}) == len(plan["groups"][0])
    assert any(c["video"] == 1 for c in d.check_specs([specs[0]], history))


def test_interrupted_run_without_output_releases_everything(env, tmp_path):
    ledger, data = env
    plan = d.plan_run(YLH, [_spec(i) for i in range(4)], _media(tmp_path), ledger=ledger, data_dir=data)
    d.release_run(YLH, plan["run_id"], "中断", ledger=ledger)
    assert d.list_runs(YLH, ledger)[0]["status"] == "released"
    assert d.collect_history(YLH, ledger, data) == {"records": [], "materials": []}


def test_manual_release_returns_rendered_too(env, tmp_path):
    ledger, data = env
    plan = d.plan_run(YLH, [_spec(i) for i in range(4)], _media(tmp_path), ledger=ledger, data_dir=data)
    d.mark_video_rendered(YLH, plan["run_id"], 1, "/out/1.mp4", ledger=ledger)
    d.release_run(YLH, plan["run_id"], "手动", keep_rendered=False, ledger=ledger)
    assert d.collect_history(YLH, ledger, data)["records"] == []


def test_exclusion_prompt_contains_published_copy(env):
    ledger, data = env
    _write_log(data, _publish_row())
    assert OLD_COPY[:20] in d.exclusion_prompt(d.collect_history(YLH, ledger, data))


@pytest.mark.parametrize("kwargs,blocked", [
    ({}, True),
    ({"platform": "douyin"}, False),
    ({"success": False}, False),
    ({"path": "/x/YLHTD2026999999_y/a.mp4"}, False),
])
def test_publish_gate_checks_caption(tmp_path, kwargs, blocked):
    log = tmp_path / "log.jsonl"
    log.write_text(json.dumps(_publish_row(**kwargs), ensure_ascii=False), "utf-8")
    with patch.object(api_browser_publish, "BROWSER_PUBLISH_LOG", log):
        hit, _ = api_browser_publish._check_caption_against_published(
            "wechat", f"/x/{YLH}_x/new.mp4", OLD_COPY + "\n#新话题")
    assert hit is blocked


def test_title_only_check_ignores_old_rows_without_path(tmp_path):
    """合成前只查标题，不传路径。路径为空的旧记录不能被当成“同一视频”，否则所有合成都被拦。"""
    log = tmp_path / "log.jsonl"
    log.write_text(json.dumps({"success": True, "platform": "wechat", "slot": "1", "title": "毫不相关的旧标题内容",
                               "video_path": "", "ts": "2026-10-28"}, ensure_ascii=False), "utf-8")
    empty_tasks = tmp_path / "tasks.json"
    empty_tasks.write_text("[]", "utf-8")
    with patch.object(api_browser_publish, "BROWSER_PUBLISH_LOG", log), \
         patch.object(api_browser_publish, "LEDGER_MD_PATH", tmp_path / "none.md"), \
         patch("creator_paths.MATRIX_TASKS_FILE", empty_tasks):
        assert api_browser_publish.check_duplicate_publish_gate("wechat", "1", "", "天气晴好适合下地种些什么新品种蔬菜呢") == (False, "")
        hit, _ = api_browser_publish.check_duplicate_publish_gate("wechat", "1", "", "毫不相关的旧标题内容")
    assert hit


def test_grade_media_matches_generation_rules(env, tmp_path):
    """素材列表的状态和生成时一致：已发布用过的不能选，已核销未发布的能选，分批库里的副本只算一个。"""
    ledger, data = env
    media = _media(tmp_path, count=6)
    plan, specs = _run_once(ledger, data, media[:4])
    _tasks(data,
           {"id": f"pub_{YLH.lower()}_1", "ylh_id": YLH, "status": "已发布",
            "video_path": f"/out/{YLH}_b0_1.mp4", "title": specs[0]["title"]},
           {"id": f"pub_{YLH.lower()}_2", "ylh_id": YLH, "status": "待发布", "quality_confirmed": True,
            "video_path": f"/out/{YLH}_b0_2.mp4", "title": specs[1]["title"]})
    batch = tmp_path / "batch"
    batch.mkdir()
    copy = batch / media[5].name
    copy.write_bytes(media[5].read_bytes())
    grades = d.grade_media(YLH, media + [copy], ledger=ledger, data_dir=data)
    published = {m["path"] for m in plan["groups"][0]}
    verified = {m["path"] for m in plan["groups"][1]}
    assert all(grades[p]["state"] == "blocked" for p in published)
    assert all(grades[p]["state"] == "warn" for p in verified)
    assert grades[str(media[5])]["state"] == "free" and grades[str(copy)]["state"] == "copy"
    usable = [p for p, g in grades.items() if g["state"] in ("free", "warn")]
    fresh, _ = d.classify_materials([Path(p) for p in usable], d.collect_history(YLH, ledger, data))
    assert len(fresh) == len(usable)  # 列表里能选的，生成时也都能用


def test_original_with_slices_yields_to_slices(env, tmp_path):
    """原片已切过时只用切片，原片不能把自己的切片判成画面重叠。"""
    ledger, data = env
    raw = tmp_path / f"{YLH}_现场视频_02_微信视频.mp4"
    raw.write_bytes(b"raw")
    slices = []
    for i, start in enumerate((0.0, 4.5, 9.0)):
        p = tmp_path / f"SLICE_{YLH}_现场视频_02__{start}s_片段{i}.mp4"
        p.write_bytes(f"s{i}".encode())
        slices.append(p)
    fresh, blocked = d.classify_materials([raw] + slices, {"records": [], "materials": []}, probe=lambda p: 4.5)
    assert {m["name"] for m in fresh} == {p.name for p in slices}
    assert [m["reason"] for m in blocked] == [d.SLICED_ORIGINAL_REASON]
    states = d.grade_media(YLH, [raw] + slices, probe=lambda p: 4.5, ledger=ledger, data_dir=data)
    assert states[str(raw)]["state"] == "copy"
    assert all(states[str(p)]["state"] == "free" for p in slices)
