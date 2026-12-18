# clickhouse

Dört Kafka topic'ini ek kod yazmadan kalıcı tablolara aktarır. Her topic için:

| Nesne | Görev |
|---|---|
| `kafka_<ad>` | Kafka engine tablosu: topic'i okur, veri tutmaz |
| `<ad>` | MergeTree tablosu: verinin kalıcı hali (`ingested_at` = ClickHouse'a yazıldığı an) |
| `<ad>_mv` | Materialized view: `kafka_<ad>` → `<ad>` |

| Topic | Tablo | Not |
|---|---|---|
| `traffic.raw` | `traffic.raw` | |
| `traffic.metrics` | `traffic.metrics` | `ReplacingMergeTree`: Spark yeniden başlarsa gelen kopyaları birleştirir; kesin sonuç için `FINAL` |
| `signal.commands` | `traffic.commands` | |
| `signal.applied` | `traffic.applied` | `end_to_end_ms`, `apply_delay_ms` hazır sütunlar (docs/contracts.md "Gecikme ölçümü") |

Ölçüm görünümleri (raporun "sistem metrikleri" bölümü buradan beslenir):

| Görünüm | İçerik |
|---|---|
| `traffic.continuity` | Koşu × yaklaşım: gelen / beklenen kayıt, eksik, en büyük `sim_time` boşluğu (kopukluk) |
| `traffic.run_summary` | Koşu başına kayıt/sn, süreklilik %, Spark gecikmesi p50/p95, uçtan uca gecikme p50/p95 |

## Dosyalar

- `init.sql`: şema. Kafka broker ve topic adları `${...}` yer tutucusudur, koda yazılmaz.
- `init.sh`: yer tutucuları ortam değişkenleriyle (`.env` → `docker-compose.yml`) doldurup `init.sql`'i çalıştırır.

İkisi de sadece **ClickHouse ilk açıldığında** (veri volume'u boşken) çalışır. Şema değiştiyse:

```bash
docker compose --profile full rm -sf clickhouse
docker volume rm adaptive-traffic_clickhouse-data      # tüm ClickHouse verisi silinir
docker compose --profile full up -d --wait clickhouse
```

Volume silinince Kafka'da hâlâ duran mesajlar baştan okunur (yeni tüketici grubu en eskiden başlar).

## Sorgu örnekleri

```bash
# Container içinden
docker exec -it clickhouse clickhouse-client --user traffic --password traffic

# Bilgisayardan (HTTP), örn. koşu özetini CSV olarak dışa aktarma
curl -u traffic:traffic "http://localhost:8123/?query=SELECT+*+FROM+traffic.run_summary+FORMAT+CSVWithNames" > run_summary.csv
```

```sql
SELECT * FROM traffic.run_summary ORDER BY run_id;
SELECT * FROM traffic.continuity WHERE run_id = 'S2_adaptive_seed1';
-- Yaklaşım ortalamalarında ALL kayıtlarını dışarıda bırakın (toplam iki kez sayılmasın)
SELECT approach, avg(avg_queue) FROM traffic.metrics FINAL
WHERE run_id = 'S2_adaptive_seed1' AND approach != 'ALL' GROUP BY approach;
```

Aynı `run_id` ile ikinci kez koşu yapılırsa kayıtlar karışır. Tekrar koşmadan önce eski kayıtları silin:

```sql
ALTER TABLE traffic.raw     DELETE WHERE run_id = 'S2_adaptive_seed1';
ALTER TABLE traffic.metrics DELETE WHERE run_id = 'S2_adaptive_seed1';
ALTER TABLE traffic.commands DELETE WHERE run_id = 'S2_adaptive_seed1';
ALTER TABLE traffic.applied DELETE WHERE run_id = 'S2_adaptive_seed1';
```
