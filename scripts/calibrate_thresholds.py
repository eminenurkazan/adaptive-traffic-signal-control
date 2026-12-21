"""Kavşak bazında eşik kalibrasyonu (D1): S1 (normal trafik) sabit zamanlı koşularından.

Her kavşak ve yol tipi (ana yol / yan yol) için, ısınma süresinden sonraki tüm 15 s pencerelerin
kol kuyruklarından:
    q_med  = %{percentile_med}'lik dilim
    q_high = %{percentile_high}'lık dilim
Alt sınırlar (config/thresholds.yaml -> calibration): q_med >= min_q_med, q_high >= q_med + min_gap,
yan yolda q_high >= min_q_high_side.
Sonuç config/thresholds.yaml -> intersections bölümüne yazılır (dosyanın geri kalanı ve yorumlar korunur).

Veri kaynağı:
  --from-csv : veri hattının dışa aktardığı pencere kayıtları
               (experiments/results/raw/S1_fixed_seed<n>_metrics.csv, scripts/run_adaptive.py --mode fixed)
  varsayılan : çevrimdışı simülasyon (scripts/offline_sim.py), Docker'da çalıştırılır

Kullanım:
    python scripts/calibrate_thresholds.py            # Docker'da: docker compose run --rm sumo python ...
    python scripts/calibrate_thresholds.py --from-csv
    python scripts/calibrate_thresholds.py --dry-run  # sadece göster, yazma
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
THRESHOLDS = ROOT / "config" / "thresholds.yaml"


def percentile(values: list[float], p: float) -> float:
    """Doğrusal aradeğerli yüzdelik (numpy'nin varsayılanıyla aynı)."""
    xs = sorted(values)
    if not xs:
        return 0.0
    k = (len(xs) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def windows_from_csv(seeds: list[int]) -> list[dict]:
    rows = []
    for seed in seeds:
        path = ROOT / "experiments" / "results" / "raw" / f"S1_fixed_seed{seed}_metrics.csv"
        if not path.exists():
            sys.exit(f"Yok: {path.relative_to(ROOT)}. Önce: python scripts/run_adaptive.py --mode fixed --scenarios S1")
        with path.open(encoding="utf-8") as f:
            rows += [r for r in csv.DictReader(f) if r["approach"] != "ALL"]
    # pencere sonu koşu başına göreli saniyeye çevrilir (ısınmayı ayırmak için)
    first = defaultdict(lambda: float("inf"))
    for r in rows:
        first[r["run_id"]] = min(first[r["run_id"]], int(r["window_start_ms"]))
    return [{"tls_id": r["tls_id"], "approach": r["approach"], "avg_queue": float(r["avg_queue"]),
             "t_s": (int(r["window_end_ms"]) - first[r["run_id"]]) / 1000} for r in rows]


def windows_from_sim(seeds: list[int]) -> list[dict]:
    sys.path.insert(0, str(ROOT / "scripts"))
    from offline_sim import simulate
    out = []
    for seed in seeds:
        print(f"S1 seed {seed} simüle ediliyor...", flush=True)
        for w in simulate("S1", seed, "fixed")["windows"]:
            out.append({**w, "t_s": w["window_end_ms"] / 1000})
    return out


def calibrate(windows: list[dict], main_of: dict[str, bool], warmup_s: float, cal: dict) -> dict:
    groups = defaultdict(list)
    for w in windows:
        if w["t_s"] > warmup_s and w["approach"] in main_of:
            groups[(w["tls_id"], "main" if main_of[w["approach"]] else "side")].append(w["avg_queue"])
    result = defaultdict(dict)
    for (tls, road), qs in sorted(groups.items()):
        q_med = max(cal["min_q_med"], percentile(qs, cal["percentile_med"]))
        q_high = max(q_med + cal["min_gap"], percentile(qs, cal["percentile_high"]))
        if road == "side":
            q_high = max(q_high, cal.get("min_q_high_side", 0.0))
        result[tls][road] = {"q_med": round(q_med, 1), "q_high": round(q_high, 1)}
        print(f"  {tls} {road:4s}: {len(qs):4d} pencere, p{cal['percentile_med']}={percentile(qs, cal['percentile_med']):5.2f} "
              f"p{cal['percentile_high']}={percentile(qs, cal['percentile_high']):5.2f} -> q_med {q_med:.1f}, q_high {q_high:.1f}")
    return dict(result)


def write_intersections(result: dict, note: str) -> None:
    text = THRESHOLDS.read_text(encoding="utf-8")
    body = yaml.safe_dump(result, sort_keys=True, default_flow_style=None, allow_unicode=True)
    block = f"# {note}\nintersections:\n" + "".join(f"  {ln}\n" for ln in body.strip().splitlines())
    new, n = re.subn(r"(?:# Kalibrasyon: [^\n]*\n)?intersections:.*?(?=\n\n#)", block.rstrip("\n"), text, flags=re.S)
    if n != 1:
        sys.exit("thresholds.yaml içinde 'intersections:' bölümü bulunamadı")
    THRESHOLDS.write_text(new, encoding="utf-8")
    print(f"{THRESHOLDS.relative_to(ROOT)} güncellendi.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from-csv", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    exp = yaml.safe_load((ROOT / "config" / "experiments.yaml").read_text(encoding="utf-8"))
    net_cfg = yaml.safe_load((ROOT / "config" / "network.yaml").read_text(encoding="utf-8"))
    cal = yaml.safe_load(THRESHOLDS.read_text(encoding="utf-8"))["calibration"]
    approaches = json.loads((ROOT / net_cfg["approaches"]["approaches_file"]).read_text(encoding="utf-8"))
    main_of = {n: a["main_road"] for k in approaches.values() for n, a in k["approaches"].items()}

    windows = windows_from_csv(exp["seeds"]) if args.from_csv else windows_from_sim(exp["seeds"])
    print(f"Kalibrasyon: {len(windows)} kol penceresi, ısınma {exp['warmup_s']} s sonrası")
    result = calibrate(windows, main_of, exp["warmup_s"], cal)
    if not args.dry_run:
        source = "veri hattı dışa aktarımı" if args.from_csv else "çevrimdışı simülasyon"
        write_intersections(result, f"Kalibrasyon: S1 sabit zamanlı, seed {exp['seeds']}, kaynak {source} "
                                    f"(scripts/calibrate_thresholds.py)")


if __name__ == "__main__":
    main()
