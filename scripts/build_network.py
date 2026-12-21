"""OSM verisinden SUMO ağını üretir, trafik ışıklarını K1-K3 ile eşleştirir.

Kullanım (repo kök dizininden):
    python scripts/build_network.py                  # ağı üret, ışıkları listele
    python scripts/build_network.py --update-config  # eşleşen TLS kimliklerini config/network.yaml'a yaz
    python scripts/build_network.py --smoke-test     # + rastgele trafikle kısa simülasyon testi

Eşleşme tamsa kavşak yaklaşımlarını (kolları) approaches.approaches_file'a, P0-P3 sinyal
planlarını signal_plans_file'a yazar.
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def find_sumo_home() -> Path:
    if os.environ.get("SUMO_HOME"):
        return Path(os.environ["SUMO_HOME"])
    try:
        import sumo  # pip paketi: eclipse-sumo
        return Path(sumo.SUMO_HOME)
    except ImportError:
        sys.exit("SUMO bulunamadı: SUMO'yu kurun ve SUMO_HOME ortam değişkenini ayarlayın.")


SUMO_HOME = find_sumo_home()
sys.path.append(str(SUMO_HOME / "tools"))
import sumolib  # noqa: E402

sys.path.insert(0, str(ROOT / "services" / "sumo_bridge"))
from approaches import build_approaches  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts"))
from build_signal_plans import write_plans  # noqa: E402

EXE = ".exe" if os.name == "nt" else ""


def binary(name: str) -> str:
    return str(SUMO_HOME / "bin" / (name + EXE))


def run(cmd: list[str]) -> None:
    print(">", Path(cmd[0]).name, " ".join(cmd[1:4]), "...")
    try:
        r = subprocess.run(cmd, capture_output=True, text=True)
    except OSError as e:
        sys.exit(f"HATA: {Path(cmd[0]).name} çalıştırılamadı ({e}).\n"
                 "Windows 'Akıllı Uygulama Denetimi' engelliyorsa SUMO'yu resmi kurulum dosyasıyla "
                 "kurun veya bu betiği SUMO çalışan bir bilgisayarda/Docker'da çalıştırın.")
    err = r.stderr.strip().splitlines()
    warnings = [ln for ln in err if ln.startswith("Warning")]
    others = [ln for ln in err if not ln.startswith("Warning")]
    if warnings:
        print(f"  ({len(warnings)} uyarı; OSM dönüşümünde normaldir)")
    for ln in others[-10:] + r.stdout.strip().splitlines()[-25:]:
        print("  " + ln)
    if r.returncode == 0xC0E90002:  # STATUS_SYSTEM_INTEGRITY_POLICY_VIOLATION
        sys.exit(f"HATA: Windows 'Akıllı Uygulama Denetimi' {Path(cmd[0]).name} programını engelledi.\n"
                 "SUMO'yu resmi kurulum dosyasıyla kurun veya betiği SUMO çalışan bir bilgisayarda/Docker'da çalıştırın.")
    if r.returncode:
        sys.exit(f"HATA: {Path(cmd[0]).name} çıkış kodu {r.returncode}")


def build_net(cfg: dict) -> Path:
    net = ROOT / cfg["net_file"]
    net.parent.mkdir(parents=True, exist_ok=True)
    # netconvert'in atladığı ışıklar config'den elle eklenir (bkz. force_tls_nodes)
    forced = [n for k in cfg["intersections"].values() for n in k.get("force_tls_nodes", [])]
    extra = ["--tls.set", ",".join(forced)] if forced else []
    # Modelde sorun çıkaran kısa bağlantı kenarları çıkarılır (bkz. remove_edges)
    removed = [e for k in cfg["intersections"].values() for e in k.get("remove_edges", [])]
    if removed:
        extra += ["--remove-edges.explicit", ",".join(removed)]
    b = cfg["build"]
    run([
        binary("netconvert"),
        "--osm-files", str(ROOT / cfg["osm_file"]),
        "--type-files", str(SUMO_HOME / "data" / "typemap" / "osmNetconvert.typ.xml"),
        "--keep-edges.in-geo-boundary", cfg["geo_boundary"],
        "--keep-edges.by-vclass", b["vclass"],
        "--remove-edges.isolated",
        "--geometry.remove", "--ramps.guess", "--junctions.join",
        "--tls.guess-signals", "--tls.discard-simple", "--tls.join",
        "--tls.default-type", "static", "--tls.cycle.time", str(b["tls_cycle_s"]),
        "--no-turnarounds.except-deadend",
        "--output.street-names",
        *extra,
        "-o", str(net),
    ])
    return net


def distance_m(lat1, lon1, lat2, lon2) -> float:
    k = math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot((lat1 - lat2) * 111_320, (lon1 - lon2) * 111_320 * k)


def list_tls(net_path: Path) -> list[dict]:
    net = sumolib.net.readNet(str(net_path), withPrograms=True)
    out = []
    for tls in net.getTrafficLights():
        conns = tls.getConnections()
        nodes = {c[0].getEdge().getToNode() for c in conns}
        x = sum(n.getCoord()[0] for n in nodes) / len(nodes)
        y = sum(n.getCoord()[1] for n in nodes) / len(nodes)
        lon, lat = net.convertXY2LonLat(x, y)
        phases = [p for prog in tls.getPrograms().values() for p in prog.getPhases()]
        out.append({
            "id": tls.getID(), "lat": lat, "lon": lon,
            "links": len(conns), "phases": len(phases),
            "cycle": sum(p.duration for p in phases),
            "streets": sorted({c[0].getEdge().getName() or "?" for c in conns}),
        })
    return out


def match(cfg: dict, tls_list: list[dict]) -> dict[str, dict | None]:
    radius = cfg["build"]["match_radius_m"]
    result = {}
    for kid, info in cfg["intersections"].items():
        lat, lon = info["approx_lat_lon"]
        best = min(tls_list, key=lambda t: distance_m(lat, lon, t["lat"], t["lon"]), default=None)
        if best and distance_m(lat, lon, best["lat"], best["lon"]) <= radius:
            result[kid] = best
        else:
            result[kid] = None
    return result


def update_config(path: Path, matches: dict[str, dict | None]) -> None:
    text = path.read_text(encoding="utf-8")
    for kid, tls in matches.items():
        if tls is None:
            continue
        # "  K1:\n    sumo_tls_id: ..." bloğundaki değeri değiştir, yorumları koru
        text = re.sub(rf"(\n  {kid}:\n    sumo_tls_id: )[^\n]*", rf'\g<1>"{tls["id"]}"', text)
    path.write_text(text, encoding="utf-8")
    print(f"{path.relative_to(ROOT)} güncellendi.")


def write_approaches(cfg: dict, net_path: Path, tls_ids: dict[str, str]) -> None:
    ac = cfg["approaches"]
    net = sumolib.net.readNet(str(net_path), withPrograms=True)
    data = build_approaches(net, tls_ids, cfg.get("main_road_name"), ac["detect_length_m"],
                            cfg["build"]["vclass"])
    out = ROOT / ac["approaches_file"]
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n== Yaklaşımlar (geriye {ac['detect_length_m']} m) -> {out.relative_to(ROOT)} ==")
    for kid, k in data.items():
        for name, a in k["approaches"].items():
            print(f"  {name:6s} {'ana yol' if a['main_road'] else 'yan yol'}  yön={a['bearing_deg']:3d}°  "
                  f"şerit={len(a['lanes'])}  kenar={len(a['edges'])}")
    write_plans(net, data, ROOT / cfg["signal_plans_file"])


def smoke_test(net_path: Path, st: dict) -> None:
    out = ROOT / "sumo" / "out"
    out.mkdir(parents=True, exist_ok=True)
    trips, routes = out / "smoke.trips.xml", out / "smoke.rou.xml"
    seed = str(st["seed"])
    run([sys.executable, str(SUMO_HOME / "tools" / "randomTrips.py"), "-n", str(net_path),
         "-o", str(trips), "-r", str(routes), "-e", str(st["trips_end_s"]), "-p", str(st["period_s"]),
         "--fringe-factor", "max", "--min-distance", str(st["min_distance_m"]), "--seed", seed,
         "--validate"])
    run([binary("sumo"), "-n", str(net_path), "-r", str(routes), "--end", str(st["sim_end_s"]),
         "--tripinfo-output", str(out / "smoke.tripinfo.xml"), "--duration-log.statistics",
         "--no-step-log", "--time-to-teleport", str(st["time_to_teleport_s"]), "--seed", seed])
    print("\nKontrol edin: 'Teleports' ve 'Collisions' 0'a yakın olmalı; "
          "'WaitingTime' ortalaması makul (birkaç on saniye) olmalı.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--network", default=os.environ.get("NETWORK_FILE", "config/network.yaml"),
                    help="ağ ayar dosyası (varsayılan: NETWORK_FILE ortam değişkeni)")
    ap.add_argument("--update-config", action="store_true", help="eşleşen TLS kimliklerini yaml'a yaz")
    ap.add_argument("--smoke-test", action="store_true", help="rastgele trafikle kısa simülasyon")
    ap.add_argument("--period", type=float, default=None,
                    help="smoke test: kaç saniyede bir araç; verilmezse yaml'daki smoke_test.period_s")
    args = ap.parse_args()

    cfg_path = ROOT / args.network
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    net_path = build_net(cfg)

    tls_list = list_tls(net_path)
    print(f"\n== Ağdaki trafik ışıkları ({len(tls_list)}) ==")
    for t in tls_list:
        print(f"  {t['id']}: {t['lat']:.5f},{t['lon']:.5f}  bağlantı={t['links']} faz={t['phases']} "
              f"döngü={t['cycle']:.0f}s  yollar={t['streets']}")

    matches = match(cfg, tls_list)
    print("\n== K1-K3 eşleşmesi ==")
    for kid, t in matches.items():
        print(f"  {kid} -> {t['id'] if t else 'BULUNAMADI (netedit ile kontrol edin)'}")

    if args.update_config:
        update_config(cfg_path, matches)
    if all(matches.values()):
        write_approaches(cfg, net_path, {k: t["id"] for k, t in matches.items()})
    else:
        print("UYARI: K1-K3 eşleşmesi eksik, yaklaşım dosyası yazılmadı.")
    if args.smoke_test:
        st = dict(cfg["smoke_test"])
        if args.period is not None:
            st["period_s"] = args.period
        smoke_test(net_path, st)


if __name__ == "__main__":
    main()
