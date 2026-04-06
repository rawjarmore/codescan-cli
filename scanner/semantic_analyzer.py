"""语义分析器 - 处理无法用正则表达式表达的规则"""

import json
import os
import glob
import time
from typing import List, Dict, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed
from tqdm import tqdm

import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.schemas import SemanticRule, SemanticFinding, SemanticAnalysisResult
from models.llm_client import LLMClient
from utils.metrics import MetricsCollector


class SemanticAnalyzer:
    """语义分析器 - 使用 LLM 分析复杂语义规则"""

    def __init__(
        self,
        llm_client: LLMClient,
        rules: Dict[str, SemanticRule],
        metrics: Optional[MetricsCollector] = None,
        max_workers: int = 2,
        max_content_lines: int = 200,
    ):
        self.client = llm_client
        self.rules = rules
        self.metrics = metrics or MetricsCollector()
        self.max_workers = max_workers
        self.max_content_lines = max_content_lines

    def analyze(self, codebase_path: str) -> List[SemanticAnalysisResult]:
        """分析整个代码仓库（按规则并发）"""
        results = []

        if not self.rules:
            return results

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

    def _analyze_rule(
        self, rule: SemanticRule, codebase_path: str
    ) -> SemanticAnalysisResult:
        """分析单条规则"""
        start_time = time.time()

        # 1. 智能选择相关文件
        selected_files = self._select_files(rule, codebase_path)

        if not selected_files:
            return SemanticAnalysisResult(
                rule_id=rule.item_id,
                category=rule.category,
                has_issue=False,
                confidence=1.0,
                analysis_time=time.time() - start_time,
            )

        # 2. 读取文件内容
        code_context = self._build_code_context(selected_files)

        # 3. 构建 prompt
        prompt = self._build_analysis_prompt(rule, code_context)

        # 4. 调用 LLM
        try:
            self.metrics.increment("llm_calls")
            response = self.client.chat_completion(
                messages=[
                    {"role": "system", "content": self._get_system_prompt()},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.1,
                response_format={"type": "json_object"},
            )

            # 5. 解析结果
            result = self._parse_response(rule, response, selected_files)
            result.analysis_time = time.time() - start_time
            return result

        except Exception as e:
            self.metrics.increment("llm_errors")
            return SemanticAnalysisResult(
                rule_id=rule.item_id,
                category=rule.category,
                has_issue=False,
                confidence=0.0,
                analysis_time=time.time() - start_time,
                error_message=str(e),
            )

    def _select_files(self, rule: SemanticRule, codebase_path: str) -> List[str]:
        """智能选择相关文件"""
        selected_files = set()

        # 策略1: 基于文件模式匹配
        for pattern in rule.file_patterns:
            full_pattern = os.path.join(codebase_path, pattern)
            matched = glob.glob(full_pattern, recursive=True)
            selected_files.update(matched)

        # 策略2: 基于关键字搜索
        if rule.keyword_hints:
            for root, _, files in os.walk(codebase_path):
                for filename in files:
                    file_path = os.path.join(root, filename)
                    try:
                        with open(
                            file_path, "r", encoding="utf-8", errors="ignore"
                        ) as f:
                            content = f.read()
                        if any(hint in content for hint in rule.keyword_hints):
                            selected_files.add(file_path)
                    except:
                        pass

        # 限制文件数量
        return list(selected_files)[: rule.max_files]

    def _build_code_context(self, files: List[str]) -> str:
        """构建代码上下文"""
        context_parts = []

        for file_path in files:
            try:
                with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                    lines = f.readlines()

                # 截断过长文件
                if len(lines) > self.max_content_lines:
                    content = "".join(lines[: self.max_content_lines])
                    content += f"\n\n... (文件共 {len(lines)} 行，已截断) ..."
                else:
                    content = "".join(lines)

                # 使用相对路径
                rel_path = os.path.basename(file_path)
                context_parts.append(f"### 文件: {rel_path}\n```java\n{content}\n```")

            except Exception as e:
                context_parts.append(
                    f"### 文件: {os.path.basename(file_path)}\n读取失败: {e}"
                )

        return "\n\n".join(context_parts)

    def _build_analysis_prompt(self, rule: SemanticRule, code_context: str) -> str:
        """构建分析 prompt"""
        check_points = "\n".join([f"- {cp}" for cp in rule.check_points])

        return f"""## 任务
请分析以下代码是否存在【{rule.category}】类问题。

## 规则说明
- 规则ID: {rule.item_id}
- 检测目标: {rule.description}
- 严重程度: {rule.severity}

## 检查要点
{check_points}

## 示例说明
{rule.example_explanation}

## 待分析代码
{code_context}

## 输出要求
请返回 JSON 格式，包含以下字段：
{{
    "has_issue": true/false,
    "confidence": 0.0-1.0,
    "findings": [
        {{
            "file_name": "文件名",
            "line_range": "行号范围（如 10-20 或 10）",
            "code_snippet": "问题代码片段",
            "description": "问题描述",
            "severity": "严重程度（critical/high/medium/low）",
            "suggested_fix": "修复建议"
        }}
    ],
    "analysis_summary": "分析总结"
}}"""

    def _get_system_prompt(self) -> str:
        """获取系统 prompt"""
        return """你是一位资深的代码安全审计专家，擅长分析复杂的代码安全问题。

你的任务是分析代码是否存在特定类型的安全或质量问题。

## 分析原则
1. **准确性优先**：只报告真正的问题，避免误报
2. **置信度评估**：根据代码上下文给出合理的置信度
3. **具体问题具体分析**：结合代码实际逻辑判断，不要机械套用规则
4. **提供修复建议**：对每个问题给出具体的修复方案

## 输出格式
严格返回 JSON 格式，不要添加任何额外解释。"""

    def _parse_response(
        self, rule: SemanticRule, response: str, selected_files: List[str]
    ) -> SemanticAnalysisResult:
        """解析 LLM 响应"""
        try:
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

            return SemanticAnalysisResult(
                rule_id=rule.item_id,
                category=rule.category,
                has_issue=data.get("has_issue", False),
                confidence=float(data.get("confidence", 0.5)),
                findings=findings,
            )

        except json.JSONDecodeError as e:
            return SemanticAnalysisResult(
                rule_id=rule.item_id,
                category=rule.category,
                has_issue=False,
                confidence=0.0,
                error_message=f"JSON 解析失败: {e}",
            )
