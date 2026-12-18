"""Senaryo ve seed için SUMO rota dosyası üretir.

Talep üç parçadan oluşur (ayarlar config/experiments.yaml -> demand):
  1. Arka plan: ağın kenarlarından girip kenarlarından çıkan rastgele yolculuklar (randomTrips.py).
  2. Ana yol koridoru: config/network.yaml -> corridor içindeki iki yönde, Poisson geliş süreçli akış.
     S2'de bu akış surge aralığında factor ile çarpılır.
  3. Yan yollar: her yan yol kolunun başından girip ana yola çıkan akış (kollar: approaches.json).
Tüm araçlar duarouter ile tek bir rota dosyasına yazılır. Aynı senaryo + seed her zaman aynı dosyayı
üretir; sabit zamanlı ve adaptif koşular bu yüzden birebir aynı araçları görür.

Kullanım (repo kök dizininden, SUMO kurulu ortamda / Docker'da):
    python scripts/build_routes.py --scenario S1 --seed 1
    python scripts/build_routes.py --all          # experiments.yaml'daki tüm senaryo x seed'ler
"""
import argparse
import json
import os
import random
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def sumo_home() -> Path:
    if os.environ.get("SUMO_HOME"):
        return Path(os.environ["SUMO_HOME"])
    try:
        import sumo
        return Path(sumo.SUMO_HOME)
    except ImportError:
        sys.exit("SUMO bulunamadı: SUMO_HOME ayarlayın veya betiği Docker'da çalıştırın.")


def load_yaml(rel: str) -> dict:
    return yaml.safe_load((ROOT / rel).read_text(encoding="utf-8"))


def run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    errors = [ln for ln in r.stderr.splitlines() if ln.startswith("Error")]
    for ln in errors[-5:]:
        print("  " + ln)
    if r.returncode:
        print(r.stdout[-2000:], r.stderr[-2000:])
        sys.exit(f"HATA: {Path(cmd[0]).name} çıkış kodu {r.returncode}")


def corridor_rate(t: float, scenario: dict, base_vph: float) -> float:
    """t anındaki koridor akışı (araç/saat)."""
    surge = scenario.get("surge")
    if surge and surge["start_s"] <= t < surge["end_s"]:
        return base_vph * surge["factor"]
    return base_vph


def corridor_trips(net_cfg: dict, exp: dict, scenario: dict, rng: random.Random) -> list[tuple[float, str, str, str]]:
    """Koridor yolculukları: (kalkış, id, from_edge, to_edge). Poisson geliş, oran zamanla değişebilir."""
    base = exp["demand"]["corridor_veh_per_hour"]
    end = exp["sim_end_s"]
    peak = base * max(1.0, scenario.get("surge", {}).get("factor", 1.0))
    trips = []
    for c in net_cfg.get("corridor", []):
        t, n = 0.0, 0
        while True:
            # Değişken oranlı Poisson süreci (thinning): en yüksek oranla aday üret, o anki oranla kabul et
            t += rng.expovariate(peak / 3600.0)
            if t >= end:
                break
            if rng.random() <= corridor_rate(t, scenario, base) / peak:
                trips.append((round(t, 2), f"cor_{c['name']}_{n}", c["from_edge"], c["to_edge"]))
                n += 1
    return trips


def side_trips(net_cfg: dict, exp: dict, rng: random.Random) -> list[tuple[float, str, str, str]]:
    """Yan yol yolculukları: her yan yol kolunun en geri kenarından ana yolun iki çıkışından birine."""
    rate = exp["demand"].get("side_street_veh_per_hour", 0)
    if not rate:
        return []
    ap_file = ROOT / net_cfg["approaches"]["approaches_file"]
    if not ap_file.exists():
        sys.exit(f"Yaklaşım dosyası yok: {ap_file}. Önce: python scripts/build_network.py")
    sinks = [c["to_edge"] for c in net_cfg.get("corridor", [])]
    trips = []
    for k in json.loads(ap_file.read_text(encoding="utf-8")).values():
        for name, a in k["approaches"].items():
            if a["main_road"]:
                continue
            src, t, n = a["edges"][-1], 0.0, 0
            while True:
                t += rng.expovariate(rate / 3600.0)
                if t >= exp["sim_end_s"]:
                    break
                trips.append((round(t, 2), f"side_{name}_{n}", src, rng.choice(sinks)))
                n += 1
    return trips


def build(scenario_id: str, seed: int) -> Path:
    exp = load_yaml("config/experiments.yaml")
    net_cfg = load_yaml(os.environ.get("NETWORK_FILE", "config/network.yaml"))
    scenario = exp["scenarios"][scenario_id]
    dem = exp["demand"]
    home = sumo_home()
    net = ROOT / net_cfg["net_file"]
    if not net.exists():
        sys.exit(f"Ağ dosyası yok: {net}. Önce: python scripts/build_network.py")

    out = ROOT / exp["route_file"].format(scenario=scenario_id, seed=seed)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix("").with_suffix("")  # .../S1_seed1
    bg_trips = Path(f"{tmp}.bg.trips.xml")
    bg_routes = Path(f"{tmp}.bg.rou.xml")  # randomTrips bunu ister; kullanılmaz, silinir
    all_trips = Path(f"{tmp}.trips.xml")

    # 1) Arka plan yolculukları. Senaryodan bağımsız: aynı seed'de S1/S2/S3'ün arka planı aynıdır.
    run([sys.executable, str(home / "tools" / "randomTrips.py"), "-n", str(net), "-o", str(bg_trips),
         "-r", str(bg_routes),
         "-b", "0", "-e", str(exp["sim_end_s"]), "-p", str(dem["background_period_s"]),
         "--fringe-factor", "max", "--min-distance", str(dem["background_min_distance_m"]),
         "--seed", str(seed), "--prefix", "bg_"])

    # 2) Koridor ve yan yol yolculukları (ayrı RNG'ler; birbirini ve arka planı etkilemez)
    trips = [(float(t.get("depart")), t.get("id"), t.get("from"), t.get("to"))
             for t in ET.parse(bg_trips).getroot().iter("trip")]
    n_bg = len(trips)
    cor = corridor_trips(net_cfg, exp, scenario, random.Random(f"corridor-{seed}"))
    side = side_trips(net_cfg, exp, random.Random(f"side-{seed}"))
    trips = sorted(trips + cor + side)

    root = ET.Element("routes")
    for depart, tid, frm, to in trips:
        ET.SubElement(root, "trip", id=tid, depart=f"{depart:.2f}", attrib={"from": frm, "to": to},
                      departLane="best", departSpeed="max")
    ET.indent(root)
    ET.ElementTree(root).write(all_trips, encoding="utf-8", xml_declaration=True)

    # 3) Rotaları hesapla (en kısa süre); rotası bulunamayan yolculuk atılır
    run([str(home / "bin" / "duarouter"), "-n", str(net), "--route-files", str(all_trips),
         "-o", str(out), "--seed", str(seed), "--ignore-errors", "--no-step-log", "--no-warnings",
         "--write-trips", "false"])
    n_routed = sum(1 for _ in ET.parse(out).getroot().iter("vehicle"))
    for p in (bg_trips, bg_routes, Path(f"{tmp}.bg.rou.alt.xml"), all_trips, Path(f"{tmp}.rou.alt.xml")):
        p.unlink(missing_ok=True)
    print(f"{scenario_id} seed={seed}: arka plan {n_bg} + koridor {len(cor)} + yan yol {len(side)} yolculuk, "
          f"rotalanan {n_routed} -> {out.relative_to(ROOT)}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scenario", default=os.environ.get("SCENARIO", "S1"))
    ap.add_argument("--seed", type=int, default=int(os.environ.get("SEED", 1)))
    ap.add_argument("--all", action="store_true", help="tüm senaryo x seed kombinasyonları")
    args = ap.parse_args()
    if args.all:
        exp = load_yaml("config/experiments.yaml")
        for s in exp["scenarios"]:
            for seed in exp["seeds"]:
                build(s, seed)
    else:
        build(args.scenario, args.seed)


if __name__ == "__main__":
    main()
