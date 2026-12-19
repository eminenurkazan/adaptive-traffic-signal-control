"""Spark pencere hesabı (services/spark_job/job.py), docs/contracts.md'deki kurallara göre.

pyspark ve Java gerekir; yoksa atlanır. Docker ile çalıştırma: tests/README.md
"""
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("pyspark")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services" / "spark_job"))
import job  # noqa: E402
from pyspark.sql import functions as F  # noqa: E402

T0 = 1_766_000_310_000 // 15_000 * 15_000  # pencere sınırına hizalı


@pytest.fixture(scope="module")
def spark():
    s = job.build_spark()
    yield s
    s.stop()


def rec(approach, offset_s, queue=0, wait=0.0, speed=None, occ=0.0, veh=0, run="r1"):
    ms = T0 + int(offset_s * 1000)
    return {"run_id": run, "tls_id": approach.split("_")[0], "approach": approach, "event_time_ms": ms,
            "produced_at_ms": ms + 7, "queue_len": float(queue), "waiting_time": float(wait),
            "mean_speed": speed, "occupancy": float(occ), "veh_count": float(veh)}


def windows(spark, records):
    raw = spark.createDataFrame(records, job.RAW_SCHEMA).withColumn(
        "event_time", F.expr("timestamp_millis(event_time_ms)"))
    return job.windowed_approaches(raw)


def test_approach_window_averages(spark):
    rows = windows(spark, [rec("K1_E", 0, queue=2, wait=10, speed=4.0, occ=0.2, veh=3),
                           rec("K1_E", 14.9, queue=4, wait=30, speed=8.0, occ=0.4, veh=5),
                           rec("K1_E", 15, queue=100, veh=100, speed=1.0)]).orderBy("window_start_ms").collect()
    assert len(rows) == 2  # 15. saniye sonraki pencereye düşer
    w = rows[0]
    assert (w.window_start_ms, w.window_end_ms) == (T0, T0 + 15_000)
    assert (w.avg_queue, w.avg_wait, w.avg_speed, w.sample_count) == (3.0, 20.0, 6.0, 2)
    assert w.avg_occupancy == pytest.approx(0.3)
    assert w.max_produced_at_ms == T0 + 14_900 + 7


def test_intersection_total_rules(spark):
    total = job.intersection_totals(windows(spark, [
        rec("K2_NW", 1, queue=6, wait=60, speed=2.0, occ=0.6, veh=9),
        rec("K2_SW", 2, queue=1, wait=5, speed=12.0, occ=0.2, veh=1)])).collect()
    assert len(total) == 1
    t = total[0]
    assert (t.approach, t.avg_queue, t.avg_wait, t.sample_count) == ("ALL", 7.0, 65.0, 2)
    assert t.avg_speed == pytest.approx((2.0 * 9 + 12.0 * 1) / 10)  # araç sayısına göre ağırlıklı
    assert t.avg_occupancy == pytest.approx(0.4)
    assert t.max_produced_at_ms == T0 + 2_000 + 7


def test_empty_approach_does_not_change_weighted_speed(spark):
    t = job.intersection_totals(windows(spark, [rec("K1_E", 0, speed=None, veh=0),
                                                rec("K1_NW", 0, speed=10.0, veh=2)])).collect()[0]
    assert t.avg_speed == pytest.approx(10.0)


def test_no_vehicle_gives_explicit_null_speed(spark):
    totals = job.intersection_totals(windows(spark, [rec("K3_N", 0), rec("K3_S", 0)]))
    msg = json.loads(job.to_kafka_rows(totals, emitted_at_ms=123).collect()[0].value)
    assert msg["avg_speed"] is None
    assert list(msg) == job.METRIC_FIELDS  # alan adları ve sırası sözleşmedeki gibi
    assert msg["emitted_at_ms"] == 123


def test_runs_and_intersections_are_not_mixed(spark):
    totals = job.intersection_totals(windows(spark, [
        rec("K1_E", 0, queue=1), rec("K1_E", 0, queue=5, run="r2"), rec("K2_SE", 0, queue=9)])).collect()
    assert {(t.run_id, t.tls_id): t.avg_queue for t in totals} == {
        ("r1", "K1"): 1.0, ("r2", "K1"): 5.0, ("r1", "K2"): 9.0}
