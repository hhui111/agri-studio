import os
import sys
import unittest
from pathlib import Path

# Add project root
sys.path.insert(0, "/path/to/home/csMVP/agri_studio")

import stock_materials
import api_matrix_publish

class TestStockMaterialsReclamation(unittest.TestCase):
    def test_reclaim_execution_and_ui_sync(self):
        print("=== 开始执行三大素材库滞留素材自动回收入库测试 ===")
        # 1. 运行素材回收
        res = stock_materials.reclaim_stranded_stock_materials()
        print("回收执行结果:", res.get("message"))
        print(f"实际回收入库数: {res.get('reclaimed_count')}, 合并去重数: {res.get('deduped_count')}, 清理槽位目录数: {len(res.get('cleaned_dirs', []))}")
        self.assertTrue(res.get("success"), "回收操作应当返回 success=True")

        # 2. 检查 04_未用高质储备资产库 物理文件存在且格式正确
        reserve_dir = stock_materials.STOCK_MATRIX_ROOT / "04_未用高质储备资产库"
        self.assertTrue(reserve_dir.exists(), "04_未用高质储备资产库 目录应当存在")
        reserve_files = [f for f in reserve_dir.glob("*") if f.is_file() and f.suffix.lower() in stock_materials.MEDIA_EXTS]
        print(f"04_未用高质储备资产库 当前物理媒体文件数: {len(reserve_files)}")
        self.assertGreater(len(reserve_files), 100, "储备库中媒体文件数应大于100")

        # 3. 检查伴生 JSON 侧车完备性
        for f in reserve_files[:10]:
            json_f = f.with_suffix(".json")
            self.assertTrue(json_f.exists(), f"文件 {f.name} 应具备伴生 JSON 侧车: {json_f.name}")

        # 4. 检查前端接口 list_ai_media_today() 是否实时同步
        media_list = api_matrix_publish.list_ai_media_today()
        items = media_list.get("items", [])
        print(f"前端 list_ai_media_today() 返回可用未使用素材总数: {len(items)}")
        self.assertGreater(len(items), 100, "前端未使用三大素材库物料数应大于100")

        # 5. 检查本地优先检索 search_local_stock_materials() 能否命中储备库物料
        local_cand = stock_materials.search_local_stock_materials(
            query="农田",
            media_type="video",
            limit=5
        )
        print(f"本地优先检索 search_local_stock_materials(农田) 命中素材数: {len(local_cand)}")
        self.assertGreater(len(local_cand), 0, "本地优先检索应能直接命中储备库素材")

if __name__ == "__main__":
    unittest.main()
