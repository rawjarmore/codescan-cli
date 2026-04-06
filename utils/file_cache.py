"""文件指纹缓存系统"""

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Optional, Dict, Any
from datetime import datetime, timedelta


class FileCache:
    """基于文件指纹的多级缓存"""

    def __init__(self, cache_dir: str = ".code_scanner_cache", max_age_days: int = 30):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.max_age_days = max_age_days

        # 内存缓存（L1）
        self._memory_cache: Dict[str, Any] = {}

        # 索引文件
        self.index_file = self.cache_dir / "cache_index.json"
        self.index = self._load_index()

    def _load_index(self) -> dict:
        """加载缓存索引"""
        if self.index_file.exists():
            try:
                with open(self.index_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except (json.JSONDecodeError, IOError):
                return {}
        return {}

    def _save_index(self):
        """保存缓存索引"""
        with open(self.index_file, "w", encoding="utf-8") as f:
            json.dump(self.index, f, ensure_ascii=False, indent=2)

    def get_file_fingerprint(self, file_path: str) -> str:
        """计算文件指纹（内容哈希 + 修改时间）"""
        try:
            stat = os.stat(file_path)

            # 对于大文件，只读取部分来计算哈希
            file_size = stat.st_size
            if file_size > 10 * 1024 * 1024:  # > 10MB
                with open(file_path, "rb") as f:
                    # 读取开头、中间、结尾各 1KB
                    chunk_size = 1024
                    chunks = []
                    chunks.append(f.read(chunk_size))
                    f.seek(file_size // 2)
                    chunks.append(f.read(chunk_size))
                    f.seek(-chunk_size, 2)
                    chunks.append(f.read(chunk_size))
                    content_hash = hashlib.md5(b"".join(chunks)).hexdigest()
            else:
                with open(file_path, "rb") as f:
                    content_hash = hashlib.md5(f.read()).hexdigest()

            return f"{content_hash}:{int(stat.st_mtime)}"
        except (IOError, OSError):
            return ""

    def get_cache_key(self, file_path: str, rule_ids: list) -> str:
        """生成缓存键"""
        file_fp = self.get_file_fingerprint(file_path)
        if not file_fp:
            return ""

        # 规则 ID 排序后哈希
        rules_str = json.dumps(sorted(rule_ids), sort_keys=True)
        rules_hash = hashlib.md5(rules_str.encode()).hexdigest()[:16]

        return f"{file_fp}_{rules_hash}"

    def get(self, cache_key: str) -> Optional[list]:
        """获取缓存数据"""
        if not cache_key:
            return None

        # L1: 内存缓存
        if cache_key in self._memory_cache:
            return self._memory_cache[cache_key]

        # L2: 磁盘缓存
        cache_file = self.cache_dir / f"{cache_key}.json"
        if cache_file.exists():
            try:
                # 检查是否过期
                mtime = datetime.fromtimestamp(cache_file.stat().st_mtime)
                if datetime.now() - mtime > timedelta(days=self.max_age_days):
                    cache_file.unlink()
                    return None

                with open(cache_file, "r", encoding="utf-8") as f:
                    data = json.load(f)

                # 回填内存缓存
                self._memory_cache[cache_key] = data
                return data
            except (json.JSONDecodeError, IOError):
                return None

        return None

    def set(self, cache_key: str, value: list):
        """设置缓存"""
        if not cache_key:
            return

        # 内存缓存
        self._memory_cache[cache_key] = value

        # 磁盘缓存
        cache_file = self.cache_dir / f"{cache_key}.json"
        try:
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump(value, f, ensure_ascii=False)

            # 更新索引
            self.index[cache_key] = {
                "created": datetime.now().isoformat(),
                "file": str(cache_file),
            }
            self._save_index()
        except IOError as e:
            print(f"Warning: Failed to write cache: {e}")

    def invalidate(self, file_path: str, rule_ids: list):
        """使缓存失效"""
        cache_key = self.get_cache_key(file_path, rule_ids)
        if cache_key:
            self._memory_cache.pop(cache_key, None)
            cache_file = self.cache_dir / f"{cache_key}.json"
            if cache_file.exists():
                cache_file.unlink()
            self.index.pop(cache_key, None)
            self._save_index()

    def clear(self):
        """清空所有缓存"""
        self._memory_cache.clear()
        for cache_file in self.cache_dir.glob("*.json"):
            if cache_file.name != "cache_index.json":
                cache_file.unlink()
        self.index.clear()
        self._save_index()

    def cleanup_expired(self):
        """清理过期缓存"""
        cutoff = datetime.now() - timedelta(days=self.max_age_days)
        expired_keys = []

        for key, info in list(self.index.items()):
            try:
                created = datetime.fromisoformat(info["created"])
                if created < cutoff:
                    expired_keys.append(key)
            except (KeyError, ValueError):
                expired_keys.append(key)

        for key in expired_keys:
            cache_file = self.cache_dir / f"{key}.json"
            if cache_file.exists():
                cache_file.unlink()
            self.index.pop(key, None)

        if expired_keys:
            self._save_index()

        return len(expired_keys)

    def get_stats(self) -> dict:
        """获取缓存统计"""
        total_files = len(list(self.cache_dir.glob("*.json")))
        total_size = sum(f.stat().st_size for f in self.cache_dir.glob("*.json"))

        return {
            "cache_dir": str(self.cache_dir),
            "total_entries": total_files,
            "total_size_mb": total_size / (1024 * 1024),
            "memory_entries": len(self._memory_cache),
            "index_entries": len(self.index),
        }
