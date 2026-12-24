# Gerçek Zamanlı Büyük Veri Tabanlı Adaptif Trafik Sinyal Kontrol Sistemi

Yazılım Laboratuvarı I – Proje II · Kocaeli Üniversitesi · Aralık 2026

## Özet

Sabit zamanlı trafik ışıkları, trafiğin o anki durumunu dikkate almaz. Bu projede, kavşaklardan gelen
ölçümleri gerçek zamanlı işleyen ve sinyal planını yoğunluğa göre değiştiren bir sistem
geliştirilmiştir. Çalışma alanı, İzmit Gazanfer Bilge Bulvarı üzerindeki üç ardışık ışıklı kavşaktır.
Yol ağı OpenStreetMap verisinden üretilmiş, trafik SUMO ile simüle edilmiştir. Ölçümler Apache
Kafka'ya yazılır ve Spark Structured Streaming ile 15 saniyelik pencerelerde özetlenir. Eşik tabanlı
bir karar servisi bu özetlere göre dört hazır plandan birini seçer; seçilen plan simülasyona geri
uygulanır. Makine öğrenmesi kullanılmamıştır.

Sistem; normal trafik (S1), talep artışı (S2) ve yol çalışması (S3) senaryolarında, sabit zamanlı
P0 planıyla karşılaştırılmıştır. Her senaryo üç farklı rastgelelik tohumuyla (seed) ve iki kontrol
moduyla, toplam 18 koşuda denenmiştir. Adaptif kontrol araç başına ortalama bekleme süresini S1'de
%11,8, S2'de %23,6 ve S3'te %31,2 azaltmış, dokuz eşleşmenin hepsinde P0'dan iyi sonuç vermiştir.
Veri hattı 324 000 ölçümü kayıpsız işlemiştir; ölçümden plan değişikliğine kadar geçen sürenin
medyanı 2,2 saniyedir. Bununla birlikte, ana yola sürekli öncelik veren sabit P1 planı çevrimdışı
simülasyonda üç senaryoda da adaptif kontrolden daha düşük bekleme vermiştir. Bu nedenle kazanç,
seçilen P0 planına göre yorumlanmalıdır (bölüm 8).

## 1. Giriş ve problem tanımı

### 1.1 Problem

Sabit zamanlı kontrolde sinyal süreleri önceden belirlenir ve trafik değişse de aynı kalır. Böyle bir plan, hazırlandığı trafik koşulunda iyi çalışabilir. Ancak trafik gün içinde değişir:
bir yönde talep artabilir ya da yol çalışması nedeniyle bir şerit kapanabilir. Sabit plan bu değişimi
görmediği için boş bir yöne yeşil verirken yoğun yönde kuyruk birikir. Sonuç daha uzun bekleme, daha
çok dur-kalk ve daha uzun yolculuk süresidir. Birbirine yakın kavşaklarda bir kavşaktaki kuyruk,
komşu kavşağın trafiğini de etkileyebilir.

### 1.2 Amaç ve yaklaşım

Projenin amacı, trafiği sürekli ölçen ve sinyal planını ölçülen yoğunluğa göre değiştiren uçtan uca
bir sistem kurmak ve bu sistemi sabit zamanlı kontrolle aynı koşullarda karşılaştırmaktır. Sistem
kapalı bir döngü olarak çalışır:

1. **Ölçüm:** Simülasyondaki her kavşak kolunun kuyruk, bekleme, hız ve doluluk değerleri her
   simülasyon saniyesinde yayınlanır.
2. **Akış analizi:** Ölçümler kısa zaman pencerelerinde özetlenir.
3. **Karar:** Özetler kavşağa özgü eşiklerle karşılaştırılır ve uygun sinyal planı seçilir.
4. **Uygulama:** Seçilen plan simülasyona uygulanır; etkisi sonraki ölçümlerde görülür.

Raporun yanıt aradığı iki soru şudur:

- Eşik tabanlı adaptif kontrol, sabit zamanlı kontrole göre bekleme süresini ve kuyruğu azaltır mı?
- Gerçek zamanlı bir veri hattı bu döngüyü kayıpsız ve yeterince düşük gecikmeyle çalıştırabilir mi?

### 1.3 Kapsam

Karar mantığı bilinçli olarak eşik tabanlıdır; makine öğrenmesi ve pekiştirmeli öğrenme kapsam
dışındadır. Her kararın gerekçesi (hangi kol, hangi değer, hangi eşik) açıkça kaydedilir. Sistem
gerçek trafik ışıklarına bağlı değildir. Bütün deneyler, gerçek yol geometrisi üzerinde sentetik
trafik talebiyle simülasyon ortamında yapılmıştır.

### 1.4 Raporun yapısı

Bölüm 2 seçilen konumu, bölüm 3 yol ağının ve senaryoların hazırlanmasını anlatır. Bölüm 4 yazılım
mimarisini ve sistem metriklerini, bölüm 5 karar mantığını açıklar. Bölüm 6 deneysel tasarımı, bölüm 7
sonuçları verir. Bölüm 8 sonuçları ve sınırlılıkları tartışır, bölüm 9 raporu sonuçlandırır.

## 2. Seçilen gerçek konum

Çalışma alanı, Kocaeli'nin İzmit ilçesindeki Gazanfer Bilge Bulvarı'nın kuzey kesimidir. Bulvar
bölünmüş bir ana yoldur; kuzeybatıda Profesör Baki Komsuoğlu Bulvarı'na bağlanır. Çalışılan kesimde
art arda üç ışıklı kavşak vardır.

![Çalışma alanı ve çevresi](../images/konum_osm_genis.png)

*Şekil 2.1. Çalışma alanı ve çevresindeki yollar. Kırmızı noktalar OpenStreetMap'te kayıtlı trafik
ışıklarıdır. Veri: © OpenStreetMap katkıcıları, ODbL.*

| Kavşak | Kesişen yollar | Tür | Yaklaşık konum (enlem, boylam) |
|---|---|---|---|
| K1 | Gazanfer Bilge Bulvarı × Eski İstanbul Caddesi | T kavşak | 40,7826, 29,9310 |
| K2 | Gazanfer Bilge Bulvarı × güneybatı bağlantı yolu | T kavşak | 40,7808, 29,9322 |
| K3 | Gazanfer Bilge Bulvarı × mahalle sokakları | 4 kollu | 40,7782, 29,9378 |

*Tablo 2.1. Seçilen kavşaklar. K1–K2 arası yaklaşık 233 m, K2–K3 arası yaklaşık 550 m'dir.*

![Üç kavşağın yakın görünümü](../images/konum_osm_yakin.png)

*Şekil 2.2. Kavşakların yakın görünümü. Kuzeybatıdan güneydoğuya doğru ışık grupları K1, K2 ve K3'tür.
Veri: © OpenStreetMap katkıcıları, ODbL.*

**Seçim gerekçesi.**

- Üç ışıklı kavşak aynı bulvar üzerinde art arda gelir. Kavşakların birbirini etkilemesi bu sayede
  gözlenebilir.
- Trafik ışıkları OpenStreetMap'te işaretlidir; kavşakların ışıklı olduğu varsayılmamıştır.
- Çalışılan kesimde raylı sistem, hemzemin geçit ve ışıklı yaya geçidi yoktur. Bunlar kontrol
  problemine ek kurallar getirirdi.
- Bulvar bölünmüş ve çok şeritlidir. Talep artışı (S2) ve şerit kapanması (S3) senaryoları bu
  yapıya uygundur.

**Elenen adaylar.**

| Aday | Elenme nedeni |
|---|---|
| Gazi Mustafa Kemal Bulvarı | Tramvay hemzemin geçidi |
| Sahil yolu | Çok sayıda raylı geçit ve iç içe paralel yollar |
| Milli İrade Meydanı kavşağı | Tek büyük kavşak; art arda kavşak yapısı yok |

*Tablo 2.2. Değerlendirilen diğer konumlar.*

Harita verisi 25.11.2026 tarihinde OpenStreetMap'ten indirilmiştir ve depoda saklanır
(`sumo/osm/gazanfer_bilge_kuzey.osm`). Böylece ağ, haritadaki sonraki değişikliklerden etkilenmeden
aynı veriyle yeniden üretilebilir.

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

Ağ üretiminden sonra kısa bir kontrol simülasyonu çalışır (`--smoke-test`): ağın kenarlarından
saatte yaklaşık 1200 rastgele araç, sabit plan, 2400 s. Ağın son hâlinde 600 yolculuğun hepsi
tamamlanır; ortalama bekleme 94 s'dir ve 7 araç sıkıştığı için ışınlanır (SUMO'nun kilitlenme
göstergesi). Bu test ağın kilitlenmeden çalıştığını denetler; deney talebi değildir. Ağın ilk
sürümünde aynı test saatte 1800 araçta belirgin sıkışma göstermişti; senaryo talepleri bu yüzden
bunun altında tutuldu (bölüm 3.4).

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

S3 için önce yalnızca şerit kapatma denendi, ancak bu ağda gecikmeyi artırmadı. Seçim denemelerinde
(sabit plan P0, 3 seed) K2_SE'nin sol şeridi kapatıldığında ortalama bekleme S1'e göre **düştü**
(45–59 s yerine 34–41 s). Darboğaz, K1'e akan trafiği kısıyor ve oradaki sıkışmayı hafifletiyordu.
Sağ şeridin kapanmasının etkisi seed'e göre değişti; K2_NW'de etki küçüktü. Gerçek yol
çalışmalarında olduğu gibi açık şeritte hız sınırı da düşürüldüğünde bekleme her seed'de belirgin
biçimde arttı (63–70 s) ve K2_SE'nin kuyruğu yaklaşık iki katına çıktı. S3 bu yüzden şerit
kapanması ve hız sınırının birlikte uygulanması olarak tanımlandı.

Bu paragraftaki ve bölüm 3.1–3.4'teki seçim denemesi sayıları, senaryolar belirlenirken yapılan
denemelerden alınmıştır. Bu denemelerde simülasyon, son araçların ağdan çıkabilmesi için 2400 s'ye
kadar sürdürülmüştür; bu yüzden deney sonuçlarıyla birebir aynı değildir. Deney koşuları 1800 s'de
biter (Tablo 6.2). Deneylerin sabit zamanlı koşularında da S3 her seed'de S1'den belirgin biçimde
kötüdür: ortalama bekleme seed 1, 2 ve 3 için S1'de 40,6 / 39,0 / 51,8 s, S3'te 60,0 / 50,9 / 62,3 s'dir.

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

Veri hattı `docker compose up -d --wait` komutuyla başlar. Başlatma sırası sağlık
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

![Dashboard: anlık durum ve kuyruklar](../images/dashboard_durum_kuyruk.png)

*Şekil 4.2. Dashboard'un anlık durum ve kuyruk bölümleri: üç kavşağın en yoğun kol kuyruğu, seçili
planlar, sistem göstergeleri, kuyruk ve bekleme serileri. Deneydeki S2, adaptif, seed 1 koşusuna
aittir; görüntü koşudan sonra saklanan veriden alındığı için alarm paneli boştur. Kesikli çizgiler
genel görsel eşiklerdir (5 ve 10 araç); karar servisi Tablo 5.3'teki kavşağa özgü eşikleri kullanır.*

![Dashboard: sinyal planları ve gecikme](../images/dashboard_planlar.png)

*Şekil 4.3. Aynı koşunun sinyal planı zaman çizelgesi, gecikmeleri ve plan komutları. Zaman ekseni
gerçek saattir; simülasyon 5 kat hızlı yürütülmüştür. Koşudaki 17 plan değişikliğinin 8'i en yoğun
kavşak olan K2'dedir.*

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

**Daha küçük bir bilgisayarda deneme.** Yukarıdaki ölçümler 16 GB RAM'li bilgisayara aittir. Sistem,
README adımları izlenerek 8 GB RAM'li ikinci bir bilgisayara sıfırdan kurulmuş ve bir adaptif koşu
(S1, seed 1) tekrarlanmıştır. 18 000 mesaj yine kayıpsız işlenmiş, ancak gecikme belirgin biçimde
artmıştır: Spark gecikmesinin p95 değeri 27,6 s'ye, uçtan uca gecikmenin medyanı yaklaşık 14 s'ye
çıkmıştır. Sistem bu bilgisayarda çalışır, fakat gecikme donanıma bağlıdır; 5 kat hız için 16 GB RAM
önerilir.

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

### 6.1 Karşılaştırılan yaklaşımlar

| Yaklaşım | Tanım |
|---|---|
| Sabit zamanlı (baseline) | Üç kavşak da koşu boyunca P0 planında kalır (39 s / 39 s yeşil, 90 s döngü) |
| Adaptif | Koşu P0 ile başlar; karar servisi bölüm 5'teki kurallarla P0–P3 arasında plan değiştirir |

*Tablo 6.1. Karşılaştırılan kontrol yaklaşımları.*

İki modda da aynı veri hattı çalışır. Sabit koşularda da ölçümler Kafka ve Spark'tan geçer, yalnızca
plan komutu üretilmez. Böylece iki mod arasındaki tek fark kontrol kararıdır.

### 6.2 Deney matrisi

| Parametre | Değer |
|---|---|
| Senaryolar | S1, S2, S3 (Tablo 3.3) |
| Kontrol modları | Sabit zamanlı (P0), adaptif |
| Seed'ler | 1, 2, 3 |
| Toplam koşu | 3 × 2 × 3 = 18 |
| Koşu süresi | 1800 simülasyon saniyesi, 1 s adım |
| Isınma | İlk 300 s |
| Simülasyon hızı | Gerçek zamanın 5 katı (koşu başına 6 dakika) |

*Tablo 6.2. Deney matrisi (`config/experiments.yaml`).*

Seed, araçların geliş anlarını ve rotalarını belirler. Aynı senaryo ve seed için iki mod birebir aynı
rota dosyasını, süreyi ve başlangıç koşullarını kullanır (bölüm 3.4). Sonuçlar bu nedenle eşleştirilmiş
olarak, yani aynı seed'in sabit ve adaptif koşusu yan yana konarak karşılaştırılabilir.

### 6.3 Metrikler

| Metrik | Tanım | Kaynak |
|---|---|---|
| Ortalama bekleme süresi | Aracın yolculuğu boyunca durarak geçirdiği toplam süre, araç ortalaması | `tripinfo` |
| Ortalama yolculuk süresi | Aracın ağda geçirdiği süre | `tripinfo` |
| Ortalama zaman kaybı | İdeal hızın altında gitmekten kaynaklanan gecikme | `tripinfo` |
| Ortalama durma sayısı | Aracın bekleme durumuna geçme sayısı | `tripinfo` |
| Ortalama hız | Bütün araçların toplam yolu ÷ toplam süresi | `tripinfo` |
| Araç başına CO₂ | SUMO emisyon modelinin hesapladığı toplam CO₂ ÷ araç sayısı | `tripinfo` |
| Tamamlanan yolculuk (throughput) | Koşu bitmeden (1800 s içinde) hedefine ulaşan araç sayısı | `tripinfo` |
| Ortalama kuyruk | 15 s'lik pencerelerde üç kavşağın toplam kuyruğu, pencere ortalaması | Spark özetleri |
| En büyük kuyruk | Aynı serinin en yüksek pencere değeri | Spark özetleri |

*Tablo 6.3. Karşılaştırma metrikleri. Sistem metrikleri bölüm 4.7'de tanımlanmıştır.*

Isınma dönemi yalnızca kuyruk metriklerinden çıkarılır. Araç metrikleri koşudaki bütün araçları
kapsar: ısınma sırasında ağa girenler ve koşu sonunda yolda kalanlar da dahildir. Yolda kalan araçlar
dışarıda bırakılsaydı, sıkışmanın en çok etkilediği araçlar hesaba katılmazdı.

İyileşme, sabit zamanlı koşuya göre yüzde olarak hesaplanır:

`iyileşme = (sabit − adaptif) / sabit × 100`

Hız ve tamamlanan yolculuk gibi büyük değerin daha iyi olduğu metriklerde işaret ters çevrilir. Yani
pozitif değer her zaman adaptif kontrolün daha iyi olduğunu gösterir. Tablolarda üç seed'in ortalaması
ve örneklem standart sapması verilir. İyileşme yüzdesi bu ortalamalardan hesaplanır. Ayrıca seed bazında
en küçük ve en büyük iyileşme ile adaptif kontrolün daha iyi olduğu seed sayısı raporlanır. Üç seed,
istatistiksel anlamlılık testi için az olduğundan böyle bir test yapılmamıştır.

### 6.4 Koşuların yürütülmesi

Koşular `scripts/run_adaptive.py` ile, aynı bilgisayarda art arda yapılmıştır. Betik her koşudan önce
Spark işinin durumunu sıfırlar ve karar servisini yeniden başlatır; böylece bir koşu diğerini
etkilemez. Koşu sonunda köprünün gönderdiği mesaj sayısı veritabanındaki kayıt sayısıyla karşılaştırılır.
Spark'ın attığı kayıt olup olmadığı da denetlenir. 18 koşunun hepsi bu denetimlerden geçmiştir.

Tablolar ve grafikler `scripts/analyze_results.py` ile üretilir; sayılar elle girilmemiştir. Deneyler
aşağıdaki komutlarla yeniden yapılabilir:

```bash
python scripts/run_adaptive.py --mode fixed
python scripts/run_adaptive.py
docker compose run --rm sumo python scripts/analyze_results.py
```

## 7. Sonuçlar

### 7.1 Bekleme süresi

Adaptif kontrol, araç başına ortalama bekleme süresini üç senaryoda da azaltmıştır. Dokuz eşleşmenin
hepsinde adaptif koşu, aynı seed'in sabit koşusundan iyidir.

| Senaryo | Sabit (s) | Adaptif (s) | İyileşme | Seed aralığı |
|---|---|---|---|---|
| S1 – Normal trafik | 43,8 ± 7,0 | 38,6 ± 4,0 | **%11,8** | %6,3 – %16,6 |
| S2 – Talep artışı | 71,2 ± 12,7 | 54,4 ± 5,1 | **%23,6** | %14,4 – %28,2 |
| S3 – Yol çalışması | 57,7 ± 6,0 | 39,7 ± 1,2 | **%31,2** | %24,7 – %34,9 |

*Tablo 7.1. Araç başına ortalama bekleme süresi (3 seed ortalaması ± standart sapma).*

![Ortalama bekleme süresi](../../experiments/results/figures/bekleme_suresi.png)

*Şekil 7.1. Ortalama bekleme süresi. Çubuklar üç seed'in ortalamasını, çizgiler standart sapmayı,
noktalar tek tek seed'leri gösterir.*

Kazanç, trafiğin bozulduğu S2 ve S3 senaryolarında normal trafiktekinden büyüktür. Adaptif koşularda
seed'ler arasındaki yayılım da daha küçüktür. Bu fark en çok S3'te belirgindir: standart sapma sabit
kontrolde 6,0 s, adaptif kontrolde 1,2 s'dir.

### 7.2 Diğer trafik metrikleri

| Metrik | S1 | S2 | S3 |
|---|---|---|---|
| Ortalama yolculuk süresi (s) | 202,8 → 196,0 (%3,4) | 246,0 → 227,9 (%7,4) | 228,4 → 205,7 (%9,9) |
| Ortalama zaman kaybı (s) | 98,5 → 90,5 (%8,1) | 146,1 → 125,6 (%14,1) | 120,7 → 94,7 (%21,5) |
| Ortalama durma sayısı | 2,1 → 1,9 (%9,8) | 3,4 → 2,8 (%19,4) | 2,4 → 2,0 (%19,4) |
| Ortalama hız (km/s) | 32,1 → 33,7 (%4,7) | 26,6 → 29,4 (%10,5) | 28,2 → 32,1 (%13,8) |
| Ortalama kuyruk (araç) | 21,4 → 18,7 (%12,8) | 38,1 → 29,2 (%23,4) | 29,0 → 19,6 (%32,6) |
| En büyük kuyruk (araç) | 55,0 → 49,4 (%10,3) | 92,4 → 64,6 (%30,1) | 73,5 → 51,5 (%29,9) |
| Araç başına CO₂ (g) | 596,7 → 594,3 (%0,4) | 659,3 → 641,5 (%2,7) | 620,7 → 602,2 (%3,0) |
| Tamamlanan yolculuk (araç) | 798,7 → 811,7 (%1,6) | 876,0 → 906,3 (%3,5) | 784,3 → 813,3 (%3,7) |

*Tablo 7.2. Diğer metrikler, sabit → adaptif (parantez içinde iyileşme). Kuyruk değerleri üç kavşağın
toplamıdır. Standart sapmalar `experiments/results/results.md` dosyasındadır.*

![Metrik başına iyileşme](../../experiments/results/figures/iyilesme_metrikler.png)

*Şekil 7.2. Adaptif kontrolün sabit kontrole göre metrik başına iyileşmesi.*

Bütün metriklerin ortalaması adaptif kontrol lehinedir. En büyük iyileşmeler bekleme süresinde ve
kuyruktadır. Yolculuk süresindeki iyileşme oran olarak daha küçüktür, çünkü yolculuğun büyük bölümü
ışıkta beklemeden geçen sürüştür. CO₂ farkı ise çok küçüktür. S1'de üç seed'in birinde adaptif koşunun
CO₂ değeri sabit koşudan %1,1 yüksek çıkmıştır; bu metrikte S1 için bir kazançtan söz edilemez.

### 7.3 Kavşak bazında kuyruk

| Kavşak | S1 | S2 | S3 |
|---|---|---|---|
| K1 | 5,1 → 5,3 (**−%3,1**) | 7,0 → 7,4 (**−%5,5**) | 5,0 → 4,8 (%3,1) |
| K2 | 11,5 → 9,0 (%21,5) | 23,2 → 16,5 (%28,7) | 18,9 → 10,4 (%45,0) |
| K3 | 4,8 → 4,4 (%8,9) | 7,9 → 5,2 (%33,6) | 5,1 → 4,3 (%15,5) |

*Tablo 7.3. Kavşak başına ortalama kuyruk (araç), sabit → adaptif. Negatif değer kuyruğun arttığını
gösterir.*

Kazancın kaynağı ağırlıklı olarak en yoğun kavşak olan K2'dir. K1'de ise kuyruk S1 ve S2'de biraz
artmıştır. Artış ortalama 0,2–0,4 araçtır ve K2 ile K3'teki azalmadan küçüktür. Yani adaptif kontrol
ağın toplamını iyileştirirken her kavşağı her senaryoda iyileştirmemiştir. Olası nedeni bölüm 8'de ele
alınmıştır.

### 7.4 Kuyruğun zaman içindeki değişimi

Aşağıdaki grafikler her senaryonun seed 1 koşularını örnek olarak gösterir. Kuyruktaki düzenli iniş ve
çıkışlar 90 saniyelik ışık döngüsünden kaynaklanır.

![S1 kuyruk zaman grafiği](../../experiments/results/figures/kuyruk_S1.png)

*Şekil 7.3. S1, seed 1: kavşak kuyrukları. İki eğri koşunun büyük bölümünde neredeyse aynıdır; bu
koşuda yalnızca 3 plan değişikliği olmuştur. Fark, K2'de yaklaşık 1200. saniyeden sonra açılır.*

![S2 kuyruk zaman grafiği](../../experiments/results/figures/kuyruk_S2.png)

*Şekil 7.4. S2, seed 1: talep artışı 600–1200. saniyeler arasındadır. Artış bittikten sonra K3'teki
kuyruk adaptif koşuda düşük kalırken sabit koşuda yüksek seyreder. K1'de adaptif koşunun 1150. saniye
dolayındaki tepe değeri, Tablo 7.3'teki K1 artışının bir örneğidir.*

![S3 kuyruk zaman grafiği](../../experiments/results/figures/kuyruk_S3.png)

*Şekil 7.5. S3, seed 1: yol çalışması 500–1300. saniyeler arasındadır. 800. saniyeden sonra K2'deki
kuyruk sabit koşuda çoğunlukla 20–35 araç arasında kalır; adaptif koşuda çoğu döngüde çok daha düşük
değerlere iner.*

### 7.5 Plan değişiklikleri ve sistem performansı

Adaptif koşularda toplam 83 plan değişikliği uygulanmıştır: 41'i P1'e, 23'ü P0'a, 14'ü P2'ye ve 5'i
P3'e geçiştir. Koşu başına değişiklik sayısı S1'de 3–10, S2'de 14–17, S3'te 3–7'dir. En çok değişiklik,
talebin koşu içinde değiştiği S2'de görülür. Sabit koşularda hiç plan değişikliği olmamıştır.

Veri hattı bütün koşularda ölçümleri kayıpsız işlemiştir. Uçtan uca gecikmenin medyanı 2,2 s, %95'lik
dilimi 2,6 s'dir (bölüm 4.7).

## 8. Tartışma ve sınırlılıklar

### 8.1 Sonuçların yorumu

Adaptif kontrol, P0 planına göre her senaryoda ve her seed'de bekleme süresini azaltmıştır. Kazanç
normal trafikte en küçüktür (S1 %11,8); talep artışında (S2 %23,6) ve yol çalışmasında (S3 %31,2)
büyür. Bu beklenen bir sonuçtur: trafik olağan düzeydeyken sistem çoğunlukla P0'da kalır ve sabit
kontrolden az ayrılır. Yoğunluk arttığında ise eşikler aşılır ve yeşil süresi yoğun yöne kayar.

Adaptif koşularda seed'ler arası yayılımın küçülmesi, sistemin en çok kötü giden koşullarda işe
yaradığına işaret eder. Üç senaryoda da saniye olarak en büyük azalma, sabit kontrolün en çok
zorlandığı seed'de görülmüştür. Yine de yalnızca üç seed vardır; yayılım değerleri kesin sonuç değil, eğilim olarak
okunmalıdır.

### 8.2 Sabit P1 planıyla karşılaştırma

Karşılaştırmanın temelindeki P0, ana yola ve yan yollara eşit yeşil verir. Çalışılan ağda ise trafiğin
büyük bölümü ana yoldadır. Bu yüzden kazancın ne kadarının uyarlamadan, ne kadarının P0'ın zayıf bir
plan olmasından geldiği ayrıca incelenmiştir. Dört plan, baştan sona hiç değiştirilmeden, çevrimdışı
simülatörle aynı rota dosyalarında çalıştırılmıştır:

| Senaryo | Sabit P0 | Sabit P1 | Sabit P2 | Sabit P3 | Adaptif (veri hattı) |
|---|---|---|---|---|---|
| S1 | 43,8 | **19,6** | 127,4 | 29,1 | 38,6 |
| S2 | 71,2 | **31,3** | 169,1 | 52,8 | 54,4 |
| S3 | 57,7 | **22,2** | 190,5 | 61,7 | 39,7 |

*Tablo 8.1. Ortalama bekleme süresi (s, 3 seed ortalaması). Sabit planlar çevrimdışı simülatörle, adaptif
sonuçlar veri hattı üzerinden elde edilmiştir. Çevrimdışı P0 sonuçları, veri hattındaki sabit koşularla
aynıdır.*

**Ana yola sürekli öncelik veren sabit P1 planı, üç senaryoda da adaptif kontrolden daha iyidir.** Yani
bu çalışma, adaptif kontrolün her sabit plandan üstün olduğunu göstermez; yalnızca eşit süreli P0
planına göre iyileşme sağladığını gösterir. Bunun olası nedenleri şunlardır:

- Üç senaryoda da ana yol baskındır; S2 ve S3'teki bozulmalar da ana yoldadır. Yan yolun uzun süre
  öncelik gerektirdiği bir senaryo denenmemiştir.
- Adaptif sistem P0 ile başlar ve kuyruk azaldığında P0'a döner. Yani zamanının bir bölümünü bu ağ için
  zayıf olan planda geçirir.
- Eşik aşılıp üç pencere geçene kadar plan değişmez; bu sürede kuyruk birikir.
- Yan yol kuyruğu eşiği aşınca seçilen P2, ana yolun yeşilini 27 saniyeye düşürür. P2'nin tek başına
  çok kötü sonuç vermesi, bu geçişlerin ana yola maliyetinin yüksek olabileceğini gösterir.

Öte yandan P1'in en iyi plan olduğu, ancak talep bilindikten ve planlar denendikten sonra
söylenebilir. Aynı tablo yanlış seçilmiş bir sabit planın (P2) ne kadar kötü sonuç verebildiğini de
gösterir. En doğrudan iyileştirme, varsayılan planın P0 yerine kavşağın olağan trafiğinden seçilmesi ve
uyarlamanın bu daha iyi başlangıç üzerinden yapılmasıdır.

### 8.3 Gecikmenin etkisi

Adaptif kazanç S1 ve S2'de, veri hattı olmadan yapılan çevrimdışı tahminden düşük çıkmıştır (S1 %17,8
yerine %11,8; S2 %33,1 yerine %23,6). S3'te iki değer birbirine çok yakındır (%31,6 ve %31,2). En olası
neden gecikmedir: çevrimdışı simülatörde karar anında uygulanır, veri hattında ise yaklaşık 2 saniye
sonra uygulanır. Simülasyon 5 kat hızlı olduğundan bu, trafik açısından yaklaşık 10 saniyedir. Gerçek
zamanlı (1 kat hızda) çalışmada aynı işleme gecikmesinin trafiğe etkisi daha küçük olur. Bu etki ayrı
bir deneyle ölçülmemiştir.

### 8.4 Sınırlılıklar

- **K1 kuyruğu.** Adaptif kontrolde K1'in ortalama kuyruğu S1'de %3,1, S2'de %5,5 artmıştır. Olası bir
  neden, K1'in ana yol eşiğinin (6,2 araç) düşük olması ve kavşağın sık plan değiştirmesidir; S2'deki
  47 plan değişikliğinin 21'i K1'dedir. Bir diğeri,
  K2'de rahatlayan trafiğin K1'e daha hızlı ulaşmasıdır. Kavşaklar birbirinden bağımsız karar verir;
  aralarında eşgüdüm yoktur. Sonuç görüldükten sonra eşik değiştirilip koşular tekrarlanmamıştır, çünkü
  bu, sistemi sonuca göre ayarlamak olurdu.
- **Parametre seçimi.** Plan histerezisi ve yan yol alt sınırı, S1–S3'ün çevrimdışı sonuçlarına bakılarak
  seçilmiştir (bölüm 5.7). S2 ve S3 bu nedenle tamamen bağımsız test senaryoları değildir.
- **CO₂.** Fark %0,4–3,0 arasındadır ve S1'de her seed'de aynı yönde değildir. Çevresel bir kazanç
  sonucuna varılamaz.
- **Örneklem.** Her senaryo üç seed ile çalıştırılmıştır; istatistiksel anlamlılık testi yapılmamıştır.
- **Trafik talebi.** Talep sentetiktir, gerçek sayımla doğrulanmamıştır. S2'deki artış ani başlar ve
  biter.
- **Ağ modeli.** K2'deki bir bağlantı ağdan çıkarılmıştır (bölüm 3.1). Kuyruk her kolda yaklaşık 100 m
  boyunca ölçülür; daha uzun kuyruklar eksik sayılır.
- **Sinyal planları.** Plan sayısı ve yeşil süreleri elle seçilmiştir, en iyileme yapılmamıştır. Işıklı
  yaya geçişi modellenmemiştir.

## 9. Sonuç

Bu projede, gerçek bir yol ağındaki üç kavşağı izleyen ve sinyal planlarını trafiğe göre değiştiren uçtan
uca bir sistem geliştirilmiştir. SUMO'dan alınan ölçümler Kafka ve Spark Structured Streaming ile
işlenir, karar ayrı bir serviste eşik kurallarıyla verilir ve seçilen plan simülasyona geri uygulanır.
Sistemin tüm servisleri tek bir Docker Compose komutuyla başlar ve ikinci bir bilgisayarda sıfırdan
kurularak doğrulanmıştır.

Bölüm 1'deki iki soruya verilen yanıtlar şöyledir:

- **Adaptif kontrol bekleme süresini ve kuyruğu azaltır mı?** Sabit P0 planına göre evet: ortalama
  bekleme üç senaryoda %11,8, %23,6 ve %31,2; toplam kuyruk %12,8, %23,4 ve %32,6 azalmıştır. Ancak ana
  yola öncelik veren sabit P1 planı bu ağda ve bu talepte adaptif kontrolden daha iyi sonuç vermiştir.
- **Veri hattı döngüyü kayıpsız ve düşük gecikmeyle çalıştırabilir mi?** Evet: 18 koşuda 324 000 kayıt
  kayıpsız işlenmiş, uçtan uca gecikmenin medyanı 2,2 s olmuştur. Gecikme donanıma bağlıdır ve 8 GB RAM'li
  bilgisayarda yaklaşık 14 saniyeye çıkmıştır.

Çalışmanın temel çıkarımı, eşik tabanlı uyarlamanın başarısının yalnızca eşiklere değil, varsayılan plana
ve plan kümesine de bağlı olduğudur. Sonraki adımlar olarak varsayılan planın kavşağın olağan trafiğinden
seçilmesi, yan yolun baskın olduğu senaryoların denenmesi, komşu kavşaklar arasında eşgüdüm kurulması,
deneylerin daha çok seed'le ve gerçek trafik sayımlarıyla tekrarlanması önerilir.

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
