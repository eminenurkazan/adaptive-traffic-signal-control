# Testler

| Dosya | Neyi dener |
|---|---|
| `test_spark_job.py` | Pencere ortalamaları ve `ALL` kavşak toplamı, sözleşmedeki kurallarla |
| `test_project_files.py` | Sözleşme ↔ ClickHouse şeması, compose ↔ `.env.example`, `thresholds.yaml` ↔ Grafana |
| `test_run_adaptive.py` | Deney matrisi ve sonuç tablosu |
| `test_analyze_results.py` | Deney analizi: tamamlanmayan araçlar dahil metrikler, ısınma sonrası kuyruk, % iyileşme yönü, seed eşleştirme, rapor tabloları |
| `test_calibration.py` | Eşik kalibrasyonu: yüzdelik hesabı, ısınmanın dışlanması, alt sınırlar |
| `test_scenario.py` | S3 yol çalışmasında kapanacak şeritlerin seçimi |
| `test_decision_service.py` | Karar kuralları: seviyeler, ardışık pencere, histerezis, en kısa kontrol aralığı, P0–P3 seçimi, kavşağa özgü eşik, pencere tamponu, sadece adaptif koşulara komut |

```bash
python -m pytest tests          # pyspark + Java yoksa Spark testleri atlanır
```

Spark testlerini yerelde, job'ın kendi imajında çalıştırma:

```bash
docker run --rm -u root -v "${PWD}:/repo" -w /repo -e PYTHONPATH=/opt/spark/python:/opt/spark/python/lib/py4j-0.10.9.7-src.zip --entrypoint sh adaptive-traffic/spark-job:3.5.7 -c "pip install -q pytest && python3 -m pytest -p no:cacheprovider tests/test_spark_job.py"
```

GitHub Actions (`.github/workflows/ci.yml`) her push'ta hepsini çalıştırır.
