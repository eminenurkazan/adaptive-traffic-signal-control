# spark_job

Spark Structured Streaming: `traffic.raw`'ı okur, `event_time_ms` üzerinden
`WINDOW_SECONDS` uzunluğunda pencerelerle kavşak/yaklaşım bazında ortalamaları hesaplar
ve `traffic.metrics`'e yazar. Karar vermez.
