"""Karar servisi kuralları: seviye, ardışık pencere, histerezis, en kısa kontrol aralığı, plan seçimi."""
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "decision_service"))
from logic import Approach, DecisionEngine, Thresholds, approach_level  # noqa: E402
from service import WindowBuffer, run_mode  # noqa: E402

CFG = {
    "levels": {"q_med": 5.0, "q_high": 10.0, "occ_high": 0.5},
    "side_road_levels": {"q_med": 2.0, "q_high": 4.0, "occ_high": 0.5},
    "intersections": {"K2": {"main": {"q_high": 14.0}}},
    "hysteresis": {"exit_ratio": 0.7},
    "consecutive_windows": 3,
    "min_control_interval_s": 60,
    "plans": {"default": "P0", "main_road_high": "P1", "side_road_high": "P2", "both_high": "P3"},
}
W = 15_000  # pencere uzunluğu (ms)


def feed(engine, queues, tls="K1", side_queues=None, start=1):
    """Her pencere için (seviye, komut) listesi. queues: ana yol kolu kuyrukları."""
    out = []
    for i, q in enumerate(queues):
        side = (side_queues or [0.0] * len(queues))[i]
        aps = [Approach(f"{tls}_SE", True, q, 0.1), Approach(f"{tls}_E", False, side, 0.0)]
        out.append(engine.on_window("S1_adaptive_seed1", tls, (start + i) * W, aps, 100 + i, 200 + i))
    return out


def engine(**changes):
    cfg = {**CFG, **changes}
    return DecisionEngine(Thresholds(cfg))


@pytest.mark.parametrize("queue, occ, previous, expected", [
    (2, 0.1, None, "LOW"),
    (5, 0.1, None, "MEDIUM"),
    (10, 0.1, None, "HIGH"),
    (1, 0.6, None, "HIGH"),        # doluluk tek başına HIGH yapar
    (8, 0.1, "HIGH", "HIGH"),      # histerezis: 8 >= 10 * 0.7
    (6, 0.1, "HIGH", "MEDIUM"),    # 6 < 7: HIGH'tan çıkar
])
def test_approach_level(queue, occ, previous, expected):
    thr = CFG["levels"]
    assert approach_level(Approach("K1_SE", True, queue, occ), thr, previous, 0.7) == expected


def test_plan_changes_only_after_consecutive_windows():
    results = feed(engine(), [12, 12, 12])
    assert [cmd for _, cmd in results[:2]] == [None, None]
    cmd = results[2][1]
    assert (cmd["previous_program_id"], cmd["program_id"], cmd["level"]) == ("P0", "P1", "HIGH")


def test_interrupted_streak_does_not_change_plan():
    results = feed(engine(), [12, 12, 2, 12, 12])
    assert all(cmd is None for _, cmd in results)


def test_hysteresis_keeps_plan_while_queue_slightly_below_threshold():
    results = feed(engine(), [12, 12, 12] + [8] * 6)  # 8 < 10 ama >= 7
    assert [cmd["program_id"] for _, cmd in results if cmd] == ["P1"]


def test_min_control_interval_delays_return_to_default():
    # P1'e 3. pencerede geçer; hemen sakinleşse de 60 s (4 pencere) dolmadan P0'a dönmez
    results = feed(engine(), [12, 12, 12, 1, 1, 1, 1, 1])
    changes = [(i + 1, cmd["program_id"]) for i, (_, cmd) in enumerate(results) if cmd]
    assert changes == [(3, "P1"), (7, "P0")]


def test_plan_selection_main_side_both():
    assert feed(engine(), [1, 1, 1], side_queues=[5, 5, 5])[2][1]["program_id"] == "P2"
    assert feed(engine(), [12, 12, 12], side_queues=[5, 5, 5])[2][1]["program_id"] == "P3"


def test_intersection_specific_threshold_overrides_default():
    # K2 ana yol eşiği 14: kuyruk 12 HIGH değil, plan değişmez; K1'de değişir
    assert all(cmd is None for _, cmd in feed(engine(), [12] * 4, tls="K2"))
    assert any(cmd for _, cmd in feed(engine(), [12] * 4, tls="K1"))


def test_command_matches_contract_and_latency_fields():
    cmd = feed(engine(), [12, 12, 12])[2][1]
    assert list(cmd) == ["run_id", "tls_id", "program_id", "previous_program_id", "level", "reason",
                         "window_end_ms", "source_produced_at_ms", "decided_at_ms"]
    assert cmd["window_end_ms"] == 3 * W and cmd["source_produced_at_ms"] == 102


def test_window_buffer_waits_for_all_approaches_in_any_order():
    buf = WindowBuffer({"K2": {"K2_NW", "K2_SE", "K2_SW"}})
    rec = lambda a, end: {"run_id": "r", "tls_id": "K2", "window_end_ms": end, "approach": a}  # noqa: E731
    assert buf.add(rec("ALL", W)) == [] and buf.add(rec("K2_SE", W)) == [] and buf.add(rec("K2_NW", W)) == []
    assert [w[2] for w in buf.add(rec("K2_SW", W))] == [W]
    # eksik kalan pencere, daha yeni pencere gelince değerlendirilir; eski pencereye geç kayıt yok sayılır
    buf.add(rec("K2_SE", 2 * W))
    assert [w[2] for w in buf.add(rec("K2_SE", 3 * W))] == [2 * W]
    assert buf.add(rec("K2_NW", 2 * W)) == []


def test_only_adaptive_runs_get_commands():
    assert run_mode("S2_adaptive_seed3") == "adaptive"
    assert run_mode("S2_fixed_seed3") == "fixed"


def test_project_thresholds_file_is_valid():
    cfg = yaml.safe_load((ROOT / "config" / "thresholds.yaml").read_text(encoding="utf-8"))
    t = Thresholds(cfg)
    for main in (True, False):
        thr = t.for_approach("K1", main)
        assert thr["q_med"] < thr["q_high"]
    assert set(cfg["plans"].values()) <= set(
        yaml.safe_load((ROOT / "config" / "signal_plans.yaml").read_text(encoding="utf-8"))["plans"])


def test_plan_hysteresis_keeps_priority_plan_until_queue_is_low():
    # P1'e geçtikten sonra ana yol MEDIUM'da (5 <= kuyruk < 7) kaldıkça P1 korunur; LOW olunca P0'a döner
    results = feed(engine(), [12, 12, 12, 6, 6, 6, 6, 6, 2, 2, 2])
    assert [(i + 1, cmd["program_id"]) for i, (_, cmd) in enumerate(results) if cmd] == [(3, "P1"), (11, "P0")]


def test_reason_explains_hysteresis():
    eng = engine()
    feed(eng, [12])                       # kol HIGH oldu
    cmd = feed(eng, [8, 8, 8], start=2)[1][1]   # 8 < 10 ama histerezisle HIGH; 3. pencerede P1
    assert cmd["program_id"] == "P1" and "histerezis" in cmd["reason"]
