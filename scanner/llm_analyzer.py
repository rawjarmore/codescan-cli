"""LLM 分析器 - 支持并发调用"""

import json
from typing import List, Dict, Optional
from tqdm import tqdm
from concurrent.futures import ThreadPoolExecutor, as_completed

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.schemas import Rule, RegexMatch, FileScanResult, AnalysisResult
from models.llm_client import LLMClient
from utils.metrics import MetricsCollector
from config import BatchConfig


class LLMAnalyzer:
    """使用 LLM 分析正则匹配结果，过滤误报（支持并发）"""

    def __init__(
        self,
        llm_client: LLMClient,
        rules: Dict[str, Rule],
        batch_config: BatchConfig,
        metrics: Optional[MetricsCollector] = None,
        max_workers: int = 3,
    ):
        self.client = llm_client
        self.rules = rules
        self.config = batch_config
        self.metrics = metrics or MetricsCollector()
        self.max_workers = max_workers

    def analyze(self, scan_results: Dict[str, FileScanResult]) -> List[AnalysisResult]:
        """分析所有扫描结果（并发处理）"""
        all_results = []

        # 收集有匹配的文件
        files_with_matches = [
            (file_path, file_result)
            for file_path, file_result in scan_results.items()
            if file_result.matches
        ]

        if not files_with_matches:
            return all_results

        # 并发处理文件
        with self.metrics.track("llm_analysis"):
            with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
                # 提交所有任务
                future_to_file = {
                    executor.submit(
                        self._analyze_file, file_path, file_result
                    ): file_path
                    for file_path, file_result in files_with_matches
                }

                # 收集结果（带进度条）
                with tqdm(total=len(future_to_file), desc="LLM 分析") as pbar:
                    for future in as_completed(future_to_file):
                        file_path = future_to_file[future]
                        try:
                            file_results = future.result()
                            all_results.extend(file_results)
                        except Exception as e:
                            print(f"\nWarning: 文件分析失败 {file_path}: {e}")
                        pbar.update(1)

        # 更新指标
        self.metrics.set_counter(
            "true_positives", sum(1 for r in all_results if r.is_true_positive)
        )
        self.metrics.set_counter(
            "false_positives", sum(1 for r in all_results if not r.is_true_positive)
        )

        return all_results

    def _analyze_file(
        self, file_path: str, file_result: FileScanResult
    ) -> List[AnalysisResult]:
        """分析单个文件的所有匹配"""

        # 读取文件内容
        try:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                file_content = f.read()
        except Exception as e:
            print(f"Warning: 无法读取文件 {file_path}: {e}")
            return []

        # 按批次处理
        results = []
        matches = file_result.matches

        for batch_start in range(0, len(matches), self.config.max_matches_per_batch):
            batch_end = min(
                batch_start + self.config.max_matches_per_batch, len(matches)
            )
            batch = matches[batch_start:batch_end]

            # 分析批次
            batch_results = self._analyze_batch(file_path, file_content, batch)
            results.extend(batch_results)

        return results

    def _analyze_batch(
        self, file_path: str, file_content: str, matches: List[RegexMatch]
    ) -> List[AnalysisResult]:
        """分析一批匹配结果"""

        # 构建匹配信息
        matches_info = []
        rules_context = {}

        for i, match in enumerate(matches):
            rule = self.rules.get(match.rule_id)

            match_info = {
                "index": i,
                "rule_id": match.rule_id,
                "line_number": match.line_number,
                "matched_text": match.matched_text,
                "context_before": match.context_before[-3:]
                if match.context_before
                else [],
                "context_after": match.context_after[:3] if match.context_after else [],
            }
            matches_info.append(match_info)

            # 收集规则上下文
            if rule and match.rule_id not in rules_context:
                rules_context[match.rule_id] = {
                    "name": rule.rule_name,
                    "category": rule.category,
                    "severity": rule.severity,
                    "description": rule.description,
                }

        # 调用 LLM
        try:
            self.metrics.increment("llm_calls")

            raw_results = self.client.analyze_code_batch(
                file_path=file_path,
                file_content=file_content,
                matches_info=matches_info,
                rules_context=rules_context,
            )

            # 解析结果
            return self._parse_results(raw_results, matches, file_path)

        except Exception as e:
            self.metrics.increment("llm_errors")
            print(f"Warning: LLM 分析失败 {file_path}: {e}")

            # 返回保守结果（全部标记为 true positive）
            return [
                AnalysisResult(
                    rule_id=m.rule_id,
                    file_path=file_path,
                    line_number=m.line_number,
                    matched_text=m.matched_text,
                    is_true_positive=True,  # 保守策略
                    confidence=0.5,
                    explanation=f"LLM 分析失败，保守标记为问题: {e}",
                    enhanced_fix="",
                )
                for m in matches
            ]

    def _parse_results(
        self, raw_results: List[Dict], matches: List[RegexMatch], file_path: str
    ) -> List[AnalysisResult]:
        """解析 LLM 返回的结果"""
        results = []

        # 创建索引映射
        index_map = {r.get("index"): r for r in raw_results if "index" in r}

        for i, match in enumerate(matches):
            raw = index_map.get(i, {})

            result = AnalysisResult(
                rule_id=match.rule_id,
                file_path=file_path,
                line_number=match.line_number,
                matched_text=match.matched_text,
                is_true_positive=raw.get("is_true_positive", True),  # 默认为 true
                confidence=float(raw.get("confidence", 0.5)),
                explanation=raw.get("explanation", "无解释"),
                enhanced_fix=raw.get("enhanced_fix", ""),
            )
            results.append(result)

        return results

    def get_statistics(self) -> dict:
        """获取分析统计"""
        llm_stats = self.client.get_statistics()
        return {
            "llm_calls": llm_stats["total_calls"],
            "llm_errors": llm_stats["total_errors"],
            "llm_retries": llm_stats["total_retries"],
            "total_tokens": llm_stats["total_tokens"],
        }
