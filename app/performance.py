"""Low-overhead, content-free timing for assistant pipeline stages."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from time import perf_counter


@dataclass
class PerformanceMetrics:
    """Aggregate durations for named stages in one assistant operation."""

    _samples: dict[str, list[float]] = field(default_factory=dict)

    def record(self, stage: str, seconds: float) -> None:
        self._samples.setdefault(stage, []).append(seconds)

    def summary(self, label: str = "voice turn") -> str:
        totals = {
            stage: sum(samples)
            for stage, samples in self._samples.items()
        }
        measured_stages = {
            stage: seconds
            for stage, seconds in totals.items()
            if not stage.endswith(("_inclusive", "_total"))
        }
        slowest = (
            max(measured_stages, key=measured_stages.get)
            if measured_stages
            else "none"
        )
        details = ", ".join(
            f"{stage}={seconds:.3f}s"
            + (
                f" ({len(self._samples[stage])} calls)"
                if len(self._samples[stage]) > 1
                else ""
            )
            for stage, seconds in sorted(
                totals.items(),
                key=lambda item: item[1],
                reverse=True,
            )
        )
        total = totals.get("interaction_total")
        total_text = f", total={total:.3f}s" if total is not None else ""
        return (
            f"[performance] {label}{total_text}; slowest={slowest}; "
            f"{details or 'no stages recorded'}"
        )

    def report(self, label: str = "voice turn") -> None:
        """Print stage names and durations, never user-provided content."""
        print(self.summary(label))


_ACTIVE_METRICS: ContextVar[PerformanceMetrics | None] = ContextVar(
    "active_performance_metrics",
    default=None,
)


@contextmanager
def performance_session() -> Iterator[PerformanceMetrics]:
    """Collect timings in the current context until the session exits."""
    metrics = PerformanceMetrics()
    token = _ACTIVE_METRICS.set(metrics)
    try:
        yield metrics
    finally:
        _ACTIVE_METRICS.reset(token)


@contextmanager
def measure_stage(stage: str) -> Iterator[None]:
    """Measure a stage when a performance session is active."""
    if not isinstance(stage, str) or not stage.strip():
        raise ValueError("Performance stage name cannot be empty.")

    metrics = _ACTIVE_METRICS.get()
    if metrics is None:
        yield
        return

    started = perf_counter()
    try:
        yield
    finally:
        metrics.record(stage, perf_counter() - started)
