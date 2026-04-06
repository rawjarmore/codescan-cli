"""代码分块器 - 语言无关的分块策略"""

import os
import hashlib
from typing import List

import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models.schemas import CodeChunk


class CodeChunker:
    """代码分块器 - 将文件分块，不截断内容"""

    # 最大块大小（行数）
    MAX_CHUNK_LINES = 100
    # 最大块大小（字符数）
    MAX_CHUNK_CHARS = 8000

    def __init__(self, max_chunk_lines: int = None, max_chunk_chars: int = None):
        self.max_chunk_lines = max_chunk_lines or self.MAX_CHUNK_LINES
        self.max_chunk_chars = max_chunk_chars or self.MAX_CHUNK_CHARS

    def chunk_file(self, file_path: str) -> List[CodeChunk]:
        """
        将文件分块
        不截断内容，保证每个块的完整性
        """
        try:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
                lines = content.split("\n")
        except Exception as e:
            print(f"Warning: 读取文件失败 {file_path}: {e}")
            return []

        if not content.strip():
            return []

        file_hash = hashlib.md5(content.encode()).hexdigest()
        language = self._detect_language(file_path)

        # 如果文件很小，直接作为单个块
        if len(lines) <= self.max_chunk_lines and len(content) <= self.max_chunk_chars:
            chunk_id = f"{file_hash}_0_{len(lines)}"
            return [
                CodeChunk(
                    chunk_id=chunk_id,
                    file_path=file_path,
                    content=content,
                    start_line=1,
                    end_line=len(lines),
                    language=language,
                    tokens_estimate=self._estimate_tokens(content),
                )
            ]

        # 按逻辑单元分块
        chunks = self._split_by_logical_units(
            file_path, content, lines, file_hash, language
        )

        return chunks

    def _split_by_logical_units(
        self,
        file_path: str,
        content: str,
        lines: List[str],
        file_hash: str,
        language: str,
    ) -> List[CodeChunk]:
        """按逻辑单元（函数、类、模块）分块"""

        chunks = []
        current_chunk_lines = []
        current_start = 1

        for i, line in enumerate(lines, 1):
            current_chunk_lines.append(line)

            # 检查是否应该在此处分块
            should_split = self._should_split_at(line, current_chunk_lines, language)

            if should_split:
                chunk_content = "\n".join(current_chunk_lines)
                chunk_id = f"{file_hash}_{current_start}_{i}"

                chunks.append(
                    CodeChunk(
                        chunk_id=chunk_id,
                        file_path=file_path,
                        content=chunk_content,
                        start_line=current_start,
                        end_line=i,
                        language=language,
                        tokens_estimate=self._estimate_tokens(chunk_content),
                    )
                )

                current_chunk_lines = []
                current_start = i + 1

        # 处理剩余内容
        if current_chunk_lines:
            chunk_content = "\n".join(current_chunk_lines)
            chunk_id = f"{file_hash}_{current_start}_{len(lines)}"

            chunks.append(
                CodeChunk(
                    chunk_id=chunk_id,
                    file_path=file_path,
                    content=chunk_content,
                    start_line=current_start,
                    end_line=len(lines),
                    language=language,
                    tokens_estimate=self._estimate_tokens(chunk_content),
                )
            )

        return chunks

    def _should_split_at(
        self, line: str, current_lines: List[str], language: str
    ) -> bool:
        """判断是否应该在此处分块"""

        current_size = len(current_lines)
        current_chars = sum(len(l) for l in current_lines)

        # 超过大小限制
        if (
            current_size >= self.max_chunk_lines
            or current_chars >= self.max_chunk_chars
        ):
            # 尝试在逻辑边界处分块
            stripped = line.strip()

            # 空行是好的分块点
            if not stripped:
                return True

            # 函数/类/方法定义开始
            if self._is_definition_start(stripped, language):
                return current_size > 10  # 至少有一些内容

            # 结束符号后
            if stripped in ["}", "];", ");", "end", '"""', "'''"]:
                return True

        return False

    def _is_definition_start(self, line: str, language: str) -> bool:
        """判断是否是定义开始（函数、类等）"""

        # 通用模式
        patterns = {
            ".java": [
                "public class",
                "private class",
                "class ",
                "public ",
                "private ",
                "protected ",
            ],
            ".py": ["def ", "class ", "async def "],
            ".js": ["function ", "class ", "const ", "let ", "var ", "export "],
            ".ts": ["function ", "class ", "export ", "interface ", "type "],
            ".cpp": ["class ", "struct ", "void ", "int ", "bool ", "string "],
            ".c": ["void ", "int ", "char ", "struct ", "typedef "],
            ".go": ["func ", "type ", "var ", "const "],
            ".rs": ["fn ", "struct ", "enum ", "impl ", "pub "],
        }

        lang_patterns = patterns.get(language, [])
        return any(line.startswith(p) for p in lang_patterns)

    def _detect_language(self, file_path: str) -> str:
        """检测语言"""
        ext_map = {
            ".py": "python",
            ".js": "javascript",
            ".ts": "typescript",
            ".tsx": "typescript",
            ".jsx": "javascript",
            ".java": "java",
            ".go": "go",
            ".rs": "rust",
            ".cpp": "cpp",
            ".cc": "cpp",
            ".cxx": "cpp",
            ".c": "c",
            ".h": "c",
            ".hpp": "cpp",
            ".cs": "csharp",
            ".php": "php",
            ".rb": "ruby",
            ".swift": "swift",
            ".kt": "kotlin",
            ".scala": "scala",
            ".lua": "lua",
            ".pl": "perl",
            ".sh": "bash",
            ".bash": "bash",
            ".zsh": "bash",
        }

        _, ext = os.path.splitext(file_path)
        return ext_map.get(ext.lower(), "unknown")

    def _estimate_tokens(self, text: str) -> int:
        """估算 token 数"""
        # 粗略估算：英文 4 字符/token，中文 1.5 字符/token
        return len(text) // 3
