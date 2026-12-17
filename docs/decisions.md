# Proje Kararları

Projenin başında birlikte aldığımız kararlar. Raporun "Yöntem" bölümü bu dosyadan beslenir.
Durum sütunu: **Öneri** = henüz onaylanmadı · **Karar** = ekip onayladı.

## Kapsam

| Konu | Karar | Durum |
|---|---|---|
| Kontrol yöntemleri | Sabit zamanlı (baseline) ve eşik tabanlı adaptif. ML / pekiştirmeli öğrenme yok (proje dökümanı) | Karar |
| Ekstra karşılaştırma | SUMO'nun hazır `actuated` kontrolü (zaman kalırsa) | Karar |
| Ekstra metrik | CO₂ / yakıt (SUMO `--emission-output`) | Karar |

## Konum

| Konu | Karar | Durum |
|---|---|---|
| Şehir / aks | İzmit, Gazanfer Bilge Bulvarı (kuzey kesimi) | Karar |
| K1 | Gazanfer Bilge Blv. × Eski İstanbul Cad. — T kavşak (≈ 40.7826, 29.9310) | Karar |
| K2 | Gazanfer Bilge Blv. × güneybatı bağlantı yolu — T kavşak (≈ 40.7808, 29.9322) | Karar |
| K3 | Gazanfer Bilge Blv. × mahalle sokakları — 4 kollu (≈ 40.7782, 29.9378) | Karar |
| Kavşak aralıkları | K1–K2 ≈ 233 m, K2–K3 ≈ 550 m | Ölçüldü |
| Veri kaynağı | OpenStreetMap, indirme: 25.11.2026, © OpenStreetMap katkıcıları, ODbL | Karar |
| Ham veri | `sumo/osm/gazanfer_bilge_kuzey.osm` | Karar |

### SUMO ağına dönüşüm (17.12.2026)

| Kontrol | Sonuç |
|---|---|
| Üretilen TLS sayısı | 3 — K1, K2, K3 koordinatla otomatik eşleşti (`config/network.yaml`) |
| K2 düzeltmesi | netconvert K2'yi ayrık şeritlerde 3 düğüm olarak üretip ışıkları taşımadı; ışık bu düğümlere `force_tls_nodes` ile elle konup tek TLS'te birleştirildi |
| Sabit plan (P0) | netconvert varsayılanı: her kavşakta 4 faz, 90 s döngü |
| Trafik testi (kenardan giriş/çıkış, 1200 araç/saat, 1800 s) | 600/600 araç yolculuğu tamamladı, 3 ışınlanma (şerit değiştirme), ort. bekleme 58 s |
| Trafik testi (1800 araç/saat) | Sıkışma başlıyor, ort. bekleme 91 s → S2 için uygun yoğunluk aralığı |
| Not | Rastgele (mahalle içi) rotalarla ağ kilitleniyor; senaryo talepleri ağın kenarlarından tanımlanmalı |

Seçim gerekçesi: aynı bulvar üzerinde art arda 3 ışıklı kavşak; ışıklar OSM'de işaretli;
raylı sistem / hemzemin geçit / ışıklı yaya geçidi yok; bölünmüş bulvar (S2 ve S3 için uygun).
Elenen adaylar: Gazi Mustafa Kemal Blv. (tramvay hemzemin geçidi), sahil yolu
(çok sayıda raylı geçit, iç içe paralel yollar), Milli İrade Meydanı kavşağı (tek büyük kavşak).

## Yazılım

| Konu | Karar | Durum |
|---|---|---|
| Python | 3.12.x (servisler Docker içinde kendi imajlarıyla çalışır) | Karar |
| SUMO | 1.28.0, Docker imajı `ghcr.io/eclipse-sumo/sumo:1.28.0` (Windows'ta Akıllı Uygulama Denetimi SUMO programlarını engelleyebildiği için) | Karar |
| Python paketleri | `requirements-dev.txt` içinde sabit sürümler; `sumolib`/`traci` = SUMO sürümü | Karar |
| Kafka istemcisi | `kafka-python` (saf Python; Windows uygulama denetimine takılmaz) | Karar |
| Kafka | `apache/kafka` imajı, KRaft modu (ZooKeeper yok), tek broker | Karar |
| Mesaj formatı | JSON, bkz. `docs/contracts.md` | Karar |
| Ayarlar | `.env` (altyapı) + `config/*.yaml` (ağ, eşikler, deneyler); kodda sabit değer yok | Karar |
| Git | Herkes doğrudan `main`'e; push öncesi `git pull --rebase`; çalışmayan kod push edilmez | Karar |

## Simülasyon ve deney

| Parametre | Değer | Durum |
|---|---|---|
| Simülasyon süresi | 1800 s (ilk 300 s ısınma, metriklere katılmaz) | Karar |
| Adım uzunluğu | 1 s | Karar |
| Spark pencere | 15 s, watermark 5 s | Karar |
| Seed'ler | 1, 2, 3 | Karar |
| SIM_SPEED | 5× (adaptif koşular) | Karar |
| Deney matrisi | 3 senaryo × 2 mod × 3 seed = 18 koşu | Karar |
| S2 | 600.–1200. saniyeler arası ana yönde talep %80 artar | Karar |
| S3 | K2'de bir şerit 500.–1300. saniyeler arası kapalı | Karar |
| P0 (sabit plan) | netconvert'in ürettiği varsayılan plan, 90 s döngü | Karar |

## Metrik tanımları

| Metrik | Tanım |
|---|---|
| Kuyruk | Şeritte hızı < 0,1 m/s olan araç sayısı (`getLastStepHaltingNumber`) |
| Bekleme süresi | SUMO `waitingTime` |
| Seyahat süresi, duruş sayısı | `tripinfo` çıktısı (`duration`, `waitingCount`) |
| Throughput | Simülasyon süresince ağı terk eden araç sayısı / saat |
| Karşılaştırma | `(sabit − adaptif) / sabit × 100` → yüzde iyileşme |
