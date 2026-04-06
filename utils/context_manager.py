"""上下文管理器 - 文件级上下文卸载"""

import os
import json
import hashlib
from pathlib import Path
from typing import Dict, List, Optional
from datetime import datetime

import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models.schemas import CodeChunk, FileSummary


class ContextManager:
    """上下文管理器 - 管理文件级缓存和状态"""

    def __init__(self, context_dir: str = ".code_scanner_context"):
        self.context_dir = Path(context_dir)
        self.summaries_dir = self.context_dir / "summaries"
        self.chunks_dir = self.context_dir / "chunks"
        self.findings_dir = self.context_dir / "findings"

        # 创建目录
        self.summaries_dir.mkdir(parents=True, exist_ok=True)
        self.chunks_dir.mkdir(parents=True, exist_ok=True)
        self.findings_dir.mkdir(parents=True, exist_ok=True)

        # 加载文件哈希
        self.hashes_file = self.context_dir / "file_hashes.json"
        self.file_hashes = self._load_hashes()

    def _load_hashes(self) -> Dict[str, str]:
        """加载文件哈希"""
        if self.hashes_file.exists():
            with open(self.hashes_file, "r", encoding="utf-8") as f:
                return json.load(f)
        return {}

    def _save_hashes(self):
        """保存文件哈希"""
        with open(self.hashes_file, "w", encoding="utf-8") as f:
            json.dump(self.file_hashes, f, ensure_ascii=False, indent=2)

    def compute_file_hash(self, file_path: str) -> str:
        """计算文件哈希"""
        try:
            with open(file_path, "rb") as f:
                content = f.read()
            return hashlib.md5(content).hexdigest()
        except Exception:
            return ""

    def is_file_changed(self, file_path: str) -> bool:
        """判断文件是否变更"""
        current_hash = self.compute_file_hash(file_path)
        cached_hash = self.file_hashes.get(file_path, "")
        return current_hash != cached_hash

    def update_file_hash(self, file_path: str):
        """更新文件哈希"""
        self.file_hashes[file_path] = self.compute_file_hash(file_path)
        self._save_hashes()

    # ==================== 摘要管理 ====================

    def get_summary_key(self, file_path: str) -> str:
        """生成摘要文件的 key"""
        file_hash = self.compute_file_hash(file_path)
        return f"{file_hash}.json"

    def load_summary(self, file_path: str) -> Optional[FileSummary]:
        """加载缓存的摘要"""
        summary_key = self.get_summary_key(file_path)
        summary_file = self.summaries_dir / summary_key

        if summary_file.exists():
            try:
                with open(summary_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                return FileSummary.from_dict(data)
            except Exception:
                return None
        return None

    def save_summary(self, summary: FileSummary):
        """保存摘要"""
        summary_file = self.summaries_dir / f"{summary.file_hash}.json"
        with open(summary_file, "w", encoding="utf-8") as f:
            json.dump(summary.to_dict(), f, ensure_ascii=False, indent=2)

        # 更新文件哈希
        self.file_hashes[summary.file_path] = summary.file_hash
        self._save_hashes()

    def load_all_summaries(self) -> Dict[str, FileSummary]:
        """加载所有摘要"""
        summaries = {}
        for summary_file in self.summaries_dir.glob("*.json"):
            try:
                with open(summary_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                summary = FileSummary.from_dict(data)
                summaries[summary.file_path] = summary
            except Exception:
                continue
        return summaries

    # ==================== 块管理 ====================

    def load_chunk(self, chunk_id: str) -> Optional[CodeChunk]:
        """加载代码块"""
        chunk_file = self.chunks_dir / f"{chunk_id}.json"

        if chunk_file.exists():
            try:
                with open(chunk_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                return CodeChunk.from_dict(data)
            except Exception:
                return None
        return None

    def save_chunk(self, chunk: CodeChunk):
        """保存代码块"""
        chunk_file = self.chunks_dir / f"{chunk.chunk_id}.json"
        with open(chunk_file, "w", encoding="utf-8") as f:
            json.dump(chunk.to_dict(), f, ensure_ascii=False, indent=2)

    def load_chunks_for_file(self, file_path: str) -> List[CodeChunk]:
        """加载文件的所有块"""
        # 先加载摘要获取 chunk_ids
        summary = self.load_summary(file_path)
        if not summary:
            return []

        chunks = []
        for chunk_id in summary.chunk_ids:
            chunk = self.load_chunk(chunk_id)
            if chunk:
                chunks.append(chunk)
        return chunks

    # ==================== 发现管理 ====================

    def save_findings(self, rule_id: str, findings: List[dict]):
        """保存分析发现"""
        findings_file = self.findings_dir / f"{rule_id}.json"
        with open(findings_file, "w", encoding="utf-8") as f:
            json.dump(findings, f, ensure_ascii=False, indent=2)

    def load_findings(self, rule_id: str) -> List[dict]:
        """加载分析发现"""
        findings_file = self.findings_dir / f"{rule_id}.json"
        if findings_file.exists():
            try:
                with open(findings_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return []
        return []

    # ==================== 状态管理 ====================

    def save_state(self, state: dict):
        """保存分析状态"""
        state_file = self.context_dir / "state.json"
        with open(state_file, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)

    def load_state(self) -> dict:
        """加载分析状态"""
        state_file = self.context_dir / "state.json"
        if state_file.exists():
            try:
                with open(state_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

    def clear(self):
        """清空所有缓存"""
        import shutil

        if self.context_dir.exists():
            shutil.rmtree(self.context_dir)
        self.context_dir.mkdir(parents=True, exist_ok=True)
        self.summaries_dir.mkdir(parents=True, exist_ok=True)
        self.chunks_dir.mkdir(parents=True, exist_ok=True)
        self.findings_dir.mkdir(parents=True, exist_ok=True)
        self.file_hashes = {}
