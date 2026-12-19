"""Koşuları tam veri hattından (SUMO -> Kafka -> Spark -> ClickHouse) sırayla geçirir.

Her koşu için:
  1. spark-job checkpoint'i silinerek sıfırlanır. Watermark geri gitmediği için, SIM_SPEED > 1 iken
     sıfırlama yapılmazsa yeni koşunun verisi "geç kalmış" sayılıp düşer (services/spark_job/README.md).
  2. sumo-bridge çalışır (senaryo, seed, mod).
  3. Kayıtların ClickHouse'a eksiksiz ulaştığı ve Spark'ın veri düşürmediği kontrol edilir.
  4. Sistem metrikleri experiments/results/system_metrics.csv'ye, pencere kayıtları
     experiments/results/raw/<run_id>_metrics.csv'ye yazılır.

Deney matrisi config/experiments.yaml'dan, altyapı ayarları .env'den okunur.

Kullanım (proje kökünde):
    python scripts/run_adaptive.py                                # adaptif 9 koşu
    python scripts/run_adaptive.py --scenarios S2 --seeds 1 2
    python scripts/run_adaptive.py --mode fixed --scenarios S1 --seeds 1
    python scripts/run_adaptive.py --dry-run                      # sadece planı göster
"""
from __future__ import annotations

import argparse
import base64
import csv
import io
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "experiments" / "results"
TABLES = ("raw", "metrics", "commands", "applied")
DECISION_SERVICE = "decision-service"
COMPOSE = ["docker", "compose", "--profile", "full"]


def load_dotenv(path: Path) -> None:
    """Var olan ortam değişkenlerini ezmeden .env'i okur."""
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def plan_runs(cfg: dict, mode: str, scenarios: list[str] | None, seeds: list[int] | None) -> list[dict]:
    """Deney matrisinden koşu listesi; matriste olmayan senaryo hatadır."""
    chosen = scenarios or list(cfg["scenarios"])
    unknown = [s for s in chosen if s not in cfg["scenarios"]]
    if unknown:
        raise ValueError(f"config/experiments.yaml'da olmayan senaryo: {', '.join(unknown)}")
    return [{"run_id": f"{sc}_{mode}_seed{seed}", "scenario": sc, "seed": seed, "mode": mode}
            for sc in chosen for seed in (seeds or cfg["seeds"])]


def merge_rows(old: list[dict], new: list[dict]) -> list[dict]:
    """Aynı run_id'nin eski satırını yenisiyle değiştirir, run_id'ye göre sıralar."""
    rows = {r["run_id"]: r for r in old}
    rows.update({r["run_id"]: r for r in new})
    return [rows[k] for k in sorted(rows)]


def compose(*args: str, capture: bool = False) -> str:
    r = subprocess.run([*COMPOSE, *args], cwd=ROOT, text=True, encoding="utf-8", errors="replace",
                       stdout=subprocess.PIPE if capture else None)
    if r.returncode != 0:
        raise RuntimeError(f"docker compose {' '.join(args)} başarısız (kod {r.returncode})")
    return r.stdout or ""


def clickhouse(sql: str) -> str:
    url = os.getenv("CLICKHOUSE_URL", "http://localhost:8123")
    cred = f"{os.getenv('CLICKHOUSE_USER', 'traffic')}:{os.getenv('CLICKHOUSE_PASSWORD', 'traffic')}"
    req = urllib.request.Request(url, data=sql.encode("utf-8"), headers={
        "Authorization": "Basic " + base64.b64encode(cred.encode()).decode()})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"ClickHouse hatası: {exc.read().decode('utf-8', 'replace')[:500]}") from exc


def query_rows(sql: str) -> list[dict]:
    """ClickHouse NULL'u CSV'ye \\N yazar; pandas'ın da anlayacağı boş değere çevrilir."""
    rows = csv.DictReader(io.StringIO(clickhouse(sql + " FORMAT CSVWithNames")))
    return [{k: "" if v == r"\N" else v for k, v in r.items()} for r in rows]


def count(sql: str) -> int:
    return int(float(clickhouse(sql).strip() or 0))


def reset_stream(checkpoint_volume: str, services: list[str]) -> None:
    compose("rm", "-sf", "spark-job")
    subprocess.run(["docker", "volume", "rm", checkpoint_volume], cwd=ROOT,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # ilk koşuda volume olmayabilir
    compose("up", "-d", "--wait", "spark-job")
    if DECISION_SERVICE in services:  # önceki koşunun ardışık pencere / plan durumu taşınmasın
        compose("restart", DECISION_SERVICE)


def wait_ingested(run_id: str, expected: int, timeout_s: float = 60) -> int:
    deadline = time.monotonic() + timeout_s
    while True:
        n = count(f"SELECT count() FROM traffic.raw WHERE run_id = '{run_id}'")
        if n >= expected or time.monotonic() > deadline:
            return n
        time.sleep(2)


def lost_in_spark(run_id: str) -> int:
    """Kapanmış pencerelere ait olup Spark sonucunda sayılmayan ham kayıt (0 olmalı).

    Koşunun son penceresi watermark ilerlemediği için kapanmaz; bu kayıp sayılmaz.
    """
    return count(f"""
        WITH (SELECT max(window_end_ms) FROM traffic.metrics WHERE run_id = '{run_id}') AS closed
        SELECT toInt64((SELECT count() FROM traffic.raw WHERE run_id = '{run_id}' AND event_time_ms < closed))
             - toInt64((SELECT sum(sample_count) FROM traffic.metrics FINAL
                        WHERE run_id = '{run_id}' AND approach = 'ALL'))""")


def export(run_id: str) -> dict:
    raw_dir = RESULTS / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / f"{run_id}_metrics.csv").write_text(clickhouse(
        f"SELECT * FROM traffic.metrics FINAL WHERE run_id = '{run_id}' "
        "ORDER BY window_start_ms, tls_id, approach FORMAT CSVWithNames"), encoding="utf-8", newline="")
    row = query_rows(f"SELECT * FROM traffic.run_summary WHERE run_id = '{run_id}'")[0]
    out = RESULTS / "system_metrics.csv"
    old = list(csv.DictReader(out.open(encoding="utf-8", newline=""))) if out.exists() else []
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row), lineterminator="\n", extrasaction="ignore", restval="")
        w.writeheader()
        w.writerows(merge_rows(old, [row]))
    return row


def run_one(run: dict, args, checkpoint_volume: str, services: list[str]) -> bool:
    run_id = run["run_id"]
    existing = count(f"SELECT count() FROM traffic.raw WHERE run_id = '{run_id}'")
    if existing and not args.overwrite:
        print(f"ATLANDI {run_id}: ClickHouse'da {existing} kayıt var (yeniden koşmak için --overwrite)")
        return True
    if existing:
        for t in TABLES:
            clickhouse(f"DELETE FROM traffic.{t} WHERE run_id = '{run_id}'")

    reset_stream(checkpoint_volume, services)
    compose("run", "--rm", "-T", "-e", f"SCENARIO={run['scenario']}", "-e", f"SEED={run['seed']}",
            "-e", f"CONTROL_MODE={run['mode']}", "-e", f"SIM_END={args.sim_end:g}", "sumo-bridge")
    meta = json.loads((ROOT / "sumo" / "out" / run_id / "run_meta.json").read_text(encoding="utf-8"))
    got = wait_ingested(run_id, meta["messages"])
    time.sleep(5)  # son pencerelerin traffic.metrics -> ClickHouse aktarımı
    lost = lost_in_spark(run_id)
    row = export(run_id)

    ok = got == meta["messages"] and lost == 0 and meta["sim_end_s"] >= args.sim_end
    print(f"{'TAMAM ' if ok else 'SORUN '} {run_id}: ClickHouse {got}/{meta['messages']} kayıt, "
          f"Spark'ta düşen {lost}, {row['records_per_s']} kayıt/sn, Spark p95 {row['spark_p95_ms']} ms", flush=True)
    if run["mode"] == "adaptive" and row["commands_applied"] in ("", "0"):
        print(f"  UYARI {run_id}: hiç plan komutu uygulanmadı")
    return ok


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(ROOT / ".env")
    cfg = yaml.safe_load((ROOT / "config/experiments.yaml").read_text(encoding="utf-8"))
    p = argparse.ArgumentParser(description="Koşuları tam veri hattından geçirir ve sistem metriklerini dışa aktarır")
    p.add_argument("--mode", default="adaptive", choices=cfg["control_modes"])
    p.add_argument("--scenarios", nargs="+")
    p.add_argument("--seeds", nargs="+", type=int)
    p.add_argument("--sim-end", type=float, default=float(cfg["sim_end_s"]))
    p.add_argument("--overwrite", action="store_true", help="aynı run_id'nin ClickHouse kayıtlarını silip yeniden koş")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    try:
        runs = plan_runs(cfg, args.mode, args.scenarios, args.seeds)
    except ValueError as exc:
        p.error(str(exc))
    speed = float(os.getenv("SIM_SPEED", "5"))
    eta = f", en az {len(runs) * args.sim_end / speed / 60:.0f} dk" if speed > 0 else ""
    print(f"{len(runs)} koşu, {args.sim_end:g} s, hız {speed:g}x{eta}: " + ", ".join(r["run_id"] for r in runs))
    if args.dry_run:
        return 0

    conf = json.loads(compose("--profile", "sim", "config", "--format", "json", capture=True))
    services = list(conf["services"])
    if args.mode == "adaptive" and DECISION_SERVICE not in services:
        print(f"HATA: docker-compose.yml'de '{DECISION_SERVICE}' servisi yok; adaptif koşu yapılamaz "
              "(plan hiç değişmez, sonuç sabit zamanlıyla aynı olur).")
        return 2
    compose("up", "-d", "--wait")
    failed = [r["run_id"] for r in runs
              if not run_one(r, args, conf["volumes"]["spark-checkpoints"]["name"], services)]
    print(f"Bitti: {len(runs) - len(failed)}/{len(runs)} koşu sorunsuz."
          + (f" Sorunlu: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
