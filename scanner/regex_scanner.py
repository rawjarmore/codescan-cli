"""正则表达式扫描器"""

import os
import re
import time
from pathlib import Path
from typing import List, Dict, Optional, Set
from concurrent.futures import ProcessPoolExecutor, as_completed
from tqdm import tqdm

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.schemas import Rule, RegexMatch, FileScanResult
from utils.file_cache import FileCache
from utils.metrics import MetricsCollector
from config import ScanConfig


class RegexScanner:
    """正则表达式扫描器"""

    def __init__(
        self,
        rules: Dict[str, Rule],
        compiled_patterns: Dict[str, re.Pattern],
        config: ScanConfig,
        cache: Optional[FileCache] = None,
        metrics: Optional[MetricsCollector] = None,
    ):
        self.rules = rules
        self.compiled_patterns = compiled_patterns
        self.config = config
        self.cache = cache
        self.metrics = metrics or MetricsCollector()

    def scan_codebase(
        self,
        codebase_path: str,
        file_extensions: List[str] = None,
        specific_files: List[str] = None,
    ) -> Dict[str, FileScanResult]:
        """扫描整个代码仓库"""

        # 收集需要扫描的文件
        if specific_files:
            files_to_scan = specific_files
        else:
            extensions = file_extensions or self.config.default_extensions
            files_to_scan = self._collect_files(codebase_path, extensions)

        self.metrics.set_counter("files_discovered", len(files_to_scan))

        # 获取规则 ID 列表（用于缓存键）
        rule_ids = list(self.rules.keys())

        # 扫描结果
        results: Dict[str, FileScanResult] = {}

        # 并行扫描
        with self.metrics.track("regex_scan"):
            with ProcessPoolExecutor(max_workers=self.config.max_workers) as executor:
                # 提交任务
                future_to_file = {}
                for file_path in files_to_scan:
                    # 检查缓存
                    if self.cache and self.config.max_workers > 0:
                        cache_key = self.cache.get_cache_key(file_path, rule_ids)
                        cached_result = self.cache.get(cache_key)

                        if cached_result:
                            self.metrics.increment("files_cached")
                            result = FileScanResult.from_dict(
                                {
                                    "file_path": file_path,
                                    "file_hash": cache_key.split("_")[0],
                                    "scan_time": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                    "matches": cached_result,
                                }
                            )
                            results[file_path] = result
                            self.metrics.increment("total_matches", len(cached_result))
                            continue

                    # 提交扫描任务
                    future = executor.submit(
                        self._scan_single_file,
                        file_path,
                        self.compiled_patterns,
                        self.config,
                    )
                    future_to_file[future] = file_path

                # 收集结果
                with tqdm(total=len(future_to_file), desc="正则扫描") as pbar:
                    for future in as_completed(future_to_file):
                        file_path = future_to_file[future]
                        try:
                            result = future.result()
                            results[file_path] = result
                            self.metrics.increment("files_scanned")
                            self.metrics.increment("total_matches", len(result.matches))

                            # 更新缓存
                            if self.cache and result.matches:
                                cache_key = self.cache.get_cache_key(
                                    file_path, rule_ids
                                )
                                self.cache.set(
                                    cache_key,
                                    [self._match_to_dict(m) for m in result.matches],
                                )
                        except Exception as e:
                            print(f"\nWarning: 扫描文件失败 {file_path}: {e}")
                            self.metrics.increment("files_skipped")

                        pbar.update(1)

        return results

    def scan_file(self, file_path: str) -> FileScanResult:
        """扫描单个文件"""
        return self._scan_single_file(file_path, self.compiled_patterns, self.config)

    @staticmethod
    def _scan_single_file(
        file_path: str, compiled_patterns: Dict[str, re.Pattern], config: ScanConfig
    ) -> FileScanResult:
        """扫描单个文件（静态方法，用于并行执行）"""
        matches = []

        try:
            # 检查文件大小
            file_size = os.path.getsize(file_path) / (1024 * 1024)  # MB
            if file_size > config.max_file_size_mb:
                return FileScanResult(
                    file_path=file_path,
                    file_hash="",
                    scan_time=time.strftime("%Y-%m-%dT%H:%M:%S"),
                    matches=[],
                )

            # 读取文件
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()

            # 对每一行应用所有规则
            for line_num, line in enumerate(lines, 1):
                for rule_id, pattern in compiled_patterns.items():
                    if pattern.search(line):
                        # 提取上下文
                        start = max(0, line_num - 1 - config.context_lines)
                        end = min(len(lines), line_num + config.context_lines)

                        match = RegexMatch(
                            rule_id=rule_id,
                            file_path=file_path,
                            line_number=line_num,
                            matched_text=line.rstrip(),
                            context_before=[
                                lines[i].rstrip() for i in range(start, line_num - 1)
                            ],
                            context_after=[
                                lines[i].rstrip() for i in range(line_num, end)
                            ],
                        )
                        matches.append(match)

            # 计算文件哈希
            file_hash = hashlib.md5(open(file_path, "rb").read()).hexdigest()

            return FileScanResult(
                file_path=file_path,
                file_hash=file_hash,
                scan_time=time.strftime("%Y-%m-%dT%H:%M:%S"),
                matches=matches,
            )

        except Exception as e:
            print(f"Warning: 扫描文件失败 {file_path}: {e}")
            return FileScanResult(
                file_path=file_path,
                file_hash="",
                scan_time=time.strftime("%Y-%m-%dT%H:%M:%S"),
                matches=[],
            )

    def _collect_files(self, codebase_path: str, extensions: List[str]) -> List[str]:
        """收集需要扫描的文件"""
        files = []
        codebase = Path(codebase_path)

        for root, dirs, filenames in os.walk(codebase):
            # 过滤忽略的目录
            dirs[:] = [d for d in dirs if d not in self.config.ignore_dirs]

            for filename in filenames:
                # 检查扩展名
                if not any(filename.endswith(ext) for ext in extensions):
                    continue

                # 检查忽略的文件模式
                if any(
                    re.match(pattern.replace("*", ".*"), filename)
                    for pattern in self.config.ignore_files
                ):
                    continue

                file_path = os.path.join(root, filename)
                files.append(file_path)

        return files

    def _match_to_dict(self, match: RegexMatch) -> dict:
        """将 RegexMatch 转换为字典"""
        return {
            "rule_id": match.rule_id,
            "file_path": match.file_path,
            "line_number": match.line_number,
            "matched_text": match.matched_text,
            "context_before": match.context_before,
            "context_after": match.context_after,
        }


# 需要导入 hashlib
import hashlib
