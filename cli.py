"""CLI 入口 - 代码扫描工具"""

import argparse
import sys
import os
import json
import time
from datetime import datetime
from pathlib import Path

# Windows 编码兼容
if sys.platform == "win32":
    import io

    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8")

from config import Config
from rules.rule_manager import RuleManager
from rules.semantic_rule_manager import SemanticRuleManager
from scanner.regex_scanner import RegexScanner
from scanner.llm_analyzer import LLMAnalyzer
from scanner.semantic_analyzer_v2 import SemanticAnalyzerV2
from scanner.report_generator import ReportGenerator
from models.llm_client import LLMClient
from models.schemas import AnalysisResult, SemanticAnalysisResult
from utils.file_cache import FileCache
from utils.metrics import MetricsCollector


def create_output_dir(base_dir: str = "./reports") -> str:
    """创建输出目录
    
    扫描报告统一存放在 reports/ 目录下，每个扫描生成一个独立的 .md 文件。
    文件名格式: report_{timestamp}_{repo_name}.md
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir = os.path.join(base_dir, f"scan_{timestamp}")
    os.makedirs(output_dir, exist_ok=True)
    return output_dir


def run_scan(args):
    """执行扫描流程"""

    print("=" * 60)
    print("代码扫描工具 - Code Scanner")
    print("=" * 60)

    # 验证参数
    if not args.rules and not args.semantic_rules:
        print("错误: 需要指定至少一种规则 (-r 或 -s)")
        return

    # 初始化指标收集器
    metrics = MetricsCollector()
    metrics.start()

    # 1. 加载配置
    print("\n[1/6] 加载配置...")
    config = Config.load(args.config)
    print(f"  ✓ 配置加载完成")

    # 初始化输出目录
    output_dir = create_output_dir(args.output or config.output.base_dir)
    
    # 记录扫描时间戳用于报告文件名
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    # 存储所有结果
    regex_analysis_results = []
    semantic_analysis_results = []
    rules = {}
    llm_client = None

    # ==================== Phase 1: 正则扫描 ====================
    if args.rules and not args.skip_regex:
        print("\n[2/6] 加载正则规则...")
        rule_manager = RuleManager(args.rules)
        rules = rule_manager.load_rules()

        # 验证规则
        is_valid, errors = rule_manager.validate()
        if not is_valid:
            print(f"  ⚠ 规则验证警告:")
            for error in errors:
                print(f"    - {error}")

        rule_stats = rule_manager.get_statistics()
        metrics.set_counter("rules_loaded", rule_stats["total_rules"])
        metrics.set_counter("rules_valid", rule_stats["valid_rules"])

        print(f"  ✓ 加载了 {len(rules)} 条正则规则")

        print("\n[3/6] 正则扫描...")

        # 初始化缓存
        cache = None
        if config.cache.enabled:
            cache = FileCache(
                cache_dir=config.cache.cache_dir, max_age_days=config.cache.max_age_days
            )
            print(f"  ✓ 缓存已启用: {config.cache.cache_dir}")

        # 初始化扫描器
        scanner = RegexScanner(
            rules=rules,
            compiled_patterns=rule_manager.compiled_patterns,
            config=config.scan,
            cache=cache,
            metrics=metrics,
        )

        # 执行扫描
        scan_results = scanner.scan_codebase(
            codebase_path=args.codebase,
            file_extensions=args.extensions if args.extensions else None,
        )

        total_matches = sum(len(r.matches) for r in scan_results.values())
        files_with_matches = sum(1 for r in scan_results.values() if r.matches)

        print(
            f"  ✓ 扫描完成: {files_with_matches} 个文件有匹配, 共 {total_matches} 处匹配"
        )

        # 保存正则匹配快照
        if args.save_snapshot:
            snapshot_path = os.path.join(output_dir, "regex_snapshot.json")
            snapshot_data = {
                "scan_time": datetime.now().isoformat(),
                "codebase": args.codebase,
                "total_files": len(scan_results),
                "files_with_matches": files_with_matches,
                "total_matches": total_matches,
                "results": {
                    path: result.to_dict()
                    for path, result in scan_results.items()
                    if result.matches
                },
            }
            with open(snapshot_path, "w", encoding="utf-8") as f:
                json.dump(snapshot_data, f, ensure_ascii=False, indent=2)
            print(f"  ✓ 正则匹配快照已保存: {snapshot_path}")

        # LLM 分析正则结果
        if not args.skip_llm and total_matches > 0:
            print("\n[4/6] LLM 分析正则匹配结果...")

            try:
                llm_client = LLMClient(config.llm)
                analyzer = LLMAnalyzer(
                    llm_client=llm_client,
                    rules=rules,
                    batch_config=config.batch,
                    metrics=metrics,
                    max_workers=config.batch.max_concurrent_files,
                )

                regex_analysis_results = analyzer.analyze(scan_results)

                true_positives = sum(
                    1 for r in regex_analysis_results if r.is_true_positive
                )
                false_positives = sum(
                    1 for r in regex_analysis_results if not r.is_true_positive
                )

                print(
                    f"  ✓ 分析完成: {true_positives} 个真实问题, {false_positives} 个误报已过滤"
                )

            except Exception as e:
                print(f"  ✗ LLM 分析失败: {e}")
                print("  ℹ 将使用正则匹配结果作为问题")
                # 降级：将所有匹配视为问题
                for path, result in scan_results.items():
                    for match in result.matches:
                        regex_analysis_results.append(
                            AnalysisResult(
                                rule_id=match.rule_id,
                                file_path=path,
                                line_number=match.line_number,
                                matched_text=match.matched_text,
                                is_true_positive=True,
                                confidence=0.5,
                                explanation="LLM 分析失败，保守标记为问题",
                                enhanced_fix="",
                            )
                        )
        elif total_matches > 0:
            # 跳过 LLM，将所有匹配视为问题
            print("\n[4/6] 跳过 LLM 分析 (--skip-llm)")
            for path, result in scan_results.items():
                for match in result.matches:
                    regex_analysis_results.append(
                        AnalysisResult(
                            rule_id=match.rule_id,
                            file_path=path,
                            line_number=match.line_number,
                            matched_text=match.matched_text,
                            is_true_positive=True,
                            confidence=1.0,
                            explanation="正则匹配（未经过 LLM 验证）",
                            enhanced_fix="",
                        )
                    )
        else:
            print("\n[4/6] 无匹配结果，跳过 LLM 分析")
    else:
        print("\n[2/6] 跳过正则扫描")
        print("[3/6] 跳过正则扫描")
        print("[4/6] 跳过正则分析")

    # ==================== Phase 2: 语义分析 ====================
    if args.semantic_rules and not args.skip_llm:
        print("\n[5/6] 语义分析...")

        try:
            # 加载语义规则
            semantic_rule_manager = SemanticRuleManager(args.semantic_rules)
            semantic_rules = semantic_rule_manager.load_rules()

            if not semantic_rules:
                print("  ⚠ 没有有效的语义规则")
            else:
                print(f"  ✓ 加载了 {len(semantic_rules)} 条语义规则")
                metrics.set_counter("semantic_rules_loaded", len(semantic_rules))

                # 初始化 LLM 客户端（如果还没有）
                if llm_client is None:
                    llm_client = LLMClient(config.llm)

                # 执行语义分析（使用 v2 分析器）
                context_dir = os.path.join(output_dir, ".context")
                semantic_analyzer = SemanticAnalyzerV2(
                    llm_client=llm_client,
                    rules=semantic_rules,
                    metrics=metrics,
                    max_workers=2,
                    context_dir=context_dir,
                )

                semantic_analysis_results = semantic_analyzer.analyze(args.codebase)

                issues_found = sum(1 for r in semantic_analysis_results if r.has_issue)
                total_findings = sum(len(r.findings) for r in semantic_analysis_results)

                print(
                    f"  ✓ 语义分析完成: {issues_found} 条规则发现问题, 共 {total_findings} 个问题"
                )

        except Exception as e:
            print(f"  ✗ 语义分析失败: {e}")
            import traceback

            traceback.print_exc()
    else:
        print("\n[5/6] 跳过语义分析")

    # ==================== Phase 3: 生成报告 ====================
    print("\n[6/6] 生成报告...")

    generator = ReportGenerator(rules)

    # 生成合并报告
    report = generator.generate_with_semantic(
        regex_results=regex_analysis_results,
        semantic_results=semantic_analysis_results,
        metrics=metrics,
        output_format=config.output.report_format,
    )

    # 保存报告（每个扫描生成一个独立的 .md 文件）
    report_ext = "md" if config.output.report_format == "markdown" else "json"
    
    # 生成报告文件名：report_{timestamp}_{repo_name}.md
    repo_name = os.path.basename(os.path.normpath(args.codebase))
    report_filename = f"report_{timestamp}_{repo_name}.{report_ext}"
    report_path = os.path.join(output_dir, report_filename)
    generator.save_report(report, report_path)

    # 保存分析结果 JSON
    results_data = {
        "regex_results": [r.to_dict() for r in regex_analysis_results],
        "semantic_results": [r.to_dict() for r in semantic_analysis_results],
    }
    results_path = os.path.join(output_dir, "analysis_results.json")
    with open(results_path, "w", encoding="utf-8") as f:
        json.dump(results_data, f, ensure_ascii=False, indent=2)

    # 结束计时
    metrics.finish()

    print(f"  ✓ 报告已保存: {report_path}")
    print(f"  ✓ 分析结果已保存: {results_path}")

    # 打印摘要
    print("\n")
    metrics.print_summary()

    # 最终提示
    total_issues = len(regex_analysis_results) + sum(
        1 for r in semantic_analysis_results if r.has_issue
    )
    if total_issues > 0:
        print(f"\n⚠️  发现 {total_issues} 类代码问题，请查看报告: {report_path}")
    else:
        print(f"\n✅ 扫描完成，未发现代码问题！")


def run_view(args):
    """查看历史报告"""

    output_dir = args.output or "./output"

    if not os.path.exists(output_dir):
        print(f"输出目录不存在: {output_dir}")
        return

    # 列出所有扫描记录
    scan_dirs = sorted(
        [
            d
            for d in os.listdir(output_dir)
            if os.path.isdir(os.path.join(output_dir, d)) and d.startswith("scan_")
        ],
        reverse=True,
    )

    if not scan_dirs:
        print("没有找到历史扫描记录")
        return

    if args.scan_id:
        # 查看特定扫描
        target_dir = None
        for d in scan_dirs:
            if args.scan_id in d:
                target_dir = os.path.join(output_dir, d)
                break

        if not target_dir:
            print(f"未找到扫描记录: {args.scan_id}")
            return

        # 显示报告内容
        report_path = os.path.join(target_dir, "report.md")
        if os.path.exists(report_path):
            with open(report_path, "r", encoding="utf-8") as f:
                print(f.read())
        else:
            print(f"报告文件不存在: {report_path}")
    else:
        # 列出所有扫描
        print("\n历史扫描记录:")
        print("=" * 60)
        for d in scan_dirs[:20]:  # 最多显示20个
            scan_time = d.replace("scan_", "")
            report_path = os.path.join(output_dir, d, "report.md")
            status = "✓ 有报告" if os.path.exists(report_path) else "✗ 无报告"
            print(f"  {scan_time}  {status}")

        print("\n使用 --scan-id 参数查看特定报告")


def run_clear_cache(args):
    """清理缓存"""

    cache_dir = args.cache_dir or ".code_scanner_cache"

    if not os.path.exists(cache_dir):
        print(f"缓存目录不存在: {cache_dir}")
        return

    cache = FileCache(cache_dir=cache_dir)

    if args.expired:
        # 只清理过期缓存
        cleared = cache.cleanup_expired()
        print(f"已清理 {cleared} 个过期缓存文件")
    else:
        # 清空所有缓存
        cache.clear()
        print("已清空所有缓存")


def main():
    """CLI 主入口"""

    parser = argparse.ArgumentParser(
        prog="code-scanner", description="代码扫描工具 - 结合正则匹配和大模型分析"
    )

    subparsers = parser.add_subparsers(dest="command", help="可用命令")

    # scan 命令
    scan_parser = subparsers.add_parser("scan", help="执行代码扫描")
    scan_parser.add_argument("codebase", help="代码仓库路径")
    scan_parser.add_argument("-r", "--rules", help="正则规则文件/目录路径")
    scan_parser.add_argument("-s", "--semantic-rules", help="语义规则文件/目录路径")
    scan_parser.add_argument(
        "-e", "--extensions", nargs="+", help="文件扩展名过滤，如 .py .java"
    )
    scan_parser.add_argument("-o", "--output", help="输出目录")
    scan_parser.add_argument("-c", "--config", help="配置文件路径")
    scan_parser.add_argument("--skip-llm", action="store_true", help="跳过大模型分析")
    scan_parser.add_argument(
        "--skip-regex", action="store_true", help="跳过正则扫描（仅执行语义分析）"
    )
    scan_parser.add_argument(
        "--save-snapshot", action="store_true", help="保存正则匹配快照"
    )

    # view 命令
    view_parser = subparsers.add_parser("view", help="查看历史报告")
    view_parser.add_argument("scan_id", nargs="?", help="扫描ID（不指定则列出所有）")
    view_parser.add_argument("-o", "--output", help="输出目录")

    # clear-cache 命令
    cache_parser = subparsers.add_parser("clear-cache", help="清理缓存")
    cache_parser.add_argument("--cache-dir", help="缓存目录路径")
    cache_parser.add_argument("--expired", action="store_true", help="只清理过期缓存")

    args = parser.parse_args()

    if args.command == "scan":
        run_scan(args)
    elif args.command == "view":
        run_view(args)
    elif args.command == "clear-cache":
        run_clear_cache(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
