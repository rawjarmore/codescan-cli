"""监控指标收集"""

import time
from datetime import datetime
from typing import Dict, List, Optional
from contextlib import contextmanager
from dataclasses import dataclass, field


class MetricsCollector:
    """指标收集器"""

    def __init__(self):
        self.start_time: Optional[datetime] = None
        self.end_time: Optional[datetime] = None

        # 计数器
        self.counters: Dict[str, int] = {
            "files_discovered": 0,
            "files_scanned": 0,
            "files_cached": 0,
            "files_skipped": 0,
            "rules_loaded": 0,
            "rules_valid": 0,
            "total_matches": 0,
            "true_positives": 0,
            "false_positives": 0,
            "llm_calls": 0,
            "llm_errors": 0,
            "llm_retries": 0,
            "semantic_rules_loaded": 0,
            "semantic_issues_found": 0,
        }

        # 计时器
        self.timers: Dict[str, float] = {
            "regex_scan": 0.0,
            "llm_analysis": 0.0,
            "semantic_analysis": 0.0,
            "report_generation": 0.0,
        }

        # 阶段时间
        self.phase_times: Dict[str, float] = {}

        # 活动计时器
        self._active_timers: Dict[str, float] = {}

    def start(self):
        """开始计时"""
        self.start_time = datetime.now()

    def finish(self):
        """结束计时"""
        self.end_time = datetime.now()

    def increment(self, counter: str, value: int = 1):
        """增加计数器"""
        if counter in self.counters:
            self.counters[counter] += value

    def set_counter(self, counter: str, value: int):
        """设置计数器值"""
        if counter in self.counters:
            self.counters[counter] = value

    def add_time(self, timer: str, seconds: float):
        """累加计时器"""
        if timer in self.timers:
            self.timers[timer] += seconds

    @contextmanager
    def track(self, phase_name: str):
        """跟踪阶段耗时的上下文管理器"""
        start = time.time()
        try:
            yield
        finally:
            elapsed = time.time() - start
            self.phase_times[phase_name] = elapsed

            # 自动映射到对应计时器
            if "regex" in phase_name.lower() or "scan" in phase_name.lower():
                self.timers["regex_scan"] += elapsed
            elif "llm" in phase_name.lower() or "analyze" in phase_name.lower():
                self.timers["llm_analysis"] += elapsed
            elif "report" in phase_name.lower():
                self.timers["report_generation"] += elapsed

    @contextmanager
    def track_sub(self, timer_name: str):
        """跟踪子任务耗时"""
        start = time.time()
        try:
            yield
        finally:
            elapsed = time.time() - start
            self.add_time(timer_name, elapsed)

    def get_duration(self) -> float:
        """获取总耗时（秒）"""
        if self.start_time and self.end_time:
            return (self.end_time - self.start_time).total_seconds()
        elif self.start_time:
            return (datetime.now() - self.start_time).total_seconds()
        return 0.0

    def get_throughput(self) -> float:
        """获取文件扫描吞吐量（文件/秒）"""
        if self.timers["regex_scan"] > 0:
            return self.counters["files_scanned"] / self.timers["regex_scan"]
        return 0.0

    def get_summary(self) -> dict:
        """获取指标摘要"""
        return {
            "timing": {
                "start_time": self.start_time.isoformat() if self.start_time else None,
                "end_time": self.end_time.isoformat() if self.end_time else None,
                "total_duration": self.get_duration(),
                **{f"{k}_time": v for k, v in self.timers.items()},
                "phase_times": self.phase_times,
            },
            "files": {
                "discovered": self.counters["files_discovered"],
                "scanned": self.counters["files_scanned"],
                "cached": self.counters["files_cached"],
                "skipped": self.counters["files_skipped"],
                "throughput_per_sec": self.get_throughput(),
            },
            "rules": {
                "loaded": self.counters["rules_loaded"],
                "valid": self.counters["rules_valid"],
            },
            "matches": {
                "total": self.counters["total_matches"],
                "true_positives": self.counters["true_positives"],
                "false_positives": self.counters["false_positives"],
                "filter_rate": (
                    self.counters["false_positives"]
                    / self.counters["total_matches"]
                    * 100
                    if self.counters["total_matches"] > 0
                    else 0
                ),
            },
            "llm": {
                "calls": self.counters["llm_calls"],
                "errors": self.counters["llm_errors"],
                "retries": self.counters["llm_retries"],
                "error_rate": (
                    self.counters["llm_errors"] / self.counters["llm_calls"] * 100
                    if self.counters["llm_calls"] > 0
                    else 0
                ),
            },
        }

    def print_summary(self):
        """打印指标摘要（终端输出）"""
        summary = self.get_summary()

        print("\n" + "=" * 60)
        print("扫描执行摘要")
        print("=" * 60)

        # 时间信息
        print(f"\n⏱️  耗时统计:")
        print(f"   总耗时: {summary['timing']['total_duration']:.2f} 秒")
        print(f"   正则扫描: {summary['timing']['regex_scan_time']:.2f} 秒")
        print(f"   LLM 分析: {summary['timing']['llm_analysis_time']:.2f} 秒")
        print(f"   报告生成: {summary['timing']['report_generation_time']:.2f} 秒")

        # 文件信息
        print(f"\n📁 文件统计:")
        print(f"   发现文件: {summary['files']['discovered']}")
        print(f"   扫描文件: {summary['files']['scanned']}")
        print(f"   缓存命中: {summary['files']['cached']}")
        print(f"   跳过文件: {summary['files']['skipped']}")
        print(f"   扫描速度: {summary['files']['throughput_per_sec']:.1f} 文件/秒")

        # 匹配信息
        print(f"\n🎯 匹配统计:")
        print(f"   总匹配数: {summary['matches']['total']}")
        print(f"   真实问题: {summary['matches']['true_positives']}")
        print(
            f"   误报过滤: {summary['matches']['false_positives']} ({summary['matches']['filter_rate']:.1f}%)"
        )

        # LLM 信息
        print(f"\n🤖 LLM 统计:")
        print(f"   调用次数: {summary['llm']['calls']}")
        print(f"   错误次数: {summary['llm']['errors']}")
        print(f"   重试次数: {summary['llm']['retries']}")
        print(f"   错误率: {summary['llm']['error_rate']:.1f}%")

        print("\n" + "=" * 60)
