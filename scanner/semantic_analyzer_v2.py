"""语义分析器 v2 - 支持分块分析和上下文卸载"""

import json
import os
import glob
import time
from typing import List, Dict, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed
from tqdm import tqdm

import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.schemas import (
    SemanticRule,
    SemanticFinding,
    SemanticAnalysisResult,
    CodeChunk,
    FileSummary,
)
from models.llm_client import LLMClient
from utils.metrics import MetricsCollector
from utils.context_manager import ContextManager
from utils.code_chunker import CodeChunker
from scanner.summary_generator import SummaryGenerator


class SemanticAnalyzerV2:
    """语义分析器 v2 - 支持分块分析和上下文卸载"""

    # 单次分析的最大 token 数
    MAX_BATCH_TOKENS = 6000

    def __init__(
        self,
        llm_client: LLMClient,
        rules: Dict[str, SemanticRule],
        metrics: Optional[MetricsCollector] = None,
        max_workers: int = 2,
        context_dir: str = ".code_scanner_context",
    ):
        self.client = llm_client
        self.rules = rules
        self.metrics = metrics or MetricsCollector()
        self.max_workers = max_workers

        # 初始化组件
        self.context = ContextManager(context_dir)
        self.chunker = CodeChunker()
        self.summary_generator = SummaryGenerator(
            llm_client, self.context, self.chunker
        )

        # 缓存
        self.summaries: Dict[str, FileSummary] = {}

    def analyze(self, codebase_path: str) -> List[SemanticAnalysisResult]:
        """分析整个代码仓库"""
        results = []

        if not self.rules:
            return results

        print("\n[语义分析] Phase 1: 收集文件...")
        all_files = self._collect_files(codebase_path)
        print(f"  ✓ 发现 {len(all_files)} 个文件")

        print("\n[语义分析] Phase 2: 生成摘要和分块...")
        self.summaries = self.summary_generator.generate_summaries(all_files)
        print(f"  ✓ 生成 {len(self.summaries)} 个文件摘要")

        print("\n[语义分析] Phase 3: 分析规则...")
        with self.metrics.track("semantic_analysis"):
            # 并发分析每条规则
            with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
                future_to_rule = {
                    executor.submit(self._analyze_rule, rule, codebase_path): rule_id
                    for rule_id, rule in self.rules.items()
                }

                with tqdm(total=len(future_to_rule), desc="语义分析") as pbar:
                    for future in as_completed(future_to_rule):
                        rule_id = future_to_rule[future]
                        try:
                            result = future.result()
                            results.append(result)
                            if result.has_issue:
                                self.metrics.increment(
                                    "semantic_issues_found", len(result.findings)
                                )
                        except Exception as e:
                            print(f"\nWarning: 语义分析失败 {rule_id}: {e}")
                            results.append(
                                SemanticAnalysisResult(
                                    rule_id=rule_id,
                                    category=self.rules[rule_id].category,
                                    has_issue=False,
                                    confidence=0.0,
                                    error_message=str(e),
                                )
                            )
                        pbar.update(1)

        return results

    def _collect_files(self, codebase_path: str) -> List[str]:
        """收集所有代码文件"""
        extensions = [
            ".py",
            ".java",
            ".js",
            ".ts",
            ".jsx",
            ".tsx",
            ".cpp",
            ".c",
            ".h",
            ".hpp",
            ".cs",
            ".go",
            ".rs",
            ".php",
            ".rb",
            ".swift",
            ".kt",
            ".scala",
        ]

        files = []
        for root, _, filenames in os.walk(codebase_path):
            # 跳过常见忽略目录
            if any(
                ignore in root
                for ignore in [
                    "node_modules",
                    ".git",
                    "__pycache__",
                    "venv",
                    "build",
                    "dist",
                    ".idea",
                    ".vscode",
                ]
            ):
                continue

            for filename in filenames:
                if any(filename.endswith(ext) for ext in extensions):
                    files.append(os.path.join(root, filename))

        return files

    def _analyze_rule(
        self, rule: SemanticRule, codebase_path: str
    ) -> SemanticAnalysisResult:
        """分析单条规则"""
        start_time = time.time()

        # 1. 基于摘要选择相关文件
        relevant_files = self._select_relevant_files(rule)

        if not relevant_files:
            return SemanticAnalysisResult(
                rule_id=rule.item_id,
                category=rule.category,
                has_issue=False,
                confidence=1.0,
                analysis_time=time.time() - start_time,
            )

        # 2. 分批分析
        all_findings = []

        for batch in self._create_analysis_batches(rule, relevant_files):
            findings = self._analyze_batch(rule, batch)
            all_findings.extend(findings)

        # 3. 保存结果
        self.context.save_findings(rule.item_id, [f.to_dict() for f in all_findings])

        return SemanticAnalysisResult(
            rule_id=rule.item_id,
            category=rule.category,
            has_issue=len(all_findings) > 0,
            confidence=0.8 if all_findings else 1.0,
            findings=all_findings,
            analysis_time=time.time() - start_time,
        )

    def _select_relevant_files(self, rule: SemanticRule) -> List[str]:
        """基于摘要选择相关文件"""
        relevant = set()

        for file_path, summary in self.summaries.items():
            # 检查文件模式
            if rule.file_patterns:
                if any(
                    self._match_pattern(file_path, pattern)
                    for pattern in rule.file_patterns
                ):
                    relevant.add(file_path)
                    continue

            # 检查关键字
            if rule.keyword_hints:
                content_lower = summary.summary_text.lower()
                if any(hint.lower() in content_lower for hint in rule.keyword_hints):
                    relevant.add(file_path)
                    continue

                # 检查 key_elements
                elements_str = " ".join(summary.key_elements).lower()
                if any(hint.lower() in elements_str for hint in rule.keyword_hints):
                    relevant.add(file_path)
                    continue

        # 限制数量
        return list(relevant)[: rule.max_files]

    def _match_pattern(self, file_path: str, pattern: str) -> bool:
        """简单的模式匹配"""
        import fnmatch

        return fnmatch.fnmatch(file_path, pattern)

    def _create_analysis_batches(
        self, rule: SemanticRule, files: List[str]
    ) -> List[List[CodeChunk]]:
        """创建分析批次"""

        all_chunks = []
        for file_path in files:
            summary = self.summaries.get(file_path)
            if not summary:
                continue

            for chunk_id in summary.chunk_ids:
                chunk = self.context.load_chunk(chunk_id)
                if chunk:
                    all_chunks.append(chunk)

        # 按 token 数分批
        batches = []
        current_batch = []
        current_tokens = 0

        for chunk in all_chunks:
            chunk_tokens = chunk.tokens_estimate or len(chunk.content) // 3

            if current_tokens + chunk_tokens > self.MAX_BATCH_TOKENS and current_batch:
                batches.append(current_batch)
                current_batch = [chunk]
                current_tokens = chunk_tokens
            else:
                current_batch.append(chunk)
                current_tokens += chunk_tokens

        if current_batch:
            batches.append(current_batch)

        return batches

    def _analyze_batch(
        self, rule: SemanticRule, chunks: List[CodeChunk]
    ) -> List[SemanticFinding]:
        """分析一批代码块"""

        # 构建上下文
        context_parts = []
        for chunk in chunks:
            context_parts.append(
                f"### 文件: {os.path.basename(chunk.file_path)} (行 {chunk.start_line}-{chunk.end_line})\n"
                f"```{chunk.language}\n{chunk.content}\n```"
            )

        code_context = "\n\n".join(context_parts)

        # 构建 prompt（支持原始格式和扩展格式）
        check_points = "\n".join([f"- {cp}" for cp in rule.manual_check_points])

        # 如果有 content_excerpt，添加到 prompt
        example_section = ""
        if rule.content_excerpt:
            example_section = f"""
## 示例代码
```
{rule.content_excerpt}
```
"""

        # 如果有 reason_why_not_regex，添加到 prompt
        reason_section = ""
        if rule.reason_why_not_regex:
            reason_section = f"""
## 为什么无法用正则表达式检测
{rule.reason_why_not_regex}
"""

        # 如果有 detection_approach，添加到 prompt
        approach_section = ""
        if rule.detection_approach:
            approach_section = f"""
## 检测方法
{rule.detection_approach}
"""

        prompt = f"""## 任务
请分析以下代码是否存在【{rule.category}】类问题。

## 规则说明
- 规则ID: {rule.item_id}
- 检测目标: {rule.description}
{reason_section}
{approach_section}
## 检查要点
{check_points}
{example_section}
## 待分析代码
{code_context}

## 输出要求
请返回 JSON 格式：
{{
    "has_issue": true/false,
    "confidence": 0.0-1.0,
    "findings": [
        {{
            "file_name": "文件名",
            "line_range": "行号范围",
            "code_snippet": "问题代码片段",
            "description": "问题描述",
            "severity": "严重程度（critical/high/medium/low）",
            "suggested_fix": "修复建议"
        }}
    ]
}}
"""

        try:
            response = self.client.chat_completion(
                messages=[
                    {
                        "role": "system",
                        "content": "你是代码安全审计专家，擅长分析各种编程语言的安全问题。请用中文回答。",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.1,
                response_format={"type": "json_object"},
            )

            data = json.loads(response)

            findings = []
            for f in data.get("findings", []):
                finding = SemanticFinding(
                    file_path=f.get("file_name", ""),
                    line_range=f.get("line_range", ""),
                    code_snippet=f.get("code_snippet", ""),
                    description=f.get("description", ""),
                    severity=f.get("severity", rule.severity),
                    suggested_fix=f.get("suggested_fix", ""),
                )
                findings.append(finding)

            return findings

        except Exception as e:
            print(f"Warning: 分析批次失败: {e}")
            return []
