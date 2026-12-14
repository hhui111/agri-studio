# -*- coding: utf-8 -*-
"""
F2 审计整改验证（2026-09-24）：跨进程发布认领锁。
复现根因：09-14 抖音号1 同片 final.mp4 两个进程并发发布，50 秒内两条成功。
本测试不触网、不发布，只验证锁语义。
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import api_browser_publish as bp  # noqa: E402

FAKE_VIDEO = Path.home() / ".openclaw" / "skills" / "find-agri-info-workflow" / \
    "data" / "matrix_publish" / "_f2_test_final.mp4"
FAKE_VIDEO.parent.mkdir(parents=True, exist_ok=True)
FAKE_VIDEO.write_bytes(b"fake-mp4-for-lock-test")

passed = []
failed = []


def check(name, cond):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name)


try:
    # 1) 首次认领成功
    ok1, info1 = bp._acquire_publish_claim("douyin", "1", FAKE_VIDEO, "F2测试片")
    check("首次认领成功", ok1 and info1)

    # 2) 同片并发第二次认领必须被拦截（这是 09-14 漏拦的场景）
    ok2, info2 = bp._acquire_publish_claim("douyin", "1", FAKE_VIDEO, "F2测试片")
    check("同片并发第二次被拦截", (not ok2) and "认领锁拦截" in info2)

    # 3) 不同账号槽位不互相阻塞
    ok3, _ = bp._acquire_publish_claim("douyin", "2", FAKE_VIDEO, "F2测试片")
    check("不同slot不互斥", ok3)

    # 4) 不同平台不互相阻塞
    ok4, _ = bp._acquire_publish_claim("wechat", "1", FAKE_VIDEO, "F2测试片")
    check("不同platform不互斥", ok4)

    # 5) 释放后可再次认领（模拟发布结束）
    bp._release_publish_claim(info1)
    ok5, info5 = bp._acquire_publish_claim("douyin", "1", FAKE_VIDEO, "F2测试片")
    check("释放后可重新认领", ok5)
    bp._release_publish_claim(info5)

    # 6) 过期锁（TTL 30 分钟）可被接管：手工写一张 31 分钟前的锁
    key = bp._claim_key("douyin", "1", FAKE_VIDEO)
    stale = bp._PUBLISH_CLAIM_DIR / f"{key}.claim"
    stale.write_text(json.dumps({"ts": time.time() - 31 * 60, "pid": 0}), encoding="utf-8")
    ok6, _ = bp._acquire_publish_claim("douyin", "1", FAKE_VIDEO, "F2测试片")
    check("过期锁可接管（不会永久卡死）", ok6)

    # 7) 权限位 0600
    mode = stale.stat().st_mode & 0o777
    check("锁文件权限0600", mode == 0o600)

finally:
    # 清理测试锁与假视频
    for p in bp._PUBLISH_CLAIM_DIR.glob("*.claim"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if d.get("title") == "F2测试片":
                p.unlink()
        except Exception:
            pass
    FAKE_VIDEO.unlink(missing_ok=True)

print(f"\n结果：{len(passed)} 通过 / {len(failed)} 失败")
sys.exit(1 if failed else 0)
