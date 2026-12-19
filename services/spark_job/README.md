# spark_job

Spark Structured Streaming: `traffic.raw`'ı okur, `event_time_ms` üzerinden
`WINDOW_SECONDS` uzunluğunda pencerelerle kavşak/yaklaşım bazında ortalamaları hesaplar
ve `traffic.metrics`'e yazar. Karar vermez.

## Nasıl çalışır

| Konu | Değer |
|---|---|
| İmaj | `apache/spark:3.5.7-python3` + Kafka bağlayıcı jar'ları (imaja gömülü, `Dockerfile`) |
| Çalışma | Tek container, `local[2]`, sürücü belleği `SPARK_DRIVER_MEMORY` |
| Pencere | `WINDOW_SECONDS` (15 s), olay zamanı `event_time_ms`, watermark `WATERMARK_SECONDS` (5 s) |
| Çıkış modu | `append`: her pencere watermark pencere sonunu geçince **bir kez** yazılır |
| Kayıtlar | Her pencerede yaklaşım başına 1 kayıt + kavşak başına 1 toplam (`approach = "ALL"`), alanlar `docs/contracts.md`'deki gibi |
| `ALL` hesabı | `foreachBatch` içinde aynı batch'teki yaklaşım kayıtlarından; hız `veh_count` ağırlıklı, araç yoksa `null` |
| Mesaj anahtarı | `tls_id` |
| Checkpoint | `spark-checkpoints` volume'u (`/opt/spark/work-dir/checkpoints`) |
| Teslim garantisi | En az bir kez (Kafka'ya toplu yazım); yeniden başlatmada son batch tekrar yazılabilir |
| Sağlık kontrolü | Job her ilerleme olayında (veri yokken de ~10 s'de bir) `/tmp/spark_job_heartbeat`'e dokunur; 60 s güncellenmezse container `unhealthy` |
| Bellek | `SPARK_DRIVER_MEMORY` (JVM heap, 1g) + container limiti `SPARK_MEM_LIMIT` (2560m); ölçülen kullanım 1,1–1,8 GB |

Ayarlar (`.env` → `docker-compose.yml`): `KAFKA_BOOTSTRAP_INTERNAL`, `TOPIC_RAW`, `TOPIC_METRICS`,
`WINDOW_SECONDS`, `WATERMARK_SECONDS`, `SPARK_MASTER`, `SPARK_DRIVER_MEMORY`,
`SPARK_SHUFFLE_PARTITIONS` (3), `SPARK_STARTING_OFFSETS` (`latest`).

## Çalıştırma

```bash
docker compose --profile full build spark-job     # ilk seferde / kod değişince
docker compose --profile full up -d spark-job
docker logs -f spark-job                          # her batch: "batch=N yaklasim_kaydi=.. kavsak_toplami=.."

# Test verisi (proje kökünde)
python scripts/mock_producer.py --duration 120 --speed 10
```

Sonuçlar Kafka UI'da (http://localhost:8080) `traffic.metrics` topic'inde görülür.

## Bilinmesi gerekenler

- **Son pencere hemen çıkmaz.** Bir pencere, ondan en az `WATERMARK_SECONDS` sonraki bir olay
  gelince kapanır. Koşu bittiğinde son pencere, sonraki veri gelene kadar bekler.
- **Watermark tüm sorgu için tektir ve geri gitmez.** `SIM_SPEED > 1` iken olay zamanı duvar
  saatinin önüne geçer (1800 s koşu 5× hızda ~1440 s ileride biter). Hemen ardından başlayan
  yeni bir koşunun `event_time_ms` değerleri bu watermark'ın gerisinde kalır ve **düşürülür**.
  Koşular arasında job sıfırlanmalı (checkpoint silinir, `latest`'ten başlar). `scripts/run_adaptive.py`
  bunu her koşudan önce kendisi yapar; elle yapmak için:

  ```bash
  docker compose --profile full rm -sf spark-job
  docker volume rm adaptive-traffic_spark-checkpoints
  docker compose --profile full up -d spark-job     # ~30 s sonra hazır
  ```
- Gecikme ölçümü: `emitted_at_ms − max_produced_at_ms` (Spark işleme gecikmesi). Mock verisiyle
  10× hızda ~1–3 s ölçüldü.
