"""P0-P3 sinyal planlarını üretir (SUMO additional dosyası).

Her kavşak için netconvert'in ürettiği programın fazları alınır; ana yol ve yan yol yeşil
fazlarının süreleri config/signal_plans.yaml'daki değerlerle değiştirilir, sarı fazlar korunur.

Kullanım (repo kök dizininden, SUMO kurulu ortamda / Docker'da):
    python scripts/build_signal_plans.py
build_network.py ağı ürettikten sonra bunu kendisi de çağırır.
"""
from __future__ import annotations

import json
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def classify_phase(state: str, link_main: dict[int, bool | None]) -> str:
    """'main' / 'side' yeşil fazı ya da 'other' (sarı, tüm kırmızı...)."""
    if "y" in state.lower():
        return "other"
    green = [i for i, c in enumerate(state) if c in "Gg"]
    main = sum(1 for i in green if link_main.get(i) is True)
    side = sum(1 for i in green if link_main.get(i) is False)
    if main == side == 0:
        return "other"
    return "main" if main >= side else "side"


def build_plans(net, approaches: dict, plans_cfg: dict) -> ET.Element:
    root = ET.Element("additional")
    root.append(ET.Comment(" scripts/build_signal_plans.py üretir; elle değiştirmeyin "))
    for kid, k in approaches.items():
        lane_main = {lane: a["main_road"] for a in k["approaches"].values() for lane in a["lanes"]}
        tls = net.getTLS(k["tls_id"])
        link_main = {idx: lane_main.get(inl.getID()) for inl, _, idx in tls.getConnections()}
        base = next(iter(tls.getPrograms().values())).getPhases()
        kinds = [classify_phase(p.state, link_main) for p in base]
        if "main" not in kinds or "side" not in kinds:
            sys.exit(f"{kid}: ana yol / yan yol yeşil fazı bulunamadı ({kinds}); planlar üretilemez.")
        for pid, p in plans_cfg["plans"].items():
            tl = ET.SubElement(root, "tlLogic", id=k["tls_id"], type="static", programID=pid, offset="0")
            tl.append(ET.Comment(f" {kid}: {p['description']} "))
            for phase, kind in zip(base, kinds):
                dur = {"main": p["main_green_s"], "side": p["side_green_s"]}.get(kind, phase.duration)
                ET.SubElement(tl, "phase", duration=f"{dur:g}", state=phase.state)
    ET.indent(root)
    return root


def write_plans(net, approaches: dict, out: Path) -> Path:
    plans_cfg = yaml.safe_load((ROOT / "config" / "signal_plans.yaml").read_text(encoding="utf-8"))
    root = build_plans(net, approaches, plans_cfg)
    out.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(out, encoding="utf-8", xml_declaration=True)
    print(f"\n== Sinyal planları -> {out.relative_to(ROOT)} ==")
    for pid, p in plans_cfg["plans"].items():
        print(f"  {pid}: ana yol {p['main_green_s']} s, yan yol {p['side_green_s']} s yeşil — {p['description']}")
    return out


def main() -> None:
    home = os.environ.get("SUMO_HOME")
    if not home:
        import sumo
        home = sumo.SUMO_HOME
    sys.path.append(str(Path(home) / "tools"))
    import sumolib

    net_cfg = yaml.safe_load((ROOT / os.environ.get("NETWORK_FILE", "config/network.yaml")).read_text(encoding="utf-8"))
    ap_file = ROOT / net_cfg["approaches"]["approaches_file"]
    if not ap_file.exists():
        sys.exit(f"Yaklaşım dosyası yok: {ap_file}. Önce: python scripts/build_network.py")
    net = sumolib.net.readNet(str(ROOT / net_cfg["net_file"]), withPrograms=True)
    write_plans(net, json.loads(ap_file.read_text(encoding="utf-8")), ROOT / net_cfg["signal_plans_file"])


if __name__ == "__main__":
    main()
