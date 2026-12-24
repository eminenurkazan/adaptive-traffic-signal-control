# Gerçek Zamanlı Büyük Veri Tabanlı Adaptif Trafik Sinyal Kontrol Sistemi

İzmit'te (Gazanfer Bilge Bulvarı) birbirine bağlı üç sinyalize kavşağın SUMO ile simüle edildiği,
trafik verisinin Kafka ve Spark Structured Streaming ile gerçek zamanlı işlendiği ve sinyal
planlarının eşik tabanlı bir karar servisiyle uyarlandığı prototip sistem.

Üç senaryoda 18 koşuluk karşılaştırmada adaptif kontrol, sabit zamanlı P0 planına göre ortalama
bekleme süresini %12–31 azalttı. Ayrıntılar ve sınırlılıklar: [proje raporu](docs/rapor/rapor.md) ·
[sonuç tabloları](experiments/results/results.md).

## Mimari

```
OpenStreetMap ──► SUMO ◄──────────────── TraCI (plan değişikliği) ─────────────┐
                   │                                                            │
                   ▼                                                            │
            sumo_bridge ──► Kafka [traffic.raw] ──► Spark Structured Streaming  │
                                                        │ (15 s pencere)        │
                                                        ▼                       │
                                               Kafka [traffic.metrics]          │
                                                 │                │             │
                                                 ▼                ▼             │
                                            ClickHouse    decision_service      │
                                                 │         (eşik + histerezis)  │
                                                 ▼                │             │
                                              Grafana   Kafka [signal.commands] ┘
```

Analiz (Spark) ve kontrol (decision_service) katmanları ayrıdır. Servisler arası mesaj
formatları: [`docs/contracts.md`](docs/contracts.md). Alınan kararlar: [`docs/decisions.md`](docs/decisions.md).

## Klasör yapısı

```
.
├─ docker-compose.yml        Servis orkestrasyonu
├─ .env.example              Altyapı ayarları (kopyalayıp .env yapın)
├─ config/                   Ağ, eşik ve deney ayarları (YAML)
├─ sumo/
│  ├─ osm/                   OpenStreetMap ham verisi
│  ├─ net/                   netconvert çıktısı (üretilir, commit'lenmez)
│  ├─ routes/                Senaryo rota dosyaları
│  └─ tls/                   Sinyal planları (P0–P3)
├─ services/
│  ├─ sumo_bridge/           TraCI → Kafka üreticisi + sinyal komutu uygulayıcı
│  ├─ decision_service/      Eşik tabanlı karar servisi
│  └─ spark_job/             Pencere tabanlı akış analizi
├─ clickhouse/               Tablo tanımları
├─ grafana/provisioning/     Veri kaynağı ve dashboard tanımları
├─ experiments/results/      Sonuç tabloları ve grafikler
├─ scripts/                  Ağ üretimi, deney koşuları ve analiz betikleri
├─ tests/                    Otomatik testler
└─ docs/                     Sözleşmeler, kararlar, diyagramlar, rapor
```

## Gereksinimler

- Docker Desktop (WSL2) — en az 8 GB RAM; 16 GB önerilir (8 GB'ta kayıpsız çalışır, ancak gecikme artar)
- Python 3.12 (yerel analiz betikleri için)
- SUMO kurulumu gerekmez: SUMO 1.28.0 projenin kendi Docker imajında çalışır
  (`docker/sumo/Dockerfile`). Windows'ta "Akıllı Uygulama Denetimi" SUMO programlarını
  engellese bile bu yol çalışır.

## Hızlı başlangıç

```bash
cp .env.example .env
pip install -r requirements-dev.txt

# 1) SUMO imajını derle (ilk seferde ~5 dk)
docker compose --profile tools build sumo

# 2) SUMO ağını OSM verisinden üret, K1-K3 ışıklarını eşleştir, kısa trafik testi yap
docker compose run --rm sumo python scripts/build_network.py --update-config --smoke-test

# 3) Senaryo x seed rota dosyalarını üret (config/experiments.yaml)
docker compose run --rm sumo python scripts/build_routes.py --all

# 4) Veri hattını başlat: Kafka, Spark, karar servisi, ClickHouse, Grafana, Kafka UI
#    (--wait: tüm healthcheck'ler geçene kadar bekler, ilk seferde imaj indirme + Spark derlemesi)
docker compose up -d --wait

# 5) Bir simülasyon koşusu: SUMO ölçümleri traffic.raw'a akar (.env: SCENARIO, SEED, SIM_SPEED)
docker compose --profile sim up sumo-bridge
```

2. adım atlanırsa karar servisi ağ dosyasını bulamaz ve sürekli yeniden başlar; ağ üretilince
kendiliğinden düzelir.

Sadece Kafka gereken hafif kurulum (~1 GB RAM): `docker compose up -d kafka kafka-init`.

| Arayüz | Adres | Not |
|---|---|---|
| Grafana | http://localhost:3000 | Dashboard açılışta gelir; düzenlemek için `admin` / `admin` (`.env`) |
| Kafka UI | http://localhost:8080 | Topic'ler ve mesajlar |
| ClickHouse | http://localhost:8123 | `traffic` veritabanı, kullanıcı `.env`'de (bkz. `clickhouse/README.md`) |

### Deney koşuları

Arka arkaya koşularda Spark job her koşudan önce sıfırlanmalıdır (nedeni: `services/spark_job/README.md`).
Bu betik sıfırlamayı, koşuyu, veri kaybı kontrolünü ve metriklerin dışa aktarımını sırayla yapar:

```bash
python scripts/run_adaptive.py --dry-run      # hangi koşular yapılacak
python scripts/run_adaptive.py --mode fixed   # sabit zamanlı 9 koşu (5x hızda yaklaşık 1 saat)
python scripts/run_adaptive.py                # adaptif 9 koşu (5x hızda yaklaşık 1 saat)
```

Sistem metrikleri `experiments/results/system_metrics.csv` dosyasına yazılır.

### Sonuçların analizi

18 koşu (sabit + adaptif) bittikten sonra karşılaştırma tabloları ve grafikler:

```bash
docker compose run --rm sumo python scripts/analyze_results.py
```

Girdiler: `sumo/out/<koşu>/tripinfo.xml` + `run_meta.json` ve `experiments/results/raw/<koşu>_metrics.csv`.
Çıktılar `experiments/results/` altında: `results.md` (rapor tabloları), `comparison.csv`
(senaryo × metrik, % iyileşme), `run_metrics.csv`, `intersection_queue.csv` ve `figures/*.png`.
Koşu çıktıları başka bir klasördeyse `--out-dir` ve `--windows-dir` ile verilir.

### Eşik kalibrasyonu ve hızlı doğrulama (veri hattı olmadan)

```bash
# Kavşak başına eşikler: S1 sabit koşularından p50 / p90 -> config/thresholds.yaml
docker compose run --rm sumo python scripts/calibrate_thresholds.py
# Aynı ölçüm + karar mantığıyla tüm senaryolarda sabit / adaptif karşılaştırması (~5 dk)
docker compose run --rm sumo python scripts/offline_sim.py --compare
```

### Testler

```bash
python -m pytest tests                        # ayrıntı: tests/README.md
```

## Veri kaynakları ve üçüncü taraf yazılımlar

- Harita verisi: © OpenStreetMap katkıcıları, [ODbL](https://opendatacommons.org/licenses/odbl/) lisansı
- [Eclipse SUMO](https://eclipse.dev/sumo/) — mikroskobik trafik simülasyonu (EPL-2.0 veya GPL-2.0+)
- Apache Kafka, Apache Spark, ClickHouse, Grafana (Docker imajları)
- Python kütüphaneleri: `requirements-dev.txt`
- Sürüm ve lisans listesi: [proje raporu](docs/rapor/rapor.md), "Kaynaklar" bölümü
