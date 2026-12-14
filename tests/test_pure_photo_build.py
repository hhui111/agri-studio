import sys
import shutil
from pathlib import Path

sys.path.insert(0, str(Path("/path/to/home/csMVP/agri_studio")))
import real_shot_promo_engine

def run_test():
    ylh_id = "ylhtd2026091501"
    work_dir = Path("/tmp") / f"real_shot_4promos_{ylh_id}"
    print(f"Checking work_dir: {work_dir}")

    # 模拟用户选中的 7 张抽帧大图
    res = real_shot_promo_engine.list_resource_media(ylh_id)
    imgs_meta = res.get("images", [])
    print(f"Total available images for {ylh_id}: {len(imgs_meta)}")
    for im in imgs_meta:
        print("  -", im.get("name"))

    selected_imgs = [im["path"] for im in imgs_meta if any(k in im["name"] for k in [
        "Frame_02", "Frame_08", "Frame_07", "Frame_06", "Frame_05", "Frame_04"
    ])]
    print(f"Selected {len(selected_imgs)} images for test: {[Path(p).name for p in selected_imgs]}")

    # 获取 specs
    specs = real_shot_promo_engine.get_promo_specs(ylh_id=ylh_id, theme="harvest", source_media=selected_imgs)
    print(f"Generated {len(specs)} promo specs.")

    # 在当前项目目录下创建测试目录以绕过沙盒限制
    p1_dir = Path("/path/to/home/csMVP/agri_studio/tests/test_pdir/promo_01")
    if p1_dir.exists():
        shutil.rmtree(p1_dir)
    p1_dir.mkdir(parents=True, exist_ok=True)

    spec0 = specs[0]
    source_media_paths = [Path(p) for p in selected_imgs]
    fallback_v = Path(res.get("primary_video", {}).get("path", ""))

    print("\n--- 正在调用 build_promo_background_segments 构建纯图片背景 ---")
    bg_video = real_shot_promo_engine.build_promo_background_segments(
        promo_idx=0,
        spec=spec0,
        source_media_list=source_media_paths,
        fallback_video=fallback_v,
        pdir=p1_dir,
        d1=4.0,
        d2=4.0,
        d3=4.0,
        d4=4.0,
    )
    for p_idx in [1, 2, 3]:
        p_dir = Path(f"/path/to/home/csMVP/agri_studio/tests/test_pdir/promo_{p_idx+1:02d}")
        p_dir.mkdir(parents=True, exist_ok=True)
        spec = specs[p_idx]
        bg_v = real_shot_promo_engine.build_promo_background_segments(
            promo_idx=p_idx,
            spec=spec,
            source_media_list=source_media_paths,
            fallback_video=fallback_v,
            pdir=p_dir,
            d1=4.0,
            d2=4.0,
            d3=4.0,
            d4=4.0,
        )
        print(f"Promo {p_idx+1:02d} bg_video: {bg_v.name}, size: {bg_v.stat().st_size} bytes")

if __name__ == "__main__":
    run_test()
