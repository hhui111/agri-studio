#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
安全过滤层模块
提供文件路径安全校验、内容敏感信息过滤、访问权限控制
"""

import os
import re
import subprocess
import pathlib
from typing import Tuple, List, Optional, Set
from dataclasses import dataclass

# 安全等级
from enum import Enum

class SecurityLevel(Enum):
    PUBLIC = "public"         # 公开
    INTERNAL = "internal"     # 内部
    CONFIDENTIAL = "confidential"  # 机密
    RESTRICTED = "restricted"     # 受限

# 比例分类
class RatioCategory(Enum):
    VERTICAL = "vertical"     # 9:16 竖屏 (混剪/短视频)
    HORIZONTAL = "horizontal" # 16:9 横屏 (微信小程序)
    SQUARE = "square"         # 1:1 正方形
    OTHER = "other"           # 其他比例

# 路由目标
class RouteTarget(Enum):
    PROMO = "promo"           # 混剪发布 (竖屏)
    MINIPROGRAM = "miniprogram" # 微信小程序 (横屏)
    SENSITIVE = "sensitive"   # 敏感隔离
    ARCHIVE = "archive"       # 内部档案库

# 敏感文件扩展名
SENSITIVE_EXTENSIONS = {
    '.env', '.env.*',
    '.pem', '.key', '.p12', '.pfx',
    '.json', '.yaml', '.yml',  # 配置文件可能包含敏感信息
    '.sqlite', '.sqlite3', '.db',  # 数据库文件
    '.log',  # 日志文件可能包含敏感信息
}

# 敏感文件名模式
SENSITIVE_FILENAMES = {
    '*secret*', '*password*', '*token*', '*key*',
    '*config*', '.git*', '*credentials*',
}

# 内容敏感模式
SENSITIVE_PATTERNS = [
    r'(?i)(password|secret|token|api[_-]key|access[_-]key|secret[_-]key).*=.*[a-zA-Z0-9+/]{16,}',
    r'(?i)mongodb://.*:.*@',
    r'(?i)postgres://.*:.*@',
    r'(?i)mysql://.*:.*@',
    r'(?i)sk-[a-zA-Z0-9]{48}',  # OpenAI key
    r'(?i)pk_[a-zA-Z0-9]{32,}',  # Stripe key
    r'(?i)gh[ps]_[a-zA-Z0-9]{36,}',  # GitHub token
    r'(?i)AWS[A-Z0-9/+=]{40}',  # AWS secret
]

@dataclass
class SecurityCheckResult:
    """安全检查结果"""
    is_safe: bool
    reason: str
    is_sensitive: bool = False
    sensitive_type: Optional[str] = None
    security_level: SecurityLevel = SecurityLevel.PUBLIC
    quarantine_path: str = ""

class SecurityFilter:
    """安全过滤器"""
    
    def __init__(self, sensitive_dir: Optional[str] = None):
        """
        初始化安全过滤器
        :param sensitive_dir: 敏感文件隔离目录
        """
        self.sensitive_extensions: Set[str] = SENSITIVE_EXTENSIONS
        self.sensitive_patterns: List[str] = SENSITIVE_PATTERNS
        self.compiled_patterns = [re.compile(p) for p in self.sensitive_patterns]
        
        # 敏感文件隔离目录
        self.sensitive_dir = pathlib.Path(sensitive_dir) if sensitive_dir else None
        if self.sensitive_dir and not self.sensitive_dir.exists():
            self.sensitive_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    
    def check_path(self, requested_path: str, allowed_dirs: List[pathlib.Path]) -> SecurityCheckResult:
        """
        检查路径是否安全，防止路径遍历攻击
        :param requested_path: 请求的路径
        :param allowed_dirs: 允许访问的目录列表
        :return: 安全检查结果
        """
        if not requested_path:
            return SecurityCheckResult(is_safe=False, reason='路径为空')
        
        try:
            requested = pathlib.Path(requested_path).resolve()
        except (OSError, ValueError, RuntimeError):
            return SecurityCheckResult(is_safe=False, reason='无效路径')
        
        # 检查是否在允许目录内
        for base in allowed_dirs:
            try:
                base_r = pathlib.Path(base).resolve()
                if str(requested).startswith(str(base_r) + os.sep) or requested == base_r:
                    # 路径合法，继续检查是否敏感
                    return self.check_file_sensitivity(requested)
            except (OSError, ValueError, RuntimeError):
                continue
        
        return SecurityCheckResult(
            is_safe=False, 
            reason=f'路径不在允许范围内: {requested_path}'
        )
    
    def check_file_sensitivity(self, file_path: pathlib.Path) -> SecurityCheckResult:
        """
        检查文件是否为敏感文件
        :param file_path: 文件路径
        :return: 检查结果
        """
        # 检查扩展名
        suffix = file_path.suffix.lower()
        name = file_path.name.lower()
        
        if suffix in self.sensitive_extensions:
            return SecurityCheckResult(
                is_safe=False,
                is_sensitive=True,
                sensitive_type='extension',
                security_level=SecurityLevel.RESTRICTED,
                reason=f'文件扩展名 {suffix} 属于敏感类型'
            )
        
        # 检查文件名模式
        for pattern in SENSITIVE_FILENAMES:
            if self._fnmatch(name, pattern):
                return SecurityCheckResult(
                    is_safe=False,
                    is_sensitive=True,
                    sensitive_type='filename',
                    security_level=SecurityLevel.RESTRICTED,
                    reason=f'文件名 {name} 匹配敏感模式 {pattern}'
                )
        
        # 如果文件存在且不大，检查内容
        if file_path.exists() and file_path.is_file():
            size = file_path.stat().st_size
            if size < 1024 * 1024:  # 1MB 以内文件检查内容
                try:
                    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                        content = f.read()
                    content_check = self.check_content(content)
                    if not content_check.is_safe:
                        return content_check
                except:
                    pass
        
        return SecurityCheckResult(is_safe=True, reason='通过安全检查')
    
    def check_content(self, content: str) -> SecurityCheckResult:
        """
        检查内容中是否包含敏感信息
        :param content: 文本内容
        :return: 检查结果
        """
        for pattern in self.compiled_patterns:
            match = pattern.search(content)
            if match:
                return SecurityCheckResult(
                    is_safe=False,
                    is_sensitive=True,
                    sensitive_type='content',
                    security_level=SecurityLevel.RESTRICTED,
                    reason=f'内容包含敏感信息: 匹配模式 {pattern.pattern[:50]}...'
                )
        
        return SecurityCheckResult(is_safe=True, reason='内容通过安全检查')

    def classify_file(self, file_path: str) -> SecurityCheckResult:
        """兼容 DataRouter 的文件分类接口。"""
        result = self.check_file_sensitivity(pathlib.Path(file_path))
        result.security_level = SecurityLevel.RESTRICTED if (result.is_sensitive or not result.is_safe) else SecurityLevel.PUBLIC
        return result

    def scan_directory(self, scan_dir: str) -> List[dict]:
        """扫描目录中的敏感文件，返回可 JSON 化结果。"""
        base = pathlib.Path(scan_dir)
        if not base.exists() or not base.is_dir():
            return []
        results = []
        for root, _, files in os.walk(base):
            for filename in files:
                path = pathlib.Path(root) / filename
                result = self.classify_file(str(path))
                if result.is_sensitive or not result.is_safe:
                    results.append({
                        'path': str(path),
                        'file_name': filename,
                        'is_safe': result.is_safe,
                        'is_sensitive': result.is_sensitive,
                        'sensitive_type': result.sensitive_type,
                        'security_level': result.security_level.value,
                        'reason': result.reason,
                        'quarantine_path': result.quarantine_path,
                    })
        return results

    def quarantine_file(self, file_path: str, force: bool = False) -> Tuple[bool, str, str]:
        """兼容 DataRouter/agri_studio 的隔离接口。"""
        source = pathlib.Path(file_path)
        if not source.exists():
            return False, '源文件不存在', ''
        if self.sensitive_dir is None:
            self.sensitive_dir = pathlib.Path.home() / '.openclaw' / 'workspace' / 'resource_management' / 'sensitive'
            self.sensitive_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        target = self.sensitive_dir / source.name
        if target.exists() and not force:
            return True, f'文件已在隔离区: {target}', str(target)
        if target.exists() and force:
            target = self.sensitive_dir / f"{source.stem}_{os.getpid()}{source.suffix}"
        try:
            import shutil
            shutil.move(str(source), str(target))
            target.chmod(0o600)
            return True, f'已隔离: {target}', str(target)
        except Exception as e:
            return False, str(e), ''

    def list_quarantined(self) -> List[dict]:
        """列出隔离区文件。"""
        files = []
        for path in self.list_isolated_files():
            try:
                stat = path.stat()
                files.append({'path': str(path), 'file_name': path.name, 'size': stat.st_size, 'modified': stat.st_mtime})
            except Exception:
                continue
        return files

    def restore_file(self, filename: str) -> bool:
        """最小恢复接口：当前仅校验隔离文件存在，避免误恢复到不安全路径。"""
        if not self.sensitive_dir:
            return False
        target = self.sensitive_dir / pathlib.Path(filename).name
        return target.exists()
    
    def _fnmatch(self, name: str, pattern: str) -> bool:
        """简单的文件名匹配"""
        import fnmatch
        return fnmatch.fnmatch(name.lower(), pattern.lower())
    
    def move_to_sensitive_isolation(self, file_path: pathlib.Path) -> Tuple[bool, str]:
        """
        将敏感文件移动到隔离目录
        :param file_path: 原文件路径
        :return: (是否成功, 新路径或错误信息)
        """
        if not self.sensitive_dir:
            return False, "未配置敏感文件隔离目录"
        
        if not file_path.exists():
            return False, "源文件不存在"
        
        try:
            # 在隔离目录创建子目录保持结构
            rel_path = file_path.relative_to(pathlib.Path.cwd())
            target_path = self.sensitive_dir / rel_path
            target_path.parent.mkdir(parents=True, exist_ok=True)
            
            # 移动文件并设置权限
            import shutil
            shutil.move(str(file_path), str(target_path))
            target_path.chmod(0o600)
            
            return True, str(target_path)
        except Exception as e:
            return False, str(e)
    
    def list_isolated_files(self) -> List[pathlib.Path]:
        """列出所有隔离的敏感文件"""
        if not self.sensitive_dir or not self.sensitive_dir.exists():
            return []
        
        result = []
        for root, _, files in os.walk(self.sensitive_dir):
            for file in files:
                result.append(pathlib.Path(root) / file)
        return result
    
    def clean_isolation(self) -> int:
        """清理空的隔离目录"""
        if not self.sensitive_dir or not self.sensitive_dir.exists():
            return 0
        
        cleaned = 0
        for root, dirs, files in os.walk(self.sensitive_dir, topdown=False):
            if not files and not dirs and root != str(self.sensitive_dir):
                try:
                    os.rmdir(root)
                    cleaned += 1
                except:
                    pass
        return cleaned


class SensitiveFileManager:
    """敏感文件管理器 - 负责敏感文件分类存储和访问控制"""
    
    def __init__(self, base_dir: str):
        """
        初始化敏感文件管理器
        :param base_dir: 基础目录
        """
        self.base_dir = pathlib.Path(base_dir)
        self.sensitive_dir = self.base_dir / "sensitive"
        self.archives_dir = self.base_dir / "internal_archives"  # 内部档案库
        
        # 创建目录并设置严格权限
        for d in [self.sensitive_dir, self.archives_dir]:
            d.mkdir(parents=True, exist_ok=True)
            try:
                d.chmod(0o700)
            except:
                pass
        
        self.security_filter = SecurityFilter(str(self.sensitive_dir))
    
    def is_file_sensitive(self, file_path: str, allowed_dirs: List[pathlib.Path]) -> SecurityCheckResult:
        """检查文件是否敏感"""
        return self.security_filter.check_path(file_path, allowed_dirs)
    
    def add_to_archive(self, source_path: str, category: str = "general") -> Tuple[bool, str]:
        """添加文件到内部档案库"""
        source = pathlib.Path(source_path)
        if not source.exists():
            return False, "源文件不存在"
        
        try:
            # 创建分类子目录
            category_dir = self.archives_dir / category
            category_dir.mkdir(parents=True, exist_ok=True)
            
            target = category_dir / source.name
            if target.exists():
                # 如果已存在，添加序号
                stem = target.stem
                suffix = target.suffix
                counter = 1
                while target.exists():
                    target = category_dir / f"{stem}_{counter}{suffix}"
                    counter += 1
            
            import shutil
            shutil.copy2(source, target)
            target.chmod(0o600)
            
            return True, str(target)
        except Exception as e:
            return False, str(e)
    
    def list_archive(self, category: Optional[str] = None) -> List[dict]:
        """列出档案库文件"""
        if category:
            search_dir = self.archives_dir / category
        else:
            search_dir = self.archives_dir
        
        if not search_dir.exists():
            return []
        
        result = []
        for root, _, files in os.walk(search_dir):
            for file in files:
                file_path = pathlib.Path(root) / file
                stat = file_path.stat()
                result.append({
                    'path': str(file_path),
                    'name': file,
                    'category': pathlib.Path(root).relative_to(self.archives_dir).as_posix(),
                    'size': file_path.stat().st_size,
                    'modified': stat.st_mtime
                })
        return result
    
    def get_archive_file(self, rel_path: str) -> Optional[pathlib.Path]:
        """获取档案库文件路径"""
        full_path = self.archives_dir / rel_path
        if full_path.exists() and full_path.is_file():
            return full_path
        return None


@dataclass
class RatioInfo:
    """图片比例信息"""
    width: int
    height: int
    ratio: float
    category: RatioCategory
    is_vertical: bool
    is_tiktok_compliant: bool


# 默认过滤器单例
_default_filter: Optional[SecurityFilter] = None
def get_security_filter() -> SecurityFilter:
    """获取默认安全过滤器单例"""
    global _default_filter
    if _default_filter is None:
        _default_filter = SecurityFilter()
    return _default_filter

