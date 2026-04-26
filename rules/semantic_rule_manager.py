"""语义规则管理器 - 支持原始格式"""

import json
import os
from pathlib import Path
from typing import Dict, List, Optional

import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models.schemas import SemanticRule


class SemanticRuleManager:
    """语义规则加载和管理"""

    def __init__(self, rules_path: str):
        self.rules_path = rules_path
        self.rules: Dict[str, SemanticRule] = {}

    def load_rules(self) -> Dict[str, SemanticRule]:
        """加载语义规则文件"""
        path = Path(self.rules_path)

        if not path.exists():
            raise FileNotFoundError(f"语义规则文件不存在: {self.rules_path}")

        if path.is_file():
            self._load_rules_file(path)
        elif path.is_dir():
            for json_file in path.glob("**/*.json"):
                self._load_rules_file(json_file)
        else:
            raise ValueError(f"无效的规则路径: {self.rules_path}")

        return self.rules

    def _load_rules_file(self, file_path: Path):
        """加载单个语义规则文件
        
        支持统一格式（non_extractable_patterns）和多种传统格式
        """
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            # 支持多种格式
            if isinstance(data, dict):
                # 格式1: 统一格式 {"non_extractable_patterns": [...]}
                if "non_extractable_patterns" in data:
                    for rule_data in data["non_extractable_patterns"]:
                        self._add_rule_original_format(rule_data)
                # 格式2: {"rules": [...]}
                elif "rules" in data:
                    for rule_data in data["rules"]:
                        self._add_rule(rule_data)
                # 格式3: 单个规则
                elif "item_id" in data:
                    self._add_rule(data)
                # 格式4: {item_id: rule_data}
                else:
                    for item_id, rule_data in data.items():
                        if isinstance(rule_data, dict):
                            rule_data["item_id"] = rule_data.get("item_id", item_id)
                            self._add_rule(rule_data)
            elif isinstance(data, list):
                for rule_data in data:
                    self._add_rule(rule_data)

        except json.JSONDecodeError as e:
            print(f"Warning: 语义规则文件格式错误 {file_path}: {e}")
        except Exception as e:
            print(f"Warning: 加载语义规则文件失败 {file_path}: {e}")

    def _add_rule_original_format(self, rule_data: dict):
        """添加原始格式的规则"""
        try:
            item_id = rule_data.get("item_id")
            if not item_id:
                print(f"Warning: 规则缺少 item_id")
                return

            rule = SemanticRule(
                item_id=item_id,
                category=rule_data.get("category", ""),
                description=rule_data.get("description", ""),
                content_excerpt=rule_data.get("content_excerpt", ""),
                reason_why_not_regex=rule_data.get("reason_why_not_regex", ""),
                detection_approach=rule_data.get("detection_approach", ""),
                suggested_action=rule_data.get("suggested_action", ""),
                manual_check_points=rule_data.get("manual_check_points", []),
                severity=rule_data.get("severity", "medium"),
                file_patterns=rule_data.get("file_patterns", []),
                keyword_hints=rule_data.get("keyword_hints", []),
                max_files=rule_data.get("max_files", 20),
            )

            self.rules[item_id] = rule

        except Exception as e:
            item_id = rule_data.get("item_id", "unknown")
            print(f"Warning: 加载语义规则失败 {item_id}: {e}")

    def _add_rule(self, rule_data: dict):
        """添加规则（兼容多种格式）"""
        try:
            item_id = rule_data.get("item_id")
            if not item_id:
                print(f"Warning: 规则缺少 item_id")
                return

            # 检查是否是原始格式
            if "content_excerpt" in rule_data or "reason_why_not_regex" in rule_data:
                self._add_rule_original_format(rule_data)
                return

            # 扩展格式
            rule = SemanticRule(
                item_id=item_id,
                category=rule_data.get("category", ""),
                description=rule_data.get("description", ""),
                content_excerpt=rule_data.get(
                    "content_excerpt", rule_data.get("example_code", "")
                ),
                reason_why_not_regex=rule_data.get("reason_why_not_regex", ""),
                detection_approach=rule_data.get("detection_approach", ""),
                suggested_action=rule_data.get(
                    "suggested_action", rule_data.get("suggested_fix", "")
                ),
                manual_check_points=rule_data.get(
                    "manual_check_points", rule_data.get("check_points", [])
                ),
                severity=rule_data.get("severity", "medium"),
                file_patterns=rule_data.get(
                    "file_patterns",
                    rule_data.get("analysis_scope", {}).get("file_patterns", []),
                ),
                keyword_hints=rule_data.get(
                    "keyword_hints",
                    rule_data.get("analysis_scope", {}).get("keyword_hints", []),
                ),
                max_files=rule_data.get(
                    "max_files",
                    rule_data.get("analysis_scope", {}).get("max_files", 20),
                ),
            )

            self.rules[item_id] = rule

        except Exception as e:
            item_id = rule_data.get("item_id", "unknown")
            print(f"Warning: 加载语义规则失败 {item_id}: {e}")

    def get_rule(self, item_id: str) -> Optional[SemanticRule]:
        """获取单条规则"""
        return self.rules.get(item_id)

    def get_all_rule_ids(self) -> List[str]:
        """获取所有规则 ID"""
        return list(self.rules.keys())

    def filter_rules(
        self,
        categories: List[str] = None,
        severities: List[str] = None,
        item_ids: List[str] = None,
    ) -> Dict[str, SemanticRule]:
        """过滤规则"""
        filtered = self.rules.copy()

        if item_ids:
            filtered = {k: v for k, v in filtered.items() if k in item_ids}

        if categories:
            filtered = {k: v for k, v in filtered.items() if v.category in categories}

        if severities:
            filtered = {k: v for k, v in filtered.items() if v.severity in severities}

        return filtered

    def validate(self) -> tuple:
        """验证所有规则"""
        errors = []

        if not self.rules:
            errors.append("没有加载任何有效语义规则")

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
            "categories": categories,
            "severities": severities,
        }
