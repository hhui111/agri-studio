import sys
from pathlib import Path

# Add project root to path
STUDIO_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_DIR))

import compliance_guard
import api_matrix_publish

def test_script_compliance_detection_and_autofix():
    bad_script = "想要高精导航和业主直连电话，评论区留言666，微信小程序芋灵辉随时获取！"
    bad_title = "青白江25亩好田"
    
    # 纯检查必须拦截
    check_bad = compliance_guard.check_script_compliance(bad_title, bad_script, raise_error=False)
    assert not check_bad["passed"], "应检测出违规词"
    
    # 自动修复应平滑转换为合规表达
    autofix_res = compliance_guard.check_and_sanitize_script(bad_title, bad_script, auto_fix=True, raise_error=False)
    assert autofix_res["passed"], f"自动修复后应过审: {autofix_res}"
    assert "微信" not in autofix_res["clean_text"]
    assert "小程序" not in autofix_res["clean_text"]
    assert "电话" not in autofix_res["clean_text"]

def test_qingbaijiang_official_scripts_compliance():
    # 验证青白江 25 亩最新宣发脚本 100% 合规
    t1 = "青白江25亩连片好田业主降租到900"
    c1 = (
        "想在成都周边找二三十亩整块好地搞种植的老板看过来！"
        "青白江城厢镇这块25亩连片平整农田，业主陈总正式把年租金调到了每亩900元，支持半年付！"
        "紧靠秀川河，排灌自流水源充足，三相动力电全部拉通，大车直接开到田头。"
        "地上水稻收割完即可交地，还直接给15到30天翻耕免租期！"
        "想了解地块实勘视频和核验数据，欢迎在评论区留言交流！"
    )
    res1 = compliance_guard.check_script_compliance(t1, c1, raise_error=False)
    assert res1["passed"], f"脚本 01 必须合规: {res1}"

    t2 = "青白江25亩降租900水电路实测"
    c2 = (
        "实地测评一块农田能不能接手，核心看水、电、路这三样！"
        "青白江城厢镇这块25亩规整地块，业主把年租金调到了每亩900元，而且支持半年付！"
        "紧挨着秀川河，常态自流排灌，动力电拉到地界，货车大机具直插地头。"
        "土质是肥沃黑沙土，种粮食中药材或搭大棚都合适，还送15到30天翻耕免租期！"
        "更多地块实测细节与合作模式，欢迎在评论区留言探讨！"
    )
    res2 = compliance_guard.check_script_compliance(t2, c2, raise_error=False)
    assert res2["passed"], f"脚本 02 必须合规: {res2}"

def test_generate_viral_copy_pool_compliance_guard():
    res = api_matrix_publish.generate_viral_copy_pool("青白江25亩土地", count=2)
    assert res.get("success"), "生成文案池必须成功"
    for item in res.get("pool", []):
        chk = compliance_guard.check_script_compliance(item.get("title", ""), item.get("copywriting", ""), raise_error=False)
        assert chk["passed"], f"文案池中的每条文案都必须通过合规质检: {item}"

if __name__ == "__main__":
    test_script_compliance_detection_and_autofix()
    test_qingbaijiang_official_scripts_compliance()
    test_generate_viral_copy_pool_compliance_guard()
    print("ALL TESTS PASSED ✅")
