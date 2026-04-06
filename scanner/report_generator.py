"""报告生成器"""

import json
import os
from datetime import datetime
from typing import List, Dict, Optional
from collections import Counter

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.schemas import Rule, AnalysisResult, SemanticAnalysisResult, SemanticFinding
from utils.metrics import MetricsCollector


class ReportGenerator:
    """生成扫描报告"""

    def __init__(self, rules: Dict[str, Rule]):
        self.rules = rules

    def generate(
        self,
        analysis_results: List[AnalysisResult],
        metrics: MetricsCollector,
        output_format: str = "markdown",
    ) -> str:
        """生成报告"""

        # 过滤出真正的问题
        true_positives = [r for r in analysis_results if r.is_true_positive]

        # 按严重程度和置信度排序
        sorted_issues = sorted(
            true_positives,
            key=lambda x: (
                self._severity_order(
                    self.rules.get(x.rule_id, Rule("", "", "", "low", "", "")).severity
                ),
                -x.confidence,
            ),
        )

        if output_format == "markdown":
            return self._generate_markdown(sorted_issues, metrics, analysis_results)
        elif output_format == "json":
            return self._generate_json(sorted_issues, metrics)
        else:
            raise ValueError(f"不支持的输出格式: {output_format}")

    def _generate_markdown(
        self,
        issues: List[AnalysisResult],
        metrics: MetricsCollector,
        all_results: List[AnalysisResult],
    ) -> str:
        """生成 Markdown 格式报告"""

        sections = []

        # 1. 报告头
        sections.append(self._generate_header())

        # 2. 扫描摘要
        sections.append(self._generate_summary(issues, all_results, metrics))

        # 3. 按严重程度的问题统计
        sections.append(self._generate_severity_breakdown(issues))

        # 4. 按分类的问题统计
        sections.append(self._generate_category_breakdown(issues))

        # 5. 问题详情
        if issues:
            sections.append(self._generate_issues_detail(issues))
        else:
            sections.append("\n## 问题详情\n\n✅ 恭喜！未发现代码问题。\n")

        # 6. 附录：扫描配置
        sections.append(self._generate_appendix(metrics))

        return "\n".join(sections)

    def _generate_header(self) -> str:
        """生成报告头"""
        return f"""# 代码扫描报告

**生成时间**: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}

---"""

    def _generate_summary(
        self,
        issues: List[AnalysisResult],
        all_results: List[AnalysisResult],
        metrics: MetricsCollector,
    ) -> str:
        """生成扫描摘要"""

        summary = metrics.get_summary()

        # 统计各严重程度的问题数
        severity_counts = Counter()
        for issue in issues:
            rule = self.rules.get(issue.rule_id)
            if rule:
                severity_counts[rule.severity] += 1

        return f"""
## 扫描概要

### 文件统计

| 指标 | 数值 |
|------|------|
| 发现文件数 | {summary["files"]["discovered"]} |
| 扫描文件数 | {summary["files"]["scanned"]} |
| 缓存命中数 | {summary["files"]["cached"]} |
| 扫描速度 | {summary["files"]["throughput_per_sec"]:.1f} 文件/秒 |

### 匹配统计

| 指标 | 数值 |
|------|------|
| 正则匹配总数 | {summary["matches"]["total"]} |
| 确认问题数 | {summary["matches"]["true_positives"]} |
| 误报过滤数 | {summary["matches"]["false_positives"]} |
| 误报过滤率 | {summary["matches"]["filter_rate"]:.1f}% |

### 问题统计

| 严重程度 | 数量 |
|----------|------|
| 🔴 Critical | {severity_counts.get("critical", 0)} |
| 🟠 High | {severity_counts.get("high", 0)} |
| 🟡 Medium | {severity_counts.get("medium", 0)} |
| 🟢 Low | {severity_counts.get("low", 0)} |
| ℹ️ Info | {severity_counts.get("info", 0)} |

---"""

    def _generate_severity_breakdown(self, issues: List[AnalysisResult]) -> str:
        """按严重程度生成统计"""

        severity_groups = {}
        for issue in issues:
            rule = self.rules.get(issue.rule_id)
            if rule:
                if rule.severity not in severity_groups:
                    severity_groups[rule.severity] = []
                severity_groups[rule.severity].append(issue)

        if not severity_groups:
            return ""

        lines = ["\n## 按严重程度分布\n"]

        severity_icons = {
            "critical": "🔴",
            "high": "🟠",
            "medium": "🟡",
            "low": "🟢",
            "info": "ℹ️",
        }

        for severity in ["critical", "high", "medium", "low", "info"]:
            if severity in severity_groups:
                count = len(severity_groups[severity])
                icon = severity_icons.get(severity, "•")
                lines.append(f"- {icon} **{severity.upper()}**: {count} 个问题")

        lines.append("\n---")
        return "\n".join(lines)

    def _generate_category_breakdown(self, issues: List[AnalysisResult]) -> str:
        """按分类生成统计"""

        category_counts = Counter()
        for issue in issues:
            rule = self.rules.get(issue.rule_id)
            if rule:
                category_counts[rule.category] += 1

        if not category_counts:
            return ""

        lines = ["\n## 按分类分布\n"]

        for category, count in category_counts.most_common():
            lines.append(f"- **{category}**: {count} 个问题")

        lines.append("\n---")
        return "\n".join(lines)

    def _generate_issues_detail(self, issues: List[AnalysisResult]) -> str:
        """生成问题详情"""

        lines = ["\n## 问题详情\n"]

        for i, issue in enumerate(issues, 1):
            rule = self.rules.get(issue.rule_id)
            if not rule:
                continue

            severity_icon = {
                "critical": "🔴",
                "high": "🟠",
                "medium": "🟡",
                "low": "🟢",
                "info": "ℹ️",
            }.get(rule.severity, "•")

            # 检测语言
            language = self._detect_language(issue.file_path)

            lines.append(f"""### {i}. {severity_icon} [{rule.rule_name}](规则: {rule.rule_id})

**文件**: `{issue.file_path}`
**行号**: {issue.line_number}
**分类**: {rule.category} | **严重程度**: {rule.severity.upper()} | **置信度**: {issue.confidence:.0%}

#### 问题描述
{issue.explanation}

#### 问题代码
```{language}
{issue.matched_text}
```

#### 修复建议
{issue.enhanced_fix or rule.suggested_fix or "无具体修复建议"}

---""")

        return "\n".join(lines)

    def _generate_appendix(self, metrics: MetricsCollector) -> str:
        """生成附录"""

        summary = metrics.get_summary()

        return f"""
## 附录

### 扫描性能

| 阶段 | 耗时 |
|------|------|
| 正则扫描 | {summary["timing"]["regex_scan_time"]:.2f} 秒 |
| LLM 分析 | {summary["timing"]["llm_analysis_time"]:.2f} 秒 |
| 报告生成 | {summary["timing"]["report_generation_time"]:.2f} 秒 |
| **总耗时** | {summary["timing"]["total_duration"]:.2f} 秒 |

### LLM 调用统计

| 指标 | 数值 |
|------|------|
| 调用次数 | {summary["llm"]["calls"]} |
| 错误次数 | {summary["llm"]["errors"]} |
| 重试次数 | {summary["llm"]["retries"]} |
| 错误率 | {summary["llm"]["error_rate"]:.1f}% |

---
*报告由 Code Scanner 自动生成*
"""

    def _generate_json(
        self, issues: List[AnalysisResult], metrics: MetricsCollector
    ) -> str:
        """生成 JSON 格式报告"""

        report = {
            "generated_at": datetime.now().isoformat(),
            "summary": metrics.get_summary(),
            "issues": [
                {
                    "rule_id": issue.rule_id,
                    "rule_name": self.rules.get(
                        issue.rule_id, Rule("", "", "", "", "", "")
                    ).rule_name,
                    "category": self.rules.get(
                        issue.rule_id, Rule("", "", "", "", "", "")
                    ).category,
                    "severity": self.rules.get(
                        issue.rule_id, Rule("", "", "", "", "", "")
                    ).severity,
                    "file_path": issue.file_path,
                    "line_number": issue.line_number,
                    "matched_text": issue.matched_text,
                    "explanation": issue.explanation,
                    "suggested_fix": issue.enhanced_fix
                    or self.rules.get(
                        issue.rule_id, Rule("", "", "", "", "", "")
                    ).suggested_fix,
                    "confidence": issue.confidence,
                }
                for issue in issues
            ],
        }

        return json.dumps(report, ensure_ascii=False, indent=2)

    def _severity_order(self, severity: str) -> int:
        """严重程度排序权重"""
        order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
        return order.get(severity, 5)

    def _detect_language(self, file_path: str) -> str:
        """根据文件扩展名检测语言"""
        ext_map = {
            ".py": "python",
            ".js": "javascript",
            ".ts": "typescript",
            ".java": "java",
            ".go": "go",
            ".rs": "rust",
            ".cpp": "cpp",
            ".c": "c",
            ".h": "c",
            ".cs": "csharp",
            ".php": "php",
            ".rb": "ruby",
            ".swift": "swift",
            ".kt": "kotlin",
        }

        for ext, lang in ext_map.items():
            if file_path.endswith(ext):
                return lang

        return "text"

    def generate_with_semantic(
        self,
        regex_results: List[AnalysisResult],
        semantic_results: List[SemanticAnalysisResult],
        metrics: MetricsCollector,
        output_format: str = "markdown",
    ) -> str:
        """生成包含语义分析结果的报告"""

        if output_format == "markdown":
            return self._generate_markdown_with_semantic(
                regex_results, semantic_results, metrics
            )
        elif output_format == "json":
            return self._generate_json_with_semantic(
                regex_results, semantic_results, metrics
            )
        else:
            raise ValueError(f"不支持的输出格式: {output_format}")

    def _generate_markdown_with_semantic(
        self,
        regex_results: List[AnalysisResult],
        semantic_results: List[SemanticAnalysisResult],
        metrics: MetricsCollector,
    ) -> str:
        """生成包含语义分析的 Markdown 报告"""

        # 过滤正则结果中的真正问题
        regex_true_positives = [r for r in regex_results if r.is_true_positive]

        # 过滤语义结果中的问题
        semantic_findings = []
        for result in semantic_results:
            if result.has_issue and result.confidence >= 0.5:
                for finding in result.findings:
                    semantic_findings.append(
                        {
                            "rule_id": result.rule_id,
                            "category": result.category,
                            "confidence": result.confidence,
                            "finding": finding,
                        }
                    )

        sections = []

        # 1. 报告头
        sections.append(self._generate_header())

        # 2. 扫描摘要（合并）
        sections.append(
            self._generate_combined_summary(
                regex_true_positives, semantic_findings, metrics
            )
        )

        # 3. 正则扫描结果
        if regex_true_positives:
            sections.append("\n## 第一部分：正则扫描结果\n")
            sections.append(self._generate_severity_breakdown(regex_true_positives))
            sections.append(self._generate_issues_detail(regex_true_positives))
        elif regex_results:
            sections.append(
                "\n## 第一部分：正则扫描结果\n\n✅ 正则扫描未发现真实问题。\n"
            )

        # 4. 语义分析结果
        if semantic_findings:
            sections.append("\n## 第二部分：语义分析结果\n")
            sections.append(self._generate_semantic_findings(semantic_findings))
        elif semantic_results:
            sections.append("\n## 第二部分：语义分析结果\n\n✅ 语义分析未发现问题。\n")

        # 5. 附录
        sections.append(self._generate_appendix(metrics))

        return "\n".join(sections)

    def _generate_combined_summary(
        self,
        regex_issues: List[AnalysisResult],
        semantic_findings: List[dict],
        metrics: MetricsCollector,
    ) -> str:
        """生成合并的扫描摘要"""

        summary = metrics.get_summary()

        # 统计正则问题的严重程度
        regex_severity_counts = Counter()
        for issue in regex_issues:
            rule = self.rules.get(issue.rule_id)
            if rule:
                regex_severity_counts[rule.severity] += 1

        # 统计语义问题的严重程度
        semantic_severity_counts = Counter()
        for item in semantic_findings:
            semantic_severity_counts[item["finding"].severity] += 1

        # 合并统计
        total_by_severity = Counter()
        total_by_severity.update(regex_severity_counts)
        total_by_severity.update(semantic_severity_counts)

        return f"""
## 扫描概要

### 问题统计

| 类型 | 数量 |
|------|------|
| 正则扫描问题 | {len(regex_issues)} |
| 语义分析问题 | {len(semantic_findings)} |
| **问题总数** | {len(regex_issues) + len(semantic_findings)} |

### 按严重程度分布

| 严重程度 | 正则 | 语义 | 合计 |
|----------|------|------|------|
| 🔴 Critical | {regex_severity_counts.get("critical", 0)} | {semantic_severity_counts.get("critical", 0)} | {total_by_severity.get("critical", 0)} |
| 🟠 High | {regex_severity_counts.get("high", 0)} | {semantic_severity_counts.get("high", 0)} | {total_by_severity.get("high", 0)} |
| 🟡 Medium | {regex_severity_counts.get("medium", 0)} | {semantic_severity_counts.get("medium", 0)} | {total_by_severity.get("medium", 0)} |
| 🟢 Low | {regex_severity_counts.get("low", 0)} | {semantic_severity_counts.get("low", 0)} | {total_by_severity.get("low", 0)} |

### 扫描性能

| 指标 | 数值 |
|------|------|
| 正则扫描耗时 | {summary["timing"]["regex_scan_time"]:.2f} 秒 |
| LLM 分析耗时 | {summary["timing"]["llm_analysis_time"]:.2f} 秒 |
| 语义分析耗时 | {summary["timing"].get("semantic_analysis_time", 0):.2f} 秒 |
| **总耗时** | {summary["timing"]["total_duration"]:.2f} 秒 |

---"""

    def _generate_semantic_findings(self, semantic_findings: List[dict]) -> str:
        """生成语义分析结果详情"""

        lines = []

        for i, item in enumerate(semantic_findings, 1):
            finding = item["finding"]
            severity_icon = {
                "critical": "🔴",
                "high": "🟠",
                "medium": "🟡",
                "low": "🟢",
                "info": "ℹ️",
            }.get(finding.severity, "•")

            language = self._detect_language(finding.file_path)

            lines.append(f"""### {i}. {severity_icon} [{item["category"]}](规则: {item["rule_id"]})

**文件**: `{finding.file_path}`
**行号**: {finding.line_range}
**置信度**: {item["confidence"]:.0%}

#### 问题描述
{finding.description}

#### 问题代码
```{language}
{finding.code_snippet}
```

#### 修复建议
{finding.suggested_fix or "请参考规则说明中的建议"}

---""")

        return "\n".join(lines)

    def _generate_json_with_semantic(
        self,
        regex_results: List[AnalysisResult],
        semantic_results: List[SemanticAnalysisResult],
        metrics: MetricsCollector,
    ) -> str:
        """生成包含语义分析的 JSON 报告"""

        report = {
            "generated_at": datetime.now().isoformat(),
            "summary": metrics.get_summary(),
            "regex_results": [r.to_dict() for r in regex_results if r.is_true_positive],
            "semantic_results": [r.to_dict() for r in semantic_results if r.has_issue],
        }

        return json.dumps(report, ensure_ascii=False, indent=2)

    def save_report(self, report: str, output_path: str):
        """保存报告到文件"""
        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(report)
