"""文件摘要生成器 - 使用 LLM 生成结构化摘要"""

import os
import json
from typing import List, Optional
from tqdm import tqdm

import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models.schemas import FileSummary, CodeChunk
from models.llm_client import LLMClient
from utils.context_manager import ContextManager
from utils.code_chunker import CodeChunker


class SummaryGenerator:
    """文件摘要生成器 - 语言无关"""

    def __init__(
        self,
        llm_client: LLMClient,
        context_manager: ContextManager,
        chunker: CodeChunker = None,
    ):
        self.client = llm_client
        self.context = context_manager
        self.chunker = chunker or CodeChunker()

    def generate_summaries(
        self, file_paths: List[str], force_refresh: bool = False
    ) -> dict:
        """
        为文件列表生成摘要
        支持增量：只重新生成变更文件的摘要
        """
        summaries = {}
        files_to_process = []

        # 检查哪些文件需要处理
        for file_path in file_paths:
            if force_refresh or self.context.is_file_changed(file_path):
                files_to_process.append(file_path)
            else:
                # 加载缓存的摘要
                cached = self.context.load_summary(file_path)
                if cached:
                    summaries[file_path] = cached
                else:
                    files_to_process.append(file_path)

        if not files_to_process:
            return summaries

        # 生成摘要
        for file_path in tqdm(files_to_process, desc="生成文件摘要"):
            summary = self._generate_single_summary(file_path)
            if summary:
                summaries[file_path] = summary
                self.context.save_summary(summary)

        return summaries

    def _generate_single_summary(self, file_path: str) -> Optional[FileSummary]:
        """为单个文件生成摘要"""

        try:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
        except Exception as e:
            print(f"Warning: 读取文件失败 {file_path}: {e}")
            return None

        if not content.strip():
            return None

        # 分块
        chunks = self.chunker.chunk_file(file_path)

        # 保存块
        for chunk in chunks:
            self.context.save_chunk(chunk)

        # 使用 LLM 生成摘要
        summary_text, key_elements, imports, annotations = self._llm_summarize(
            file_path, content
        )

        # 计算文件哈希
        file_hash = self.context.compute_file_hash(file_path)
        language = self.chunker._detect_language(file_path)

        return FileSummary(
            file_path=file_path,
            file_hash=file_hash,
            language=language,
            lines_of_code=len(content.split("\n")),
            summary_text=summary_text,
            key_elements=key_elements,
            imports=imports,
            annotations=annotations,
            chunk_ids=[c.chunk_id for c in chunks],
        )

    def _llm_summarize(self, file_path: str, content: str) -> tuple:
        """使用 LLM 生成摘要"""

        file_name = os.path.basename(file_path)
        language = self.chunker._detect_language(file_path)

        # 截取代表性内容（开头、中间、结尾）
        lines = content.split("\n")
        if len(lines) > 100:
            sample_lines = (
                lines[:30]
                + ["\n... (中间部分省略) ...\n"]
                + lines[len(lines) // 2 - 5 : len(lines) // 2 + 5]
                + ["\n... (中间部分省略) ...\n"]
                + lines[-30:]
            )
            sample_content = "\n".join(sample_lines)
        else:
            sample_content = content

        prompt = f"""## 任务
分析以下 {language} 代码文件，生成结构化摘要。

## 文件名
{file_name}

## 代码内容
```{language}
{sample_content}
```

## 输出要求
请返回 JSON 格式：
{{
    "summary": "文件的整体功能描述（2-3句话）",
    "key_elements": ["关键元素列表，如类名、函数名、主要组件"],
    "imports": ["导入的模块/包"],
    "annotations": ["使用的注解（如果有）"]
}}
"""

        try:
            response = self.client.chat_completion(
                messages=[
                    {
                        "role": "system",
                        "content": "你是代码分析专家，擅长分析各种编程语言的代码结构。请用中文回答。",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.1,
                response_format={"type": "json_object"},
            )

            data = json.loads(response)
            return (
                data.get("summary", ""),
                data.get("key_elements", []),
                data.get("imports", []),
                data.get("annotations", []),
            )

        except Exception as e:
            print(f"Warning: 生成摘要失败 {file_path}: {e}")
            return ("", [], [], [])
