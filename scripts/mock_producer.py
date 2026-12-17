"""
Sahte trafik verisi ureticisi (mock producer).

sumo_bridge hazir olana kadar `traffic.raw` topic'ine docs/contracts.md'deki formatta
mesaj basar. Boylece spark_job / ClickHouse / Grafana SUMO'yu beklemeden gelistirilir.

Ayarlar .env'den okunur (KAFKA_BOOTSTRAP_EXTERNAL, TOPIC_RAW, SIM_END, SIM_SPEED, SCENARIO, SEED).
Kavsak kimlikleri config/network.yaml'dan okunur.

Kullanim (proje kok klasorunde):
    python scripts/mock_producer.py
    python scripts/mock_producer.py --scenario S2 --seed 2 --speed 10
"""
import argparse
import json
import os
import random
import sys
import time
from pathlib import Path

import yaml
from kafka import KafkaProducer

ROOT = Path(__file__).resolve().parents[1]

# Ana yon: Gazanfer Bilge Blv. (kuzeybati - guneydogu). Yan yollar digerleri.
# Gercek yaklasim kimlikleri sumo_bridge'den gelecek; burada sadece makul bir taklit var.
MAIN_DIRS = ("NW", "SE")
DEFAULT_APPROACHES = {"K1": ["NW", "SE", "SW"], "K2": ["NW", "SE", "SW"], "K3": ["NW", "SE", "NE", "SW"]}


def load_env(path: Path) -> None:
    """Ek paket gerektirmeyen .env okuyucu; var olan ortam degiskenlerini ezmez."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def now_ms() -> int:
    return int(time.time() * 1000)


def load_intersections() -> list[str]:
    net_file = ROOT / os.getenv("NETWORK_FILE", "config/network.yaml")
    try:
        data = yaml.safe_load(net_file.read_text(encoding="utf-8"))
        return list(data["intersections"].keys())
    except Exception:
        return ["K1", "K2", "K3"]


def demand_at(scenario: str, sim_time: float, cfg: dict) -> tuple[float, float]:
    """(ana yon carpani, yan yol carpani). config/experiments.yaml'daki S2/S3 araliklarini kullanir."""
    s = cfg.get("scenarios", {}).get(scenario, {})
    if scenario == "S2":
        surge = s.get("surge", {})
        if surge.get("start_s", 600) <= sim_time <= surge.get("end_s", 1200):
            return surge.get("factor", 1.8), 1.0
    if scenario == "S3":
        closure = s.get("lane_closure", {})
        if closure.get("start_s", 500) <= sim_time <= closure.get("end_s", 1300):
            return 1.6, 1.2  # kapasite dusunce kuyruk buyur
    return 1.0, 1.0


def make_record(run_id, scenario, mode, tls_id, direction, sim_time, run_start_ms, factor, rng):
    queue_len = max(0, int(rng.gauss(4 * factor, 1.5)))
    veh_count = queue_len + max(0, int(rng.gauss(3 * factor, 1.0)))
    return {
        "run_id": run_id,
        "scenario": scenario,
        "control_mode": mode,
        "tls_id": tls_id,
        "approach": f"{tls_id}_{direction}",
        "sim_time": float(sim_time),
        "event_time_ms": run_start_ms + int(sim_time * 1000),
        "produced_at_ms": now_ms(),
        "active_program": "P0",
        "queue_len": queue_len,
        "waiting_time": round(queue_len * max(0.0, rng.gauss(8, 2)), 2),
        "mean_speed": round(max(0.0, rng.gauss(12.0 / factor, 1.5)), 2),  # m/s
        "occupancy": round(min(1.0, max(0.0, rng.gauss(0.15 * factor, 0.05))), 3),  # 0-1
        "veh_count": veh_count,
    }


def main() -> int:
    load_env(ROOT / ".env")

    p = argparse.ArgumentParser(description="traffic.raw icin sahte veri ureticisi")
    p.add_argument("--scenario", default=os.getenv("SCENARIO", "S1"), choices=["S1", "S2", "S3"])
    p.add_argument("--seed", type=int, default=int(os.getenv("SEED", 1)))
    p.add_argument("--duration", type=float, default=float(os.getenv("SIM_END", 1800)))
    p.add_argument("--speed", type=float, default=float(os.getenv("SIM_SPEED", 5)),
                   help="1 = gercek zaman, 5 = 5 kat hizli, 0 = beklemeden")
    p.add_argument("--step", type=float, default=float(os.getenv("SIM_STEP", 1)))
    args = p.parse_args()

    bootstrap = os.getenv("KAFKA_BOOTSTRAP_EXTERNAL", "localhost:29092")
    topic = os.getenv("TOPIC_RAW", "traffic.raw")
    mode = "mock"
    run_id = f"{args.scenario}_{mode}_seed{args.seed}"
    exp_cfg = yaml.safe_load((ROOT / "config/experiments.yaml").read_text(encoding="utf-8")) or {}
    tls_ids = load_intersections()
    rng = random.Random(args.seed)
    run_start_ms = now_ms()

    try:
        # Anahtar ve deger burada bytes'a cevrilir (kafka-python 3.x serializer uyarisi olmasin diye)
        producer = KafkaProducer(bootstrap_servers=bootstrap, linger_ms=10)
    except Exception as exc:
        print(f"Kafka'ya baglanilamadi ({bootstrap}): {exc}")
        print("Once 'docker compose up -d' ile Kafka'yi baslatin.")
        return 1

    print(f"run_id={run_id}  topic={topic}  bootstrap={bootstrap}  kavsaklar={tls_ids}")
    sent, sim_time = 0, 0.0
    try:
        while sim_time <= args.duration:
            main_f, side_f = demand_at(args.scenario, sim_time, exp_cfg)
            for tls_id in tls_ids:
                for d in DEFAULT_APPROACHES.get(tls_id, ["N", "S", "E", "W"]):
                    factor = main_f if d in MAIN_DIRS else side_f
                    rec = make_record(run_id, args.scenario, mode, tls_id, d,
                                      sim_time, run_start_ms, factor, rng)
                    producer.send(topic, key=tls_id.encode("utf-8"),
                                  value=json.dumps(rec).encode("utf-8"))
                    sent += 1
            if int(sim_time) % 60 == 0:
                print(f"sim_time={int(sim_time):>5}s  gonderilen={sent}")
            sim_time += args.step
            if args.speed > 0:
                time.sleep(args.step / args.speed)
    except KeyboardInterrupt:
        print("\nDurduruldu.")
    finally:
        producer.flush()
        producer.close()
    print(f"Toplam {sent} mesaj gonderildi.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
