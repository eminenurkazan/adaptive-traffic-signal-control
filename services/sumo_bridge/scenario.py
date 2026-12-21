"""Senaryo olayları (koşu sırasında TraCI ile uygulanır).

S3 - yol çalışması (config/experiments.yaml -> scenarios.S3.lane_closure):
    approach: hangi kol (sumo/net/approaches.json'daki ad)
    lanes:    kolun giriş kenarında kaç şerit kapanır
    side:     right | left  (hangi taraftan)
    speed_kmh: açık kalan şeritlerin hız sınırı (yoksa değişmez)
    start_s / end_s: olay aralığı (simülasyon saniyesi)
Kapanan şeritte binek araç (passenger) sürüşü yasaklanır; araçlar diğer şeride geçer.
Rotalar S1 ile aynıdır, fark sadece kapasitedir.
"""
from __future__ import annotations


def closure_lanes(closure: dict, approaches: dict) -> tuple[list[str], list[str]]:
    """(kapanan şeritler, açık kalan şeritler) - kolun giriş kenarında."""
    name = closure["approach"]
    for k in approaches.values():
        if name in k["approaches"]:
            entry = k["approaches"][name]["edges"][0]
            lanes = sorted((ln for ln in k["approaches"][name]["lanes"] if ln.rsplit("_", 1)[0] == entry),
                           key=lambda ln: int(ln.rsplit("_", 1)[1]))
            n = closure.get("lanes", 1)
            if n >= len(lanes):
                raise ValueError(f"{name}: {len(lanes)} şeridin {n} tanesi kapatılamaz (yol tamamen kapanır)")
            # SUMO'da indeks 0 en sağdaki, en büyük indeks en soldaki şerittir
            closed = lanes[-n:] if closure.get("side", "right") == "left" else lanes[:n]
            return closed, [ln for ln in lanes if ln not in closed]
    raise ValueError(f"Kol bulunamadı: {name}")


class ScenarioEvents:
    def __init__(self, traci, scenario: dict, approaches: dict, vclass: str = "passenger"):
        self.traci = traci
        self.vclass = vclass
        self.closure = scenario.get("lane_closure")
        self.lanes, self.open_lanes = closure_lanes(self.closure, approaches) if self.closure else ([], [])
        self.original: dict[str, list[str]] = {}
        self.speeds: dict[str, float] = {}

    def step(self, sim_time: float) -> str | None:
        """Bu adımda olan olayı uygular; olay olduysa açıklamasını döner."""
        if not self.closure:
            return None
        if sim_time == self.closure["start_s"]:
            for ln in self.lanes:
                self.original[ln] = list(self.traci.lane.getAllowed(ln))
                self.traci.lane.setDisallowed(ln, [self.vclass])
            msg = f"şerit kapandı: {', '.join(self.lanes)}"
            if self.closure.get("speed_kmh"):
                for ln in self.open_lanes:
                    self.speeds[ln] = self.traci.lane.getMaxSpeed(ln)
                    self.traci.lane.setMaxSpeed(ln, self.closure["speed_kmh"] / 3.6)
                msg += f"; {', '.join(self.open_lanes)} hız sınırı {self.closure['speed_kmh']} km/s"
            return msg
        if sim_time == self.closure["end_s"]:
            for ln in self.lanes:
                self.traci.lane.setAllowed(ln, self.original.get(ln, []))
            for ln, v in self.speeds.items():
                self.traci.lane.setMaxSpeed(ln, v)
            return f"yol çalışması bitti: {', '.join(self.lanes)} açıldı"
        return None
