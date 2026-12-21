"""Eşik tabanlı karar mantığı (Kafka'dan bağımsız; testler doğrudan bunu dener).

Her pencere için:
  1. Her kolun seviyesi (LOW / MEDIUM / HIGH) eşiklerden ve histerezisten bulunur.
  2. Kavşağın seviyesi = kollarının en yüksek seviyesi.
  3. Hedef plan: ana yol ve/veya yan yol kolu HIGH mı? -> P1 / P2 / P3. Hiçbiri HIGH değilse
     varsayılan plana (P0) ancak o anki planın öncelik verdiği kollar LOW'a inince dönülür
     (plan histerezisi: öncelikli plan işe yarayıp kuyruğu azaltınca hemen geri dönülmesin).
  4. Hedef, `consecutive_windows` pencere üst üste aynıysa ve son değişiklikten bu yana
     `min_control_interval_s` geçtiyse plan değişir ve bir komut üretilir.
Ayarlar: config/thresholds.yaml.
"""
from __future__ import annotations

from dataclasses import dataclass, field

LEVELS = ("LOW", "MEDIUM", "HIGH")


@dataclass
class Approach:
    """Bir kolun bir penceredeki ölçümü (traffic.metrics kaydı)."""
    name: str
    main_road: bool
    avg_queue: float
    avg_occupancy: float


@dataclass
class IntersectionState:
    plan: str
    candidate: str | None = None
    streak: int = 0
    last_change_ms: int | None = None
    levels: dict[str, str] = field(default_factory=dict)  # kol -> son seviye (histerezis için)


class Thresholds:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.exit_ratio = cfg["hysteresis"]["exit_ratio"]
        self.consecutive = cfg["consecutive_windows"]
        self.min_interval_ms = cfg["min_control_interval_s"] * 1000
        self.plans = cfg["plans"]

    def for_approach(self, tls_id: str, main_road: bool) -> dict:
        """Önce kavşağa özgü eşik, yoksa yol tipinin varsayılanı."""
        base = dict(self.cfg["levels"] if main_road else self.cfg["side_road_levels"])
        own = (self.cfg.get("intersections") or {}).get(tls_id, {}).get("main" if main_road else "side", {})
        base.update(own)
        return base


def approach_level(a: Approach, thr: dict, previous: str | None, exit_ratio: float) -> str:
    q, occ = a.avg_queue or 0.0, a.avg_occupancy or 0.0
    if q >= thr["q_high"] or occ >= thr["occ_high"]:
        return "HIGH"
    if previous == "HIGH" and (q >= thr["q_high"] * exit_ratio or occ >= thr["occ_high"] * exit_ratio):
        return "HIGH"  # histerezis: eşiğin biraz altına inmek HIGH'tan çıkarmaz
    if q >= thr["q_med"]:
        return "MEDIUM"
    return "LOW"


class DecisionEngine:
    def __init__(self, thresholds: Thresholds):
        self.t = thresholds
        self.state: dict[tuple[str, str], IntersectionState] = {}

    def on_window(self, run_id: str, tls_id: str, window_end_ms: int, approaches: list[Approach],
                  source_produced_at_ms: int, now_ms: int) -> tuple[str, dict | None]:
        """Bir kavşağın bir penceresini değerlendirir. (kavşak seviyesi, komut ya da None) döner."""
        st = self.state.setdefault((run_id, tls_id), IntersectionState(plan=self.t.plans["default"]))
        levels, why = {}, {}
        for a in approaches:
            thr = self.t.for_approach(tls_id, a.main_road)
            levels[a.name] = approach_level(a, thr, st.levels.get(a.name), self.t.exit_ratio)
            if levels[a.name] == "HIGH":
                if (a.avg_queue or 0) >= thr["q_high"] or (a.avg_occupancy or 0) >= thr["occ_high"]:
                    why[a.name] = f"{a.name} HIGH (avg_queue={a.avg_queue:.1f}, eşik {thr['q_high']:g})"
                else:  # eşiğin altında ama histerezis yüzünden hâlâ HIGH
                    why[a.name] = (f"{a.name} HIGH sürüyor (avg_queue={a.avg_queue:.1f}, histerezis çıkışı "
                                   f"{thr['q_high'] * self.t.exit_ratio:.1f})")
        st.levels = levels
        level = max(levels.values(), key=LEVELS.index, default="LOW")

        main_high = any(levels[a.name] == "HIGH" for a in approaches if a.main_road)
        side_high = any(levels[a.name] == "HIGH" for a in approaches if not a.main_road)
        if main_high or side_high:
            target = self.t.plans["both_high" if main_high and side_high else
                                  "main_road_high" if main_high else "side_road_high"]
        else:
            # öncelik verilen kollar (P1: ana yol, P2: yan yol, P3: hepsi) hâlâ LOW değilse planı koru
            group = {self.t.plans["main_road_high"]: {True}, self.t.plans["side_road_high"]: {False},
                     self.t.plans["both_high"]: {True, False}}.get(st.plan, set())
            busy = [a.name for a in approaches if a.main_road in group and levels[a.name] != "LOW"]
            target = st.plan if busy else self.t.plans["default"]

        if target == st.candidate:
            st.streak += 1
        else:
            st.candidate, st.streak = target, 1

        if target == st.plan or st.streak < self.t.consecutive:
            return level, None
        if st.last_change_ms is not None and window_end_ms - st.last_change_ms < self.t.min_interval_ms:
            return level, None  # en kısa kontrol aralığı dolmadı

        reason = (f"{st.streak} ardışık pencere: " + "; ".join(why.values())) if why else \
                 f"{st.streak} ardışık pencerede HIGH kol yok"
        command = {
            "run_id": run_id, "tls_id": tls_id, "program_id": target, "previous_program_id": st.plan,
            "level": level, "reason": reason, "window_end_ms": window_end_ms,
            "source_produced_at_ms": source_produced_at_ms, "decided_at_ms": now_ms,
        }
        st.plan, st.last_change_ms = target, window_end_ms
        return level, command
