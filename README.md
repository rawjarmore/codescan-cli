# Code Scanner - 代码扫描工具

基于正则表达式和大语言模型（LLM）的智能代码扫描工具，用于自动检测代码中的潜在问题并过滤误报。

## 📋 项目概述

Code Scanner 是一个 CLI 工具，采用**三阶段流水线架构**，结合传统正则匹配的速度优势和 LLM 的智能分析能力，实现高效、准确的代码扫描。

### 核心特性

- 🚀 **高性能并行扫描**：多进程并行正则匹配，支持大规模代码仓库
- 🤖 **智能误报过滤**：使用 LLM 分析上下文，过滤 60%+ 的误报
- 🧠 **语义深度分析**：支持无法用正则表达式表达的复杂规则（如跨过程污点分析、并发竞态检测）
- 💾 **文件指纹缓存**：基于 MD5 + 修改时间的缓存机制，跳过未变化文件
- ⚡ **并发 LLM 调用**：支持多文件并发分析，性能提升 2.7 倍
- 📊 **结构化报告**：生成详细的 Markdown 报告，包含问题描述和修复建议
- 🔧 **灵活规则系统**：支持正则规则和语义规则两种类型

## 🏗️ 设计方案

### 架构设计

```
┌─────────────────────────────────────────────────────────────────┐
│                        CLI 入口 (cli.py)                        │
│                      argparse + tqdm                            │
└─────────────────────────────────────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────┐
│                    规则管理器                                    │
│  • RuleManager: 正则规则                                        │
│  • SemanticRuleManager: 语义规则                                │
└─────────────────────────────────────────────────────────────────┘
                               │
        ┌──────────────────────┼──────────────────────┐
        ▼                      ▼                      ▼
┌───────────────┐    ┌─────────────────┐    ┌─────────────────┐
│ Phase 1       │    │ Phase 2         │    │ Phase 3         │
│ 正则扫描      │───▶│ LLM 精筛        │───▶│ 语义分析        │
│ (并行)        │    │ (并发)          │    │ (按规则)        │
└───────────────┘    └─────────────────┘    └─────────────────┘
        │                      │                      │
        └──────────────────────┼──────────────────────┘
                               ▼
                    ┌─────────────────┐
                    │ Phase 4: 报告   │
                    │  合并生成       │
                    └─────────────────┘
```

### 扫描流程

1. **正则扫描**：快速筛选可疑代码片段（100+ 文件/秒）
2. **LLM 精筛**：分析上下文，过滤正则匹配的误报
3. **语义分析**：针对复杂规则进行深度分析（如业务逻辑漏洞）
4. **报告生成**：合并两类结果，生成统一报告

### 四阶段流水线

#### Phase 1: 正则扫描
- **目标**：快速筛选可疑代码片段
- **实现**：ProcessPoolExecutor 并行扫描
- **性能**：100+ 文件/秒
- **输出**：RegexMatch 列表 + 上下文

#### Phase 2: LLM 精筛
- **目标**：分析上下文，过滤正则匹配的误报
- **实现**：ThreadPoolExecutor 并发调用
- **批次控制**：每批最多 20 个匹配，避免上下文溢出
- **输出**：AnalysisResult（含置信度和解释）

#### Phase 3: 语义分析
- **目标**：分析无法用正则表达式表达的复杂规则
- **实现**：按规则逐个分析，智能选择相关文件
- **适用场景**：跨过程污点分析、业务逻辑漏洞、并发竞态检测
- **输出**：SemanticAnalysisResult（含 findings 列表）

#### Phase 4: 报告生成
- **目标**：合并正则和语义结果，生成统一报告
- **格式**：Markdown（可扩展 JSON/HTML）
- **内容**：按类型/严重程度统计，含修复建议

### 关键设计决策

| 决策点 | 选择 | 理由 |
|--------|------|------|
| CLI 框架 | argparse | 零依赖，标准库足够 |
| 进度显示 | tqdm | 业界标准，终端兼容性好 |
| 并行模型 | ProcessPool + ThreadPool | CPU/IO 密集型分离 |
| 缓存策略 | 文件指纹 (MD5+mtime) | 简单可靠，无需数据库 |
| LLM 调用 | OpenAI 兼容格式 | 内网部署灵活 |
| 规则格式 | JSON | 易于程序处理和版本控制 |

### 数据流

```
┌─────────────────────────────────────────────────────────────────┐
│                         正则规则 (JSON)                          │
└─────────────────────────────────────────────────────────────────┘
                               │
                               ▼
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│ RuleManager │ ──▶ │ RegexMatch  │ ──▶ │ LLMAnalyzer │
│  解析规则    │     │  正则匹配    │     │  精筛过滤    │
└─────────────┘     └─────────────┘     └─────────────┘
                                              │
                                              ▼
                                    ┌─────────────────┐
                                    │ AnalysisResult  │
                                    │ (正则分析结果)   │
                                    └─────────────────┘

┌─────────────────────────────────────────────────────────────────┐
│                        语义规则 (JSON)                           │
└─────────────────────────────────────────────────────────────────┘
                               │
                               ▼
┌─────────────────────┐     ┌─────────────────────┐
│ SemanticRuleManager │ ──▶ │ SemanticAnalyzer    │
│  解析语义规则        │     │  智能文件选择 + LLM  │
└─────────────────────┘     └─────────────────────┘
                                        │
                                        ▼
                              ┌─────────────────────┐
                              │ SemanticResult      │
                              │ (语义分析结果)       │
                              └─────────────────────┘

                              ┌─────────────────────┐
                              │ ReportGenerator     │
                              │  合并生成报告        │
                              └─────────────────────┘
```

## 📁 项目结构

```
code-scanner/
├── cli.py                  # CLI 入口
├── config.py               # 配置管理（dataclass）
├── config.yaml             # 默认配置文件
├── requirements.txt        # 依赖列表
│
├── scanner/                # 扫描核心模块
│   ├── __init__.py
│   ├── regex_scanner.py    # Phase 1: 正则扫描器
│   ├── llm_analyzer.py     # Phase 2: LLM 精筛
│   ├── semantic_analyzer_v2.py # Phase 3: 语义分析器 v2
│   ├── summary_generator.py # 文件摘要生成器
│   └── report_generator.py # Phase 4: 报告生成器
│
├── rules/                  # 规则管理
│   ├── rule_manager.py     # 正则规则加载器
│   ├── semantic_rule_manager.py # 语义规则加载器
│   ├── java_rules.json     # Java 正则规则集
│   ├── semantic_rules.json # 语义规则集
│   └── example_rules.json  # Python 示例规则
│
├── models/                 # 数据模型
│   ├── schemas.py          # 数据结构定义（含 CodeChunk, FileSummary）
│   └── llm_client.py       # LLM 客户端（OpenAI 格式）
│
├── utils/                  # 工具模块
│   ├── file_cache.py       # 文件指纹缓存
│   ├── context_manager.py  # 上下文管理器（文件级卸载）
│   ├── code_chunker.py     # 代码分块器
│   └── metrics.py          # 性能指标收集
│
└── output/                 # 扫描输出目录
```

## 🚀 使用方法

### 安装依赖

```bash
pip install -r requirements.txt
```

### 配置 LLM

编辑 `config.yaml`：

```yaml
llm:
  base_url: "https://your-llm-api.com/v1"  # LLM API 地址
  api_key: "your-api-key"                    # API 密钥
  model_name: "your-model-name"              # 模型名称
```

### 基本使用

```bash
# 扫描代码仓库（正则规则）
python cli.py scan /path/to/codebase -r rules/java_rules.json

# 扫描代码仓库（语义规则）
python cli.py scan /path/to/codebase -s rules/semantic_rules.json

# 完整扫描（正则 + 语义）
python cli.py scan /path/to/codebase -r rules/java_rules.json -s rules/semantic_rules.json

# 指定文件类型
python cli.py scan /path/to/codebase -r rules/ -e .java .py

# 跳过 LLM 分析（仅正则匹配）
python cli.py scan /path/to/codebase -r rules/ --skip-llm

# 跳过正则扫描（仅语义分析）
python cli.py scan /path/to/codebase -s rules/semantic_rules.json --skip-regex

# 指定输出目录
python cli.py scan /path/to/codebase -r rules/ -o ./my_output

# 查看历史报告
python cli.py view

# 清理缓存
python cli.py clear-cache
```

### 命令说明

| 命令 | 说明 | 参数 |
|------|------|------|
| `scan` | 执行代码扫描 | `codebase` -r/-s `rules` [-e] [-o] [--skip-llm] [--skip-regex] |
| `view` | 查看历史报告 | [`scan_id`] |
| `clear-cache` | 清理缓存 | [--expired] |

## 📏 规则格式

```json
{
  "rule_id": "JAVA_SEC_002",
  "rule_name": "SQL 注入 - String.format",
  "category": "Security",
  "severity": "critical",
  "description": "检测使用 String.format 构建 SQL 查询",
  "pattern": "String\\.format\\s*\\(\\s*[\"'].*SELECT|INSERT|UPDATE|DELETE|WHERE",
  "pattern_explanation": "匹配 String.format 中包含 SQL 关键字",
  "suggested_fix": "使用 PreparedStatement 参数化查询",
  "fix_example": {
    "before": "String sql = String.format(\"SELECT * FROM users WHERE name = '%s'\", name);",
    "after": "PreparedStatement ps = conn.prepareStatement(\"SELECT * FROM users WHERE name = ?\");\nps.setString(1, name);"
  },
  "limitations": ["可能误报注释中的 SQL"]
}
```

### 规则字段说明

| 字段 | 必需 | 说明 |
|------|------|------|
| rule_id | ✅ | 规则唯一标识 |
| rule_name | ✅ | 规则显示名称 |
| category | ✅ | 分类（Security/Performance/Quality） |
| severity | ✅ | 严重程度（critical/high/medium/low/info） |
| description | ✅ | 规则详细描述 |
| pattern | ✅ | 正则表达式 |
| suggested_fix | ❌ | 修复建议 |
| fix_example | ❌ | 修复前后示例 |

### 语义规则格式

语义规则用于检测**无法用正则表达式表达**的复杂问题，如跨过程污点分析、业务逻辑漏洞等。

#### 格式一：原始格式（推荐）

```json
{
  "non_extractable_patterns": [
    {
      "item_id": "ITEM_001",
      "category": "SQL注入漏洞",
      "description": "检测用户输入经过多个方法调用后最终流入SQL执行的安全漏洞",
      "content_excerpt": "// UserController.java\npublic Response login(@RequestParam String username) {\n    String sql = \"SELECT * FROM users WHERE username='\" + username + \"'\";\n}",
      "reason_why_not_regex": "正则无法追踪变量在多个方法间的传递路径，无法跨越Controller→Service→DAO的调用链",
      "detection_approach": "使用LLM分析代码上下文，识别用户输入到SQL执行的数据流路径",
      "suggested_action": "使用PreparedStatement参数化查询，避免字符串拼接",
      "manual_check_points": [
        "检查Controller层接收的用户输入参数",
        "检查Service层是否有数据净化逻辑",
        "检查DAO层SQL拼接点是否使用参数化查询"
      ],
      "file_patterns": ["**/*.java"],
      "keyword_hints": ["SELECT", "INSERT", "UPDATE", "DELETE", "sql"]
    }
  ]
}
```

#### 格式二：扩展格式

```json
{
  "item_id": "SEM_001",
  "category": "跨过程污点分析",
  "severity": "critical",
  "description": "检测用户输入数据经过多个方法调用后流入危险函数",
  
  "analysis_scope": {
    "file_patterns": ["**/*Controller.java", "**/*Service*.java"],
    "keyword_hints": ["@RequestBody", "executeQuery"],
    "max_files": 20
  },
  
  "check_points": [
    "检查DTO/VO对象中所有String类型字段是否有输入验证",
    "审查DAO层所有SQL拼接点是否使用PreparedStatement"
  ],
  
  "content_excerpt": "// 示例代码...",
  "suggested_action": "使用PreparedStatement参数化查询..."
}
```

#### 语义规则字段说明

| 字段 | 必需 | 说明 |
|------|------|------|
| item_id | ✅ | 规则唯一标识 |
| category | ✅ | 分类（如：SQL注入漏洞、跨过程污点分析） |
| description | ✅ | 规则详细描述 |
| content_excerpt | ✅ | 文档原文摘录，保留上下文 |
| reason_why_not_regex | ✅ | 详细说明为何无法使用正则 |
| detection_approach | ✅ | 建议的替代检测方案 |
| suggested_action | ✅ | 具体的处理步骤或建议 |
| manual_check_points | ✅ | 人工审核检查点列表 |
| file_patterns | ❌ | 文件模式匹配（如 `**/*.java`） |
| keyword_hints | ❌ | 关键字提示，用于文件筛选 |
| severity | ❌ | 严重程度（默认 medium） |
| max_files | ❌ | 最大文件数（默认 20） |

#### 为什么需要语义规则？

```
┌─────────────────────────────────────────────────────────────────┐
│                    正则无法检测的问题                             │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  1. 跨过程污点分析                                                │
│     Controller → Service → DAO 的数据流追踪                      │
│                                                                  │
│  2. 业务逻辑漏洞                                                  │
│     支付金额篡改、优惠券重复使用、权限绕过                         │
│                                                                  │
│  3. 并发竞态条件                                                  │
│     Check-Then-Act 模式、非原子操作                              │
│                                                                  │
│  4. 上下文相关问题                                                │
│     需要理解代码语义才能判断的问题                                │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

#### 语义分析 vs 正则扫描

| 维度 | 正则扫描 | 语义分析 |
|------|----------|----------|
| 速度 | 100+ 文件/秒 | 1-5 文件/秒 |
| 准确性 | 可能有误报 | 上下文感知，更准确 |
| 适用场景 | 语法级问题 | 语义级问题 |
| Token 消耗 | 低 | 高 |
| 典型问题 | 硬编码密码、弱加密 | 污点分析、业务逻辑漏洞 |

## ⚙️ 配置说明

```yaml
# LLM 配置
llm:
  base_url: LLM API 地址（OpenAI 兼容格式）
  api_key: API 密钥
  model_name: 模型名称
  timeout: 请求超时（秒）
  max_retries: 最大重试次数

# 批处理配置
batch:
  max_tokens_per_batch: 每批最大 token 数
  max_matches_per_batch: 每批最大匹配数
  context_lines: 上下文行数
  max_concurrent_files: 最大并发文件数

# 扫描配置
scan:
  default_extensions: 默认扫描的文件类型
  ignore_dirs: 忽略的目录
  max_workers: 并行扫描进程数
  max_file_size_mb: 最大文件大小（MB）

# 缓存配置
cache:
  enabled: 是否启用缓存
  cache_dir: 缓存目录
  max_age_days: 缓存有效期（天）
```

## 📊 性能数据

### 测试环境
- 代码仓库：100 个 Java 文件，约 5000 行代码
- 规则数量：15 条
- LLM：mimo-v2-flash

### 性能指标

| 指标 | 数值 |
|------|------|
| 正则扫描速度 | 112.5 文件/秒 |
| LLM 分析耗时 | 31.98 秒（并发） |
| 总耗时 | 32.91 秒 |
| 误报过滤率 | 61.4% |
| 缓存命中率 | 18.2% |

### 并发优化效果

| 模式 | 耗时 | 提升 |
|------|------|------|
| 串行 | 89.87 秒 | - |
| 并发 (3 workers) | 32.91 秒 | **2.7x** |

## 🔧 扩展指南

### 添加新规则

1. 创建 JSON 规则文件
2. 定义 pattern（正则表达式）
3. 添加测试用例
4. 运行验证

### 支持新语言

1. 在 `config.py` 的 `default_extensions` 添加扩展名
2. 在 `rules/` 目录添加对应规则
3. 如需语法高亮，在 `_detect_language` 添加映射

### 自定义报告格式

1. 继承 `ReportGenerator` 类
2. 实现 `generate` 方法
3. 在 `cli.py` 注册新格式

## 🐛 已知问题

1. **正则误报**：某些规则可能匹配注释或字符串中的内容
2. **大文件处理**：超过 5MB 的文件会被跳过
3. **LLM 依赖**：需要稳定的网络连接和 API 服务

## 📝 更新日志

### v1.4.0 (2026-04-05)
- ✨ 支持原始语义规则格式 (`non_extractable_patterns`)
- ✨ 规则字段优化：`reason_why_not_regex`、`detection_approach`、`manual_check_points`
- 📝 更新语义规则文档

### v1.3.0 (2026-04-05)
- ✨ 语义分析上下文管理优化
- ✨ 代码分块器：按逻辑单元分块，不截断内容
- ✨ 上下文管理器：文件级缓存，支持增量分析
- ✨ 文件摘要生成器：LLM 生成语言无关摘要

### v1.2.0 (2026-04-05)
- ✨ 新增语义分析功能，支持无法用正则表达式表达的复杂规则
- ✨ 支持跨过程污点分析、业务逻辑漏洞检测等场景
- ✨ 新增 `-s` 参数指定语义规则文件
- ✨ 新增 `--skip-regex` 参数跳过正则扫描

### v1.1.0 (2026-04-05)
- ✨ 添加并发 LLM 调用支持，性能提升 2.7 倍
- 🐛 修复报告中代码块语言检测问题

### v1.0.0 (2026-04-05)
- 🎉 初始版本发布
- ✨ 实现三阶段扫描流水线
- ✨ 支持文件指纹缓存
- ✨ 生成 Markdown 报告

## 📄 许可证

MIT License

## 👥 贡献

欢迎提交 Issue 和 Pull Request！

---

**Code Scanner** - 让代码扫描更智能 🚀
