# sumo_bridge

SUMO'yu TraCI ile çalıştırır; her simülasyon saniyesinde her kavşak yaklaşımı için kuyruk,
bekleme, hız, doluluk ve araç sayısını `traffic.raw` topic'ine yazar. Mesaj formatı:
`docs/contracts.md`.

| Dosya | Görev |
|---|---|
| `bridge.py` | Simülasyonu çalıştırır, ölçümleri Kafka'ya gönderir, `SIM_SPEED` ile hızı ayarlar |
| `approaches.py` | Hangi şeridin hangi yaklaşıma (K2_NW, K3_E ...) ait olduğunu ağdan çıkarır; `scripts/build_network.py` sonucu `sumo/net/approaches.json`'a yazar |

Çalıştırma (ağ ve rotalar üretildikten sonra, bkz. ana README):

```bash
docker compose --profile sim up sumo-bridge                          # .env'deki senaryo / seed
docker compose run --rm -e SCENARIO=S2 -e SEED=2 sumo-bridge          # tek seferlik farklı ayar
docker compose run --rm -e SIM_SPEED=0 -e SIM_END=180 sumo-bridge     # hızlı deneme
```

Her koşunun çıktıları `sumo/out/<run_id>/` altına yazılır: `tripinfo.xml` (araç başına yolculuk
süresi, bekleme, durma, CO₂), `summary.xml` (adım adım ağ özeti), `run_meta.json` (mesaj sayısı,
gerçek süre, mesaj/s).

Komutlar: her adımda `signal.commands` okunur. Bu koşuya ait komuttaki plan
`traci.trafficlight.setProgram()` ile uygulanır; ışık o anki fazda kalır, sadece süreler değişir.
Sonuç `signal.applied`'a yazılır (uçtan uca gecikme = `applied_at_ms − source_produced_at_ms`).
`CONTROL_MODE` `adaptive` değilse komutlar uygulanmaz: sabit zamanlı koşu da aynı veri hattından
geçer ama hep P0'da kalır.
