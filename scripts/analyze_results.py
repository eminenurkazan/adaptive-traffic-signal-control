"""Deney analizi: sabit zamanlı ve adaptif koşuların karşılaştırması.

Girdiler (koşular bittikten sonra):
  sumo/out/<run_id>/tripinfo.xml       araç başına bekleme, yolculuk süresi, durma, CO2
  sumo/out/<run_id>/run_meta.json      koşu başlangıcı, hız katsayısı, uygulanan komut sayısı
  experiments/results/raw/<run_id>_metrics.csv   Spark'ın 15 s pencereleri (ClickHouse dışa aktarımı)
  experiments/results/system_metrics.csv         veri hattı ölçümleri (scripts/run_adaptive.py)

Çıktılar (experiments/results/):
  run_metrics.csv          koşu başına metrikler (18 satır)
  comparison.csv           senaryo x metrik: sabit / adaptif ortalama ± std, % iyileşme, kazanılan seed sayısı
  intersection_queue.csv   senaryo x kavşak: ortalama kuyruk, sabit / adaptif
  results.md               rapora konacak tablolar
  figures/*.png            grafikler

Kullanım:
  docker compose run --rm sumo python scripts/analyze_results.py
  docker compose run --rm sumo python scripts/analyze_results.py --out-dir /yol/sumo_out --windows-dir /yol/pencereler

Notlar:
  - Araç metrikleri tüm araçları kapsar; koşu sonunda yolda kalanlar da tripinfo'ya yazılır
    (sumo/izmit.sumocfg: tripinfo-output.write-unfinished). Aynı seed'de iki mod aynı araçları içerir.
  - Kuyruk metrikleri ısınma (warmup_s) sonrası pencerelerden hesaplanır.
  - İyileşme % = (sabit - adaptif) / sabit x 100; metrik "büyük daha iyi" ise işaret çevrilir.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "experiments" / "results"

# ad, başlık, birim, büyük değer daha mı iyi
METRICS = [
    ("avg_wait_s", "Ort. bekleme süresi", "s", False),
    ("avg_travel_s", "Ort. yolculuk süresi", "s", False),
    ("avg_time_loss_s", "Ort. zaman kaybı", "s", False),
    ("avg_stops", "Ort. durma sayısı", "adet", False),
    ("avg_speed_kmh", "Ort. hız", "km/s", True),
    ("avg_queue", "Ort. kuyruk (3 kavşak toplamı)", "araç", False),
    ("max_queue", "En büyük kuyruk (3 kavşak toplamı)", "araç", False),
    ("co2_g_per_veh", "Araç başına CO2", "g", False),
    ("finished", "Tamamlanan yolculuk", "araç", True),
]


# ---------------------------------------------------------------- okuma

def trip_metrics(tripinfo: Path) -> dict:
    """tripinfo.xml -> araç metrikleri (tamamlanmayan araçlar dahil)."""
    n = finished = 0
    wait = travel = loss = stops = co2_mg = dist = 0.0
    for _, el in ET.iterparse(tripinfo, events=("end",)):
        if el.tag != "tripinfo":
            continue
        n += 1
        if float(el.get("arrival", "-1")) >= 0:
            finished += 1
        wait += float(el.get("waitingTime", 0))
        travel += float(el.get("duration", 0))
        loss += float(el.get("timeLoss", 0))
        stops += float(el.get("waitingCount", 0))
        dist += float(el.get("routeLength", 0))
        em = el.find("emissions")
        if em is not None:
            co2_mg += float(em.get("CO2_abs", 0))
        el.clear()
    if n == 0:
        raise ValueError(f"{tripinfo}: hiç araç yok")
    return {
        "vehicles": n, "finished": finished, "unfinished": n - finished,
        "avg_wait_s": wait / n, "avg_travel_s": travel / n, "avg_time_loss_s": loss / n,
        "avg_stops": stops / n,
        # toplam yol / toplam süre (yolda kalan araçların o ana kadarki yolu dahil)
        "avg_speed_kmh": dist / travel * 3.6 if travel else 0.0,
        "co2_g_per_veh": co2_mg / 1000 / n, "co2_kg_total": co2_mg / 1e6,
    }


def read_windows(path: Path, run_start_ms: int) -> list[dict]:
    """Spark pencere CSV'si -> kavşak toplamı (ALL) kayıtları, simülasyon saniyesiyle.

    Olay zamanı simülasyon zamanından türetilir (contracts.md: event_time_ms = run_start_ms + sim_time x 1000);
    bu yüzden koşu hızından (sim_speed) bağımsızdır.
    """
    rows = []
    with path.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r["approach"] != "ALL":
                continue
            rows.append({
                "tls_id": r["tls_id"],
                "t_s": (int(r["window_end_ms"]) - run_start_ms) / 1000,
                "avg_queue": float(r["avg_queue"]) if r["avg_queue"] not in ("", "\\N") else 0.0,
            })
    return rows


def queue_metrics(windows: list[dict], warmup_s: float) -> dict:
    """Isınma sonrası: kavşak başına ortalama kuyruk, 3 kavşak toplamının ortalaması ve en büyüğü."""
    after = [w for w in windows if w["t_s"] > warmup_s]
    per_tls: dict[str, list[float]] = {}
    per_t: dict[float, float] = {}
    for w in after:
        per_tls.setdefault(w["tls_id"], []).append(w["avg_queue"])
        key = round(w["t_s"] / 5) * 5          # aynı pencerenin kavşak kayıtlarını birleştir
        per_t[key] = per_t.get(key, 0.0) + w["avg_queue"]
    totals = list(per_t.values()) or [0.0]
    out = {"avg_queue": statistics.fmean(totals), "max_queue": max(totals)}
    for tls, qs in sorted(per_tls.items()):
        out[f"queue_{tls}"] = statistics.fmean(qs)
    return out


def read_system(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as f:
        return {r["run_id"]: r for r in csv.DictReader(f)}


# ---------------------------------------------------------------- hesap

def improvement(fixed: float, adaptive: float, higher_is_better: bool) -> float | None:
    if fixed == 0:
        return None
    pct = (fixed - adaptive) / abs(fixed) * 100
    return -pct if higher_is_better else pct


def compare(runs: list[dict], scenarios: list[str]) -> list[dict]:
    """Senaryo x metrik karşılaştırması (seed ortalaması, std, eşleştirilmiş seed kazancı)."""
    rows = []
    for sc in scenarios:
        fixed = {r["seed"]: r for r in runs if r["scenario"] == sc and r["mode"] == "fixed"}
        adapt = {r["seed"]: r for r in runs if r["scenario"] == sc and r["mode"] == "adaptive"}
        seeds = sorted(set(fixed) & set(adapt))
        if not seeds:
            continue
        for key, title, unit, hib in METRICS:
            f = [fixed[s][key] for s in seeds if fixed[s].get(key) is not None]
            a = [adapt[s][key] for s in seeds if adapt[s].get(key) is not None]
            if len(f) != len(seeds) or len(a) != len(seeds):
                continue
            wins = sum((y > x) if hib else (y < x) for x, y in zip(f, a))
            fm, am = statistics.fmean(f), statistics.fmean(a)
            per_seed = [improvement(x, y, hib) for x, y in zip(f, a)]
            per_seed = [p for p in per_seed if p is not None]
            rows.append({
                "scenario": sc, "metric": key, "title": title, "unit": unit,
                "fixed_mean": fm, "fixed_std": statistics.stdev(f) if len(f) > 1 else 0.0,
                "adaptive_mean": am, "adaptive_std": statistics.stdev(a) if len(a) > 1 else 0.0,
                "improvement_pct": improvement(fm, am, hib),
                "seed_improvement_min": min(per_seed) if per_seed else None,
                "seed_improvement_max": max(per_seed) if per_seed else None,
                "adaptive_wins": wins, "seeds": len(seeds),
            })
    return rows


def intersection_rows(runs: list[dict], scenarios: list[str]) -> list[dict]:
    rows = []
    tls_ids = sorted({k[6:] for r in runs for k in r if k.startswith("queue_")})
    for sc in scenarios:
        for tls in tls_ids:
            vals = {m: [r[f"queue_{tls}"] for r in runs
                        if r["scenario"] == sc and r["mode"] == m and f"queue_{tls}" in r]
                    for m in ("fixed", "adaptive")}
            if not vals["fixed"] or not vals["adaptive"]:
                continue
            f, a = statistics.fmean(vals["fixed"]), statistics.fmean(vals["adaptive"])
            rows.append({"scenario": sc, "tls_id": tls, "fixed_avg_queue": f, "adaptive_avg_queue": a,
                         "improvement_pct": improvement(f, a, False)})
    return rows


# ---------------------------------------------------------------- yazma

def fmt(x, nd=1):
    if x is None or x == "":
        return "–"
    if isinstance(x, str):
        return x
    return f"{x:,.{nd}f}".replace(",", " ").replace(".", ",")


def pct(x, nd=1):
    """Türkçe yüzde yazımı: %12,5 / −%3,1."""
    if x is None:
        return "–"
    return ("−" if x < 0 else "") + "%" + fmt(abs(x), nd)


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()})


def markdown(runs, comp, inter, scenarios, names, system) -> str:
    out = ["# Deney sonuçları: sabit zamanlı (P0) ve adaptif kontrol", "",
           "`scripts/analyze_results.py` ile üretilmiştir; elle düzenlemeyin.", "",
           f"Koşular: {len(runs)} ({len({r['seed'] for r in runs})} seed × {len(scenarios)} senaryo × 2 mod). "
           "Değerler seed ortalaması ± standart sapma. İyileşme = (sabit − adaptif) / sabit; "
           "\"Kazanılan seed\" adaptifin sabitten iyi olduğu seed sayısıdır.", ""]
    for sc in scenarios:
        rows = [c for c in comp if c["scenario"] == sc]
        if not rows:
            continue
        out += [f"## {sc}: {names.get(sc, '')}", "",
                "| Metrik | Sabit | Adaptif | İyileşme | Seed aralığı | Kazanılan seed |",
                "|---|---|---|---|---|---|"]
        for c in rows:
            out.append(f"| {c['title']} ({c['unit']}) | {fmt(c['fixed_mean'])} ± {fmt(c['fixed_std'])} | "
                       f"{fmt(c['adaptive_mean'])} ± {fmt(c['adaptive_std'])} | **{pct(c['improvement_pct'])}** | "
                       f"{pct(c['seed_improvement_min'])} … {pct(c['seed_improvement_max'])} | "
                       f"{c['adaptive_wins']}/{c['seeds']} |")
        out.append("")
    if inter:
        out += ["## Kavşak başına ortalama kuyruk (ısınma sonrası, araç)", "",
                "| Senaryo | Kavşak | Sabit | Adaptif | İyileşme |", "|---|---|---|---|---|"]
        out += [f"| {r['scenario']} | {r['tls_id']} | {fmt(r['fixed_avg_queue'])} | "
                f"{fmt(r['adaptive_avg_queue'])} | {pct(r['improvement_pct'])} |" for r in inter]
        out.append("")
    out += ["## Koşu başına", "",
            "| Koşu | Araç | Tamamlanan | Ort. bekleme (s) | Ort. yolculuk (s) | Durma | Hız (km/s) | CO2 (g/araç) | "
            "Plan değişikliği | Uçtan uca p95 (ms) |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in runs:
        sysm = system.get(r["run_id"], {})
        out.append(f"| {r['run_id']} | {r['vehicles']} | {r['finished']} | {fmt(r['avg_wait_s'])} | "
                   f"{fmt(r['avg_travel_s'])} | {fmt(r['avg_stops'], 2)} | {fmt(r['avg_speed_kmh'])} | "
                   f"{fmt(r.get('co2_g_per_veh'), 0)} | "
                   f"{r.get('commands_applied', '–')} | {sysm.get('e2e_p95_ms') or '–'} |")
    out.append("")
    return "\n".join(out)


# ---------------------------------------------------------------- grafikler

INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
C_FIXED, C_ADAPT, C_3 = "#257de0", "#f47230", "#00b894"   # kategorik sıra: mavi, turuncu, aqua


def _style(plt):
    plt.rcParams.update({
        "font.size": 10, "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "xtick.color": INK2,
        "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRID, "grid.linewidth": 0.8,
        "axes.axisbelow": True, "legend.frameon": False, "figure.dpi": 150, "savefig.bbox": "tight",
        "text.color": INK, "axes.titlecolor": INK, "axes.titlesize": 11,
    })


def plot_wait(plt, runs, comp, scenarios, path):
    fig, ax = plt.subplots(figsize=(7, 4))
    w = 0.36
    for i, sc in enumerate(scenarios):
        c = next((c for c in comp if c["scenario"] == sc and c["metric"] == "avg_wait_s"), None)
        if c is None:
            continue
        for j, (mode, color, mean) in enumerate((("fixed", C_FIXED, c["fixed_mean"]),
                                                 ("adaptive", C_ADAPT, c["adaptive_mean"]))):
            x = i + (j - 0.5) * (w + 0.03)
            std = c["fixed_std"] if mode == "fixed" else c["adaptive_std"]
            ax.bar(x, mean, w, color=color, label=("Sabit zamanlı (P0)" if mode == "fixed" else "Adaptif")
                   if i == 0 else None, zorder=2)
            ax.errorbar(x, mean, yerr=std, color=INK, linewidth=1.2, capsize=5, capthick=1.2, zorder=3)
            pts = [r["avg_wait_s"] for r in runs if r["scenario"] == sc and r["mode"] == mode]
            ax.scatter([x + w * 0.28] * len(pts), pts, s=16, color="white", edgecolor=INK2, linewidth=0.8,
                       zorder=4)
            ax.text(x, mean / 2, fmt(mean), ha="center", va="center", color="white", fontsize=9,
                    fontweight="bold", zorder=4)
        top = max([r["avg_wait_s"] for r in runs if r["scenario"] == sc]
                  + [c["fixed_mean"] + c["fixed_std"], c["adaptive_mean"] + c["adaptive_std"]])
        ax.text(i, top + 3, pct(-c['improvement_pct']), ha="center", color=INK, fontsize=10,
                fontweight="bold")
    ax.set_xticks(range(len(scenarios)), scenarios)
    ax.set_ylabel("Araç başına ortalama bekleme (s)")
    ax.set_title("Ortalama bekleme süresi (çubuk = 3 seed ortalaması ± std, nokta = tek seed)", loc="left")
    ax.set_ylim(0, ax.get_ylim()[1] * 1.08)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.09), ncols=2)
    fig.savefig(path)
    plt.close(fig)


def plot_improvements(plt, comp, scenarios, path):
    keys = [m for m in METRICS if m[0] != "finished"]
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    h = 0.26
    colors = [C_FIXED, C_ADAPT, C_3]
    for j, sc in enumerate(scenarios):
        vals = []
        for key, *_ in keys:
            c = next((c for c in comp if c["scenario"] == sc and c["metric"] == key), None)
            vals.append(c["improvement_pct"] if c and c["improvement_pct"] is not None else 0)
        ys = [i + (j - 1) * (h + 0.02) for i in range(len(keys))]
        ax.barh(ys, vals, h, color=colors[j % 3], label=sc, zorder=2)
        for y, v in zip(ys, vals):
            ax.text(v + (1 if v >= 0 else -1), y, f"{pct(v, 0)}", va="center", fontsize=7.5, color=INK2,
                    ha="left" if v >= 0 else "right")
    ax.set_yticks(range(len(keys)), [m[1] for m in keys])
    ax.invert_yaxis()
    ax.axvline(0, color=AXIS, linewidth=1)
    ax.grid(axis="x", color=GRID)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Adaptifin sabite göre iyileşmesi (%, büyük daha iyi)")
    ax.set_title("Metrik başına iyileşme (3 seed ortalaması)", loc="left")
    ax.legend(loc="lower right", ncols=3)
    fig.savefig(path)
    plt.close(fig)


def plot_queue_timeline(plt, series, scenario, seed, cfg, path):
    """series[(mode)] = ALL pencere kayıtları; kavşak başına küçük çoklu grafik."""
    tls_ids = sorted({w["tls_id"] for rows in series.values() for w in rows})
    fig, axes = plt.subplots(len(tls_ids), 1, figsize=(7.5, 1.9 * len(tls_ids) + 0.6), sharex=True)
    axes = list(axes) if len(tls_ids) > 1 else [axes]
    sc = cfg["scenarios"].get(scenario, {})
    band = sc.get("surge") or sc.get("lane_closure")
    band_label = "talep artışı" if "surge" in sc else "yol çalışması" if "lane_closure" in sc else None
    for ax, tls in zip(axes, tls_ids):
        if band:
            ax.axvspan(band["start_s"], band["end_s"], color="#f2f2f2", zorder=0)
        ax.axvspan(0, cfg.get("warmup_s", 0), color="#fafafa", zorder=0)
        for mode, color, label in (("fixed", C_FIXED, "Sabit (P0)"), ("adaptive", C_ADAPT, "Adaptif")):
            pts = sorted((w["t_s"], w["avg_queue"]) for w in series.get(mode, []) if w["tls_id"] == tls)
            if pts:
                ax.plot(*zip(*pts), color=color, linewidth=1.6, label=label)
        ax.set_ylabel(f"{tls}\nkuyruk (araç)")
        ax.set_ylim(bottom=0)
    if band_label:
        axes[0].text((band["start_s"] + band["end_s"]) / 2, axes[0].get_ylim()[1] * 0.92, band_label,
                     ha="center", va="top", fontsize=8, color=INK2)
    axes[0].text(cfg.get("warmup_s", 0) / 2, axes[0].get_ylim()[1] * 0.92, "ısınma", ha="center", va="top",
                 fontsize=8, color=INK2)
    axes[0].set_title(f"{scenario}, seed {seed}: kavşak kuyruğu (15 s pencere)", loc="left")
    axes[0].legend(loc="lower right", ncols=2, bbox_to_anchor=(1, 1.0))
    axes[-1].set_xlabel("Simülasyon zamanı (s)")
    fig.savefig(path)
    plt.close(fig)


# ---------------------------------------------------------------- ana akış

def run_ids(cfg: dict) -> list[tuple[str, str, int]]:
    return [(sc, mode, seed) for sc in cfg["scenarios"] for mode in ("fixed", "adaptive") for seed in cfg["seeds"]]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--experiments", default=str(ROOT / "config/experiments.yaml"))
    p.add_argument("--out-dir", default=str(ROOT / "sumo/out"), help="koşu klasörleri (tripinfo.xml, run_meta.json)")
    p.add_argument("--windows-dir", default=str(RESULTS / "raw"), help="<run_id>_metrics.csv pencere dosyaları")
    p.add_argument("--system", default=str(RESULTS / "system_metrics.csv"))
    p.add_argument("--results", default=str(RESULTS), help="çıktı klasörü")
    p.add_argument("--timeline-seed", type=int, default=1, help="kuyruk zaman grafiği için seed")
    p.add_argument("--no-plots", action="store_true")
    a = p.parse_args(argv)

    cfg = yaml.safe_load(Path(a.experiments).read_text(encoding="utf-8"))
    out_dir, win_dir, res = Path(a.out_dir), Path(a.windows_dir), Path(a.results)
    scenarios = list(cfg["scenarios"])
    names = {k: v.get("name", "") for k, v in cfg["scenarios"].items()}
    warmup = float(cfg.get("warmup_s", 0))

    runs, missing, windows = [], [], {}
    for sc, mode, seed in run_ids(cfg):
        rid = f"{sc}_{mode}_seed{seed}"
        trip, meta_p = out_dir / rid / "tripinfo.xml", out_dir / rid / "run_meta.json"
        if not trip.exists() or not meta_p.exists():
            missing.append(rid)
            continue
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
        row = {"run_id": rid, "scenario": sc, "mode": mode, "seed": seed, **trip_metrics(trip),
               "commands_applied": meta.get("commands_applied")}
        win = win_dir / f"{rid}_metrics.csv"
        if win.exists():
            windows[rid] = read_windows(win, meta["run_start_ms"])
            row.update(queue_metrics(windows[rid], warmup))
        else:
            print(f"uyarı: {win} yok; kuyruk metrikleri boş")
        runs.append(row)
    if missing:
        print(f"uyarı: {len(missing)} koşunun çıktısı yok: {', '.join(missing)}")
    if not runs:
        print(f"hata: {out_dir} altında koşu bulunamadı", file=sys.stderr)
        return 1

    system = read_system(Path(a.system))
    comp = compare(runs, scenarios)
    inter = intersection_rows(runs, scenarios)
    res.mkdir(parents=True, exist_ok=True)
    write_csv(res / "run_metrics.csv", runs)
    write_csv(res / "comparison.csv", comp)
    write_csv(res / "intersection_queue.csv", inter)
    (res / "results.md").write_text(markdown(runs, comp, inter, scenarios, names, system), encoding="utf-8")

    print(f"{'senaryo':8} {'metrik':18} {'sabit':>8} {'adaptif':>8} {'iyileşme':>9}  kazanılan")
    for c in comp:
        print(f"{c['scenario']:8} {c['metric']:18} {c['fixed_mean']:8.1f} {c['adaptive_mean']:8.1f} "
              f"{c['improvement_pct'] if c['improvement_pct'] is not None else float('nan'):8.1f}%  "
              f"{c['adaptive_wins']}/{c['seeds']}")

    if not a.no_plots:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        _style(plt)
        fig_dir = res / "figures"
        fig_dir.mkdir(exist_ok=True)
        plot_wait(plt, runs, comp, scenarios, fig_dir / "bekleme_suresi.png")
        plot_improvements(plt, comp, scenarios, fig_dir / "iyilesme_metrikler.png")
        for sc in scenarios:
            series = {m: windows.get(f"{sc}_{m}_seed{a.timeline_seed}", []) for m in ("fixed", "adaptive")}
            if any(series.values()):
                plot_queue_timeline(plt, series, sc, a.timeline_seed, cfg, fig_dir / f"kuyruk_{sc}.png")
        print(f"grafikler: {fig_dir}")
    print(f"sonuçlar: {res}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
