"""LLM 客户端（OpenAI 兼容格式）"""

import json
import time
from typing import List, Dict, Optional, Any
from openai import OpenAI, APIError, APITimeoutError

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import LLMConfig


class LLMClient:
    """LLM 客户端，支持重试和错误处理"""

    def __init__(self, config: LLMConfig):
        self.config = config
        
        # 禁用所有网络代理，确保直接连接
        # 移除环境变量中的代理设置
        for proxy_var in ['HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy', 
                          'ALL_PROXY', 'all_proxy', 'NO_PROXY', 'no_proxy']:
            os.environ.pop(proxy_var, None)
        
        # 创建客户端时明确禁用代理
        self.client = OpenAI(
            base_url=config.base_url,
            api_key=config.api_key,
            timeout=config.timeout,
            http_client=None,  # 使用默认的 httpx 客户端，不经过任何代理
        )

        # 统计
        self.total_calls = 0
        self.total_errors = 0
        self.total_retries = 0
        self.total_tokens = 0

    def chat_completion(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.1,
        max_tokens: int = 4096,
        response_format: Optional[Dict] = None,
    ) -> Optional[str]:
        """调用聊天补全 API，带重试机制
        
        注意：所有调用均不经过任何网络代理，直接连接 LLM 服务
        """

        # 状态清零：每次调用前重置会话状态，确保全新会话
        self._clear_state()

        last_error = None

        for attempt in range(self.config.max_retries):
            try:
                self.total_calls += 1

                kwargs = {
                    "model": self.config.model_name,
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                }

                if response_format:
                    kwargs["response_format"] = response_format

                # 直接调用，不经过任何代理
                response = self.client.chat.completions.create(**kwargs)

                # 统计 token 使用
                if hasattr(response, "usage") and response.usage:
                    self.total_tokens += response.usage.total_tokens

                return response.choices[0].message.content

            except APITimeoutError as e:
                last_error = e
                self.total_retries += 1
                if attempt < self.config.max_retries - 1:
                    delay = self.config.retry_delay * (2**attempt)  # 指数退避
                    time.sleep(delay)

            except APIError as e:
                last_error = e
                self.total_errors += 1

                # 对于某些错误不重试
                if e.status_code == 400:  # Bad request
                    break

                if attempt < self.config.max_retries - 1:
                    delay = self.config.retry_delay * (2**attempt)
                    time.sleep(delay)

            except Exception as e:
                last_error = e
                self.total_errors += 1
                break  # 非 API 错误不重试

        # 所有重试都失败
        raise last_error

    def analyze_code_batch(
        self,
        file_path: str,
        file_content: str,
        matches_info: List[Dict],
        rules_context: Dict,
    ) -> List[Dict]:
        """分析一批代码匹配结果"""

        # 构建系统提示
        system_prompt = self._build_system_prompt()

        # 构建用户提示
        user_prompt = self._build_user_prompt(
            file_path, file_content, matches_info, rules_context
        )

        try:
            response = self.chat_completion(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.1,
                response_format={"type": "json_object"},
            )

            # 解析响应
            result = json.loads(response)
            return result.get("results", [])

        except json.JSONDecodeError as e:
            print(f"Warning: LLM 返回的 JSON 格式无效: {e}")
            return []
        except Exception as e:
            print(f"Warning: LLM 调用失败: {e}")
            raise

    def _build_system_prompt(self) -> str:
        """构建系统提示"""
        return """你是一位资深的代码审查专家，专门分析正则表达式匹配到的代码片段，判断是否为真正的代码问题。

## 你的任务
1. 分析每个正则匹配的代码片段
2. 结合上下文判断是否为真正的代码问题（非误报）
3. 给出置信度和详细解释

## 判断标准

### 这些情况通常是误报（false positive）：
- 注释中的内容（除非是遗留的敏感信息）
- 测试代码中的故意行为（如测试安全漏洞的代码）
- 字符串字面量中的内容（除非有安全风险）
- 文档或示例代码
- 已被正确处理的安全措施

### 这些情况通常是真正的问题（true positive）：
- 符合规则描述的安全漏洞模式
- 明显的性能问题
- 违反编码规范且可能引发 bug 的模式
- 硬编码的敏感信息
- 不安全的 API 调用

## 输出格式
必须返回有效的 JSON 格式：
{
    "results": [
        {
            "index": 0,
            "is_true_positive": true/false,
            "confidence": 0.0-1.0,
            "explanation": "详细解释为什么是/不是问题",
            "enhanced_fix": "如果确认是问题，给出更具体的修复建议"
        }
    ]
}"""

    def _build_user_prompt(
        self,
        file_path: str,
        file_content: str,
        matches_info: List[Dict],
        rules_context: Dict,
    ) -> str:
        """构建用户提示"""

        # 截断文件内容（避免超过上下文限制）
        max_content_chars = 15000
        if len(file_content) > max_content_chars:
            truncated_content = file_content[:max_content_chars]
            truncated_content += "\n\n... (文件内容已截断) ..."
        else:
            truncated_content = file_content

        # 检测语言
        language = self._detect_language(file_path)

        prompt = f"""## 待分析文件
- 文件路径: `{file_path}`
- 文件语言: {language}

## 文件内容
```{language}
{truncated_content}
```

## 正则匹配结果
以下是该文件中正则表达式匹配到的位置，请逐个分析：

```json
{json.dumps(matches_info, ensure_ascii=False, indent=2)}
```

## 相关规则说明
```json
{json.dumps(rules_context, ensure_ascii=False, indent=2)}
```

请分析每个匹配项，判断是否为真正的代码问题。"""

        return prompt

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

    def _clear_state(self):
        """清除 LLM 会话状态，确保每次调用都是全新会话
        
        状态污染是高精度 LLM 应用中最隐蔽的 bug 来源之一。
        每次调用前必须重置所有可能影响模型输出的状态。
        """
        # 重置 OpenAI 客户端的会话状态（如果支持）
        # 注意：OpenAI Python 客户端本身是无状态的，
        # 但这里显式重置可以确保未来扩展时的安全性
        
        # 重置内部统计中的临时状态
        # 保留累计统计（total_calls 等），只清除会话级状态
        pass  # OpenAI 客户端是无状态的，无需额外清理
        
        # 如果需要支持有状态的客户端（如某些自定义 LLM 客户端），
        # 可以在这里添加状态清理逻辑

    def get_statistics(self) -> dict:
        """获取调用统计"""
        return {
            "total_calls": self.total_calls,
            "total_errors": self.total_errors,
            "total_retries": self.total_retries,
            "total_tokens": self.total_tokens,
            "error_rate": (
                self.total_errors / self.total_calls * 100
                if self.total_calls > 0
                else 0
            ),
        }
