#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
图片比例自动识别分类模块
分析媒体文件尺寸比例，自动分类到不同规格
支持: 9:16竖屏、16:9横屏、1:1正方形、4:3传统、3:2摄影等常见比例
"""

import os
from pathlib import Path
from typing import Tuple, List, Dict, Optional, Union
from dataclasses import dataclass
from enum import Enum

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False
    print("[RatioClassifier] 警告: Pillow 未安装，将无法读取图片尺寸")

try:
    import cv2
    HAS_CV2 = True
except ImportError:
    HAS_CV2 = False

class AspectRatio(Enum):
    """标准宽高比分类"""
    RATIO_9_16 = "9:16"    # 竖屏 (抖音, 手机)
    RATIO_16_9 = "16:9"    # 横屏 (YouTube, 电脑)
    RATIO_1_1 = "1:1"      # 正方形 (Instagram, 头像)
    RATIO_4_3 = "4:3"      # 传统电视
    RATIO_3_2 = "3:2"      # 摄影胶片
    RATIO_2_3 = "2:3"      # 肖像摄影
    RATIO_5_4 = "5:4"      # 中画幅
    RATIO_UNKNOWN = "unknown"  # 未知比例

@dataclass
class RatioInfo:
    """图片比例信息"""
    file_path: str
    width: int
    height: int
    calculated_ratio: float
    category: AspectRatio
    category_name: str
    is_vertical: bool
    is_horizontal: bool
    tolerance: float
    matched: bool

class RatioClassifier:
    """宽高比自动分类器"""
    
    # 标准比例定义: (宽高比数值, 容差, 枚举)
    STANDARD_RATIOS = [
        (9/16, 0.05, AspectRatio.RATIO_9_16),    # 0.5625
        (16/9, 0.05, AspectRatio.RATIO_16_9),    # 1.7778
        (1/1, 0.03, AspectRatio.RATIO_1_1),      # 1.0000
        (4/3, 0.05, AspectRatio.RATIO_4_3),      # 1.3333
        (3/2, 0.05, AspectRatio.RATIO_3_2),      # 1.5000
        (2/3, 0.05, AspectRatio.RATIO_2_3),      # 0.6667
        (5/4, 0.05, AspectRatio.RATIO_5_4),      # 1.2500
    ]
    
    # 常见设备分辨率参考
    RESOLUTION_REFERENCE = {
        "1080p_vertical": (1080, 1920, 9/16),
        "4K_vertical": (2160, 3840, 9/16),
        "1080p_horizontal": (1920, 1080, 16/9),
        "4K_horizontal": (3840, 2160, 16/9),
        "square_1080": (1080, 1080, 1/1),
    }
    
    def __init__(self, default_tolerance: float = 0.05):
        """
        初始化比例分类器
        :param default_tolerance: 默认容差
        """
        self.default_tolerance = default_tolerance
    
    def _parse_video_dimensions(self, file_path: str) -> Tuple[int, int]:
        """
        从视频文件获取分辨率 (使用opencv，如果可用)
        :param file_path: 视频文件路径
        :return: (width, height)
        """
        if not HAS_CV2:
            return 0, 0
        
        try:
            cap = cv2.VideoCapture(file_path)
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            cap.release()
            return width, height
        except Exception as e:
            print(f"[RatioClassifier] 无法读取视频尺寸 {file_path}: {e}")
            return 0, 0
    
    def classify_by_dimensions(self, file_path: str, width: int, height: int, 
                               tolerance: Optional[float] = None) -> RatioInfo:
        """
        根据宽高尺寸进行分类
        :param file_path: 文件路径
        :param width: 宽度
        :param height: 高度
        :param tolerance: 容差，如果不指定使用默认值
        :return: 比例信息
        """
        if tolerance is None:
            tolerance = self.default_tolerance
        
        # 计算宽高比 w/h
        calculated_ratio = width / height if height > 0 else 0
        
        # 匹配最接近的标准比例
        matched_category = AspectRatio.RATIO_UNKNOWN
        min_diff = float('inf')
        matched = False
        
        for standard_ratio, standard_tol, category in self.STANDARD_RATIOS:
            diff = abs(calculated_ratio - standard_ratio)
            if diff < min_diff:
                min_diff = diff
                if diff <= max(tolerance, standard_tol):
                    matched_category = category
                    matched = True
                else:
                    matched_category = AspectRatio.RATIO_UNKNOWN
        
        is_vertical = calculated_ratio < 1.0
        is_horizontal = calculated_ratio > 1.0
        
        return RatioInfo(
            file_path=file_path,
            width=width,
            height=height,
            calculated_ratio=calculated_ratio,
            category=matched_category,
            category_name=matched_category.value,
            is_vertical=is_vertical,
            is_horizontal=is_horizontal,
            tolerance=tolerance,
            matched=matched
        )
    
    def classify_file(self, file_path: Union[str, Path], 
                     tolerance: Optional[float] = None) -> Optional[RatioInfo]:
        """
        分类文件，自动检测是图片还是视频
        :param file_path: 文件路径
        :param tolerance: 容差
        :return: 比例信息，如果无法读取则返回None
        """
        file_path = Path(file_path)
        if not file_path.exists():
            return None
        
        suffix = file_path.suffix.lower()
        
        # 图片文件
        image_extensions = ['.jpg', '.jpeg', '.png', '.gif', '.bmp', '.tiff', '.webp', '.heic']
        video_extensions = ['.mp4', '.mov', '.avi', '.mkv', '.flv', '.wmv', '.m4v']
        
        width, height = 0, 0
        
        if suffix in image_extensions:
            if HAS_PIL:
                try:
                    with Image.open(file_path) as img:
                        width, height = img.size
                except Exception as e:
                    print(f"[RatioClassifier] 无法读取图片 {file_path}: {e}")
                    return None
            else:
                return None
        
        elif suffix in video_extensions:
            width, height = self._parse_video_dimensions(str(file_path))
            if width == 0 or height == 0:
                return None
        
        else:
            # 不支持的文件类型
            return None
        
        return self.classify_by_dimensions(str(file_path), width, height, tolerance)
    
    def classify_directory(self, dir_path: Union[str, Path], 
                          recursive: bool = True) -> Dict[str, RatioInfo]:
        """
        分类目录中所有媒体文件
        :param dir_path: 目录路径
        :param recursive: 是否递归
        :return: 文件路径到比例信息的字典
        """
        dir_path = Path(dir_path)
        results = {}
        
        if not dir_path.exists() or not dir_path.is_dir():
            return results
        
        extensions = [
            '.jpg', '.jpeg', '.png', '.gif', '.bmp', '.tiff', '.webp', '.heic',
            '.mp4', '.mov', '.avi', '.mkv', '.m4v'
        ]
        
        pattern = "**/*" if recursive else "*"
        for file_path in dir_path.glob(pattern):
            if file_path.is_file() and file_path.suffix.lower() in extensions:
                info = self.classify_file(file_path)
                if info:
                    results[str(file_path)] = info
        
        return results
    
    def get_statistics(self, results: Dict[str, RatioInfo]) -> Dict[str, int]:
        """统计分类结果"""
        stats = {ratio.value: 0 for ratio in AspectRatio}
        for info in results.values():
            stats[info.category.value] += 1
        return stats
    
    def filter_by_ratio(self, results: Dict[str, RatioInfo], 
                       target: AspectRatio) -> List[str]:
        """筛选特定比例的文件路径"""
        return [path for path, info in results.items() if info.category == target]
    
    def filter_vertical(self, results: Dict[str, RatioInfo]) -> List[str]:
        """筛选竖屏文件"""
        return [path for path, info in results.items() if info.is_vertical]
    
    def filter_horizontal(self, results: Dict[str, RatioInfo]) -> List[str]:
        """筛选横屏文件"""
        return [path for path, info in results.items() if info.is_horizontal]
    
    def is_tiktok_compliant(self, info: RatioInfo) -> bool:
        """检查是否符合抖音标准(9:16竖屏)"""
        return info.category == AspectRatio.RATIO_9_16 or (
            info.is_vertical and 0.5 <= info.calculated_ratio <= 0.625
        )
    
    def get_category_files(self, results: Dict[str, RatioInfo]) -> Dict[AspectRatio, List[str]]:
        """按类别分组文件"""
        grouped = {ratio: [] for ratio in AspectRatio}
        for path, info in results.items():
            grouped[info.category].append(path)
        return grouped


# 默认分类器
_default_classifier: Optional[RatioClassifier] = None

def get_ratio_classifier() -> RatioClassifier:
    """获取默认比例分类器单例"""
    global _default_classifier
    if _default_classifier is None:
        _default_classifier = RatioClassifier()
    return _default_classifier


def print_classification_report(results: Dict[str, RatioInfo]):
    """打印分类报告"""
    classifier = get_ratio_classifier()
    stats = classifier.get_statistics(results)
    
    print("=" * 60)
    print("图片/视频比例分类报告")
    print("=" * 60)
    print(f"总文件数: {len(results)}")
    print("-" * 60)
    for ratio, count in stats.items():
        if count > 0:
            print(f"  {ratio}: {count} 个文件")
    print("-" * 60)
    
    vertical = len(classifier.filter_vertical(results))
    horizontal = len(classifier.filter_horizontal(results))
    tiktok_compliant = sum(1 for info in results.values() if classifier.is_tiktok_compliant(info))
    
    print(f"竖屏文件总数: {vertical}")
    print(f"横屏文件总数: {horizontal}")
    print(f"抖音合规(9:16)文件: {tiktok_compliant}")
    print("=" * 60)
