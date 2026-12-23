# Gerçek Zamanlı Büyük Veri Tabanlı Adaptif Trafik Sinyal Kontrol Sistemi

Yazılım Laboratuvarı I – Proje II · Kocaeli Üniversitesi · Aralık 2026

## Özet

> *Yazılacak.*

## 1. Giriş ve problem tanımı

> *Yazılacak.* Sabit zamanlı sinyal kontrolünün değişen trafiğe uyum sağlayamaması; gerçek zamanlı ölçüm,
akış analizi ve eşik tabanlı karar ile planın değiştirilmesi fikri; projenin kapsamı (makine
öğrenmesi yok) ve raporun yapısı.

## 2. Seçilen gerçek konum

> *Yazılacak.* İzmit, Gazanfer Bilge Bulvarı (kuzey kesimi); K1, K2, K3 ve kavşak aralıkları; seçim
gerekçesi ve elenen adaylar (`docs/decisions.md` → Konum). Görseller: `docs/images/konum_osm_genis.png`,
`docs/images/konum_osm_yakin.png`.

## 3. Veri ve senaryo hazırlama

Bu bölüm, OpenStreetMap verisinden simülasyon ağının nasıl üretildiğini, trafik talebinin nasıl
oluşturulduğunu ve üç deney senaryosunun nasıl tanımlandığını anlatır. Ağ ve talep tamamen
betiklerle üretilir (`scripts/build_network.py`, `scripts/build_routes.py`). Bütün ayarlar
`config/network.yaml` ve `config/experiments.yaml` dosyalarındadır, kodda sabit değer yoktur.

### 3.1 Yol ağının üretilmesi

Ham veri, çalışma alanını kapsayan OpenStreetMap çıktısıdır (`sumo/osm/gazanfer_bilge_kuzey.osm`).
SUMO'nun `netconvert` aracı bu veriyi simülasyon ağına çevirir. Kullanılan başlıca ayarlar:

| Ayar | Amaç |
|---|---|
| Coğrafi sınır (`29.9265, 40.7760` – `29.9420, 40.7850`) | Yalnızca çalışma alanındaki yollar tutulur |
| Yalnızca binek araç yolları, yalıtılmış yollar silinir | Yaya yolları ve bağlantısız parçalar ağa girmez |
| Kavşak birleştirme, ışıkların tahmini ve birleştirilmesi | Bölünmüş yolda birkaç düğüme dağılmış bir kavşak tek kavşak ve tek ışık olur |
| Sabit zamanlı ışık, 90 s döngü | Her ışıklı kavşağa başlangıç planı (P0) üretilir |
| Dönüş yasağı (çıkmaz sokaklar hariç) | Araçlar kavşakta U dönüşü yapmaz |

Ağ üretildikten sonra betik, SUMO'daki ışık kimliklerini koordinatlarına göre projenin K1, K2 ve K3
kavşaklarıyla eşleştirir (en fazla 80 m uzaklık) ve sonucu `config/network.yaml` dosyasına yazar.
İki noktada elle düzeltme gerekti; ikisi de ayar dosyasında tanımlıdır, ağ her üretildiğinde
otomatik uygulanır:

- **K2'nin ışığı.** `netconvert`, K2'yi bölünmüş yolun şeritlerinde üç ayrı düğüm olarak üretti ve
  OSM'deki ışıkları bu düğümlere taşımadı. Işık üç düğüme elle konuldu ve tek bir ışık programında
  birleştirildi (`force_tls_nodes`).
- **K2'deki 0,1 metrelik bağlantı.** Güneydoğudan gelip orta refüjden yan yola sola dönen araçlar
  için `netconvert` 0,1 m uzunluğunda bir bekleme alanı üretti. Burada ışık bekleyen tek bir araç
  ana yolu kilitliyordu; normal trafikte (S1) simülasyon bittiğinde 38 araç hâlâ bekliyordu. Bu
  bağlantı ağdan çıkarıldı (`remove_edges`); o yöne gidecek araçlar başka bir yoldan dolaşır. Gerçek
  yoldan küçük bir sapmadır. K2'nin düğümlerini tek kavşakta birleştirmek de denendi, ancak ana yol
  araçları kavşaktan iki kez geçip ortada kaldı ve ağ kilitlendi.

Ağ üretiminden sonra kısa bir kontrol simülasyonu çalışır (saatte yaklaşık 1200 araç, 1800 s).
Sonuçta 600 yolculuğun hepsi tamamlandı ve ortalama bekleme 58 s oldu. Saatte 1800 araçta sıkışma
başladı (ortalama bekleme 91 s); bu, senaryo talepleri için üst sınırı gösterdi.

### 3.2 Kavşak kolları (yaklaşımlar)

Ölçümler kavşak kolu düzeyinde yapılır. Bir kol, ışığın kontrol ettiği giriş yolu ile aynı yol
boyunca bu yolun en az 100 m gerisidir. Kısa bağlantı yollarında da kuyruk ölçülebilsin diye geri
uzantı eklenmiştir. Kolun adı aracın geldiği yönü gösterir; örneğin `K2_SE`, K2'ye güneydoğudan gelen
koldur. Bir kolun Gazanfer Bilge Bulvarı'na (ana yol) mı yoksa yan yola mı ait olduğu da otomatik
belirlenir. Sonuç `sumo/net/approaches.json` dosyasına yazılır.

| Kavşak | Ana yol kolları | Yan yol kolları | Toplam şerit |
|---|---|---|---|
| K1 (T kavşak) | K1_NW, K1_SE | K1_E | 11 |
| K2 (T kavşak) | K2_NW, K2_SE | K2_SW | 18 |
| K3 (4 kollu) | K3_E, K3_W | K3_N, K3_S | 20 |

*Tablo 3.1. Kavşak kolları. Üç kavşakta toplam 10 kol vardır; her kavşakta iki ana yol kolu bulunur.*

### 3.3 Ölçüm

Köprü servisi (`sumo-bridge`) simülasyonu TraCI ile adım adım yürütür ve her simülasyon saniyesinde
her kol için bir ölçüm yayınlar:

| Gösterge | Tanım |
|---|---|
| Kuyruk | Kolun şeritlerinde hızı 0,1 m/s'nin altında olan araç sayısı |
| Bekleme süresi | Koldaki araçların o ana kadar biriken bekleme süresi (SUMO `waitingTime`) |
| Hız | Koldaki araçların ortalama hızı; araç yoksa tanımsız (`null`) |
| Doluluk | Şeritlerin araçla dolu oranı, şerit uzunluğuna göre ağırlıklı (0–1) |

Araç düzeyindeki metrikler (yolculuk süresi, durma sayısı, CO₂) SUMO'nun `tripinfo` çıktısından
alınır. Koşu sonunda yolda kalan araçlar da bu çıktıya yazılır; böylece sıkışan araçlar
karşılaştırmanın dışında kalmaz.

### 3.4 Trafik talebi

Gerçek trafik sayımı bulunmadığından talep sentetik olarak üretilmiştir. Proje dökümanı buna izin
verir. Talep üç parçadan oluşur:

| Parça | Tanım | Miktar |
|---|---|---|
| Arka plan | Ağın kenarından girip kenarından çıkan rastgele yolculuklar (en az 300 m) | Ortalama 5 s'de bir araç (≈ 720 araç/saat) |
| Ana yol koridoru | Bulvar boyunca, ağın bir ucundan diğerine iki yönde akış | Her yönde 400 araç/saat |
| Yan yollar | Her yan yol kolunun başından ana yolun iki çıkışından birine | Kol başına 100 araç/saat |

*Tablo 3.2. Trafik talebi (`config/experiments.yaml` → `demand`).*

Bütün gelişler Poisson sürecine uyar; araçlar rastgele aralıklarla gelir. Mahalle içinden başlayan
rastgele yolculuklar ilk denemelerde ağı kilitlediği için bütün yolculuklar ağın kenarlarından
başlar. Değerler denemeyle seçilmiştir. Arka plan ve koridor için beş, yan yollar için dört ayar
denendi. Seçilen ayarda normal trafik (S1) kilitlenmeden çalışır; talep artışında (S2) bekleme her
seed'de S1'den belirgin biçimde yüksektir. Yan yol talebi saatte 200 araca çıkarıldığında S2'de ağ
kilitlendi (koşu sonunda 69 araç yolda kaldı).

**Tekrarlanabilirlik ve adil karşılaştırma.** Her talep parçası, seed'den türetilen ayrı bir rastgele
sayı üreteci kullanır. Bu yüzden aynı senaryo ve seed her zaman birebir aynı rota dosyasını üretir.
Sabit zamanlı ve adaptif koşular aynı rota dosyasını, aynı simülasyon süresini ve aynı başlangıç
koşullarını kullanır; yani iki yaklaşım birebir aynı araçlarla karşılaştırılır. S1 koşularında
seed 1, 2 ve 3 için ağa sırasıyla 925, 951 ve 913 araç girer; her seed'de iki kontrol modundaki
araç sayısı aynıdır.

### 3.5 Senaryolar

| Senaryo | Tanım | Uygulama |
|---|---|---|
| **S1 – Normal trafik** | Tablo 3.2'deki dengeli talep; eşik kalibrasyonu bu senaryodan yapılır | Rota dosyası |
| **S2 – Talep artışı** | 600. ile 1200. saniyeler arasında ana yol koridorundaki akış 1,8 katına çıkar; arka plan ve yan yollar değişmez | Rota dosyası (değişken oranlı Poisson süreci) |
| **S3 – Yol çalışması** | 500. ile 1300. saniyeler arasında K2'nin en yoğun kolunda (K2_SE, güneydoğudan gelen ana yol) sağ şerit kapanır ve açık kalan şeritte hız 30 km/s'ye düşer | Simülasyon sırasında TraCI ile; rotalar S1 ile aynıdır |

*Tablo 3.3. Deney senaryoları. Her koşu 1800 s sürer; ilk 300 s ısınma dönemidir.*

S3 için önce yalnızca şerit kapatma denendi, ancak bu ağda gecikmeyi artırmadı. K2_SE'nin sol şeridi
kapatıldığında ortalama bekleme 45–59 s'den 34–41 s'ye **düştü**. Darboğaz, K1'e akan trafiği
kısıyor ve oradaki sıkışmayı hafifletiyordu. Sağ şeridin kapanmasının etkisi seed'e göre değişti;
K2_NW'de etki küçüktü. Gerçek yol çalışmalarında olduğu gibi açık şeritte hız sınırı da
düşürüldüğünde bekleme her seed'de belirgin biçimde arttı (63–70 s). K2_SE'nin kuyruğu yaklaşık iki
katına çıktı. S3 bu yüzden şerit kapanması ve hız sınırının birlikte uygulanması olarak tanımlandı.

## 4. Yazılım mimarisi

### 4.1 Genel bakış

Sistem, birbirine yalnızca Kafka topic'leri üzerinden bağlı servislerden oluşur. SUMO'da üretilen
kavşak ölçümleri Kafka'ya yazılır, Spark Structured Streaming bunları kısa zaman pencerelerinde
özetler, karar servisi özetlere eşik kurallarını uygular ve seçilen sinyal planı simülasyona geri
beslenir. Ham veri, özetler ve kararlar ClickHouse'ta saklanır, Grafana'da canlı izlenir.

![Sistem mimarisi ve veri akışı](../images/mimari.png)

*Şekil 4.1. Sistem mimarisi ve veri akışı (düzenlenebilir kaynak: `docs/images/mimari.drawio`).*

Tasarımda dört ilke izlenmiştir:

- **Analiz ve kontrol ayrıdır.** Spark yalnızca gösterge üretir. Plan seçimi ayrı bir serviste
  yapılır; eşikler değiştiğinde Spark işi değişmez.
- **Servisler sözleşmeyle konuşur.** Mesaj alanları, birimler ve gecikme formülleri
  `docs/contracts.md`'de tanımlıdır. Bu dosya ile veritabanı şemasının uyumu otomatik testle denetlenir.
- **Ayarlar koddan ayrıdır.** Altyapı ayarları `.env`'de; ağ, eşik ve deney ayarları `config/*.yaml`'dadır.
- **SUMO'ya tek TraCI bağlantısı açılır.** Ölçümü okuyan ve planı uygulayan servis aynıdır (`sumo-bridge`).

### 4.2 Servisler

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

### 4.3 Veri akışı

| Topic | Üretici → tüketici | İçerik |
|---|---|---|
| `traffic.raw` | `sumo-bridge` → Spark, ClickHouse | Yaklaşım başına her simülasyon saniyesinde bir ölçüm |
| `traffic.metrics` | Spark → karar servisi, ClickHouse | Pencere başına yaklaşım ve kavşak özetleri |
| `signal.commands` | karar servisi → `sumo-bridge`, ClickHouse | Plan değişikliği kararı ve gerekçesi |
| `signal.applied` | `sumo-bridge` → ClickHouse | Komutun uygulandığı an |

Her topic üç bölümlüdür ve mesaj anahtarı kavşak kimliğidir. Böylece bir kavşağın mesajları aynı
bölüme düşer ve üretildikleri sırayla okunur. Ağda üç kavşak ve toplam on yaklaşım vardır; bir
simülasyon saniyesi 10 kayıt, 1800 saniyelik bir koşu 18 000 kayıt üretir.

### 4.4 Pencere tabanlı akış analizi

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

### 4.5 Saklama ve izleme

ClickHouse dört topic'i kendi Kafka tablo motoruyla okur; materialized view'lar satırları kalıcı
MergeTree tablolarına taşır. Bu nedenle ayrı bir aktarım servisi yoktur. Spark en az bir kez teslim
garantisi verdiğinden özet tablosu `ReplacingMergeTree`'dir: aynı pencerenin tekrar yazılan kopyaları
tek kayda iner.

Grafana dashboard'u üç kavşağın anlık durumunu, çalışan sinyal planını, kuyruk ve bekleme
serilerini, plan değişikliklerinin zaman çizelgesini, gecikmeleri ve sistem metriklerini gösterir.
Bir yaklaşımın kuyruğu üç ardışık pencerede yüksek yoğunluk eşiğini aşarsa alarm verir. Veri
kaynağı, dashboard ve alarm depodaki dosyalardan kurulur; elle ayar gerekmez.

### 4.6 Dayanıklılık ve taşınabilirlik

- Sürekli çalışan servisler çökme veya yeniden başlatma sonrası kendiliğinden kalkar. Kafka süreci
  koşu dışında sonlandırıldığında broker'ın bir dakika içinde yeniden sağlıklı duruma geldiği ve
  Spark işinin yeniden başlamadan beklediği gözlenmiştir.
- Her servisin bellek sınırı vardır ve `.env`'den değiştirilebilir.
- Ağa özgü bilgiler (kavşaklar, ana yol, yaklaşım tanımı) `config/network.yaml`'dadır.
- Şema, ayar ve pencere hesabı testleri her gönderimde GitHub Actions üzerinde çalışır.

### 4.7 Sistem metrikleri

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

## 5. Eşik (threshold) mantığı ve karar servisi

Karar servisi (`services/decision_service/`), Spark'ın 15 saniyelik pencere özetlerini okur. Her
kavşak için yoğunluk düzeyini belirler ve gerekirse dört hazır sinyal planından birini seçer. Kurallar
`logic.py` içindedir, Kafka bağlantısı `service.py` içindedir. Bütün eşikler ve süreler
`config/thresholds.yaml` dosyasından okunur. Makine öğrenmesi kullanılmaz.

### 5.1 Sinyal planları

Her kavşakta dört fazlı bir döngü vardır: ana yol yeşili, sarı, yan yol yeşili, sarı. Planlar faz
sırasını ve ışık durumlarını değiştirmez, yalnızca yeşil sürelerini değiştirir. Sarı süreleri
(6 s) korunur.

| Plan | Ana yol yeşili | Yan yol yeşili | Döngü | Ne zaman |
|---|---|---|---|---|
| P0 – Sabit | 39 s | 39 s | 90 s | Varsayılan; sabit zamanlı koşuların tamamı |
| P1 – Ana yol öncelikli | 54 s | 24 s | 90 s | Yalnızca ana yol kolları yoğun |
| P2 – Yan yol öncelikli | 27 s | 51 s | 90 s | Yalnızca yan yol kolları yoğun |
| P3 – Uzun döngü | 62 s | 46 s | 120 s | Ana yol ve yan yol birlikte yoğun |

*Tablo 5.1. Sinyal planları (`config/signal_plans.yaml`).*

P0, `netconvert`'in ürettiği başlangıç planıyla aynıdır. P1–P3, P0'ın fazlarından otomatik
türetilir (`scripts/build_signal_plans.py`). Bir fazın ana yol fazı mı yan yol fazı mı olduğu, o
fazda yeşil yanan bağlantıların hangi kollara ait olduğuna bakılarak bulunur. Plan, koşu ortasında
TraCI ile değiştirilir (`setProgram`). Ardından ışık aynı faz numarasına geri getirilir; böylece ışık
o anki fazında kalır, yalnızca süreler değişir. Ani kırmızı ya da sarı atlaması olmaz.

### 5.2 Yoğunluk düzeyleri

Düzey önce her kol için ayrı ayrı belirlenir. Kullanılan değerler, kolun 15 s'lik penceredeki
ortalama kuyruğu (`avg_queue`) ve ortalama doluluğudur (`avg_occupancy`):

| Düzey | Koşul |
|---|---|
| HIGH (yüksek) | kuyruk ≥ `q_high` veya doluluk ≥ `occ_high` (0,50) |
| MEDIUM (orta) | kuyruk ≥ `q_med` |
| LOW (düşük) | diğer durumlar |

*Tablo 5.2. Kol düzeyinin belirlenmesi.*

Kavşağın düzeyi, kollarının en yüksek düzeyidir. Bu düzey Grafana'da ve plan komutlarında gösterilir.
Plan seçimi ise kol düzeylerine göre yapılır, çünkü önemli olan hangi yönün yoğun olduğudur.

**Düzey histerezisi.** HIGH olan bir kolun bu düzeyden çıkması için kuyruğun `q_high` değerinin
%70'inin altına inmesi gerekir (`exit_ratio: 0.7`). Örneğin eşiği 10 araç olan bir kol, kuyruk 8'e
indiğinde hâlâ HIGH sayılır. Böylece eşik çevresinde dalgalanan bir kuyruk, düzeyin her pencerede
değişmesine yol açmaz.

### 5.3 Eşiklerin kalibrasyonu

Eşikler kavşak ve yol tipi (ana yol / yan yol) başına ayrı belirlenir. Kavşaklar arasında trafik çok
farklıdır: S1'de K2'nin ana yolunda pencerelerin %10'unda kuyruk 18 aracı geçerken, K3'te bu değer
8 araçtır. Yan yollarda ise kuyruk çoğu pencerede sıfırdır. Tek bir eşik bu yüzden ya K2'yi sürekli
yoğun gösterir ya da yan yolları hiç yoğun göstermez.

Eşikler normal trafikten öğrenilir (`scripts/calibrate_thresholds.py`). S1 senaryosunun sabit
zamanlı koşularında (3 seed) ısınma sonrası bütün 15 s pencerelerin kuyrukları toplanır:

- `q_med` = kuyrukların %50'lik dilimi (medyan): yarı yarıya olağan trafik.
- `q_high` = kuyrukların %90'lık dilimi: normal trafikte yalnızca pencerelerin %10'unda aşılan düzey.

Yan yollarda kuyruk çoğunlukla 0 olduğundan dilimler anlamsız derecede küçük çıkar. Bu yüzden alt
sınırlar konmuştur: `q_med` ≥ 1, `q_high` ≥ `q_med` + 1 ve yan yolda `q_high` ≥ 3 araç.

| Kavşak | Ana yol `q_med` / `q_high` | Yan yol `q_med` / `q_high` |
|---|---|---|
| K1 | 1,1 / 6,2 | 1,0 / 3,0 |
| K2 | 2,4 / 18,6 | 1,0 / 3,0 |
| K3 | 1,0 / 7,8 | 1,0 / 3,0 |

*Tablo 5.3. Kalibre edilmiş eşikler (araç). Kaynak: S1, sabit zamanlı, seed 1–3.*

Yan yol alt sınırının 3 olmasının nedeni şudur: P1 seçildiğinde yan yolun kırmızı süresi uzar ve
yan yolda 2 araçlık kuyruk olağan hâle gelir. Sınır 2 olduğunda sistem P1 ile P2 arasında gidip
geldi. Seçim için çevrimdışı simülatörle (`scripts/offline_sim.py`) 18 koşu yapıldı. Alt sınır 2'de
S2'deki kazanç %9, 3'te %33, 4'te %42 oldu; ancak 4'te P2 neredeyse hiç seçilmedi. 3 seçildi: bu
değerde her senaryoda ve her seed'de kazanç vardır ve dört planın hepsi kullanılır.

### 5.4 Plan seçimi

Her pencerede, kol düzeylerinden bir hedef plan çıkarılır:

| Durum | Hedef plan |
|---|---|
| Yalnızca ana yol kollarından en az biri HIGH | P1 |
| Yalnızca yan yol kollarından en az biri HIGH | P2 |
| Hem ana yol hem yan yol kollarından HIGH olan var | P3 |
| Hiçbir kol HIGH değil | P0; ancak çalışan plan P1, P2 veya P3 ise ve öncelik verdiği kollar henüz LOW değilse plan korunur |

*Tablo 5.4. Hedef planın seçimi.*

Son satırdaki kural **plan histerezisidir**. Bu kural olmadan şu döngü oluşuyordu: ana yol yoğunlaşır,
sistem P1'e geçer, kuyruk azalır, sistem P0'a döner ve kuyruk yeniden birikir. S2'deki çevrimdışı
denemede bir koşuda 21–33 plan değişikliği oldu ve sabit plana göre kazanç yoktu (−%0,6).

### 5.5 Değişikliği sınırlayan kurallar

Hedef plan, çalışan plandan farklıysa hemen uygulanmaz. Üç koşul birlikte aranır:

1. **Ardışık pencere:** Aynı hedef en az 3 ardışık pencere (45 simülasyon saniyesi) boyunca istenmeli.
   Tek bir pencerelik dalgalanma plan değiştirmez.
2. **En kısa kontrol aralığı:** Kavşakta son plan değişikliğinden bu yana en az 60 simülasyon saniyesi
   geçmiş olmalı. Böylece bir planın etkisini göstermesine zaman tanınır.
3. **Histerezis:** Düzey histerezisi (bölüm 5.2) ve plan histerezisi (bölüm 5.4) birlikte geçerlidir.

Bütün koşullar sağlandığında servis `signal.commands` topic'ine bir komut yazar. Komutta kavşak,
yeni ve eski plan, kavşak düzeyi, kararın gerekçesi ve gecikme ölçümü için zaman damgaları bulunur.
Gerekçe, kararı veren kolu ve değerini açıkça yazar; örneğin `3 ardışık pencere: K2_SE HIGH
(avg_queue=18.7, eşik 18.6)`. Bu metin Grafana'daki plan değişikliği zaman çizelgesinde görünür.

### 5.6 Servisin çalışması

- **Pencere tamponu.** Spark bir pencerenin kol ve kavşak kayıtlarını ayrı mesajlar olarak yazar.
  Servis bir kavşağın kayıtlarını, penceredeki bütün kollar ve kavşak toplamı gelene kadar ya da
  daha yeni bir pencere başlayana kadar bekletir. Böylece karar hep tam bir pencereyle verilir.
- **Yalnızca adaptif koşular.** Koşu kimliği kontrol modunu içerir (örneğin `S2_adaptive_seed1`).
  Servis sabit zamanlı koşulara komut göndermez. Köprü servisi de sabit modda gelen komutları yok
  sayar. Böylece iki mod aynı veri hattından geçer, ancak yalnızca adaptif koşularda plan değişir.
- **Uygulama.** Köprü servisi komutu alınca planı değiştirir ve uygulandığı anı `signal.applied`
  topic'ine yazar. Uçtan uca gecikme bu kayıttan ölçülür (bölüm 4.7).
- **Durum.** Her kavşağın çalışan planı, kol düzeyleri ve son değişiklik zamanı koşu kimliğine göre
  ayrı tutulur; arka arkaya koşular birbirini etkilemez.
- **Testler.** Karar kuralları 18 birim testle denetlenir: düzeyler, ardışık pencere, histerezis,
  en kısa aralık, plan seçimi, kavşağa özgü eşik, pencere tamponu ve sabit koşulların yok sayılması.

### 5.7 Parametrelerin seçimi üzerine not

Eşiklerin kendisi (`q_med`, `q_high`) yalnızca S1'in sabit zamanlı koşularından hesaplanmıştır;
adaptif koşular ve S2–S3 kalibrasyonda kullanılmamıştır. Ancak plan histerezisi ve yan yol alt
sınırı, S1–S3'ün çevrimdışı simülasyon sonuçlarına bakılarak seçilmiştir. Bu nedenle S2 ve S3,
sistem için tamamen görülmemiş senaryolar sayılamaz. Bu durum bölüm 8'de sınırlılık olarak ele
alınmıştır. Pencere süresi (15 s), ardışık pencere sayısı (3), histerezis oranı (0,7) ve en kısa
kontrol aralığı (60 s) ise ayarlanmamış, baştan seçilen değerlerdir.

## 6. Deneysel tasarım

> *Yazılacak.* Karşılaştırılan iki yaklaşım (sabit zamanlı P0, eşik tabanlı adaptif); deney matrisi
(3 senaryo × 2 mod × 3 seed = 18 koşu, 1800 s, 300 s ısınma, 5 kat hız); adil karşılaştırma koşulları
(bölüm 3.4); metrikler ve iyileşme formülü; koşuların yürütülmesi (`scripts/run_adaptive.py`) ve
analiz (`scripts/analyze_results.py`).

## 7. Sonuçlar

> *Yazılacak.* Tablolar `experiments/results/results.md`, grafikler `experiments/results/figures/`
(bekleme süresi, metrik başına iyileşme, senaryo başına kuyruk–zaman). Kavşak başına kuyruk ve
sistem metrikleri (bölüm 4.7).

## 8. Tartışma ve sınırlılıklar

> *Yazılacak.* Ele alınacak konular:

- Kazancın senaryoya göre artması (S1 %11,8, S2 %23,6, S3 %31,2) ve adaptifin seed'ler arası daha
  düşük yayılımı.
- Sabit P1 planı her senaryoda adaptiften iyi (çevrimdışı, 3 seed: S1 19,6 s, S2 31,3 s, S3 22,2 s);
  adaptifin varsayılan planı P0 olduğu için. Geliştirme önerisi: varsayılan planın da veriden seçilmesi.
- Plan histerezisi ve yan yol alt sınırının S1–S3 çevrimdışı sonuçlarına bakılarak seçilmesi (bölüm 5.7).
- Gerçek kazancın çevrimdışı tahminden düşük olması (S1 %17,8 → %11,8, S2 %33,1 → %23,6):
  ~2 s gecikme, 5 kat hızda ~10 simülasyon saniyesine karşılık gelir.
- K1'in kuyruğunun adaptifte biraz artması (S1 −%3, S2 −%6).
- CO₂ farkının küçük olması (%0–3).
- Model sadeleştirmeleri: sentetik talep, K2'den çıkarılan bağlantı, 100 m kol uzunluğu (daha uzun
  kuyruklar eksik sayılır), elle seçilmiş plan süreleri.

## 9. Sonuç

> *Yazılacak.*

## Kaynaklar: veri ve üçüncü taraf yazılımlar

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
