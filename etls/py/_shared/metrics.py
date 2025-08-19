"""metrics.py – Shared lightweight metrics primitives.

Contains a thread-safe `MetricsCollector` and a `Timer` context manager.
ETL-specific wrappers can be defined per-service.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from threading import Lock
from typing import Dict, Any, Optional, List


@dataclass
class MetricValue:
    value: float
    timestamp: float = field(default_factory=time.time)
    labels: Dict[str, str] = field(default_factory=dict)


class MetricsCollector:
    def __init__(self, max_history: int = 1000):
        self.max_history = max_history
        self._lock = Lock()
        self._counters: Dict[str, float] = defaultdict(float)
        self._gauges: Dict[str, float] = defaultdict(float)
        self._histograms: Dict[str, deque] = defaultdict(lambda: deque(maxlen=max_history))
        self._timers: Dict[str, List[float]] = defaultdict(list)

    def increment_counter(self, name: str, value: float = 1.0, labels: Optional[Dict[str, str]] = None) -> None:
        key = self._make_key(name, labels or {})
        with self._lock:
            self._counters[key] += value

    def set_gauge(self, name: str, value: float, labels: Optional[Dict[str, str]] = None) -> None:
        key = self._make_key(name, labels or {})
        with self._lock:
            self._gauges[key] = value

    def observe_histogram(self, name: str, value: float, labels: Optional[Dict[str, str]] = None) -> None:
        key = self._make_key(name, labels or {})
        with self._lock:
            self._histograms[key].append(MetricValue(value, labels=labels or {}))

    def record_timer(self, name: str, duration: float, labels: Optional[Dict[str, str]] = None) -> None:
        key = self._make_key(name, labels or {})
        with self._lock:
            if len(self._timers[key]) >= self.max_history:
                self._timers[key] = self._timers[key][-self.max_history // 2 :]
            self._timers[key].append(duration)

    def get_metrics(self) -> Dict[str, Any]:
        with self._lock:
            histogram_stats = {}
            for key, values in self._histograms.items():
                if values:
                    vals = [v.value for v in values]
                    histogram_stats[key] = {
                        "count": len(vals),
                        "sum": sum(vals),
                        "min": min(vals),
                        "max": max(vals),
                        "avg": sum(vals) / len(vals),
                        "recent": vals[-10:] if len(vals) > 10 else vals,
                    }

            timer_stats = {}
            for key, durations in self._timers.items():
                if durations:
                    timer_stats[key] = {
                        "count": len(durations),
                        "sum": sum(durations),
                        "min": min(durations),
                        "max": max(durations),
                        "avg": sum(durations) / len(durations),
                        "p95": self._percentile(durations, 0.95),
                        "p99": self._percentile(durations, 0.99),
                    }

            return {
                "counters": dict(self._counters),
                "gauges": dict(self._gauges),
                "histograms": histogram_stats,
                "timers": timer_stats,
                "timestamp": time.time(),
            }

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._gauges.clear()
            self._histograms.clear()
            self._timers.clear()

    @staticmethod
    def _make_key(name: str, labels: Dict[str, str]) -> str:
        if not labels:
            return name
        label_str = ",".join(f"{k}={v}" for k, v in sorted(labels.items()))
        return f"{name}{{{label_str}}}"

    @staticmethod
    def _percentile(values: List[float], percentile: float) -> float:
        if not values:
            return 0.0
        sorted_values = sorted(values)
        index = int(len(sorted_values) * percentile)
        return sorted_values[min(index, len(sorted_values) - 1)]


class Timer:
    def __init__(self, collector: MetricsCollector, name: str, labels: Optional[Dict[str, str]] = None):
        self.collector = collector
        self.name = name
        self.labels = labels
        self.start_time = 0.0

    def __enter__(self) -> "Timer":
        self.start_time = time.time()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        duration = time.time() - self.start_time
        self.collector.record_timer(self.name, duration, self.labels)


