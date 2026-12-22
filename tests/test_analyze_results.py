"""scripts/analyze_results.py: araç metrikleri, kuyruk pencereleri ve sabit / adaptif karşılaştırması."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from analyze_results import compare, improvement, main, queue_metrics, read_windows, trip_metrics  # noqa: E402

TRIPINFO = """<tripinfos>
    <tripinfo id="a" arrival="60.00" duration="50.00" routeLength="1000.00" waitingTime="10.00" waitingCount="1" timeLoss="12.00">
        <emissions CO2_abs="300000.00"/>
    </tripinfo>
    <tripinfo id="b" arrival="-1" duration="100.00" routeLength="500.00" waitingTime="30.00" waitingCount="3" timeLoss="40.00">
        <emissions CO2_abs="500000.00"/>
    </tripinfo>
</tripinfos>
"""
HEADER = '"run_id","tls_id","approach","window_start_ms","window_end_ms","avg_queue","avg_wait"\n'


def write_run(root: Path, run_id: str, wait: float, queue: float) -> None:
    d = root / "out" / run_id
    d.mkdir(parents=True)
    (d / "tripinfo.xml").write_text(TRIPINFO.replace('waitingTime="10.00"', f'waitingTime="{wait}"'),
                                    encoding="utf-8")
    (d / "run_meta.json").write_text(json.dumps({"run_start_ms": 0, "sim_speed": 5.0, "commands_applied": 2}),
                                     encoding="utf-8")
    lines = [HEADER] + [f'"{run_id}","{tls}","ALL",{t - 15000},{t},{queue},0\n'
                        for t in range(15000, 1800001, 15000) for tls in ("K1", "K2")]
    (root / "win").mkdir(exist_ok=True)
    (root / "win" / f"{run_id}_metrics.csv").write_text("".join(lines), encoding="utf-8")


def test_trip_metrics_counts_unfinished_vehicles():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "tripinfo.xml"
        p.write_text(TRIPINFO, encoding="utf-8")
        m = trip_metrics(p)
    assert (m["vehicles"], m["finished"], m["unfinished"]) == (2, 1, 1)
    assert m["avg_wait_s"] == 20 and m["avg_travel_s"] == 75 and m["avg_stops"] == 2
    assert m["avg_speed_kmh"] == pytest.approx(1500 / 150 * 3.6)          # toplam yol / toplam süre
    assert m["co2_g_per_veh"] == 400 and m["co2_kg_total"] == pytest.approx(0.8)


def test_windows_use_sim_time_and_skip_warmup(tmp_path):
    p = tmp_path / "w.csv"
    p.write_text(HEADER + '"r","K1","ALL",0,50000,9,0\n"r","K1","K1_E",0,50000,4,0\n'
                 '"r","K1","ALL",285000,300000,2,0\n"r","K2","ALL",285000,300000,3,0\n'
                 '"r","K1","ALL",335000,350000,\\N,0\n', encoding="utf-8")
    rows = read_windows(p, run_start_ms=0)       # koşu hızı önemsiz: olay zamanı simülasyon zamanı
    assert [r["t_s"] for r in rows] == [50, 300, 300, 350]      # yaklaşım kaydı (K1_E) alınmaz
    q = queue_metrics(rows, warmup_s=100)                         # t=50 ısınmada
    assert q["avg_queue"] == pytest.approx(2.5) and q["max_queue"] == 5
    assert q["queue_K1"] == 1 and q["queue_K2"] == 3


def test_improvement_sign():
    assert improvement(100, 80, higher_is_better=False) == 20
    assert improvement(100, 120, higher_is_better=True) == 20
    assert improvement(0, 5, False) is None


def test_compare_pairs_seeds_and_counts_wins():
    runs = [{"scenario": "S1", "mode": m, "seed": s, "avg_wait_s": w}
            for m, s, w in [("fixed", 1, 50), ("fixed", 2, 40), ("adaptive", 1, 40), ("adaptive", 2, 44)]]
    c = next(r for r in compare(runs, ["S1"]) if r["metric"] == "avg_wait_s")
    assert c["fixed_mean"] == 45 and c["adaptive_mean"] == 42
    assert c["improvement_pct"] == pytest.approx(100 / 15)
    assert c["adaptive_wins"] == 1 and c["seeds"] == 2
    assert c["seed_improvement_min"] == pytest.approx(-10) and c["seed_improvement_max"] == pytest.approx(20)


def test_main_writes_tables(tmp_path):
    exp = tmp_path / "experiments.yaml"
    exp.write_text("warmup_s: 300\nseeds: [1]\nscenarios:\n  S1: {name: Normal}\n", encoding="utf-8")
    write_run(tmp_path, "S1_fixed_seed1", wait=10.0, queue=4)
    write_run(tmp_path, "S1_adaptive_seed1", wait=2.0, queue=2)
    res = tmp_path / "res"
    assert main(["--experiments", str(exp), "--out-dir", str(tmp_path / "out"), "--windows-dir",
                 str(tmp_path / "win"), "--system", str(tmp_path / "yok.csv"), "--results", str(res),
                 "--no-plots"]) == 0
    for name in ("run_metrics.csv", "comparison.csv", "intersection_queue.csv", "results.md"):
        assert (res / name).exists(), name
    md = (res / "results.md").read_text(encoding="utf-8")
    assert "| Ort. bekleme süresi (s) | 20,0 ± 0,0 | 16,0 ± 0,0 | **%20,0** |" in md
    assert "| S1 | K1 | 4,0 | 2,0 | %50,0 |" in md
