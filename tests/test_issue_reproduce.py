# -*- coding: utf-8 -*-
import sys
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import api_daily_ops
import api_video

test_cases = [
    {
        "id": "CASE-1 (图1真实样本·实勘客观档案)",
        "title": "实勘三趟，我劝你给土地建一份客观档案",
        "copywriting": "跑了三趟现场才敢说真话：很多老板包地看一次就敢交定金，几万块差旅成本打了水漂，水电路全有问题！拿地前必须建立客观档案，逐项核验！",
        "topic": "#土地流转 #土地实勘 #农业投资避坑 #三农 #芋灵辉",
        "expected_theme": "experience",
        "expected_tag": "📋 土地实勘 · 尽调排雷",
        "expected_kp": "实勘建立客观档案·现场核清再定",
    },
    {
        "id": "CASE-2 (图2真实样本·退租残值清算与延包)",
        "title": "退租残值清算与延包合同争议：地上大棚会被无偿收回吗？",
        "copywriting": "土地流转合同到期，地上大棚到底归谁？残值怎么清算？很多租地老板没写清这行字，地上大棚直接被无偿收回！又该如何防范这类合同风险？",
        "topic": "#土地流转 #大棚投资 #合同纠纷 #三农 #芋灵辉",
        "expected_theme": "experience",
        "expected_tag": "⚖️ 退租清算 · 合同排雷",
        "expected_kp": "退租清算早约定·防设施被无偿收",
    },
    {
        "id": "CASE-3 (大棚每平米造价核算)",
        "title": "大棚每平米造价算不清？施工队偷工减料坑死你",
        "copywriting": "建大棚钢架壁厚差一点，每平米造价差几百，预算直接超标翻倍！造价细目一定要核清！",
        "topic": "#大棚造价 #农业工程 #避坑",
        "expected_theme": "experience",
        "expected_tag": "💰 设施造价 · 成本核算",
        "expected_kp": "大棚造价核细目·防施工超支打工",
    },
    {
        "id": "CASE-4 (老旧大棚接手盘活)",
        "title": "接手二手老旧大棚，这三个暗坑千万别碰",
        "copywriting": "看似便宜的二手温室大棚，膜老化、水电路瘫痪，改造费用比重建还贵！",
        "topic": "#二手大棚 #大棚改造 #投资避坑",
        "expected_theme": "experience",
        "expected_tag": "🏚️ 老旧设施 · 盘活排雷",
        "expected_kp": "接手大棚项目·排查隐形风险",
    },
    {
        "id": "CASE-5 (看护房审批合规与违建)",
        "title": "大棚看护房被认定违建强拆？设施农用地备案千万别漏",
        "copywriting": "很多老板以为承包了地就能随便盖看护房，没做设施农用地备案，直接被下达限期拆除通知书！",
        "topic": "#设施农用地 #违建 #土地审批",
        "expected_theme": "experience",
        "expected_tag": "🚫 合规用地 · 红线排雷",
        "expected_kp": "设施农用地·审批不全切忌动工",
    },
    {
        "id": "CASE-6 (隐形底账算账)",
        "title": "回农村包地搞农业，先算清这三笔隐形底账",
        "copywriting": "别光看地租便宜，人工、水电、土地复垦这三笔账算不透，老本都得赔光！",
        "topic": "#算账 #包地 #创业避坑",
        "expected_theme": "experience",
        "expected_tag": "💡 投资底账 · 成本测算",
        "expected_kp": "投资账没算透·前期千万别掏钱",
    },
    {
        "id": "CASE-7 (真农技实操·病虫防治)",
        "title": "番茄灰霉病怎么治？叶背喷施与大棚通风实操",
        "copywriting": "大棚湿度过大容易爆发灰霉病和白粉病，配药比例怎么调？看清叶背喷药，通风控湿防大于治！",
        "topic": "#番茄种植 #病虫害防治 #农技",
        "expected_theme": "technique",
        "expected_tag": "🧪 病虫害防控 · 田间必读",
        "expected_kp": "看清叶背·对症配药",
    },
    {
        "id": "CASE-8 (真农技实操·科学水肥)",
        "title": "大棚草莓冲施肥避坑：薄肥勤施切忌烧根",
        "copywriting": "草莓膨果期氮磷钾配比不当极易烧根死棵，水肥一体化必须严格控制浓度！",
        "topic": "#草莓施肥 #水肥一体化 #种植技术",
        "expected_theme": "technique",
        "expected_tag": "💧 科学水肥 · 高产管护",
        "expected_kp": "薄肥勤施·切忌烧根",
    },
    {
        "id": "CASE-9 (行情预警·市场走势)",
        "title": "产地砂糖橘价格暴跌烂市？客商走货迟缓切忌盲目囤货",
        "copywriting": "近期产地价格跳水，掉价严重，冷库囤货走货迟缓，切忌盲目跟风！",
        "topic": "#砂糖橘行情 #农产品价格 #代办收购",
        "expected_theme": "market",
        "expected_tag": "📉 价格走势 · 跌势预警",
        "expected_kp": "走货迟缓·切忌盲目囤货",
    },
    {
        "id": "CASE-10 (高标准农田政策申报)",
        "title": "2026年高标准农田建设最新补助政策发布",
        "copywriting": "农业农村部印发最新通知，针对新型农业经营主体申报高标准农田补助标准出炉！",
        "topic": "#高标准农田 #惠农补贴 #政策解读",
        "expected_theme": "policy",
        "expected_tag": "🌾 高标准农田 · 政策拆解",
        "expected_kp": "当地口径没核准·别申报",
    },
]

all_passed = True
print("=" * 80)
print("【多主题智能分类与顶部胶囊/红色印章推断 全链路回归测试】")
print("=" * 80)

for c in test_cases:
    cid = c["id"]
    title = c["title"]
    copywriting = c["copywriting"]
    topic = c["topic"]
    exp_theme = c["expected_theme"]
    exp_tag = c["expected_tag"]
    exp_kp = c["expected_kp"]

    # 1. 自动分类器
    actual_theme = api_daily_ops._auto_match_cover_type(title, copywriting, allow_poster=False)

    # 2. 动态推断配置
    cfg = api_video.infer_dynamic_cover_config(
        actual_theme,
        title=title,
        copywriting=copywriting,
        topic=topic,
    )
    actual_tag = cfg.get(f"{actual_theme}_category_tag")
    actual_kp = cfg.get(f"{actual_theme}_key_point")

    theme_ok = (actual_theme == exp_theme)
    tag_ok = (actual_tag == exp_tag)
    kp_ok = (actual_kp == exp_kp)

    passed = theme_ok and tag_ok and kp_ok
    if not passed:
        all_passed = False

    status_str = "✅ PASS" if passed else "❌ FAIL"
    print(f"\n{status_str} | {cid}")
    print(f"  标题: {title}")
    print(f"  主题: 实际=[{actual_theme}] / 期望=[{exp_theme}] {'✓' if theme_ok else '✗'}")
    print(f"  胶囊: 实际=[{actual_tag}] / 期望=[{exp_tag}] {'✓' if tag_ok else '✗'}")
    print(f"  印章: 实际=[{actual_kp}] / 期望=[{exp_kp}] {'✓' if kp_ok else '✗'}")

print("\n" + "=" * 80)
if all_passed:
    print("🎉 恭喜！所有 10 组典型真实业务样本测试 100% 通过！")
    print("根本原因彻底根治：")
    print("1. 强化隔离门禁：消除了土地流转/合同/残值/实勘等非农技口播误入农技的漏洞；")
    print("2. 细分标签体系：补全实勘尽调、退租清算、造价细目、老旧大棚盘活等核心避坑场景；")
    print("3. 标题优先判定：确保印章与胶囊由主标题主旨命中，杜绝口播辅词反客为主；")
    print("4. 清洗单字陷阱：剔除'棚'、'草'、'药'、'涨'、'跌'等单字宽泛拦截。")
else:
    print("⚠️ 存在未通过的测试用例，请查看上方差异分析！")
print("=" * 80)
