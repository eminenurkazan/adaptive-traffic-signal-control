# grafana

Veri kaynağı ve dashboard elle tıklanarak değil, `provisioning/` dosyalarıyla kurulur.
Grafana her açılışta bunları okur: http://localhost:3000 (giriş gerekmez, düzenlemek için `admin` / `admin`).

| Dosya | Görev |
|---|---|
| `provisioning/datasources/clickhouse.yaml` | ClickHouse veri kaynağı (eklenti `grafana-clickhouse-datasource` 4.26.0, docker-compose'da) |
| `provisioning/dashboards/dashboards.yaml` | Dashboard klasörünü Grafana'ya tanıtır |
| `provisioning/alerting/queue.yaml` | "Uzun kuyruk" alarmı: bir yaklaşım 3 ardışık pencerede `q_high`'ı aşarsa |
| `provisioning/dashboards/traffic.json` | "Adaptif Trafik Sinyal Kontrolü" dashboard'u |

## Dashboard

Üstteki **Koşu** listesinden `run_id` seçilir (en yeni koşu en üstte). Zaman ekseni duvar saatidir;
geçmiş bir koşuyu görmek için zaman aralığını o koşunun saatine getirin.

| Bölüm | Paneller | Kaynak |
|---|---|---|
| Anlık durum | En yoğun kolun kuyruğu (K1–K3, eşik renkli), seçili plan, kayıt/sn, Spark gecikmesi, veri sürekliliği, çalan kuyruk alarmları | `metrics`, `raw`, `continuity` |
| Kuyruk ve bekleme | Kavşak toplam kuyruk ve bekleme, yaklaşım kuyrukları (q_med / q_high çizgili) | `metrics` |
| Sinyal planları ve gecikme | Plan değişiklikleri (State timeline), gecikmeler, plan komutları tablosu | `raw`, `metrics`, `applied`, `commands` |
| Sistem metrikleri | Kayıt/sn (üretilen ve ClickHouse'a yazılan), yaklaşım bazında süreklilik, tüm koşuların özeti | `raw`, `continuity`, `run_summary` |

Renk eşikleri `config/thresholds.yaml` ile aynıdır (`q_med` = 5, `q_high` = 10). Eşikler değişirse
`traffic.json`'daki iki panel ve `alerting/queue.yaml` da güncellenmelidir; unutulursa testler hata verir.

Dashboard'u arayüzde değiştirdiyseniz: **Export → Export as JSON** ile indirip `traffic.json`'un yerine koyun.
