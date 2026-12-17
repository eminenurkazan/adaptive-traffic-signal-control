# decision_service

`traffic.metrics` topic'ini okur, `config/thresholds.yaml`'daki kurallara göre
(seviye, ardışık pencere, histerezis, minimum kontrol aralığı) plan değişikliği kararı verir
ve `signal.commands`'a yazar. Spark'tan bağımsız çalışır (analiz ve kontrol katmanları ayrı).
