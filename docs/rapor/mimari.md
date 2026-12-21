# Yazılım Mimarisi ve Sistem Metrikleri

> Final raporunun mimari, veri akışı, sistem metrikleri ve üçüncü taraf yazılım bölümleri.

## 1. Genel bakış

Sistem, birbirine yalnızca Kafka topic'leri üzerinden bağlı servislerden oluşur. SUMO'da üretilen
kavşak ölçümleri Kafka'ya yazılır, Spark Structured Streaming bunları kısa zaman pencerelerinde
özetler, karar servisi özetlere eşik kurallarını uygular ve seçilen sinyal planı simülasyona geri
beslenir. Ham veri, özetler ve kararlar ClickHouse'ta saklanır, Grafana'da canlı izlenir.

![Sistem mimarisi ve veri akışı](../images/mimari.png)

*Şekil 1. Sistem mimarisi ve veri akışı (düzenlenebilir kaynak: `docs/images/mimari.drawio`).*

Tasarımda dört ilke izlenmiştir:

- **Analiz ve kontrol ayrıdır.** Spark yalnızca gösterge üretir. Plan seçimi ayrı bir serviste
  yapılır; eşikler değiştiğinde Spark işi değişmez.
- **Servisler sözleşmeyle konuşur.** Mesaj alanları, birimler ve gecikme formülleri
  `docs/contracts.md`'de tanımlıdır. Bu dosya ile veritabanı şemasının uyumu otomatik testle denetlenir.
- **Ayarlar koddan ayrıdır.** Altyapı ayarları `.env`'de; ağ, eşik ve deney ayarları `config/*.yaml`'dadır.
- **SUMO'ya tek TraCI bağlantısı açılır.** Ölçümü okuyan ve planı uygulayan servis aynıdır (`sumo-bridge`).

## 2. Servisler

| Servis | Görev | Teknoloji |
|---|---|---|
| `sumo-bridge` | Simülasyonu yürütür, her simülasyon saniyesinde her yaklaşımın ölçümünü yayınlar; adaptif koşularda plan komutlarını uygular ve uygulandığını yayınlar | SUMO 1.28.0, TraCI, Python 3.12 |
| `kafka`, `kafka-init` | Olay akışı; topic'lerin otomatik oluşturulması | Apache Kafka 3.9.0 (KRaft, tek broker) |
| `spark-job` | Pencere tabanlı akış analizi | Apache Spark 3.5.7 (`local[2]`) |
| `decision-service` | Kavşak ve yol tipine göre eşik, 3 ardışık pencere, histerezis ve en az 60 s kontrol aralığı ile P0–P3 arasında plan seçimi | Python 3.12 |
| `clickhouse` | Akışın kalıcı saklanması, ölçüm görünümleri | ClickHouse 25.8 |
| `grafana` | Canlı dashboard ve kuyruk alarmı | Grafana 12.3.0 |
| `kafka-ui` | Geliştirme sırasında mesaj inceleme | Kafbat UI |

Veri hattı `docker compose --profile full up -d --wait` komutuyla başlar. Başlatma sırası sağlık
kontrolleriyle belirlenir: topic'ler Kafka hazır olunca oluşturulur, Spark ve ClickHouse topic'lerden
sonra, Grafana ClickHouse'tan sonra başlar.

## 3. Veri akışı

| Topic | Üretici → tüketici | İçerik |
|---|---|---|
| `traffic.raw` | `sumo-bridge` → Spark, ClickHouse | Yaklaşım başına her simülasyon saniyesinde bir ölçüm |
| `traffic.metrics` | Spark → karar servisi, ClickHouse | Pencere başına yaklaşım ve kavşak özetleri |
| `signal.commands` | karar servisi → `sumo-bridge`, ClickHouse | Plan değişikliği kararı ve gerekçesi |
| `signal.applied` | `sumo-bridge` → ClickHouse | Komutun uygulandığı an |

Her topic üç bölümlüdür ve mesaj anahtarı kavşak kimliğidir. Böylece bir kavşağın mesajları aynı
bölüme düşer ve üretildikleri sırayla okunur. Ağda üç kavşak ve toplam on yaklaşım vardır; bir
simülasyon saniyesi 10 kayıt, 1800 saniyelik bir koşu 18 000 kayıt üretir.

## 4. Pencere tabanlı akış analizi

Spark işi 15 saniyelik, örtüşmeyen pencereler kullanır. Pencereler mesajın varış anına değil **olay
zamanına** göre kurulur:

`event_time_ms = run_start_ms + sim_time × 1000`

Bu sayede simülasyon gerçek zamandan hızlı yürütülse de her pencere tam 15 simülasyon saniyesini
kapsar. Geç gelen kayıtlar için 5 saniyelik watermark tanımlıdır. Sonuçlar `append` modunda yazılır:
bir pencere, watermark pencerenin sonunu geçtiğinde bir kez yayınlanır.

Her pencerede iki tür kayıt üretilir. Yaklaşım kaydı, o koldaki örneklerin ortalamasıdır. Kavşak
toplamı (`approach = "ALL"`) yaklaşımlardan türetilir:

| Gösterge | Kavşak toplamındaki hesap | Gerekçe |
|---|---|---|
| Kuyruk, bekleme süresi | Yaklaşım ortalamalarının toplamı | Kavşakta bekleyen toplam yük |
| Hız | Araç sayısına göre ağırlıklı ortalama | Boş kollar ortalamayı bozmaz; hiç araç yoksa tanımsızdır (`null`) |
| Doluluk | Yaklaşımların düz ortalaması | Oran olduğu için toplanamaz |

**Ardışık koşular.** Watermark akış boyunca yalnızca ileri gider. Simülasyon 5 kat hızlı
yürütüldüğünde 1800 saniyelik bir koşunun olay zamanı, koşu bittiğinde gerçek saatin yaklaşık 24
dakika önündedir. Hemen ardından başlayan koşunun kayıtları bu yüzden geç kalmış sayılıp atılır.
Koşular `scripts/run_adaptive.py` ile yürütülür; betik her koşudan önce Spark'ın durumunu sıfırlar
ve koşu sonunda atılan kayıt olup olmadığını denetler.

## 5. Saklama ve izleme

ClickHouse dört topic'i kendi Kafka tablo motoruyla okur; materialized view'lar satırları kalıcı
MergeTree tablolarına taşır. Bu nedenle ayrı bir aktarım servisi yoktur. Spark en az bir kez teslim
garantisi verdiğinden özet tablosu `ReplacingMergeTree`'dir: aynı pencerenin tekrar yazılan kopyaları
tek kayda iner.

Grafana dashboard'u üç kavşağın anlık durumunu, çalışan sinyal planını, kuyruk ve bekleme
serilerini, plan değişikliklerinin zaman çizelgesini, gecikmeleri ve sistem metriklerini gösterir.
Bir yaklaşımın kuyruğu üç ardışık pencerede yüksek yoğunluk eşiğini aşarsa alarm verir. Veri
kaynağı, dashboard ve alarm depodaki dosyalardan kurulur; elle ayar gerekmez.

## 6. Dayanıklılık ve taşınabilirlik

- Sürekli çalışan servisler çökme veya yeniden başlatma sonrası kendiliğinden kalkar. Kafka süreci
  koşu dışında sonlandırıldığında broker'ın bir dakika içinde yeniden sağlıklı duruma geldiği ve
  Spark işinin yeniden başlamadan beklediği gözlenmiştir.
- Her servisin bellek sınırı vardır ve `.env`'den değiştirilebilir.
- Ağa özgü bilgiler (kavşaklar, ana yol, yaklaşım tanımı) `config/network.yaml`'dadır.
- Şema, ayar ve pencere hesabı testleri her gönderimde GitHub Actions üzerinde çalışır.

## 7. Sistem metrikleri

| Metrik | Tanım |
|---|---|
| İşlenen kayıt/saniye | `traffic.raw` kayıt sayısı ÷ ilk ve son üretim anı arasındaki gerçek süre |
| Veri sürekliliği | Gelen kayıt ÷ beklenen kayıt; her yaklaşımın ilk ve son `sim_time` değeri arasındaki her adımda bir kayıt beklenir |
| Spark gecikmesi | `emitted_at_ms − max_produced_at_ms` |
| Uçtan uca gecikme | `applied_at_ms − source_produced_at_ms` |

Deney matrisinin 18 koşusu (3 senaryo × 2 kontrol modu × 3 seed, her biri 1800 s, 5 kat hızda)
`scripts/run_adaptive.py` ile arka arkaya veri hattından geçirilmiştir (22.12.2026, 16 GB RAM'li tek
bilgisayar; ayrıntılar `experiments/results/system_metrics.csv`):

| Metrik | Sonuç (18 koşu) |
|---|---|
| İşlenen kayıt | Koşu başına 18 000, toplam 324 000 |
| Kayıt/saniye | 50 (her koşuda) |
| Veri sürekliliği | Her koşuda %100; Spark'ta atılan kayıt 0 |
| Spark gecikmesi | p50 1,94 s, p95 2,41 s (koşu bazında p95 2,20–2,91 s) |
| Uygulanan plan değişikliği | Adaptif koşularda toplam 83 (koşu başına 3–17); sabit koşularda 0 |
| Uçtan uca gecikme | p50 2,20 s, p95 2,60 s, en fazla 3,73 s (83 komut) |

50 kayıt/s sistemin üst sınırı değil, bu ağın 5 kat hızda ürettiği yüktür (10 yaklaşım × 5).
Uçtan uca gecikmenin büyük kısmı Spark penceresinin kapanmasını beklemekten gelir; karar
servisi ve komutun uygulanması birlikte yaklaşık 0,3 saniyedir. Koşular sırasında veri hattı
servisleri toplam yaklaşık 4,4 GB bellek kullanmıştır; karar servisi bunun yalnızca 25 MB'ıdır.

Spark gecikmesi gerçek (duvar) saatle ölçülür ve watermark beklemesini içerir: 5 kat hızda 5
simülasyon saniyelik watermark yaklaşık 1 saniyeye karşılık gelir, kalanı işleme süresidir.
Simülasyon hızlandırıldığında aynı gerçek gecikme daha uzun bir simülasyon süresine denk düşer:
5 kat hızda 2 saniyelik gecikme, araçlar açısından yaklaşık 10 saniyedir. Adaptif kontrolün
sonuçları yorumlanırken bu etki dikkate alınmalıdır.

## 8. Veri kaynağı ve üçüncü taraf yazılımlar

Yol ağı OpenStreetMap'ten alınmıştır (© OpenStreetMap katkıcıları, ODbL).

| Yazılım | Sürüm | Kullanım | Lisans |
|---|---|---|---|
| Eclipse SUMO, TraCI, sumolib | 1.28.0 | Trafik simülasyonu ve kontrolü | EPL-2.0 veya GPL-2.0+ |
| Apache Kafka | 3.9.0 | Olay akışı | Apache-2.0 |
| Apache Spark | 3.5.7 | Akış analizi | Apache-2.0 |
| ClickHouse | 25.8 | Zaman serisi saklama | Apache-2.0 |
| Grafana | 12.3.0 | Dashboard ve alarm | AGPL-3.0-only |
| Grafana ClickHouse eklentisi | 4.26.0 | Veri kaynağı | Apache-2.0 |
| Kafbat UI | güncel imaj | Topic inceleme | Apache-2.0 |
| kafka-python | 3.0.13 | Kafka istemcisi | Apache-2.0 |
| PyYAML | 6.0.4 | Ayar dosyaları | MIT |
| pyproj | 3.8.0 | Koordinat dönüşümü | MIT |
| pandas, matplotlib | 3.1.2, 3.11.2 | Analiz ve grafikler | BSD-3-Clause, Matplotlib lisansı (PSF tabanlı) |
| pytest | 9.2.0 | Testler | MIT |
