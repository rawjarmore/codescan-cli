# 语义分析上下文管理方案

## 问题
当前语义分析器在处理大型代码仓库时存在上下文溢出风险。

假设场景:
- 20 个文件 × 200 行 × 50 字符 = 200,000 字符 ≈ 50,000 tokens
- 加上 prompt 和规则描述，可能超过模型限制

## 解决方案: 渐进式上下文管理

### 方案架构

```
┌─────────────────────────────────────────────────────────────────┐
│                    渐进式语义分析流程                             │
└─────────────────────────────────────────────────────────────────┘

Phase 1: 代码摘要 (Code Summarization)
├── 为每个文件生成结构化摘要
├── 提取: 类名、方法签名、import、注解
├── 输出: {file}.summary.json
└── Token 消耗: ~500/文件

Phase 2: 依赖图构建 (Dependency Graph)
├── 基于 import/调用关系构建图
├── 识别入口点 (Controller/Service)
├── 输出: dependency_graph.json
└── 无需 LLM

Phase 3: 分层分析 (Layered Analysis)
├── Layer 1: 入口点分析 (Controller)
├── Layer 2: 业务逻辑分析 (Service)
├── Layer 3: 数据访问分析 (DAO/Mapper)
└── 每层只分析相关代码

Phase 4: 结果聚合 (Result Aggregation)
├── 合并各层分析结果
├── 去重和置信度评估
└── 输出最终报告
```

### 上下文卸载机制

```
┌─────────────────────────────────────────────────────────────────┐
│                    文件级上下文卸载                               │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  .code_scanner_context/                                         │
│  ├── summaries/                                                 │
│  │   ├── UserController.java.summary.json                      │
│  │   ├── OrderService.java.summary.json                        │
│  │   └── ...                                                   │
│  ├── dependency_graph.json                                      │
│  ├── analysis_state.json        # 分析状态追踪                  │
│  └── findings/                                                  │
│      ├── SEM_001_findings.json  # 污点分析结果                  │
│      └── SEM_002_findings.json  # 并发分析结果                  │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

### 文件摘要格式

```json
{
  "file_path": "UserController.java",
  "package": "com.shop.controller",
  "imports": ["java.util.*", "org.springframework.*"],
  "classes": [
    {
      "name": "UserController",
      "annotations": ["@RestController", "@RequestMapping"],
      "methods": [
        {
          "name": "createOrder",
          "annotations": ["@PostMapping", "@RequestBody"],
          "parameters": ["OrderRequest req"],
          "return_type": "Response",
          "calls": ["orderService.process"]
        }
      ]
    }
  ],
  "lines_of_code": 150
}
```

### 分层分析 Prompt 设计

```python
# Layer 1: 入口点分析
LAYER1_PROMPT = """
## 分析目标: Controller 层
基于以下代码摘要，识别潜在的安全问题入口点。

## 代码摘要
{summaries}

## 分析要点
1. 哪些方法接收用户输入?
2. 输入参数类型是什么?
3. 是否有输入验证?

## 输出
返回需要深入分析的方法列表
"""

# Layer 2: 业务逻辑分析
LAYER2_PROMPT = """
## 分析目标: Service 层
基于以下完整代码和摘要，分析数据流。

## 相关代码
{full_code}

## 上层调用信息
{caller_info}

## 分析要点
1. 数据如何处理?
2. 是否有净化逻辑?
3. 调用了哪些下层方法?
"""
```

### 实现建议

```python
class ProgressiveSemanticAnalyzer:
    """渐进式语义分析器"""
    
    def __init__(self, context_dir: str = ".code_scanner_context"):
        self.context_dir = context_dir
        self.summaries_dir = os.path.join(context_dir, "summaries")
        self.findings_dir = os.path.join(context_dir, "findings")
        
    def analyze(self, codebase_path: str, rules: Dict[str, SemanticRule]):
        """渐进式分析流程"""
        
        # Phase 1: 生成摘要
        summaries = self._generate_summaries(codebase_path)
        
        # Phase 2: 构建依赖图
        dep_graph = self._build_dependency_graph(summaries)
        
        # Phase 3: 分层分析
        for rule in rules.values():
            findings = self._layered_analyze(rule, summaries, dep_graph)
            self._save_findings(rule.item_id, findings)
            
        # Phase 4: 聚合结果
        return self._aggregate_findings()
    
    def _generate_summaries(self, codebase_path: str) -> Dict[str, dict]:
        """为每个文件生成摘要"""
        summaries = {}
        
        for file_path in self._collect_files(codebase_path):
            # 检查缓存
            cached = self._load_cached_summary(file_path)
            if cached and not self._is_file_changed(file_path):
                summaries[file_path] = cached
                continue
            
            # 生成新摘要
            summary = self._extract_summary(file_path)
            self._save_summary(file_path, summary)
            summaries[file_path] = summary
            
        return summaries
    
    def _layered_analyze(self, rule: SemanticRule, summaries: dict, dep_graph: dict):
        """分层分析"""
        findings = []
        
        # Layer 1: 分析入口点
        entry_points = self._identify_entry_points(summaries, rule)
        entry_analysis = self._analyze_layer1(rule, entry_points, summaries)
        
        # Layer 2: 分析业务逻辑
        if entry_analysis.needs_deep_analysis:
            service_files = self._get_related_services(entry_analysis, dep_graph)
            service_analysis = self._analyze_layer2(rule, service_files)
            findings.extend(service_analysis)
            
        # Layer 3: 分析数据访问
        if service_analysis.needs_dao_analysis:
            dao_files = self._get_related_daos(service_analysis, dep_graph)
            dao_analysis = self._analyze_layer3(rule, dao_files)
            findings.extend(dao_analysis)
            
        return findings
```

### Token 消耗对比

| 方案 | 文件数 | Token/文件 | 总 Token | 适用场景 |
|------|--------|-----------|----------|---------|
| 当前方案 | 20 | 5,000 | 100,000 | 小型项目 |
| 渐进式方案 | 20 | 500+2000 | 10,000+40,000 | 大型项目 |

渐进式方案优势:
1. 摘要阶段只消耗 10% Token
2. 详细分析只针对相关文件
3. 中间结果可缓存复用
4. 支持断点续传
