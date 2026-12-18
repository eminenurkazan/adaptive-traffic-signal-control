# Gerçek Zamanlı Büyük Veri Tabanlı Adaptif Trafik Sinyal Kontrol Sistemi

İzmit'te (Gazanfer Bilge Bulvarı) birbirine bağlı üç sinyalize kavşağın SUMO ile simüle edildiği,
trafik verisinin Kafka ve Spark Structured Streaming ile gerçek zamanlı işlendiği ve sinyal
planlarının eşik tabanlı bir karar servisiyle uyarlandığı prototip sistem.

> **Durum:** geliştirme aşamasında. Çalıştırma adımları her bileşen tamamlandıkça güncellenir.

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
├─ experiments/              Deney koşturma ve analiz betikleri
├─ scripts/                  Yardımcı betikler (ağ üretimi vb.)
└─ docs/                     Sözleşmeler, kararlar, diyagramlar, rapor
```

## Gereksinimler

- Docker Desktop (WSL2) — en az 8 GB RAM; tüm servisler için 16 GB önerilir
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

# 4) Kafka'yı başlat (topic'ler otomatik oluşturulur)
docker compose up -d

# 5) Bir simülasyon koşusu: SUMO ölçümleri traffic.raw topic'ine akar (.env: SCENARIO, SEED, SIM_SPEED)
docker compose --profile sim up sumo-bridge

# 6) Tüm servisler (Kafka UI dahil)
docker compose --profile full up -d
```

Kafka UI: http://localhost:8080

## Veri kaynakları ve üçüncü taraf yazılımlar

- Harita verisi: © OpenStreetMap katkıcıları, [ODbL](https://opendatacommons.org/licenses/odbl/) lisansı
- [Eclipse SUMO](https://eclipse.dev/sumo/) — mikroskobik trafik simülasyonu (EPL-2.0)
- Apache Kafka, Apache Spark, ClickHouse, Grafana (Docker imajları)
- Python kütüphaneleri: `requirements-dev.txt`
