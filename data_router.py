#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
数据路由模块
根据媒体文件比例分类和安全等级，自动路由到对应UI页签
实现产业资源自动分配 + 敏感文件安全隔离
"""

import os
import json
import time
from pathlib import Path
from typing import Tuple, List, Dict, Optional, Any, NamedTuple
from dataclasses import dataclass, asdict
from enum import Enum

from security_filter import (
    SecurityFilter, 
    SecurityCheckResult, 
    SecurityLevel, 
    get_security_filter
)
from ratio_classifier import (
    RatioClassifier, 
    RatioInfo, 
    AspectRatio, 
    get_ratio_classifier
)

class RouteTarget(Enum):
    """路由目标页签"""
    AGRICULTURE_TECH = "agri-tech"           # 农业技术
    PROMO_WORKFLOW = "promo-workflow"       # 推广流程
    MATRIX_SOCIAL = "matrix-social"         # 矩阵社交
    POLICY_WORKFLOW = "policy-workflow"     # 政策流程
    PLANNING_WORKFLOW = "planning-workflow" # 产业规划
    QUARANTINE = "quarantine"               # 隔离区(特殊)
    UNCLASSIFIED = "unclassified"           # 未分类

@dataclass
class RoutedFile:
    """已路由文件信息"""
    file_path: str
    security_info: SecurityCheckResult
    ratio_info: Optional[RatioInfo]
    target_tab: RouteTarget
    assigned: bool
    metadata: Dict[str, Any]

class RoutingRules:
    """路由规则定义"""
    
    # 默认路由规则映射
    # 根据安全等级和比例组合决定目标页签
    
    # 安全等级 -> (比例分类 -> 目标页签)
    DEFAULT_RULES: Dict[SecurityLevel, Dict[AspectRatio, RouteTarget]] = {
        SecurityLevel.PUBLIC: {
            AspectRatio.RATIO_9_16: RouteTarget.MATRIX_SOCIAL,      # 公开竖屏 -> 抖音社交矩阵
            AspectRatio.RATIO_16_9: RouteTarget.PROMO_WORKFLOW,     # 公开横屏 -> 推广
            AspectRatio.RATIO_1_1: RouteTarget.MATRIX_SOCIAL,       # 正方形 -> 社交
            AspectRatio.RATIO_4_3: RouteTarget.AGRICULTURE_TECH,    # 传统比例 -> 技术资料
            AspectRatio.RATIO_3_2: RouteTarget.AGRICULTURE_TECH,    # 摄影 -> 技术
            AspectRatio.RATIO_2_3: RouteTarget.MATRIX_SOCIAL,       # 肖像竖屏 -> 社交
            AspectRatio.RATIO_5_4: RouteTarget.PLANNING_WORKFLOW,   # 中画幅 -> 规划
            AspectRatio.RATIO_UNKNOWN: RouteTarget.UNCLASSIFIED,
        },
        SecurityLevel.INTERNAL: {
            AspectRatio.RATIO_9_16: RouteTarget.POLICY_WORKFLOW,    # 内部竖屏 -> 政策内部
            AspectRatio.RATIO_16_9: RouteTarget.PLANNING_WORKFLOW,  # 内部横屏 -> 规划
            AspectRatio.RATIO_1_1: RouteTarget.POLICY_WORKFLOW,
            AspectRatio.RATIO_4_3: RouteTarget.AGRICULTURE_TECH,
            AspectRatio.RATIO_UNKNOWN: RouteTarget.UNCLASSIFIED,
        },
        SecurityLevel.CONFIDENTIAL: {
            # 机密文件都去规划流程(需要审批)
            AspectRatio.RATIO_9_16: RouteTarget.PLANNING_WORKFLOW,
            AspectRatio.RATIO_16_9: RouteTarget.PLANNING_WORKFLOW,
            AspectRatio.RATIO_UNKNOWN: RouteTarget.PLANNING_WORKFLOW,
        },
        SecurityLevel.RESTRICTED: {
            # 受限文件直接隔离
            AspectRatio.RATIO_9_16: RouteTarget.QUARANTINE,
            AspectRatio.RATIO_16_9: RouteTarget.QUARANTINE,
            AspectRatio.RATIO_UNKNOWN: RouteTarget.QUARANTINE,
        }
    }
    
    # 内容类型关键词规则
    # 文件名包含关键词 -> 优先路由
    KEYWORD_RULES: Dict[str, RouteTarget] = {
        "技术": RouteTarget.AGRICULTURE_TECH,
        "农业": RouteTarget.AGRICULTURE_TECH,
        "种植": RouteTarget.AGRICULTURE_TECH,
        "养殖": RouteTarget.AGRICULTURE_TECH,
        "推广": RouteTarget.PROMO_WORKFLOW,
        "宣传": RouteTarget.PROMO_WORKFLOW,
        "广告": RouteTarget.PROMO_WORKFLOW,
        "抖音": RouteTarget.MATRIX_SOCIAL,
        "快手": RouteTarget.MATRIX_SOCIAL,
        "短视频": RouteTarget.MATRIX_SOCIAL,
        "矩阵": RouteTarget.MATRIX_SOCIAL,
        "政策": RouteTarget.POLICY_WORKFLOW,
        "文件": RouteTarget.POLICY_WORKFLOW,
        "规划": RouteTarget.PLANNING_WORKFLOW,
        "产业": RouteTarget.PLANNING_WORKFLOW,
        "土地": RouteTarget.PLANNING_WORKFLOW,
        "流转": RouteTarget.PLANNING_WORKFLOW,
        "资源": RouteTarget.PLANNING_WORKFLOW,
        "秘密": RouteTarget.QUARANTINE,
        "机密": RouteTarget.QUARANTINE,
        "敏感": RouteTarget.QUARANTINE,
    }


class DataRouter:
    """数据路由器 - 整合安全过滤和比例分类，自动路由"""
    
    def __init__(self, 
                 security_filter: Optional[SecurityFilter] = None,
                 ratio_classifier: Optional[RatioClassifier] = None):
        """
        初始化数据路由器
        :param security_filter: 安全过滤器
        :param ratio_classifier: 比例分类器
        """
        self.security_filter = security_filter or get_security_filter()
        self.ratio_classifier = ratio_classifier or get_ratio_classifier()
        self.rules = RoutingRules()
        self._routing_cache: Dict[str, RoutedFile] = {}
        self._cache_file = Path.home() / ".agri_studio" / "routing_cache.json"
        self._load_cache()
    
    def _load_cache(self):
        """加载路由缓存"""
        if self._cache_file.exists():
            try:
                with open(self._cache_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    for path, entry in data.items():
                        try:
                            security_payload = entry.get('security_info') or {}
                            security_payload['security_level'] = SecurityLevel(security_payload.get('security_level', SecurityLevel.PUBLIC.value))
                            security_info = SecurityCheckResult(**security_payload)

                            ratio_info = None
                            ratio_payload = entry.get('ratio_info')
                            if ratio_payload:
                                ratio_payload['category'] = AspectRatio(ratio_payload.get('category', AspectRatio.RATIO_UNKNOWN.value))
                                ratio_info = RatioInfo(**ratio_payload)

                            self._routing_cache[path] = RoutedFile(
                                file_path=entry.get('file_path', path),
                                security_info=security_info,
                                ratio_info=ratio_info,
                                target_tab=RouteTarget(entry.get('target_tab', RouteTarget.UNCLASSIFIED.value)),
                                assigned=bool(entry.get('assigned', True)),
                                metadata=entry.get('metadata') or {},
                            )
                        except Exception as item_error:
                            print(f"[DataRouter] 跳过损坏缓存项 {path}: {item_error}")
            except Exception as e:
                print(f"[DataRouter] 警告: 无法加载路由缓存: {e}")
    
    def _save_cache(self):
        """保存路由缓存"""
        try:
            self._cache_file.parent.mkdir(parents=True, exist_ok=True)
            serializable = {}
            for path, routed in self._routing_cache.items():
                if not isinstance(routed, RoutedFile):
                    continue
                # 序列化枚举
                routed_dict = asdict(routed)
                routed_dict['security_info']['security_level'] = routed.security_info.security_level.value
                if routed.ratio_info:
                    routed_dict['ratio_info']['category'] = routed.ratio_info.category.value
                routed_dict['target_tab'] = routed.target_tab.value
                serializable[path] = routed_dict
            
            with open(self._cache_file, 'w', encoding='utf-8') as f:
                json.dump(serializable, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"[DataRouter] 警告: 无法保存路由缓存: {e}")
    
    def route_file(self, file_path: str, force_reclassify: bool = False) -> RoutedFile:
        """
        路由单个文件
        :param file_path: 文件路径
        :param force_reclassify: 是否强制重新分类
        :return: 路由结果
        """
        # 检查缓存
        if file_path in self._routing_cache and not force_reclassify:
            return self._routing_cache[file_path]
        
        # 安全分类
        security_info = self.security_filter.classify_file(file_path)
        
        # 比例分类(只对媒体文件)
        ratio_info = self.ratio_classifier.classify_file(file_path)
        
        # 根据关键词进行匹配
        file_name = Path(file_path).name.lower()
        target_tab = self._apply_rules(security_info, ratio_info, file_name)
        
        # 如果需要隔离，执行隔离
        if target_tab == RouteTarget.QUARANTINE and security_info.is_sensitive:
            success, msg, _ = self.security_filter.quarantine_file(file_path, force=False)
            if success:
                print(f"[DataRouter] {msg}")
        
        # 创建路由结果
        result = RoutedFile(
            file_path=file_path,
            security_info=security_info,
            ratio_info=ratio_info,
            target_tab=target_tab,
            assigned=True,
            metadata={
                "routed_at": time.time(),
                "force_reclassify": force_reclassify
            }
        )
        
        # 缓存
        self._routing_cache[file_path] = result
        self._save_cache()
        
        return result
    
    def _apply_rules(self, security_info: SecurityCheckResult, 
                    ratio_info: Optional[RatioInfo], 
                    file_name: str) -> RouteTarget:
        """应用路由规则"""
        # 关键词优先规则
        for keyword, target in self.rules.KEYWORD_RULES.items():
            if keyword.lower() in file_name:
                # 如果是关键词匹配到隔离，直接返回
                if target == RouteTarget.QUARANTINE:
                    return target
        
        # 受限级别直接隔离
        if security_info.security_level == SecurityLevel.RESTRICTED:
            return RouteTarget.QUARANTINE
        
        # 获取比例类别
        if ratio_info:
            ratio_category = ratio_info.category
        else:
            ratio_category = AspectRatio.RATIO_UNKNOWN
        
        # 查找规则表
        level_rules = self.rules.DEFAULT_RULES.get(security_info.security_level, {})
        target = level_rules.get(ratio_category, RouteTarget.UNCLASSIFIED)
        
        return target
    
    def route_directory(self, dir_path: str, recursive: bool = True, 
                       auto_quarantine: bool = True) -> Dict[str, RoutedFile]:
        """
        路由目录中所有文件
        :param dir_path: 目录路径
        :param recursive: 是否递归
        :param auto_quarantine: 是否自动隔离敏感文件
        :return: 路由结果字典
        """
        dir_path = Path(dir_path)
        results = {}
        
        if not dir_path.exists() or not dir_path.is_dir():
            return results
        
        # 获取所有文件
        pattern = "**/*" if recursive else "*"
        for file_path in dir_path.glob(pattern):
            if file_path.is_file():
                # 跳过隐藏文件
                if file_path.name.startswith('.'):
                    continue
                # 跳过缓存和索引
                if file_path.name in ['quarantine_index.json', 'routing_cache.json']:
                    continue
                
                result = self.route_file(str(file_path))
                results[str(file_path)] = result
        
        # 自动隔离
        if auto_quarantine:
            quarantined = [f for f in results.values() 
                          if f.target_tab == RouteTarget.QUARANTINE 
                          and not f.security_info.quarantine_path]
            for f in quarantined:
                if f.security_info.is_sensitive:
                    self.security_filter.quarantine_file(f.file_path, force=False)
        
        self._save_cache()
        return results
    
    def get_files_by_tab(self, target_tab: RouteTarget) -> List[RoutedFile]:
        """获取路由到指定页签的所有文件"""
        if isinstance(target_tab, str):
            try:
                target_tab = RouteTarget(target_tab)
            except ValueError:
                return []
        return [routed for routed in self._routing_cache.values() 
                if routed.target_tab == target_tab]

    def auto_route_directory(self, dir_path: str, recursive: bool = True) -> Dict[str, Any]:
        """兼容 agri_studio API 的目录自动路由接口。"""
        results = self.route_directory(dir_path, recursive=recursive, auto_quarantine=True)
        return {
            "success": True,
            "summary": self.get_statistics(),
            "details": [self._routed_to_dict(item) for item in results.values()],
        }

    def get_summary(self) -> Dict[str, Any]:
        """兼容 agri_studio API 的路由汇总接口。"""
        return self.get_statistics()

    def _routed_to_dict(self, routed: RoutedFile) -> Dict[str, Any]:
        """将 RoutedFile 转成 JSON 友好结构。"""
        ratio = routed.ratio_info
        security = routed.security_info
        return {
            "path": routed.file_path,
            "file_name": Path(routed.file_path).name,
            "target_tab": routed.target_tab.value,
            "assigned": routed.assigned,
            "security_level": security.security_level.value,
            "is_sensitive": security.is_sensitive,
            "sensitive_type": security.sensitive_type,
            "reason": security.reason,
            "ratio": ratio.category.value if ratio else "N/A",
            "width": ratio.width if ratio else None,
            "height": ratio.height if ratio else None,
            "is_vertical": ratio.is_vertical if ratio else None,
            "metadata": routed.metadata,
        }
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取路由统计信息"""
        stats = {
            "total_files": len(self._routing_cache),
            "by_tab": {},
            "by_security_level": {},
            "by_ratio": {},
        }
        
        # 按页签统计
        for tab in RouteTarget:
            stats["by_tab"][tab.value] = len(self.get_files_by_tab(tab))
        
        # 按安全等级
        for level in SecurityLevel:
            count = sum(1 for r in self._routing_cache.values() 
                       if r.security_info.security_level == level)
            stats["by_security_level"][level.value] = count
        
        # 按比例
        for ratio in AspectRatio:
            count = sum(1 for r in self._routing_cache.values() 
                       if r.ratio_info and r.ratio_info.category == ratio)
            stats["by_ratio"][ratio.value] = count
        
        return stats
    
    def get_routing_summary(self) -> Dict[str, List[Dict[str, Any]]]:
        """生成按页签分组的汇总信息，用于API返回"""
        summary = {}
        for tab in RouteTarget:
            files = self.get_files_by_tab(tab)
            summary[tab.value] = [
                {
                    "path": r.file_path,
                    "file_name": Path(r.file_path).name,
                    "security_level": r.security_info.security_level.value,
                    "is_sensitive": r.security_info.is_sensitive,
                    "ratio": r.ratio_info.category_name if r.ratio_info else "N/A",
                    "is_vertical": r.ratio_info.is_vertical if r.ratio_info else None,
                }
                for r in files
            ]
        return summary
    
    def clear_cache(self):
        """清空缓存"""
        self._routing_cache.clear()
        if self._cache_file.exists():
            self._cache_file.unlink()
    

# 默认路由器单例
_default_router: Optional[DataRouter] = None

def get_data_router() -> DataRouter:
    """获取默认数据路由器单例"""
    global _default_router
    if _default_router is None:
        _default_router = DataRouter()
    return _default_router


def print_routing_report(router: DataRouter):
    """打印路由报告"""
    stats = router.get_statistics()
    summary = router.get_routing_summary()
    
    print("=" * 60)
    print("数据路由汇总报告")
    print("=" * 60)
    print(f"已路由文件总数: {stats['total_files']}")
    print("-" * 60)
    
    print("\n按目标页签:")
    for tab, count in stats['by_tab'].items():
        if count > 0:
            print(f"  {tab}: {count} 个文件")
    
    print("\n按安全等级:")
    for level, count in stats['by_security_level'].items():
        if count > 0:
            print(f"  {level}: {count} 个文件")
    
    print("\n按比例分类:")
    for ratio, count in stats['by_ratio'].items():
        if count > 0:
            print(f"  {ratio}: {count} 个文件")
    
    print("=" * 60)
    
    # 显示隔离文件
    quarantine_files = summary.get(RouteTarget.QUARANTINE.value, [])
    if quarantine_files:
        print(f"\n⚠️ 已隔离文件 ({len(quarantine_files)}):")
        for f in quarantine_files[:10]:  # 只显示前10个
            print(f"  - {f['file_name']} ({f['security_level']})")
        if len(quarantine_files) > 10:
            print(f"  ... 还有 {len(quarantine_files) - 10} 个")
    
    print("=" * 60)
