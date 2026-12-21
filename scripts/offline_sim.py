"""Çevrimdışı simülasyon: Kafka / Spark olmadan, aynı ölçüm + pencere + karar mantığıyla.

Gerçek deneyler veri hattından geçer (scripts/run_adaptive.py). Bu betik hızlı doğrulama içindir:
  - köprünün ölçümü (services/sumo_bridge: Meter, senaryo olayları, plan uygulama),
  - Spark'ın 15 s pencere ortalaması (aynı tanım: pencere içindeki saniyelik değerlerin ortalaması),
  - karar servisinin kuralları (services/decision_service/logic.py)
tek süreçte çalışır. Fark: komut beklemeden uygulanır (veri hattı gecikmesi yok) ve pencereler
olay zamanına değil simülasyon zamanına hizalıdır.

Kullanım (Docker'da):
    python scripts/offline_sim.py --scenario S2 --seed 1 --mode adaptive
    python scripts/offline_sim.py --compare               # tüm senaryo x seed, sabit vs adaptif
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "services" / "sumo_bridge"))
sys.path.insert(0, str(ROOT / "services" / "decision_service"))
from bridge import Meter, apply_command  # noqa: E402
from logic import Approach, DecisionEngine, Thresholds  # noqa: E402
from scenario import ScenarioEvents  # noqa: E402


def load(rel: str) -> dict:
    return yaml.safe_load((ROOT / rel).read_text(encoding="utf-8"))


def simulate(scenario: str, seed: int, mode: str, thresholds: dict | None = None) -> dict:
    """Bir koşu. Dönen: ortalama bekleme, biten araç, kalan araç, komutlar, pencere kayıtları."""
    import sumo
    import traci

    exp, net_cfg = load("config/experiments.yaml"), load(os.environ.get("NETWORK_FILE", "config/network.yaml"))
    plans = load("config/signal_plans.yaml")
    approaches = json.loads((ROOT / net_cfg["approaches"]["approaches_file"]).read_text(encoding="utf-8"))
    window = int(os.environ.get("WINDOW_SECONDS", "15"))
    engine = DecisionEngine(Thresholds(thresholds or load(os.environ.get("THRESHOLDS_FILE", "config/thresholds.yaml"))))
    main = {n: a["main_road"] for k in approaches.values() for n, a in k["approaches"].items()}
    tls_ids = {kid: k["tls_id"] for kid, k in approaches.items()}
    run_id = f"{scenario}_{mode}_seed{seed}"

    tripinfo = Path(tempfile.gettempdir()) / f"offline_{run_id}.tripinfo.xml"
    traci.start([str(Path(sumo.SUMO_HOME) / "bin" / "sumo"), "-c", str(ROOT / "sumo/izmit.sumocfg"),
                 "-n", str(ROOT / net_cfg["net_file"]), "-a", str(ROOT / net_cfg["signal_plans_file"]),
                 "-r", str(ROOT / exp["route_file"].format(scenario=scenario, seed=seed)),
                 "--seed", str(seed), "--tripinfo-output", str(tripinfo), "--no-warnings",
                 "--duration-log.statistics", "false", "--device.emissions.probability", "0"])
    for t in tls_ids.values():
        traci.trafficlight.setProgram(t, plans["default_plan"])
    meter = Meter(traci, approaches)
    events = ScenarioEvents(traci, exp["scenarios"][scenario], approaches)

    acc = defaultdict(lambda: [0.0, 0.0, 0])  # kol -> [kuyruk toplamı, doluluk toplamı, örnek]
    windows, commands = [], []
    sim_time = 0.0
    while sim_time < exp["sim_end_s"]:
        traci.simulationStep()
        sim_time = traci.simulation.getTime()
        events.step(sim_time)
        for kid, name, _, m in meter.read():
            a = acc[(kid, name)]
            a[0] += m["queue_len"]; a[1] += m["occupancy"]; a[2] += 1
        if sim_time % window == 0:  # pencere kapandı
            end_ms = int(sim_time * 1000)
            by_tls = defaultdict(list)
            for (kid, name), (q, occ, n) in acc.items():
                rec = {"tls_id": kid, "approach": name, "window_end_ms": end_ms,
                       "avg_queue": q / n, "avg_occupancy": occ / n}
                windows.append(rec)
                by_tls[kid].append(Approach(name, main[name], rec["avg_queue"], rec["avg_occupancy"]))
            acc.clear()
            if mode == "adaptive":
                for kid, aps in by_tls.items():
                    _, cmd = engine.on_window(run_id, kid, end_ms, aps, 0, 0)
                    if cmd and apply_command(traci, cmd, tls_ids, set(plans["plans"])) is None:
                        commands.append((sim_time, kid, cmd["previous_program_id"], cmd["program_id"]))
    left = traci.vehicle.getIDCount()
    traci.close()
    waits = [float(x) for x in re.findall(r'waitingTime="([\d.]+)"', tripinfo.read_text(encoding="utf-8"))]
    tripinfo.unlink(missing_ok=True)
    return {"run_id": run_id, "avg_wait_s": round(sum(waits) / len(waits), 1), "finished": len(waits),
            "left": left, "commands": commands, "windows": windows}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scenario", default="S1")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--mode", default="adaptive", choices=["fixed", "adaptive"])
    ap.add_argument("--compare", action="store_true", help="tüm senaryo x seed için sabit ve adaptif")
    args = ap.parse_args()
    if not args.compare:
        r = simulate(args.scenario, args.seed, args.mode)
        print(f"{r['run_id']}: ort. bekleme {r['avg_wait_s']} s, biten {r['finished']}, kalan {r['left']}, "
              f"{len(r['commands'])} plan değişikliği")
        for c in r["commands"]:
            print(f"  t={c[0]:6.0f} s  {c[1]}: {c[2]} -> {c[3]}")
        return
    exp = load("config/experiments.yaml")
    print(f"{'senaryo':8s} {'sabit (s)':>22s} {'adaptif (s)':>22s} {'iyileşme':>9s}  komut")
    for sc in exp["scenarios"]:
        f = [simulate(sc, s, "fixed") for s in exp["seeds"]]
        a = [simulate(sc, s, "adaptive") for s in exp["seeds"]]
        fw = sum(r["avg_wait_s"] for r in f) / len(f)
        aw = sum(r["avg_wait_s"] for r in a) / len(a)
        print(f"{sc:8s} {str([r['avg_wait_s'] for r in f]):>22s} {str([r['avg_wait_s'] for r in a]):>22s} "
              f"{100 * (fw - aw) / fw:8.1f}%  {[len(r['commands']) for r in a]}", flush=True)


if __name__ == "__main__":
    main()
