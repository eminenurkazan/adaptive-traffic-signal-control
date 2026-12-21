"""Karar servisi: traffic.metrics -> eşik kuralları -> signal.commands.

Spark bir pencerenin kol kayıtlarını ve kavşak toplamını (approach = "ALL") aynı anda yazar,
ama Kafka'da sıraları garanti değildir. Servis bu yüzden kayıtları (run_id, kavşak, pencere)
için biriktirir; kavşağın tüm kolları ve ALL kaydı gelince pencereyi değerlendirir. Aynı
kavşağın daha yeni bir penceresi gelirse eksik kalan eski pencereler de değerlendirilir.

Sadece adaptif koşulara komut gönderir: koşu kimliği <senaryo>_<mod>_seed<n> biçimindedir
(docs/contracts.md); mod "adaptive" değilse pencereler yok sayılır. Böylece sabit zamanlı
koşular da aynı veri hattından geçer ama planları hiç değişmez.

Ayarlar (.env): KAFKA_BOOTSTRAP, TOPIC_METRICS, TOPIC_COMMANDS, THRESHOLDS_FILE, NETWORK_FILE
"""
from __future__ import annotations

import json
import os
import signal
import sys
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from logic import Approach, DecisionEngine, Thresholds  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
ALL = "ALL"


def log(msg: str) -> None:
    print(f"[decision] {msg}", flush=True)


def run_mode(run_id: str) -> str | None:
    parts = run_id.split("_")
    return parts[1] if len(parts) >= 3 else None


class WindowBuffer:
    """Pencere kayıtlarını biriktirir; tamamlanan pencereleri sırayla verir."""

    def __init__(self, expected: dict[str, set[str]]):
        self.expected = expected  # kavşak -> kol adları
        self.pending: dict[tuple[str, str, int], dict] = {}
        self.done: dict[tuple[str, str], int] = {}  # (run, kavşak) -> değerlendirilen son pencere

    def add(self, rec: dict) -> list[tuple[str, str, int, dict]]:
        run, tls, end = rec["run_id"], rec["tls_id"], int(rec["window_end_ms"])
        if end <= self.done.get((run, tls), -1):
            return []  # zaten değerlendirilmiş pencereye geç gelen kayıt
        w = self.pending.setdefault((run, tls, end), {"approaches": {}, "all": None})
        if rec["approach"] == ALL:
            w["all"] = rec
        else:
            w["approaches"][rec["approach"]] = rec
        ready = []
        for key in sorted(k for k in self.pending if k[0] == run and k[1] == tls):
            win = self.pending[key]
            complete = win["all"] is not None and self.expected.get(tls, set()) <= set(win["approaches"])
            if complete or key[2] < end:  # tam ya da daha yeni pencere geldi
                if win["approaches"]:
                    ready.append((run, tls, key[2], self.pending.pop(key)))
                else:
                    self.pending.pop(key)
                self.done[(run, tls)] = key[2]
            else:
                break
        return ready


def main() -> None:
    from kafka import KafkaConsumer, KafkaProducer
    from kafka.errors import KafkaError

    e = os.environ.get
    bootstrap = e("KAFKA_BOOTSTRAP") or e("KAFKA_BOOTSTRAP_INTERNAL", "kafka:9092")
    topic_in, topic_out = e("TOPIC_METRICS", "traffic.metrics"), e("TOPIC_COMMANDS", "signal.commands")
    thr = Thresholds(yaml.safe_load((ROOT / e("THRESHOLDS_FILE", "config/thresholds.yaml")).read_text(encoding="utf-8")))
    net_cfg = yaml.safe_load((ROOT / e("NETWORK_FILE", "config/network.yaml")).read_text(encoding="utf-8"))
    ap_file = ROOT / net_cfg["approaches"]["approaches_file"]
    if not ap_file.exists():
        sys.exit(f"Yaklaşım dosyası yok: {ap_file.relative_to(ROOT)}. Önce: python scripts/build_network.py")
    approaches = json.loads(ap_file.read_text(encoding="utf-8"))
    is_main = {name: a["main_road"] for k in approaches.values() for name, a in k["approaches"].items()}
    buffer = WindowBuffer({kid: set(k["approaches"]) for kid, k in approaches.items()})
    engine = DecisionEngine(thr)

    for i in range(30):
        try:
            consumer = KafkaConsumer(topic_in, bootstrap_servers=bootstrap, group_id="decision-service",
                                     auto_offset_reset="latest", enable_auto_commit=True,
                                     value_deserializer=lambda b: json.loads(b))
            producer = KafkaProducer(bootstrap_servers=bootstrap, acks=1, key_serializer=str.encode,
                                     value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode())
            break
        except (KafkaError, OSError):
            log(f"Kafka bekleniyor ({bootstrap}) {i + 1}/30...")
            time.sleep(2)
    else:
        sys.exit(f"Kafka'ya bağlanılamadı: {bootstrap}")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    log(f"{topic_in} -> {topic_out} | ardışık {thr.consecutive} pencere, en kısa aralık "
        f"{thr.min_interval_ms // 1000} s, histerezis {thr.exit_ratio}")

    skipped: set[str] = set()
    try:
        for msg in consumer:
            rec = msg.value
            mode = run_mode(rec.get("run_id", ""))
            if mode != "adaptive":
                if rec.get("run_id") not in skipped:
                    skipped.add(rec.get("run_id"))
                    log(f"{rec.get('run_id')}: mod '{mode}' adaptif değil, komut gönderilmeyecek")
                continue
            for run, tls, end, win in buffer.add(rec):
                aps = [Approach(n, is_main.get(n, True), r["avg_queue"], r["avg_occupancy"])
                       for n, r in win["approaches"].items() if n in is_main]
                src = max(r["max_produced_at_ms"] for r in [*win["approaches"].values(), *([win["all"]] if win["all"] else [])])
                level, cmd = engine.on_window(run, tls, end, aps, src, int(time.time() * 1000))
                if cmd:
                    producer.send(topic_out, key=tls, value=cmd)
                    producer.flush()
                    log(f"{run} {tls}: {cmd['previous_program_id']} -> {cmd['program_id']} ({level}) {cmd['reason']}")
    finally:
        producer.close()
        consumer.close()


if __name__ == "__main__":
    main()
