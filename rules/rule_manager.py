"""规则管理器"""

import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models.schemas import Rule


class RuleManager:
    """规则加载和管理"""

    def __init__(self, rules_path: str):
        self.rules_path = rules_path
        self.rules: Dict[str, Rule] = {}
        self.compiled_patterns: Dict[str, re.Pattern] = {}
        self.invalid_rules: List[Tuple[str, str]] = []  # (rule_id, error_message)

    def load_rules(self) -> Dict[str, Rule]:
        """加载规则文件
        
        支持统一格式（extractable_patterns）和传统格式（规则列表）
        """
        path = Path(self.rules_path)

        if not path.exists():
            raise FileNotFoundError(f"规则文件不存在: {self.rules_path}")

        if path.is_file():
            # 单个规则文件
            self._load_rules_file(path)
        elif path.is_dir():
            # 规则目录，加载所有 JSON 文件
            for json_file in path.glob("**/*.json"):
                self._load_rules_file(json_file)
        else:
            raise ValueError(f"无效的规则路径: {self.rules_path}")

        return self.rules

    def _load_rules_file(self, file_path: Path):
        """加载单个规则文件
        
        支持统一格式（extractable_patterns）和传统格式
        """
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            # 支持统一格式：{"extractable_patterns": [...]}
            if isinstance(data, dict) and "extractable_patterns" in data:
                for rule_data in data["extractable_patterns"]:
                    self._add_rule(rule_data)
                return

            # 支持单个规则或规则列表
            if isinstance(data, dict):
                if "rule_id" in data:
                    # 单个规则
                    self._add_rule(data)
                elif "rules" in data:
                    # 包含 rules 字段的对象
                    for rule_data in data["rules"]:
                        self._add_rule(rule_data)
                else:
                    # 规则字典 {rule_id: rule_data}
                    for rule_id, rule_data in data.items():
                        if isinstance(rule_data, dict):
                            rule_data["rule_id"] = rule_data.get("rule_id", rule_id)
                            self._add_rule(rule_data)
            elif isinstance(data, list):
                # 规则列表
                for rule_data in data:
                    self._add_rule(rule_data)

        except json.JSONDecodeError as e:
            print(f"Warning: 规则文件格式错误 {file_path}: {e}")
        except Exception as e:
            print(f"Warning: 加载规则文件失败 {file_path}: {e}")

    def _add_rule(self, rule_data: dict):
        """添加单条规则"""
        try:
            # 确保必需字段存在
            required_fields = ["rule_id", "rule_name", "pattern"]
            for field in required_fields:
                if field not in rule_data:
                    raise ValueError(f"缺少必需字段: {field}")

            # 创建 Rule 对象
            rule = Rule(
                rule_id=rule_data["rule_id"],
                rule_name=rule_data["rule_name"],
                category=rule_data.get("category", "General"),
                severity=rule_data.get("severity", "medium"),
                description=rule_data.get("description", ""),
                pattern=rule_data["pattern"],
                pattern_explanation=rule_data.get("pattern_explanation", ""),
                suggested_fix=rule_data.get("suggested_fix", ""),
                fix_example_before=rule_data.get("fix_example", {}).get("before", ""),
                fix_example_after=rule_data.get("fix_example", {}).get("after", ""),
                limitations=rule_data.get("limitations", []),
            )

            # 验证正则表达式
            try:
                compiled = re.compile(rule.pattern)
                self.compiled_patterns[rule.rule_id] = compiled
                self.rules[rule.rule_id] = rule
            except re.error as e:
                self.invalid_rules.append((rule.rule_id, f"正则表达式错误: {e}"))

        except Exception as e:
            rule_id = rule_data.get("rule_id", "unknown")
            self.invalid_rules.append((rule_id, str(e)))

    def get_rule(self, rule_id: str) -> Optional[Rule]:
        """获取单条规则"""
        return self.rules.get(rule_id)

    def get_pattern(self, rule_id: str) -> Optional[re.Pattern]:
        """获取编译后的正则模式"""
        return self.compiled_patterns.get(rule_id)

    def get_rules_by_category(self, category: str) -> List[Rule]:
        """按分类获取规则"""
        return [r for r in self.rules.values() if r.category == category]

    def get_rules_by_severity(self, severity: str) -> List[Rule]:
        """按严重程度获取规则"""
        return [r for r in self.rules.values() if r.severity == severity]

    def get_all_rule_ids(self) -> List[str]:
        """获取所有规则 ID"""
        return list(self.rules.keys())

    def filter_rules(
        self,
        categories: List[str] = None,
        severities: List[str] = None,
        rule_ids: List[str] = None,
    ) -> Dict[str, Rule]:
        """过滤规则"""
        filtered = self.rules.copy()

        if rule_ids:
            filtered = {k: v for k, v in filtered.items() if k in rule_ids}

        if categories:
            filtered = {k: v for k, v in filtered.items() if v.category in categories}

        if severities:
            filtered = {k: v for k, v in filtered.items() if v.severity in severities}

        return filtered

    def validate(self) -> Tuple[bool, List[str]]:
        """验证所有规则"""
        errors = []

        if not self.rules:
            errors.append("没有加载任何有效规则")

        for rule_id, error in self.invalid_rules:
            errors.append(f"规则 {rule_id}: {error}")

        return len(errors) == 0, errors

    def get_statistics(self) -> dict:
        """获取规则统计信息"""
        categories = {}
        severities = {}

        for rule in self.rules.values():
            categories[rule.category] = categories.get(rule.category, 0) + 1
            severities[rule.severity] = severities.get(rule.severity, 0) + 1

        return {
            "total_rules": len(self.rules),
            "valid_rules": len(self.rules) - len(self.invalid_rules),
            "invalid_rules": len(self.invalid_rules),
            "categories": categories,
            "severities": severities,
        }

    def export_rules(self, output_path: str, rule_ids: List[str] = None):
        """导出规则到文件"""
        rules_to_export = self.rules
        if rule_ids:
            rules_to_export = {k: v for k, v in self.rules.items() if k in rule_ids}

        rules_list = [rule.to_dict() for rule in rules_to_export.values()]

        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(rules_list, f, ensure_ascii=False, indent=2)
