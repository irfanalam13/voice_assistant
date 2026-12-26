import pytest

from app import performance


def test_measure_stage_records_elapsed_time(monkeypatch):
    readings = iter([2.0, 2.375])
    monkeypatch.setattr(performance, "perf_counter", lambda: next(readings))

    with performance.performance_session() as metrics:
        with performance.measure_stage("embedding_generation"):
            pass

    summary = metrics.summary()
    assert "embedding_generation=0.375s" in summary
    assert "slowest=embedding_generation" in summary


def test_measure_stage_records_duration_when_operation_fails(monkeypatch):
    readings = iter([4.0, 4.5])
    monkeypatch.setattr(performance, "perf_counter", lambda: next(readings))

    with performance.performance_session() as metrics:
        with pytest.raises(RuntimeError, match="offline"):
            with performance.measure_stage("ollama_request"):
                raise RuntimeError("offline")

    assert "ollama_request=0.500s" in metrics.summary()


def test_report_excludes_inclusive_totals_from_slowest_stage(monkeypatch):
    readings = iter([0.0, 0.1, 0.1, 0.8])
    monkeypatch.setattr(performance, "perf_counter", lambda: next(readings))

    with performance.performance_session() as metrics:
        with performance.measure_stage("sqlite_query"):
            pass
        with performance.measure_stage("interaction_total"):
            pass

    summary = metrics.summary()
    assert "slowest=sqlite_query" in summary
    assert "interaction_total=0.700s" in summary
