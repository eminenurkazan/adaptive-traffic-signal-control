"""SUMO - Kafka köprüsü.

SUMO'yu TraCI ile adım adım çalıştırır; her simülasyon saniyesinde her kavşak yaklaşımı için
kuyruk, bekleme, hız, doluluk ve araç sayısını `traffic.raw` topic'ine yazar
(format: docs/contracts.md). Simülasyon hızı SIM_SPEED ile ayarlanır.

Sürüm 1: sadece ölçüm üretir. signal.commands -> uygulama -> signal.applied adımı sonraki sürümde.

Ayarlar ortam değişkenlerinden (.env) okunur:
    KAFKA_BOOTSTRAP, TOPIC_RAW, SUMO_CONFIG, NETWORK_FILE, SIM_END, SIM_STEP, SIM_SPEED,
    SCENARIO, CONTROL_MODE, SEED
Ön koşullar: scripts/build_network.py (ağ + yaklaşımlar) ve scripts/build_routes.py (rotalar).

Çalıştırma:
    docker compose --profile sim up sumo-bridge
    docker compose run --rm -e SCENARIO=S2 -e SEED=2 sumo-bridge
"""
from __future__ import annotations

import json
import os
import signal
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def load_dotenv(path: Path) -> None:
    """Docker dışında çalıştırıldığında .env'i okur; var olan değişkenleri ezmez."""
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def settings() -> dict:
    load_dotenv(ROOT / ".env")
    e = os.environ.get
    s = {
        "bootstrap": e("KAFKA_BOOTSTRAP") or e("KAFKA_BOOTSTRAP_INTERNAL", "kafka:9092"),
        "topic_raw": e("TOPIC_RAW", "traffic.raw"),
        "sumo_config": e("SUMO_CONFIG", "sumo/izmit.sumocfg"),
        "network_file": e("NETWORK_FILE", "config/network.yaml"),
        "sim_end": float(e("SIM_END", "1800")),
        "sim_step": float(e("SIM_STEP", "1")),
        "sim_speed": float(e("SIM_SPEED", "5")),
        "scenario": e("SCENARIO", "S1"),
        "mode": e("CONTROL_MODE", "adaptive"),
        "seed": int(e("SEED", "1")),
    }
    s["run_id"] = f"{s['scenario']}_{s['mode']}_seed{s['seed']}"
    return s


def sumo_command(s: dict, net_cfg: dict, exp: dict, out_dir: Path) -> list[str]:
    import sumo  # eclipse-sumo paketi; SUMO_HOME'u ve sumo programını verir
    routes = ROOT / exp["route_file"].format(scenario=s["scenario"], seed=s["seed"])
    net = ROOT / net_cfg["net_file"]
    for p, how in ((net, "python scripts/build_network.py"),
                   (ROOT / net_cfg["signal_plans_file"], "python scripts/build_network.py"),
                   (routes, f"python scripts/build_routes.py --scenario {s['scenario']} --seed {s['seed']}")):
        if not p.exists():
            sys.exit(f"Dosya yok: {p.relative_to(ROOT)}. Önce: {how}")
    return [str(Path(sumo.SUMO_HOME) / "bin" / "sumo"),
            "-c", str(ROOT / s["sumo_config"]), "-n", str(net), "-r", str(routes),
            "--seed", str(s["seed"]), "--step-length", str(s["sim_step"]),
            "-a", str(ROOT / net_cfg["signal_plans_file"]),  # P0-P3 planları
            "--tripinfo-output", str(out_dir / "tripinfo.xml"),
            "--summary-output", str(out_dir / "summary.xml")]


def connect_kafka(bootstrap: str, attempts: int = 30):
    from kafka import KafkaProducer
    from kafka.errors import KafkaError
    for i in range(attempts):
        try:
            return KafkaProducer(bootstrap_servers=bootstrap, linger_ms=20, acks=1,
                                 key_serializer=str.encode,
                                 value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode())
        except (KafkaError, OSError):  # Kafka henüz hazır değil
            print(f"Kafka bekleniyor ({bootstrap}) {i + 1}/{attempts}...", flush=True)
            time.sleep(2)
    sys.exit(f"Kafka'ya bağlanılamadı: {bootstrap}. Önce: docker compose up -d")


class Meter:
    """Yaklaşım ölçümleri: şerit aboneliklerinden her adımda tek TraCI çağrısıyla okunur."""

    def __init__(self, traci, approaches: dict):
        tc = traci.constants
        self.traci = traci
        self.vars = (tc.LAST_STEP_VEHICLE_HALTING_NUMBER, tc.VAR_WAITING_TIME, tc.LAST_STEP_MEAN_SPEED,
                     tc.LAST_STEP_OCCUPANCY, tc.LAST_STEP_VEHICLE_NUMBER)
        self.approaches = approaches  # {"K1": {"tls_id":..., "approaches": {"K1_NW": {"lanes": [...]}}}}
        self.length = {}
        for k in approaches.values():
            traci.trafficlight.subscribe(k["tls_id"], [tc.TL_CURRENT_PROGRAM])
            for a in k["approaches"].values():
                for lane in a["lanes"]:
                    traci.lane.subscribe(lane, self.vars)
                    self.length[lane] = traci.lane.getLength(lane)

    def read(self):
        """(kid, approach, program, ölçümler) üretir."""
        halt, wait, speed, occ, num = self.vars
        lanes = self.traci.lane.getAllSubscriptionResults()
        tls = self.traci.trafficlight.getAllSubscriptionResults()
        prog_var = self.traci.constants.TL_CURRENT_PROGRAM
        for kid, k in self.approaches.items():
            program = tls[k["tls_id"]][prog_var]
            for name, a in k["approaches"].items():
                r = [lanes[ln] for ln in a["lanes"]]
                lens = [self.length[ln] for ln in a["lanes"]]
                n = sum(x[num] for x in r)
                yield kid, name, program, {
                    "queue_len": sum(x[halt] for x in r),
                    "waiting_time": round(sum(x[wait] for x in r), 2),
                    # araç yoksa hız tanımsız (null); varsa araç sayısına göre ağırlıklı
                    "mean_speed": round(sum(x[speed] * x[num] for x in r) / n, 3) if n else None,
                    # şerit uzunluğuna göre ağırlıklı doluluk; SUMO 1.28 değeri zaten 0-1 oranı verir
                    "occupancy": round(sum(x[occ] * L for x, L in zip(r, lens)) / sum(lens), 4),
                    "veh_count": n,
                }


def main() -> None:
    s = settings()
    net_cfg = yaml.safe_load((ROOT / s["network_file"]).read_text(encoding="utf-8"))
    exp = yaml.safe_load((ROOT / "config/experiments.yaml").read_text(encoding="utf-8"))
    ap_file = ROOT / net_cfg["approaches"]["approaches_file"]
    if not ap_file.exists():
        sys.exit(f"Yaklaşım dosyası yok: {ap_file.relative_to(ROOT)}. Önce: python scripts/build_network.py")
    approaches = json.loads(ap_file.read_text(encoding="utf-8"))

    out_dir = ROOT / "sumo" / "out" / s["run_id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    producer = connect_kafka(s["bootstrap"])

    import traci
    traci.start(sumo_command(s, net_cfg, exp, out_dir))
    plans = yaml.safe_load((ROOT / "config/signal_plans.yaml").read_text(encoding="utf-8"))
    for k in approaches.values():  # her koşu aynı başlangıç planıyla başlar
        traci.trafficlight.setProgram(k["tls_id"], plans["default_plan"])
    meter = Meter(traci, approaches)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # docker stop -> temiz kapanış

    run_start_ms = int(time.time() * 1000)
    wall0 = time.monotonic()
    sent, sim_time = 0, 0.0
    print(f"Koşu {s['run_id']} başladı: {s['sim_end']:.0f} s simülasyon, hız {s['sim_speed']:g}x, "
          f"topic {s['topic_raw']}, {sum(len(k['approaches']) for k in approaches.values())} yaklaşım", flush=True)
    try:
        while sim_time < s["sim_end"]:
            traci.simulationStep()
            sim_time = traci.simulation.getTime()
            event_ms = run_start_ms + int(sim_time * 1000)
            for kid, name, program, m in meter.read():
                producer.send(s["topic_raw"], key=kid, value={
                    "run_id": s["run_id"], "scenario": s["scenario"], "control_mode": s["mode"],
                    "tls_id": kid, "approach": name, "sim_time": sim_time,
                    "event_time_ms": event_ms, "produced_at_ms": int(time.time() * 1000),
                    "active_program": program, **m})
                sent += 1
            if s["sim_speed"] > 0:  # SIM_SPEED: 1 simülasyon saniyesi = 1/SIM_SPEED gerçek saniye
                lag = wall0 + sim_time / s["sim_speed"] - time.monotonic()
                if lag > 0:
                    time.sleep(lag)
            if sim_time % 60 == 0:
                print(f"  t={sim_time:5.0f} s  mesaj={sent}  araç={traci.vehicle.getIDCount()}  "
                      f"gerçek={time.monotonic() - wall0:5.1f} s", flush=True)
    finally:
        producer.flush()
        producer.close()
        traci.close()
        wall = time.monotonic() - wall0
        meta = {"run_id": s["run_id"], "scenario": s["scenario"], "control_mode": s["mode"], "seed": s["seed"],
                "run_start_ms": run_start_ms, "sim_end_s": sim_time, "sim_speed": s["sim_speed"],
                "messages": sent, "wall_s": round(wall, 2), "records_per_s": round(sent / wall, 1) if wall else None}
        (out_dir / "run_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        print(f"Bitti: {sent} mesaj, {wall:.1f} s gerçek süre, {meta['records_per_s']} mesaj/s. "
              f"Çıktılar: {out_dir.relative_to(ROOT)}", flush=True)


if __name__ == "__main__":
    main()
