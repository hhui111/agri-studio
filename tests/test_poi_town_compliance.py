#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
自动化测试套件：POI 乡镇级截断与脱敏合规性全面验证
涵盖：
1. api_matrix_publish._clean_poi_address 核心算法单元测试
2. _resolve_publish_advanced_mounts 管道级强行过滤测试
3. publish_tasks.json 任务库全量数据静态合规扫描（防跳单零容忍）
"""
import json
import re
import sys
from pathlib import Path

AGRI_STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio").resolve()
sys.path.insert(0, str(AGRI_STUDIO_DIR))

import creator_paths
import api_matrix_publish

def test_clean_poi_address_unit():
    print("▶ 1. 验证 _clean_poi_address 函数的乡镇截断与防跳单能力...")
    cases = [
        ("四川省成都市青白江区城厢镇双石桥", "成都市青白江区城厢镇"),
        ("成都市青白江区城厢镇双石桥", "成都市青白江区城厢镇"),
        ("成都市青白江区城厢镇绣川河社区8组（双石桥）", "成都市青白江区城厢镇"),
        ("青白江区城厢镇双石桥旁", "青白江区城厢镇"),
        ("城厢镇双石桥", "城厢镇"),
        ("四川省成都市双流区彭镇天民村九组", "成都市双流区彭镇"),
        ("成都市新都区新繁街道叶家坝5组", "成都市新都区新繁街道"),
        ("雅安市名山区万古镇万亩茶园核心区", "雅安市名山区万古镇"),
        ("眉山市东坡区尚义镇英乡村3组", "眉山市东坡区尚义镇"),
        ("陕西省安康市镇坪县曾家镇双石村", "安康市镇坪县曾家镇"),
        ("成都市青白江区（私信领定位）", "成都市青白江区"),
        ("成都市大邑县", "成都市大邑县"),
        ("成都市青白江区平坝熟地25亩", "成都市青白江区"),
    ]
    for raw, expected in cases:
        out = api_matrix_publish._clean_poi_address(raw)
        assert out == expected, f"截断错误: 原始='{raw}', 期望='{expected}', 实际='{out}'"
        assert len(out) <= 20, f"长度超标: {len(out)} > 20"
        # 严禁包含微观地名
        assert not re.search(r"(\d+组|双石桥|村|弄|巷|门牌|号院)", out), f"残留微观地名: {out}"
    print("  ✅ _clean_poi_address 单元测试通过 (13/13)")


def test_resolve_publish_advanced_mounts_pipeline():
    print("\n▶ 2. 验证 _resolve_publish_advanced_mounts 高级挂载管道的 POI 过滤...")
    # 测试用例 A: 入参携带超精度 POI，必须被强制清洗
    poi_in = "成都市青白江区城厢镇双石桥"
    m_poi, m_col, m_art, m_ck = api_matrix_publish._resolve_publish_advanced_mounts(
        platform="wechat",
        ylh_id="YLHTD2026091501",
        content_kind="resource",
        title="青白江25亩土地流转实勘",
        poi=poi_in
    )
    assert m_poi == "成都市青白江区城厢镇", f"管道未拦截超精度 POI: {m_poi}"
    assert "双石桥" not in m_poi

    # 测试用例 B: 入参为空，从 customer_profiles 自动提取 address 并清洗
    m_poi_auto, _, _, _ = api_matrix_publish._resolve_publish_advanced_mounts(
        platform="douyin",
        ylh_id="YLHTD2026091501",
        content_kind="resource",
        title="青白江25亩土地流转实勘",
        poi=""
    )
    assert m_poi_auto == "成都市青白江区城厢镇", f"从地块档案自动提取 POI 截断错误: {m_poi_auto}"
    print("  ✅ _resolve_publish_advanced_mounts 管道强校验通过")


def test_tasks_json_audit():
    print("\n▶ 3. 扫描 publish_tasks.json 全量任务静态 POI 合规性...")
    tasks_file = creator_paths.MATRIX_TASKS_FILE
    tasks = json.loads(tasks_file.read_text(encoding="utf-8"))

    scanned_count = 0
    forbidden_pattern = re.compile(r"(\d+组|双石桥|绣川河\d*组?|村\d*组?|社区\d*组?|路\d*号|巷|弄|桥头|大桥|小桥|门牌|号院)")

    for t in tasks:
        poi = t.get("poi")
        if poi:
            scanned_count += 1
            match = forbidden_pattern.search(poi)
            assert not match, f"任务 [{t.get('id')}] POI 包含非法微观地名: '{poi}' (命中 '{match.group(1)}')"
            assert len(poi) <= 20, f"任务 [{t.get('id')}] POI 超过20字: '{poi}'"

    print(f"  ✅ publish_tasks.json 中所有携带 POI 的 {scanned_count} 条任务 100% 合规，无微观地址泄露！")


if __name__ == "__main__":
    print("=" * 70)
    print("🛡️ 【防跳单安全门禁】POI 乡镇级截断合规自动化验证")
    print("=" * 70)
    try:
        test_clean_poi_address_unit()
        test_resolve_publish_advanced_mounts_pipeline()
        test_tasks_json_audit()
        print("\n" + "=" * 70)
        print("🎉 全部合规性测试通过！POI 严格锁定在镇/乡/街道，商业闭环护城河完备。")
        print("=" * 70)
        sys.exit(0)
    except AssertionError as err:
        print(f"\n❌ 测试断言失败: {err}")
        sys.exit(1)
    except Exception as err:
        print(f"\n❌ 执行异常: {err}")
        sys.exit(1)
