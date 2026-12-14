#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Yulinghui oral narration voice-role library."""

import random

VOICE_ROLE_LIBRARY = [
    # 🌶️ 纯正四川真人实录克隆音色矩阵（基于用户实录微信真人口播音频，五大业务全覆盖，短视频黄金节奏 1.12~1.18x）
    {"id": "sichuan_real_master", "name": "🌶️ 四川真人原声·勘验老把式", "group": "四川纯正方言", "gender": "male", "accent": "sichuan", "use_sovits": True, "sovits_ref": "四川地道原声_老把式_黄金短片段", "sovits_speed": 1.14, "doubao_voice": "zh_male_m191_uranus_bigtts", "edge_voice": "zh-CN-YunyangNeural", "rate": "+6%", "pitch": "0Hz", "style": "用户真人微信实录纯正四川话，地道川味调值、底气扎实，适合土地流转现场勘验、水电路排查"},
    {"id": "sichuan_real_policy", "name": "🌶️ 四川真人原声·政策明白人", "group": "四川纯正方言", "gender": "male", "accent": "sichuan", "use_sovits": True, "sovits_ref": "四川地道原声_政策明白人_黄金短片段", "sovits_speed": 1.12, "doubao_voice": "zh_male_m191_uranus_bigtts", "edge_voice": "zh-CN-YunyangNeural", "rate": "+4%", "pitch": "0Hz", "style": "用户真人微信实录纯正四川话，从容沉稳、盖碗茶龙门阵腔调，适合农业政策补贴、基本农田红线合规解读"},
    {"id": "sichuan_real_spicy", "name": "🌶️ 四川真人原声·带货把式", "group": "四川纯正方言", "gender": "male", "accent": "sichuan", "use_sovits": True, "sovits_ref": "四川地道原声_带货把式_黄金短片段", "sovits_speed": 1.18, "doubao_voice": "zh_male_m191_uranus_bigtts", "edge_voice": "zh-CN-YunxiNeural", "rate": "+8%", "pitch": "+1Hz", "style": "用户真人微信实录纯正四川话，明快热忱、极富感染力，适合源头鲜果地头现采、助农带货爆款口播"},
    {"id": "sichuan_real_platform", "name": "🌶️ 四川真人原声·平台直联", "group": "四川纯正方言", "gender": "male", "accent": "sichuan", "use_sovits": True, "sovits_ref": "四川地道原声_平台直联_黄金短片段", "sovits_speed": 1.14, "doubao_voice": "zh_male_m191_uranus_bigtts", "edge_voice": "zh-CN-YunjianNeural", "rate": "+6%", "pitch": "0Hz", "style": "用户真人微信实录纯正四川话，底气充沛、诚信真实、掷地有声，适合芋灵辉V2R土地直联平台求真号召"},
    {"id": "sichuan_real_agri", "name": "🌶️ 四川真人原声·农技专家", "group": "四川纯正方言", "gender": "male", "accent": "sichuan", "use_sovits": True, "sovits_ref": "四川地道原声_农技专家_黄金短片段", "sovits_speed": 1.12, "doubao_voice": "zh_male_m191_uranus_bigtts", "edge_voice": "zh-CN-YunyangNeural", "rate": "+4%", "pitch": "-1Hz", "style": "用户真人微信实录纯正四川话，朴实亲切、温和叮嘱、经验老到，适合大棚温湿度管护、水肥控制与农技指导"},
    # 普通话男声
    {"id": "mandarin_male_expert", "name": "普通话男声-农技专家", "group": "普通话男声", "gender": "male", "accent": "mandarin", "edge_voice": "zh-CN-YunyangNeural", "rate": "-2%", "pitch": "-2Hz", "style": "专业可靠，适合政策、农技、项目说明"},
    {"id": "mandarin_male_boss", "name": "普通话男声-项目老板", "group": "普通话男声", "gender": "male", "accent": "mandarin", "edge_voice": "zh-CN-YunjianNeural", "rate": "-4%", "pitch": "-3Hz", "style": "沉稳有分量，适合招商、土地流转"},
    {"id": "mandarin_male_sales", "name": "普通话男声-带货主播", "group": "普通话男声", "gender": "male", "accent": "mandarin", "edge_voice": "zh-CN-YunxiNeural", "rate": "+6%", "pitch": "+2Hz", "style": "节奏明快，适合短视频卖点口播"},
    {"id": "mandarin_male_youth", "name": "普通话男声-阳光青年", "group": "普通话男声", "gender": "male", "accent": "mandarin", "edge_voice": "zh-CN-YunxiNeural", "rate": "+3%", "pitch": "+4Hz", "style": "亲和自然，适合探地、现场走拍"},
    {"id": "mandarin_male_news", "name": "普通话男声-新闻播报", "group": "普通话男声", "gender": "male", "accent": "mandarin", "edge_voice": "zh-CN-YunyangNeural", "rate": "0%", "pitch": "0Hz", "style": "清晰稳重，适合公告、政策解读"},
    # 普通话女声
    {"id": "mandarin_female_host", "name": "普通话女声-亲切主持", "group": "普通话女声", "gender": "female", "accent": "mandarin", "edge_voice": "zh-CN-XiaoxiaoNeural", "rate": "+2%", "pitch": "+2Hz", "style": "温和亲切，适合农业宣传片"},
    {"id": "mandarin_female_consultant", "name": "普通话女声-咨询顾问", "group": "普通话女声", "gender": "female", "accent": "mandarin", "edge_voice": "zh-CN-XiaoyiNeural", "rate": "0%", "pitch": "+1Hz", "style": "清楚耐听，适合项目介绍和客户咨询"},
    {"id": "mandarin_female_emotion", "name": "普通话女声-情感种草", "group": "普通话女声", "gender": "female", "accent": "mandarin", "edge_voice": "zh-CN-XiaoyiNeural", "rate": "-2%", "pitch": "+2Hz", "style": "更有感染力，适合生活化农业内容"},
    {"id": "mandarin_female_fast", "name": "普通话女声-快节奏主播", "group": "普通话女声", "gender": "female", "accent": "mandarin", "edge_voice": "zh-CN-XiaoxiaoNeural", "rate": "+8%", "pitch": "+4Hz", "style": "活泼利落，适合信息流短视频"},
    {"id": "mandarin_female_story", "name": "普通话女声-故事旁白", "group": "普通话女声", "gender": "female", "accent": "mandarin", "edge_voice": "zh-CN-XiaoyiNeural", "rate": "-4%", "pitch": "-1Hz", "style": "柔和叙事，适合乡村故事和案例"},
    # 四川口音男声（参数模拟/旧版）
    {"id": "sichuan_male_broker", "name": "🌶️ 四川男声-土地经纪", "group": "四川口音男声", "gender": "male", "accent": "sichuan", "use_sovits": True, "sovits_ref": "本人原声_稳定版", "sovits_speed": 1.1, "edge_voice": "zh-CN-YunxiNeural", "rate": "+4%", "pitch": "-1Hz", "style": "熟人介绍感，适合土地流转带看"},
    {"id": "sichuan_male_live", "name": "🌶️ 四川男声-直播讲解", "group": "四川口音男声", "gender": "male", "accent": "sichuan", "use_sovits": True, "sovits_ref": "本人原声_稳定版", "sovits_speed": 1.2, "edge_voice": "zh-CN-YunxiNeural", "rate": "+8%", "pitch": "+1Hz", "style": "热情直接，适合快节奏口播"},
    {"id": "sichuan_male_policy", "name": "🌶️ 四川男声-政策明白人", "group": "四川口音男声", "gender": "male", "accent": "sichuan", "use_sovits": True, "sovits_ref": "本人原声_稳定版", "sovits_speed": 0.95, "edge_voice": "zh-CN-YunyangNeural", "rate": "-1%", "pitch": "0Hz", "style": "通俗解释，适合政策和补贴说明"},
    # 四川口音女声（使用 GPT-SoVITS 本地克隆 + 四川话韵律）
    {"id": "sichuan_female_consultant", "name": "🌶️ 四川女声-本地顾问", "group": "四川口音女声", "gender": "female", "accent": "sichuan", "use_sovits": True, "sovits_ref": "本人原声_v3高精度", "sovits_speed": 1.0, "edge_voice": "zh-CN-XiaoyiNeural", "rate": "0%", "pitch": "+1Hz", "style": "清晰可信，适合客户咨询转化"},
    {"id": "sichuan_female_sales", "name": "🌶️ 四川女声-热情带看", "group": "四川口音女声", "gender": "female", "accent": "sichuan", "use_sovits": True, "sovits_ref": "本人原声_v3高精度", "sovits_speed": 1.15, "edge_voice": "zh-CN-XiaoxiaoNeural", "rate": "+7%", "pitch": "+3Hz", "style": "热情、有行动号召，适合短视频投放"},
    {"id": "sichuan_female_story", "name": "🌶️ 四川女声-乡村故事", "group": "四川口音女声", "gender": "female", "accent": "sichuan", "use_sovits": True, "sovits_ref": "本人原声_v3高精度", "sovits_speed": 0.9, "edge_voice": "zh-CN-XiaoyiNeural", "rate": "-3%", "pitch": "+1Hz", "style": "有生活气，适合乡村、民宿、农家乐"},
    {"id": "sichuan_female_news", "name": "🌶️ 四川女声-信息播报", "group": "四川口音女声", "gender": "female", "accent": "sichuan", "use_sovits": True, "sovits_ref": "本人原声_v3高精度", "sovits_speed": 1.0, "edge_voice": "zh-CN-XiaoyiNeural", "rate": "+1%", "pitch": "0Hz", "style": "干净清楚，适合批量资讯口播"},

    # 豆包高质量音色 (Volcengine Seed-TTS)
    {"id": "doubao_female_gentle", "name": "豆包女声-温柔知性", "group": "豆包高质量音色", "gender": "female", "accent": "mandarin", "doubao_voice": "zh_female_vv_uranus_bigtts", "edge_voice": "zh-CN-XiaoxiaoNeural", "style": "细腻温柔，适合农技科普、情感共鸣"},
    {"id": "doubao_male_steady", "name": "豆包男声-沉稳磁性", "group": "豆包高质量音色", "gender": "male", "accent": "mandarin", "doubao_voice": "zh_male_ad_xl", "edge_voice": "zh-CN-YunjianNeural", "style": "沉稳大气，适合政策解读、新闻纪实"},
    {"id": "doubao_female_sales", "name": "豆包女声-带货活力", "group": "豆包高质量音色", "gender": "female", "accent": "mandarin", "doubao_voice": "zh_female_live_xl", "edge_voice": "zh-CN-XiaoxiaoNeural", "style": "热情洋溢，带货属性强，适合流量短视频"},
    {"id": "doubao_male_youth", "name": "豆包男声-阳光朝气", "group": "豆包高质量音色", "gender": "male", "accent": "mandarin", "doubao_voice": "zh_male_sun_xl", "edge_voice": "zh-CN-YunxiNeural", "style": "阳光干练，适合探地、外景主持"},
    {"id": "doubao_storyteller", "name": "豆包男声-沧桑故事", "group": "豆包高质量音色", "gender": "male", "accent": "mandarin", "doubao_voice": "zh_male_story_xl", "edge_voice": "zh-CN-YunyangNeural", "style": "充满阅历，适合三农纪录片、人物纪实"},
    
    # 豆包四川方言音色 (Seed-TTS 2.0 原生多方言能力)
    {"id": "doubao_sichuan_female", "name": "🌶️ 豆包女声-四川小何", "group": "豆包四川方言", "gender": "female", "accent": "sichuan", "doubao_voice": "zh_female_xiaohe_uranus_bigtts", "edge_voice": "zh-CN-XiaoxiaoNeural", "style": "清脆灵动，自带原生四川语调，适合本地生活"},
    {"id": "doubao_sichuan_male", "name": "🌶️ 豆包男声-四川云舟", "group": "豆包四川方言", "gender": "male", "accent": "sichuan", "doubao_voice": "zh_male_m191_uranus_bigtts", "edge_voice": "zh-CN-YunjianNeural", "style": "沉稳干练，四川话口播自然，适合本地招商"},
]


def list_voice_roles(group=None):
    roles = list(VOICE_ROLE_LIBRARY)
    
    # 动态融入本地专属音频资产
    try:
        import api_local_voice_engines
        local_refs = api_local_voice_engines.list_local_voice_refs() or []
        
        # 内置角色已绑定的参考音频，不需要重复作为新角色列出
        bound_refs = {r.get("sovits_ref") for r in roles if r.get("sovits_ref")}
        
        for ref in local_refs:
            ref_name = ref.get("name")
            if ref_name not in bound_refs:
                # 包装为动态本地克隆音色
                name_prefix = "👤 本人克隆：" if ("本人" in ref_name or "原声" in ref_name) else "🎙️ 录音克隆："
                accent = "sichuan" if "四川" in ref_name else "mandarin"
                accent_zh = "四川话" if accent == "sichuan" else "普通话"
                
                roles.append({
                    "id": f"dynamic_local_{ref_name}",
                    "name": f"{name_prefix}{ref_name}",
                    "group": f"本地克隆{accent_zh}男声" if "男" in ref_name else f"本地克隆{accent_zh}女声",
                    "gender": "male" if "男" in ref_name else "female",
                    "accent": accent,
                    "use_sovits": True,
                    "sovits_ref": ref_name,
                    "sovits_speed": 1.0,
                    "edge_voice": "zh-CN-YunyangNeural" if "男" in ref_name else "zh-CN-XiaoxiaoNeural",
                    "rate": "0%",
                    "pitch": "0Hz",
                    "style": f"基于本地专属音频 {ref_name} 的动态语音合成"
                })
    except Exception as e:
        print(f"⚠️ 融入本地专属音频遇到异常 (忽略): {e}", flush=True)

    if not group or group == "all":
        return roles
    return [v for v in roles if v.get("group") == group or v.get("accent") == group or group in v.get("group", "")]


def _fallback_mandarin_role():
    """查无此角色时回到普通话 Edge，不能落到音色库第一条四川话上。"""
    for role in VOICE_ROLE_LIBRARY:
        if role.get("accent") == "mandarin" and not role.get("use_sovits"):
            return role
    return VOICE_ROLE_LIBRARY[0]


def _role_is_sichuan(role):
    if not role:
        return False
    if role.get("accent") == "sichuan":
        return True
    text = f"{role.get('group') or ''}{role.get('name') or ''}"
    return "四川" in text


def get_voice_role(role_id):
    # 首先查内置的
    for role in VOICE_ROLE_LIBRARY:
        if role["id"] == role_id:
            return role
            
    # 其次支持动态生成的 ID
    if role_id and role_id.startswith("dynamic_local_"):
        ref_name = role_id[len("dynamic_local_"):]
        accent = "sichuan" if "四川" in ref_name else "mandarin"
        return {
            "id": role_id,
            "name": ref_name,
            "gender": "male" if "男" in ref_name else "female",
            "accent": accent,
            "use_sovits": True,
            "sovits_ref": ref_name,
            "sovits_speed": 1.0,
            "edge_voice": "zh-CN-YunyangNeural" if "男" in ref_name else "zh-CN-XiaoxiaoNeural",
            "rate": "0%",
            "pitch": "0Hz",
        }
        
    return _fallback_mandarin_role()


def get_available_voice_ids():
    """返回当前真正可用的音色 ID 列表（Edge 总是可用，Sovits 需服务在线且有参考音频）。"""
    try:
        report = check_voice_library_availability(verbose=False)
        return [d["id"] for d in report.get("details", []) if d.get("available")]
    except Exception:
        # 兜底：至少返回所有非本地克隆的普通话音色
        return [r["id"] for r in VOICE_ROLE_LIBRARY if not r.get("use_sovits", False)]


def pick_random_voice_role(target=None):
    """从可用音色中随机挑选一个。支持全库随机或按类别/口音随机挑选。"""
    avail = get_available_voice_ids()
    if not avail:
        return "mandarin_male_sales"

    avail_set = set(avail)
    all_roles = list_voice_roles()

    target_str = str(target or "").strip()
    if not target_str or target_str.lower() in ("random", "all"):
        # 未指定四川话时，随机只在普通话里挑。豆包四川话没有 use_sovits，
        # 会混进可用列表，再被口播硬门禁挡掉 Edge。
        roles_by_id = {r.get("id"): r for r in list_voice_roles()}
        mandarin_ids = [rid for rid in avail if not _role_is_sichuan(roles_by_id.get(rid))]
        if mandarin_ids:
            return random.choice(mandarin_ids)
        return _fallback_mandarin_role()["id"]

    group_name = None
    accent_name = None

    if target_str.startswith("group:"):
        group_name = target_str[len("group:"):].strip()
    elif target_str.startswith("accent:"):
        accent_name = target_str[len("accent:"):].strip()
    elif target_str in ("random_sichuan_real", "sichuan_real_random"):
        group_name = "四川纯正方言"
    elif target_str in ("random_mandarin_male",):
        group_name = "普通话男声"
    elif target_str in ("random_mandarin_female",):
        group_name = "普通话女声"
    elif target_str in ("random_doubao",):
        group_name = "豆包高质量音色"
    elif any(r.get("group") == target_str for r in all_roles):
        group_name = target_str
    elif any(r.get("accent") == target_str for r in all_roles):
        accent_name = target_str

    if group_name or accent_name:
        group_roles = []
        for r in all_roles:
            rid = r.get("id")
            if not rid:
                continue
            if group_name and (r.get("group") == group_name or group_name in r.get("group", "")):
                group_roles.append(rid)
            elif accent_name and (r.get("accent") == accent_name):
                group_roles.append(rid)

        if group_roles:
            ready_in_group = [rid for rid in group_roles if rid in avail_set]
            if ready_in_group:
                return random.choice(ready_in_group)
            # 即使本地 Sovits 离线，也严格锁定在该分组内（由 TTS 底层自动走云端/豆包四川话降级），绝不乱串到其他类别
            return random.choice(group_roles)

    return random.choice(avail)


def check_voice_library_availability(verbose: bool = True) -> dict:
    """
    全面检查口播音色库可用性。
    - Edge TTS 音色：只要网络通基本可用。
    - 本地 GPT-SoVITS 音色：需参考音频文件存在 + 服务在线。
    返回结构化报告。
    """
    import api_local_voice_engines as le

    report = {
        "total_roles": 0,
        "edge_available": 0,
        "sovits_defined": 0,
        "sovits_ready": 0,
        "unavailable_sichuan": [],
        "details": [],
        "sovits_server_online": le.is_sovits_online(),
        "local_refs_found": len(le.list_local_voice_refs()),
    }

    roles = list_voice_roles()
    report["total_roles"] = len(roles)

    for role in roles:
        rid = role.get("id")
        name = role.get("name", rid)
        use_sovits = bool(role.get("use_sovits"))
        ref = role.get("sovits_ref")

        entry = {
            "id": rid,
            "name": name,
            "type": "Sovits" if use_sovits else "Edge-TTS",
            "available": False,
            "reason": "",
        }

        if not use_sovits:
            # Edge TTS 音色
            entry["available"] = True
            entry["reason"] = "Edge TTS (云端)，默认可用"
            report["edge_available"] += 1
        else:
            report["sovits_defined"] += 1
            # 检查本地 ref 是否存在
            refs = le.list_local_voice_refs()
            ref_exists = any(ref and (ref in r["name"] or r["name"] in (ref or "")) for r in refs)

            if not ref_exists:
                entry["reason"] = f"缺少参考音频文件 (期望包含 {ref})"
                report["unavailable_sichuan"].append(rid)
            elif not report["sovits_server_online"]:
                entry["reason"] = "Sovits 服务未运行 (http://127.0.0.1:9873)"
                report["unavailable_sichuan"].append(rid)
            else:
                entry["available"] = True
                entry["reason"] = "Sovits 就绪"
                report["sovits_ready"] += 1

        report["details"].append(entry)

    if verbose:
        print("\n" + "=" * 70)
        print("🎙️  口播音色库可用性检查报告")
        print("=" * 70)
        print(f"总定义音色数: {report['total_roles']}")
        print(f"Edge-TTS 音色 (云端): {report['edge_available']} 个 → 基本可用")
        print(f"Sovits 本地克隆定义: {report['sovits_defined']} 个")
        print(f"  - 本地参考音频文件: {report['local_refs_found']} 个")
        print(f"  - Sovits 服务在线: {report['sovits_server_online']}")
        print(f"  - 当前真正可用 Sovits 音色: {report['sovits_ready']} 个")
        if report["unavailable_sichuan"]:
            print(f"\n⚠️  不可用的四川话音色 ({len(report['unavailable_sichuan'])}):")
            for rid in report["unavailable_sichuan"]:
                print(f"   - {rid}")
        print("\n详细列表:")
        for d in report["details"]:
            status = "✅" if d["available"] else "❌"
            print(f"  {status} {d['id']:<32} | {d['type']:<10} | {d['reason']}")
        print("=" * 70 + "\n")

    return report
