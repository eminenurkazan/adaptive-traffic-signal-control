"""Eşik kalibrasyonu: yüzdelik hesabı ve alt sınırlar."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from calibrate_thresholds import calibrate, percentile  # noqa: E402

CAL = {"percentile_med": 50, "percentile_high": 90, "min_q_med": 1.0, "min_gap": 1.0, "min_q_high_side": 3.0}


def test_percentile_matches_linear_interpolation():
    assert percentile([0, 10], 50) == 5
    assert percentile(list(range(11)), 90) == 9
    assert percentile([], 50) == 0.0


def test_calibrate_uses_percentiles_after_warmup_and_applies_floors():
    windows = [{"tls_id": "K1", "approach": "K1_SE", "avg_queue": float(q), "t_s": 300 + q} for q in range(1, 21)]
    windows += [{"tls_id": "K1", "approach": "K1_SE", "avg_queue": 99.0, "t_s": 100}]          # ısınma: sayılmaz
    windows += [{"tls_id": "K1", "approach": "K1_E", "avg_queue": 0.0, "t_s": 400}] * 10        # sakin yan yol
    result = calibrate(windows, {"K1_SE": True, "K1_E": False}, warmup_s=300, cal=CAL)
    assert result["K1"]["main"] == {"q_med": 10.5, "q_high": 18.1}
    assert result["K1"]["side"] == {"q_med": 1.0, "q_high": 3.0}   # alt sınırlar
