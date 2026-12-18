"""Kavşak yaklaşımlarını (kavşağa giren kolları) SUMO ağından çıkarır.

Bir yaklaşım: ışığın kontrol ettiği bir giriş kenarı + aynı yol boyunca geriye doğru, toplam
`detect_length_m` metreye ulaşana kadar eklenen kenarlar. Kısa bağlantı kenarlarında (ayrık şeritli
kavşaklarda 0,1 m olabiliyor) kuyruk ancak böyle ölçülebilir. Geriye yürüme başka bir ışıklı kavşağa
gelince durur. Ölçüm kenar bazında olduğundan son kenar uzunsa yaklaşım detect_length_m'den uzun olur.

Yaklaşım adı, kolun pusula yönüdür (aracın GELDİĞİ taraf, durma çizgisinden 30 m geriye bakılarak): K2_NW ...
Aynı yöne düşen giriş kenarları tek yaklaşımda birleşir.

Çıktı (scripts/build_network.py bunu config/network.yaml -> approaches.approaches_file'a yazar):
    {"K2": {"tls_id": "...", "approaches": {"K2_NW": {"lanes": [...], "main_road": true,
                                                     "bearing_deg": 302, "edges": [...]}}}}
"""
from __future__ import annotations

import math

COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


def compass(bearing_deg: float) -> str:
    return COMPASS[int(((bearing_deg % 360) + 22.5) // 45) % 8]


def _is_signalized(node) -> bool:
    return "traffic_light" in node.getType()


def _upstream(edge, detect_m: float) -> list:
    """Giriş kenarından geriye doğru tek bir yol zinciri (en fazla detect_m, ışıklı düğümde durur).

    Her adımda aynı isimli yol, yoksa en çok şeritli yol seçilir; yan sokaklar yaklaşıma katılmaz.
    """
    chain, dist, e = [edge], edge.getLength(), edge
    while dist < detect_m and not _is_signalized(e.getFromNode()):
        preds = [p for p in e.getIncoming() if p not in chain and p.getFromNode() != e.getToNode()]
        if not preds:
            break
        e = max(preds, key=lambda p: (bool(e.getName()) and p.getName() == e.getName(),
                                      p.getLaneNumber(), p.getLength()))
        chain.append(e)
        dist += e.getLength()
    return chain


def _bearing(chain, probe_m: float = 30.0) -> float:
    """Durma çizgisinden geriye probe_m metredeki noktanın yönü (0 = kuzey, saat yönünde)."""
    pts = []
    for e in chain:  # zincir aşağıdan yukarıya; her kenarın şekli ters çevrilir
        pts.extend(reversed(e.getShape()))
    x0, y0 = pts[0]
    walked, (px, py) = 0.0, pts[0]
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        seg = math.hypot(bx - ax, by - ay)
        px, py = bx, by
        walked += seg
        if walked >= probe_m:
            break
    return math.degrees(math.atan2(px - x0, py - y0)) % 360


def build_approaches(net, tls_ids: dict[str, str], main_road_name: str | None,
                     detect_m: float, vclass: str = "passenger") -> dict:
    """tls_ids: {"K1": "<sumo tls id>", ...}"""
    result = {}
    for kid, tls_id in tls_ids.items():
        tls = net.getTLS(tls_id)
        conns = tls.getConnections()
        own_nodes = {c[0].getEdge().getToNode() for c in conns}

        groups: dict[str, dict] = {}
        claimed: set[str] = set()
        entry_edges = []
        for in_lane, _, _ in conns:
            e = in_lane.getEdge()
            # aynı TLS'in iki düğümü arasındaki iç kenarlar ayrı yaklaşım değildir
            if e not in entry_edges and e.getFromNode() not in own_nodes:
                entry_edges.append(e)

        for entry in entry_edges:
            edges = _upstream(entry, detect_m)
            bearing = _bearing(edges)
            name = f"{kid}_{compass(bearing)}"
            g = groups.setdefault(name, {"lanes": [], "main_road": False, "bearing_deg": round(bearing),
                                         "edges": []})
            # OSM'de ilk parçanın adı boş olabiliyor; zincirde ana yol varsa kol ana yoldur
            g["main_road"] |= bool(main_road_name) and any(e.getName() == main_road_name for e in edges)
            for e in edges:
                g["edges"].append(e.getID())
                for lane in e.getLanes():
                    if lane.allows(vclass) and lane.getID() not in claimed:
                        claimed.add(lane.getID())
                        g["lanes"].append(lane.getID())
        result[kid] = {"tls_id": tls_id, "approaches": dict(sorted(groups.items()))}
    return result
