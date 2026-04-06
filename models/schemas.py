"""数据模型定义"""

from dataclasses import dataclass, field, asdict
from typing import Optional, List
from datetime import datetime
import json


@dataclass
class Rule:
    """代码检查规则（正则）"""

    rule_id: str
    rule_name: str
    category: str
    severity: str  # critical/high/medium/low/info
    description: str
    pattern: str
    pattern_explanation: str = ""
    suggested_fix: str = ""
    fix_example_before: str = ""
    fix_example_after: str = ""
    limitations: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SemanticRule:
    """语义规则（无法用正则表达式表达的规则）"""

    item_id: str
    category: str
    description: str
    content_excerpt: str = ""  # 文档原文摘录，保留上下文
    reason_why_not_regex: str = ""  # 详细说明为何无法使用正则
    detection_approach: str = ""  # 建议的替代检测方案
    suggested_action: str = ""  # 具体的处理步骤或建议
    manual_check_points: List[str] = field(default_factory=list)  # 人工审核检查点

    # 可选扩展字段
    severity: str = "medium"  # 严重程度（可选）
    file_patterns: List[str] = field(default_factory=list)  # 文件模式（可选）
    keyword_hints: List[str] = field(default_factory=list)  # 关键字提示（可选）
    max_files: int = 20

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class RegexMatch:
    """正则匹配结果"""

    rule_id: str
    file_path: str
    line_number: int
    matched_text: str
    context_before: list = field(default_factory=list)
    context_after: list = field(default_factory=list)

    def get_context_block(self, max_lines: int = 10) -> str:
        """获取上下文代码块"""
        lines = []
        if self.context_before:
            lines.extend(self.context_before[-max_lines:])
        lines.append(f">>> {self.matched_text}  # Line {self.line_number}")
        if self.context_after:
            lines.extend(self.context_after[:max_lines])
        return "\n".join(lines)


@dataclass
class FileScanResult:
    """单文件扫描结果"""

    file_path: str
    file_hash: str
    scan_time: str
    matches: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "file_path": self.file_path,
            "file_hash": self.file_hash,
            "scan_time": self.scan_time,
            "matches": [asdict(m) for m in self.matches],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "FileScanResult":
        matches = [RegexMatch(**m) for m in data.get("matches", [])]
        return cls(
            file_path=data["file_path"],
            file_hash=data["file_hash"],
            scan_time=data["scan_time"],
            matches=matches,
        )


@dataclass
class AnalysisResult:
    """大模型分析结果（正则匹配过滤）"""

    rule_id: str
    file_path: str
    line_number: int
    matched_text: str
    is_true_positive: bool
    confidence: float  # 0-1
    explanation: str
    enhanced_fix: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SemanticFinding:
    """语义分析发现的问题"""

    file_path: str
    line_range: str  # "10-20" 或 "10"
    code_snippet: str
    description: str
    severity: str
    suggested_fix: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SemanticAnalysisResult:
    """语义分析结果"""

    rule_id: str
    category: str
    has_issue: bool
    confidence: float
    findings: List[SemanticFinding] = field(default_factory=list)
    analysis_time: float = 0.0
    tokens_used: int = 0
    error_message: str = ""

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "category": self.category,
            "has_issue": self.has_issue,
            "confidence": self.confidence,
            "findings": [f.to_dict() for f in self.findings],
            "analysis_time": self.analysis_time,
            "tokens_used": self.tokens_used,
            "error_message": self.error_message,
        }


@dataclass
class CodeChunk:
    """代码块 - 完整内容，不截断"""

    chunk_id: str  # 唯一标识: {file_hash}_{start_line}_{end_line}
    file_path: str
    content: str  # 完整内容，不截断
    start_line: int
    end_line: int
    language: str = ""  # 编程语言
    tokens_estimate: int = 0  # 预估 token 数

    def to_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "file_path": self.file_path,
            "content": self.content,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "language": self.language,
            "tokens_estimate": self.tokens_estimate,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CodeChunk":
        return cls(**data)


@dataclass
class FileSummary:
    """文件摘要 - 语言无关"""

    file_path: str
    file_hash: str
    language: str
    lines_of_code: int
    summary_text: str  # LLM 生成的摘要
    key_elements: List[str] = field(default_factory=list)  # 关键元素（类名、函数名等）
    imports: List[str] = field(default_factory=list)  # 导入语句
    annotations: List[str] = field(default_factory=list)  # 注解（如果有）
    chunk_ids: List[str] = field(default_factory=list)  # 关联的代码块 ID

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "FileSummary":
        return cls(**data)


@dataclass
class ScanMetrics:
    """扫描指标"""

    start_time: datetime
    end_time: Optional[datetime] = None

    # 文件统计
    files_discovered: int = 0
    files_scanned: int = 0
    files_cached: int = 0

    # 规则统计
    rules_loaded: int = 0
    rules_valid: int = 0

    # 匹配统计
    total_matches: int = 0
    true_positives: int = 0
    false_positives: int = 0

    # 性能统计
    regex_scan_time: float = 0.0
    llm_analysis_time: float = 0.0
    llm_calls: int = 0
    llm_errors: int = 0
    llm_retries: int = 0

    # 语义分析统计
    semantic_rules_loaded: int = 0
    semantic_analysis_time: float = 0.0
    semantic_issues_found: int = 0

    def finish(self):
        """结束计时"""
        self.end_time = datetime.now()

    @property
    def duration_seconds(self) -> float:
        if self.end_time:
            return (self.end_time - self.start_time).total_seconds()
        return 0.0

    @property
    def scan_throughput(self) -> float:
        """文件扫描吞吐量（文件/秒）"""
        if self.regex_scan_time > 0:
            return self.files_scanned / self.regex_scan_time
        return 0.0

    def to_dict(self) -> dict:
        return {
            "start_time": self.start_time.isoformat(),
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "duration_seconds": self.duration_seconds,
            "files_discovered": self.files_discovered,
            "files_scanned": self.files_scanned,
            "files_cached": self.files_cached,
            "rules_loaded": self.rules_loaded,
            "rules_valid": self.rules_valid,
            "total_matches": self.total_matches,
            "true_positives": self.true_positives,
            "false_positives": self.false_positives,
            "regex_scan_time": self.regex_scan_time,
            "llm_analysis_time": self.llm_analysis_time,
            "scan_throughput": self.scan_throughput,
            "llm_calls": self.llm_calls,
            "llm_errors": self.llm_errors,
            "llm_retries": self.llm_retries,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)
