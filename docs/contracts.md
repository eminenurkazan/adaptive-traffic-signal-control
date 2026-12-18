# Servisler Arası Sözleşme (Kafka Topic'leri ve Mesaj Formatları)

Bu dosya servislerin birbirine ne gönderdiğini tanımlar. **Bir alanı değiştirmeden önce ekibe haber verin**;
üretici ve tüketici aynı anda güncellenmelidir.

## Genel kurallar

| Kural | Değer |
|---|---|
| Format | JSON, UTF-8, alan adları `snake_case` |
| Zaman damgası (duvar saati) | Unix epoch **milisaniye**, `*_ms` ile biter (`produced_at_ms`) |
| Simülasyon zamanı | `sim_time`, **saniye** (float) |
| Olay zamanı (Spark için) | `event_time_ms = run_start_ms + sim_time * 1000` |
| Birimler | süre: s · hız: m/s · uzunluk: m · doluluk: 0–1 arası oran |
| Mesaj anahtarı (key) | `tls_id` → aynı kavşağın mesajları aynı partition'a gider, sıra korunur |

## Kimlikler

| Ne | Biçim | Örnek |
|---|---|---|
| Kavşak | `K1`, `K2`, `K3` (SUMO TLS kimliği ile eşleşmesi `config/network.yaml` içinde) | `K2` |
| Yaklaşım listesi | Hangi şeritlerin hangi yaklaşıma ait olduğu ve ana yol / yan yol bilgisi: `sumo/net/approaches.json` (`scripts/build_network.py` üretir) | `K2_NW`: ana yol |
| Yaklaşım (kavşağa giren kol) | `<kavşak>_<pusula yönü>` (N, NE, E, SE, S, SW, W, NW); yön, aracın **geldiği** taraftır | `K2_NW` |
| Sinyal planı | `P0` sabit · `P1` ana yön öncelikli · `P2` yan yol öncelikli · `P3` uzun döngü | `P1` |
| Senaryo | `S1` normal · `S2` talep artışı · `S3` kapasite azalması | `S2` |
| Kontrol modu | `fixed` · `adaptive` (· ekstra: `actuated`; geliştirme için sahte veri: `mock`) | `adaptive` |
| Koşu kimliği | `<senaryo>_<mod>_seed<n>` | `S2_adaptive_seed1` |

## Topic'ler

| Topic | Üretici → Tüketici | Sıklık |
|---|---|---|
| `traffic.raw` | sumo_bridge → spark_job | Her simülasyon saniyesinde, her yaklaşım için 1 mesaj |
| `traffic.metrics` | spark_job → decision_service, ClickHouse | Her pencere kapanışında, her yaklaşım için 1 mesaj + her kavşak için 1 toplam mesajı (`approach = "ALL"`) |
| `signal.commands` | decision_service → sumo_bridge, ClickHouse | Sadece plan değişikliği kararı verildiğinde |
| `signal.applied` | sumo_bridge → ClickHouse | Her uygulanan komut için 1 mesaj |

Topic adları kodda sabit yazılmaz; `.env` içindeki `TOPIC_*` değişkenlerinden okunur.

### `traffic.raw`

```json
{
  "run_id": "S2_adaptive_seed1",
  "scenario": "S2",
  "control_mode": "adaptive",
  "tls_id": "K2",
  "approach": "K2_NW",
  "sim_time": 312.0,
  "event_time_ms": 1766000312000,
  "produced_at_ms": 1766000062417,
  "active_program": "P0",
  "queue_len": 7,
  "waiting_time": 45.2,
  "mean_speed": 3.1,
  "occupancy": 0.42,
  "veh_count": 9
}
```

| Alan | Açıklama | SUMO kaynağı (TraCI) |
|---|---|---|
| `queue_len` | Yaklaşımdaki duran araç sayısı (hız < 0,1 m/s) | `lane.getLastStepHaltingNumber` toplamı |
| `waiting_time` | Yaklaşımdaki araçların toplam bekleme süresi (s) | `lane.getWaitingTime` toplamı |
| `mean_speed` | Ortalama hız (m/s); yaklaşımda araç yoksa `null` | `lane.getLastStepMeanSpeed`, araç sayısına göre ağırlıklı ortalama |
| `occupancy` | Doluluk oranı (0–1) | `lane.getLastStepOccupancy` (SUMO 1.28'de zaten 0–1), şerit uzunluğuna göre ağırlıklı ortalama |
| `veh_count` | Yaklaşımdaki araç sayısı | `lane.getLastStepVehicleNumber` toplamı |
| `active_program` | O anda kavşakta çalışan plan | `trafficlight.getProgram` (P0–P3 planları eklenene kadar netconvert'in `0` programı) |

### `traffic.metrics`

```json
{
  "run_id": "S2_adaptive_seed1",
  "tls_id": "K2",
  "approach": "K2_NW",
  "window_start_ms": 1766000300000,
  "window_end_ms": 1766000315000,
  "avg_queue": 8.4,
  "avg_wait": 52.1,
  "avg_speed": 2.7,
  "avg_occupancy": 0.47,
  "sample_count": 15,
  "max_produced_at_ms": 1766000065410,
  "emitted_at_ms": 1766000065980
}
```

Pencere: `WINDOW_SECONDS` (varsayılan 15 s), olay zamanına (`event_time_ms`) göre, watermark `WATERMARK_SECONDS`.

Spark her pencere için iki tür kayıt üretir. İkisi de aynı topic'e, aynı alanlarla yazılır:

| Kayıt | `approach` | Kimin işine yarar |
|---|---|---|
| Yaklaşım kaydı | `K2_NW`, `K2_SE` … | Karar servisi: hangi kolun yoğun olduğunu bulur (ana yön mü, yan yol mu → P1/P2/P3) |
| Kavşak toplamı | `ALL` | Kavşağın genel yoğunluk seviyesi (LOW/MEDIUM/HIGH), Grafana kavşak panelleri, deney analizi |

Kavşak toplamındaki (`approach = "ALL"`) alanlar, aynı penceredeki o kavşağa ait kayıtlardan şöyle hesaplanır:

| Alan | Hesap |
|---|---|
| `avg_queue` | Yaklaşımların `avg_queue` **toplamı** (kavşakta bekleyen toplam araç) |
| `avg_wait` | Yaklaşımların `avg_wait` **toplamı** |
| `avg_speed` | Penceredeki ham kayıtlardan, araç sayısına (`veh_count`) göre ağırlıklı ortalama; hiç araç yoksa `null` |
| `avg_occupancy` | Yaklaşımların `avg_occupancy` düz ortalaması |
| `sample_count` | Yaklaşımların `sample_count` toplamı |
| `max_produced_at_ms` | Yaklaşımların en büyüğü (gecikme ölçümü bozulmasın diye) |

```json
{
  "run_id": "S2_adaptive_seed1",
  "tls_id": "K2",
  "approach": "ALL",
  "window_start_ms": 1766000300000,
  "window_end_ms": 1766000315000,
  "avg_queue": 19.6,
  "avg_wait": 131.8,
  "avg_speed": 3.4,
  "avg_occupancy": 0.38,
  "sample_count": 45,
  "max_produced_at_ms": 1766000065410,
  "emitted_at_ms": 1766000065990
}
```

Tüketiciler bu iki kaydı `approach` alanına bakarak ayırır. Yaklaşım ortalaması hesaplayan sorgularda
`approach != 'ALL'` filtresi unutulmamalıdır; yoksa toplam iki kez sayılır.

### `signal.commands`

```json
{
  "run_id": "S2_adaptive_seed1",
  "tls_id": "K2",
  "program_id": "P1",
  "previous_program_id": "P0",
  "level": "HIGH",
  "reason": "K2_NW 3 ardışık pencerede HIGH (avg_queue=12.3 >= 10.0)",
  "window_end_ms": 1766000315000,
  "source_produced_at_ms": 1766000065410,
  "decided_at_ms": 1766000066120
}
```

### `signal.applied`

`signal.commands` mesajının tüm alanları + şunlar:

```json
{
  "applied_at_ms": 1766000066305,
  "applied_sim_time": 318.0
}
```

## Gecikme ölçümü

| Ölçüm | Formül |
|---|---|
| **Uçtan uca gecikme** | `applied_at_ms − source_produced_at_ms` |
| Spark işleme gecikmesi | `emitted_at_ms − max_produced_at_ms` |
| Karar gecikmesi | `decided_at_ms − emitted_at_ms` (metrics mesajından) |
| Uygulama gecikmesi | `applied_at_ms − decided_at_ms` |
