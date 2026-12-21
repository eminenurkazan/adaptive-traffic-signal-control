# decision_service

`traffic.metrics` topic'ini okur, `config/thresholds.yaml`'daki kurallarla kavşak başına plan
kararı verir ve sadece plan değişeceği zaman `signal.commands`'a komut yazar.
Mesaj formatları: `docs/contracts.md`.

| Dosya | Görev |
|---|---|
| `logic.py` | Kurallar (Kafka'dan bağımsız, testler bunu dener) |
| `service.py` | Kafka okuma/yazma, pencere kayıtlarını biriktirme |

Kurallar:

1. **Seviye (kol bazında):** HIGH = kuyruk ≥ `q_high` veya doluluk ≥ `occ_high`; MEDIUM = kuyruk ≥ `q_med`; LOW = diğer.
   Eşikler kavşak ve yol tipine (ana yol / yan yol) göre ayrı verilebilir.
2. **Kavşak seviyesi:** kollarının en yüksek seviyesi (komutta `level` alanı).
3. **Hedef plan:** sadece ana yol HIGH → P1, sadece yan yol HIGH → P2, ikisi de → P3. Hiçbiri HIGH değilse
   P0'a ancak o anki planın öncelik verdiği kollar LOW'a inince dönülür (plan histerezisi).
4. **Ardışık pencere:** hedef `consecutive_windows` pencere üst üste aynı olmalı.
5. **Histerezis:** HIGH'tan çıkmak için kuyruğun `q_high × exit_ratio` altına inmesi gerekir.
6. **En kısa kontrol aralığı:** bir kavşakta iki plan değişikliği arasında en az `min_control_interval_s` (simülasyon saniyesi).

Sadece adaptif koşulara komut gönderir (koşu kimliğindeki mod, örn. `S1_adaptive_seed1`);
sabit zamanlı koşular aynı veri hattından geçer ama plan değişmez.
