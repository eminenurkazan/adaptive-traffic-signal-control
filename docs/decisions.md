# Proje Kararları

Projenin başında birlikte aldığımız kararlar. Raporun "Yöntem" bölümü bu dosyadan beslenir.
Durum sütunu: **Öneri** = henüz onaylanmadı · **Karar** = ekip onayladı · **Çözüldü** = konuşulacak
bir sorundu, çözüldü.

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

### Trafik talebi ve ölçüm (18.12.2026)

| Konu | Karar | Durum |
|---|---|---|
| Talep modeli | Arka plan: ağın kenarından girip kenarından çıkan rastgele yolculuklar, ortalama 5 s'de 1 araç (≈720 araç/saat). Ana yol koridoru: Gazanfer Bilge Blv. boyunca her yönde 400 araç/saat. Yan yollar: her yan yol kolunun başından ana yola, kol başına 100 araç/saat. Hepsi Poisson geliş. Ayarlar `config/experiments.yaml` → `demand` | Karar |
| S2 uygulaması | Koridor akışı 600.–1200. saniyeler arasında ×1,8; arka plan değişmez | Karar |
| Seçim testi (sabit plan, 3 seed) | S1: ort. bekleme 45–59 s, kilitlenme yok. S2: 66–92 s, her seed'de S1'den belirgin yüksek. Arka plan/koridor için 5, yan yol için 4 ayar denendi; diğerleri ya S2'yi ayırt etmedi ya da ağı kilitledi (yan yol 200 araç/saatte S2'de 69 araç yolda kaldı) | — |
| Adil karşılaştırma | Aynı senaryo + seed her zaman aynı rota dosyasını üretir (`scripts/build_routes.py`); sabit ve adaptif koşular birebir aynı araçları görür. S3'ün rotaları S1 ile aynıdır, fark sadece şerit kapanmasıdır | Karar |
| K2 model sadeleştirmesi | Güneydoğudan gelip orta refüjden yan yola sola dönüş için netconvert 0,1 m'lik bir bağlantı üretiyor; orada ışık bekleyen tek araç ana yolu kilitliyordu (S1'de 38 araç simülasyon bitince hâlâ bekliyordu). Bu bağlantı kenarı (`228653471#0`) ağdan çıkarıldı; o yöne gidecek araçlar başka yoldan dolaşıyor | Karar |
| Denenen ve vazgeçilen | K2'nin düğümlerini tek kavşakta birleştirmek: ana yol araçları kavşaktan iki kez geçip ortada kaldı, ağ kilitlendi | — |
| Yaklaşım tanımı | Işığın kontrol ettiği giriş kenarı + aynı yol boyunca geriye ≥100 m. Ad, kolun pusula yönü (aracın geldiği taraf). Sonuç: K1: E, NW, SE · K2: NW, SE, SW · K3: E, N, S, W. Her kavşakta 2 ana yol kolu var. Liste: `sumo/net/approaches.json` | Karar |
| Ölçüm ayrıntısı | Kuyruk = hızı 0,1 m/s altındaki araç. Doluluk şerit uzunluğuna göre ağırlıklı (SUMO 1.28 bu değeri zaten 0–1 oranı verir). Araç yoksa hız `null` | Karar |
| Planların tek başına etkisi (21.12, 3 seed, baştan sona aynı plan) | S1: P0 45–59 s, P1 20–21 s, P2 105–204 s, P3 28–34 s. S2: P0 66–92 s, P1 31–36 s, P2 154–233 s, P3 57–59 s. P0 sakin yan yollara ana yolla eşit yeşil verdiği için zayıf; raporda adaptif kazancın bir kısmının buradan geldiği açıkça yazılmalı | — |
| S3 seçim testi (21.12, P0, 3 seed) | Sadece şerit kapatmak gecikmeyi artırmadı: K2_SE sol şeridi kapanınca bekleme 45–59 s'den 34–41 s'ye **düştü** (kapanma K1'e akan trafiği kısıp oradaki sıkışmayı rahatlatıyor), sağ şerit sonuçları karışık, K2_NW'de etki küçük. Sağ şerit kapalı + 30 km/s ile bekleme her seed'de yükseldi: 63–70 s (S1: 45–59 s), K2_SE kuyruğu ~2 kat; bir seed'de koşu sonunda 3 araç yolda kaldı | — |
| Eşik kalibrasyonu (D1, 21.12) | Kavşak ve yol tipi (ana/yan) başına: S1 sabit koşularında ısınma sonrası 15 s pencere kuyruklarının p50'si `q_med`, p90'ı `q_high`. Alt sınırlar: `q_med` ≥ 1, `q_high` ≥ `q_med` + 1, yan yolda `q_high` ≥ 3. Sonuç: K1 ana 1,1/6,2 · K2 ana 2,4/18,6 · K3 ana 1,0/7,8 · yan yollar 1,0/3,0. Komut: `scripts/calibrate_thresholds.py` | Karar |
| Plan histerezisi | Hiçbir kol HIGH değilse P0'a ancak o anki planın öncelik verdiği kollar LOW'a inince dönülür. Olmadan S2'de 21–33 plan değişikliği oldu ve kazanç yoktu (−%0,6) | Karar |
| Yan yol `q_high` alt sınırı | 3 araç. Çevrimdışı 18 koşu: alt sınır 2 → S2 kazancı %9 (P1↔P2 salınımı), 3 → %33, 4 → %42 ama P2 neredeyse hiç seçilmiyor. 3 seçildi: her senaryo ve seed'de kazanç var ve dört plan da kullanılıyor | Karar |
| Çevrimdışı beklenen sonuç (21.12, gecikmesiz) | Ort. bekleme sabit → adaptif: S1 %17,8, S2 %33,1, S3 %31,6 daha az; 9 adaptif koşunun hepsinde sabitten iyi. Gerçek deney veri hattından geçer (`scripts/run_adaptive.py`); gecikme yüzünden sonuçlar biraz farklı olabilir | — |
| Kapalı döngü denemesi (21.12, veri hattı: SUMO → Kafka → Spark → karar → SUMO, 8 GB bilgisayar, Grafana/ClickHouse kapalı) | S2 seed 2, 1200 s, 5× hız: 12 000 mesaj, kayıp yok, 5 plan değişikliği uygulandı (K2: P0→P2→P1→P0→P1, K1: P0→P1). Uçtan uca gecikme 2,6–3,6 s (Spark penceresi + yazma ~2,5 s, karar + uygulama 0,1–0,35 s). Bellek: Kafka ~0,6 GB, Spark ~0,9 GB, karar servisi ~50 MB | — |
| Not: servis yeniden başlatma | Karar servisi kodu ve eşikleri başlangıçta yükler; eşik veya kod değişince `docker compose restart decision-service` gerekir (`scripts/run_adaptive.py` her koşudan önce bunu yapar) | — |
| Deney sonuçları (22.12, 18 koşu, veri hattı üzerinden) | Ort. bekleme sabit → adaptif: S1 43,8 → 38,6 s (%11,8), S2 71,2 → 54,4 s (%23,6), S3 57,7 → 39,7 s (%31,2); 9 adaptif koşunun hepsi sabitten iyi. Durma %10–19, kuyruk %13–33, ortalama hız %5–14, tamamlanan yolculuk %2–4 iyileşti; CO2 farkı küçük (%0–3). Çevrimdışı tahminden (S1 %17,8, S2 %33,1) düşük: gerçek hatta ~2 s gecikme var ve komutlar pencere kapandıktan sonra geliyor. Tablolar: `experiments/results/results.md` | — |
| Not: K1 kuyruğu | S1 ve S2'de K1'in ortalama kuyruğu adaptifte biraz arttı (−%3, −%6); K2 ve K3'teki kazanç bunu fazlasıyla karşılıyor. K1 ana yol eşiği (6,2) düşük olduğu için K1 sık P1'e geçiyor olabilir; raporda sınırlılık olarak yazılmalı. Ekip kararı (22.12): koşular tekrarlanmayacak; raporda sınırlılık olarak yazılacak (sonucu gördükten sonra eşik değiştirmek 'sonuca göre ayar' olurdu). | Karar |
| Bilinen durum | Yan yol talebi eklendikten sonra yan yollarda ortalama kuyruk 0,2–1,5 araç (önce ≈ 0); ana yolda 1–20, en yoğun kol K2_SE. Yan yollar için ana yolla aynı eşik kullanılırsa P2 (yan yol öncelikli) nadiren devreye girer; eşik kalibrasyonunda (D1) yan yol ve ana yol için ayrı eşik düşünülmeli. Çözüm (21.12): eşik kalibrasyonunda yan yollara ayrı eşik verildi (q_high ≥ 3), bkz. 'Eşik kalibrasyonu' ve 'Yan yol q_high alt sınırı' satırları. | Çözüldü |

Seçim gerekçesi: aynı bulvar üzerinde art arda 3 ışıklı kavşak; ışıklar OSM'de işaretli;
raylı sistem / hemzemin geçit / ışıklı yaya geçidi yok; bölünmüş bulvar (S2 ve S3 için uygun).
Elenen adaylar: Gazi Mustafa Kemal Blv. (tramvay hemzemin geçidi), sahil yolu
(çok sayıda raylı geçit, iç içe paralel yollar), Milli İrade Meydanı kavşağı (tek büyük kavşak).

## Yazılım

| Konu | Karar | Durum |
|---|---|---|
| Python | 3.12.x (servisler Docker içinde kendi imajlarıyla çalışır) | Karar |
| SUMO | 1.28.0, projenin kendi Docker imajında (`docker/sumo/Dockerfile`: python:3.12-slim + `eclipse-sumo` paketi; resmi 1,5 GB imajdan çok küçük). Windows'ta Akıllı Uygulama Denetimi SUMO programlarını engelleyebildiği için | Karar |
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
| S3 | K2'de yol çalışması, 500.–1300. saniyeler: K2_SE kolunun (güneydoğudan gelen ana yol) sağ şeridi kapalı, açık şeritte hız 30 km/s. Uygulama: `services/sumo_bridge/scenario.py` | Karar |
| P0 (sabit plan) | netconvert'in ürettiği varsayılan plan, 90 s döngü | Karar |
| P1–P3 | P0'ın fazlarından türetilir, sadece yeşil süreleri değişir (sarı 6 s korunur). P1 ana yol 54 / yan yol 24 s (90 s), P2 27 / 51 s (90 s), P3 62 / 46 s (120 s). Ayar: `config/signal_plans.yaml` | Karar |
| Plan değişimi | Koşu ortasında `setProgram` + aynı faz numarası: ışık o anki fazda kalır, sadece süreler değişir (ani kırmızı/sarı atlaması yok; 18.12 testinde doğrulandı) | Karar |

## Metrik tanımları

| Metrik | Tanım |
|---|---|
| Kuyruk | Şeritte hızı < 0,1 m/s olan araç sayısı (`getLastStepHaltingNumber`) |
| Bekleme süresi | SUMO `waitingTime` |
| Seyahat süresi, duruş sayısı | `tripinfo` çıktısı (`duration`, `waitingCount`) |
| Throughput | Simülasyon süresince ağı terk eden araç sayısı / saat |
| Karşılaştırma | `(sabit − adaptif) / sabit × 100` → yüzde iyileşme |
