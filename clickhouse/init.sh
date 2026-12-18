#!/bin/bash
# ClickHouse ilk açılışta (veri klasörü boşken) /docker-entrypoint-initdb.d altındaki bu betiği çalıştırır.
# init.sql içindeki ${...} yer tutucularını ortam değişkenleriyle doldurur ve şemayı kurar.
# Not: entrypoint bu dosyayı "source" edebilir; bu yüzden exit / set -e kullanılmaz.

sed -e "s|\${KAFKA_BOOTSTRAP_INTERNAL}|${KAFKA_BOOTSTRAP_INTERNAL}|g" \
    -e "s|\${TOPIC_RAW}|${TOPIC_RAW}|g" \
    -e "s|\${TOPIC_METRICS}|${TOPIC_METRICS}|g" \
    -e "s|\${TOPIC_COMMANDS}|${TOPIC_COMMANDS}|g" \
    -e "s|\${TOPIC_APPLIED}|${TOPIC_APPLIED}|g" \
    -e "s|\${CLICKHOUSE_KAFKA_FLUSH_MS}|${CLICKHOUSE_KAFKA_FLUSH_MS}|g" \
    /opt/clickhouse-init/init.sql \
  | clickhouse-client --user "${CLICKHOUSE_USER}" --password "${CLICKHOUSE_PASSWORD}" --multiquery

echo "[init.sh] traffic şeması kuruldu (Kafka: ${KAFKA_BOOTSTRAP_INTERNAL})"
