"""配置管理"""

import os
import yaml
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class LLMConfig:
    """LLM 配置"""

    base_url: str = "http://localhost:8000/v1"
    api_key: str = "dummy"
    model_name: str = "default"
    timeout: int = 120
    max_retries: int = 3
    retry_delay: float = 1.0  # 秒


@dataclass
class BatchConfig:
    """批处理配置"""

    max_tokens_per_batch: int = 8000
    max_matches_per_batch: int = 20
    context_lines: int = 5
    concurrent_batches: int = 3
    max_concurrent_files: int = 3  # 并发处理文件数


@dataclass
class ScanConfig:
    """扫描配置"""

    default_extensions: list = field(
        default_factory=lambda: [
            ".py",
            ".java",
            ".js",
            ".ts",
            ".go",
            ".rs",
            ".cpp",
            ".c",
            ".h",
            ".cs",
            ".php",
            ".rb",
        ]
    )
    ignore_dirs: list = field(
        default_factory=lambda: [
            "node_modules",
            ".git",
            "__pycache__",
            "vendor",
            "build",
            "dist",
            ".venv",
            "venv",
            "env",
        ]
    )
    ignore_files: list = field(
        default_factory=lambda: ["*.min.js", "*.min.css", "*.bundle.js"]
    )
    max_workers: int = 4
    max_file_size_mb: float = 5.0
    context_lines: int = 5


@dataclass
class CacheConfig:
    """缓存配置"""

    enabled: bool = True
    cache_dir: str = ".code_scanner_cache"
    max_age_days: int = 30


@dataclass
class OutputConfig:
    """输出配置"""

    base_dir: str = "./reports"      # 扫描报告统一存放在 reports/ 目录下
    keep_snapshots: bool = True
    max_history: int = 50
    report_format: str = "markdown"  # markdown/html/json


@dataclass
class Config:
    """全局配置"""

    llm: LLMConfig = field(default_factory=LLMConfig)
    batch: BatchConfig = field(default_factory=BatchConfig)
    scan: ScanConfig = field(default_factory=ScanConfig)
    cache: CacheConfig = field(default_factory=CacheConfig)
    output: OutputConfig = field(default_factory=OutputConfig)

    @classmethod
    def load(cls, config_path: Optional[str] = None) -> "Config":
        """加载配置文件"""
        if config_path and os.path.exists(config_path):
            with open(config_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
            return cls._from_dict(data)

        # 尝试默认配置文件位置
        default_paths = [
            "config.yaml",
            "config.yml",
            os.path.expanduser("~/.code_scanner/config.yaml"),
        ]
        for path in default_paths:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f) or {}
                return cls._from_dict(data)

        return cls()  # 返回默认配置

    @classmethod
    def _from_dict(cls, data: dict) -> "Config":
        """从字典创建配置"""
        return cls(
            llm=LLMConfig(**data.get("llm", {})),
            batch=BatchConfig(**data.get("batch", {})),
            scan=ScanConfig(**data.get("scan", {})),
            cache=CacheConfig(**data.get("cache", {})),
            output=OutputConfig(**data.get("output", {})),
        )

    def save(self, config_path: str):
        """保存配置到文件"""
        data = {
            "llm": self.llm.__dict__,
            "batch": self.batch.__dict__,
            "scan": self.scan.__dict__,
            "cache": self.cache.__dict__,
            "output": self.output.__dict__,
        }
        os.makedirs(os.path.dirname(config_path) or ".", exist_ok=True)
        with open(config_path, "w", encoding="utf-8") as f:
            yaml.dump(data, f, default_flow_style=False, allow_unicode=True)
