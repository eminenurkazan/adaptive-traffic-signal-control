-- ClickHouse şeması: her Kafka topic'i için
--   kafka_<ad>  (Kafka engine: topic'i okur, veri tutmaz)
--   <ad>        (MergeTree: kalıcı tablo)
--   <ad>_mv     (materialized view: kafka_<ad> -> <ad>, ek kod gerekmez)
-- Mesaj formatları: docs/contracts.md.
-- ${...} yer tutucularını clickhouse/init.sh ortam değişkenleriyle (.env -> docker-compose) doldurur;
-- broker ve topic adları koda yazılmaz.
-- Bu dosya ClickHouse veri klasörü boşken (ilk açılışta) bir kez çalışır; şema değişirse
-- clickhouse-data volume'u silinip container yeniden başlatılır (bkz. clickhouse/README.md).
-- ingested_at: satırın ClickHouse'a yazıldığı an (kayıt/sn ve gecikme ölçümü için).

CREATE DATABASE IF NOT EXISTS traffic;

-- ---------------------------------------------------------------- traffic.raw
CREATE TABLE IF NOT EXISTS traffic.raw
(
    run_id          LowCardinality(String),
    scenario        LowCardinality(String),
    control_mode    LowCardinality(String),
    tls_id          LowCardinality(String),
    approach        LowCardinality(String),
    sim_time        Float64,
    event_time_ms   Int64,
    produced_at_ms  Int64,
    active_program  LowCardinality(String),
    queue_len       UInt32,
    waiting_time    Float64,
    mean_speed      Nullable(Float64),
    occupancy       Float64,
    veh_count       UInt32,
    ingested_at     DateTime64(3),
    produced_at     DateTime64(3) ALIAS fromUnixTimestamp64Milli(produced_at_ms)
)
ENGINE = MergeTree
ORDER BY (run_id, tls_id, approach, sim_time);

CREATE TABLE IF NOT EXISTS traffic.kafka_raw
(
    run_id          String,
    scenario        String,
    control_mode    String,
    tls_id          String,
    approach        String,
    sim_time        Float64,
    event_time_ms   Int64,
    produced_at_ms  Int64,
    active_program  String,
    queue_len       UInt32,
    waiting_time    Float64,
    mean_speed      Nullable(Float64),
    occupancy       Float64,
    veh_count       UInt32
)
ENGINE = Kafka
SETTINGS kafka_broker_list = '${KAFKA_BOOTSTRAP_INTERNAL}',
         kafka_topic_list = '${TOPIC_RAW}',
         kafka_group_name = 'clickhouse_raw',
         kafka_format = 'JSONEachRow',
         kafka_flush_interval_ms = ${CLICKHOUSE_KAFKA_FLUSH_MS},
         kafka_skip_broken_messages = 1000;

CREATE MATERIALIZED VIEW IF NOT EXISTS traffic.raw_mv TO traffic.raw AS
SELECT *, now64(3) AS ingested_at
FROM traffic.kafka_raw;

-- ------------------------------------------------------------ traffic.metrics
-- Spark en az bir kez yazar (yeniden başlatmada son batch tekrar gelebilir).
-- ReplacingMergeTree aynı pencere kaydının kopyalarını birleştirir; kesin sonuç için FINAL kullanın.
CREATE TABLE IF NOT EXISTS traffic.metrics
(
    run_id              LowCardinality(String),
    tls_id              LowCardinality(String),
    approach            LowCardinality(String),
    window_start_ms     Int64,
    window_end_ms       Int64,
    avg_queue           Float64,
    avg_wait            Float64,
    avg_speed           Nullable(Float64),
    avg_occupancy       Float64,
    sample_count        UInt32,
    max_produced_at_ms  Int64,
    emitted_at_ms       Int64,
    ingested_at         DateTime64(3),
    max_produced_at     DateTime64(3) ALIAS fromUnixTimestamp64Milli(max_produced_at_ms)
)
ENGINE = ReplacingMergeTree(ingested_at)
ORDER BY (run_id, tls_id, approach, window_start_ms);

CREATE TABLE IF NOT EXISTS traffic.kafka_metrics
(
    run_id              String,
    tls_id              String,
    approach            String,
    window_start_ms     Int64,
    window_end_ms       Int64,
    avg_queue           Float64,
    avg_wait            Float64,
    avg_speed           Nullable(Float64),
    avg_occupancy       Float64,
    sample_count        UInt32,
    max_produced_at_ms  Int64,
    emitted_at_ms       Int64
)
ENGINE = Kafka
SETTINGS kafka_broker_list = '${KAFKA_BOOTSTRAP_INTERNAL}',
         kafka_topic_list = '${TOPIC_METRICS}',
         kafka_group_name = 'clickhouse_metrics',
         kafka_format = 'JSONEachRow',
         kafka_flush_interval_ms = ${CLICKHOUSE_KAFKA_FLUSH_MS},
         kafka_skip_broken_messages = 1000;

CREATE MATERIALIZED VIEW IF NOT EXISTS traffic.metrics_mv TO traffic.metrics AS
SELECT *, now64(3) AS ingested_at
FROM traffic.kafka_metrics;

-- ------------------------------------------------------------ signal.commands
CREATE TABLE IF NOT EXISTS traffic.commands
(
    run_id                  LowCardinality(String),
    tls_id                  LowCardinality(String),
    program_id              LowCardinality(String),
    previous_program_id     LowCardinality(String),
    level                   LowCardinality(String),
    reason                  String,
    window_end_ms           Int64,
    source_produced_at_ms   Int64,
    decided_at_ms           Int64,
    ingested_at             DateTime64(3),
    decided_at              DateTime64(3) ALIAS fromUnixTimestamp64Milli(decided_at_ms)
)
ENGINE = MergeTree
ORDER BY (run_id, tls_id, decided_at_ms);

CREATE TABLE IF NOT EXISTS traffic.kafka_commands
(
    run_id                  String,
    tls_id                  String,
    program_id              String,
    previous_program_id     String,
    level                   String,
    reason                  String,
    window_end_ms           Int64,
    source_produced_at_ms   Int64,
    decided_at_ms           Int64
)
ENGINE = Kafka
SETTINGS kafka_broker_list = '${KAFKA_BOOTSTRAP_INTERNAL}',
         kafka_topic_list = '${TOPIC_COMMANDS}',
         kafka_group_name = 'clickhouse_commands',
         kafka_format = 'JSONEachRow',
         kafka_flush_interval_ms = ${CLICKHOUSE_KAFKA_FLUSH_MS},
         kafka_skip_broken_messages = 1000;

CREATE MATERIALIZED VIEW IF NOT EXISTS traffic.commands_mv TO traffic.commands AS
SELECT *, now64(3) AS ingested_at
FROM traffic.kafka_commands;

-- ------------------------------------------------------------- signal.applied
CREATE TABLE IF NOT EXISTS traffic.applied
(
    run_id                  LowCardinality(String),
    tls_id                  LowCardinality(String),
    program_id              LowCardinality(String),
    previous_program_id     LowCardinality(String),
    level                   LowCardinality(String),
    reason                  String,
    window_end_ms           Int64,
    source_produced_at_ms   Int64,
    decided_at_ms           Int64,
    applied_at_ms           Int64,
    applied_sim_time        Float64,
    ingested_at             DateTime64(3),
    applied_at              DateTime64(3) ALIAS fromUnixTimestamp64Milli(applied_at_ms),
    -- docs/contracts.md "Gecikme ölçümü"
    end_to_end_ms           Int64 ALIAS applied_at_ms - source_produced_at_ms,
    apply_delay_ms          Int64 ALIAS applied_at_ms - decided_at_ms
)
ENGINE = MergeTree
ORDER BY (run_id, tls_id, applied_at_ms);

CREATE TABLE IF NOT EXISTS traffic.kafka_applied
(
    run_id                  String,
    tls_id                  String,
    program_id              String,
    previous_program_id     String,
    level                   String,
    reason                  String,
    window_end_ms           Int64,
    source_produced_at_ms   Int64,
    decided_at_ms           Int64,
    applied_at_ms           Int64,
    applied_sim_time        Float64
)
ENGINE = Kafka
SETTINGS kafka_broker_list = '${KAFKA_BOOTSTRAP_INTERNAL}',
         kafka_topic_list = '${TOPIC_APPLIED}',
         kafka_group_name = 'clickhouse_applied',
         kafka_format = 'JSONEachRow',
         kafka_flush_interval_ms = ${CLICKHOUSE_KAFKA_FLUSH_MS},
         kafka_skip_broken_messages = 1000;

CREATE MATERIALIZED VIEW IF NOT EXISTS traffic.applied_mv TO traffic.applied AS
SELECT *, now64(3) AS ingested_at
FROM traffic.kafka_applied;

-- -------------------------------------------------- Ölçüm görünümleri (rapor / Grafana)
-- Veri sürekliliği: her koşu ve yaklaşım için beklenen / gelen kayıt ve en büyük boşluk.
-- Adım uzunluğu veriden çıkarılır (ardışık sim_time farklarının en küçüğü).
CREATE VIEW IF NOT EXISTS traffic.continuity AS
SELECT
    run_id,
    approach,
    count()                                                         AS records,
    min(sim_time)                                                   AS first_sim_time,
    max(sim_time)                                                   AS last_sim_time,
    arrayDifference(arraySort(groupArray(sim_time)))                AS diffs,
    arrayMin(arrayFilter(x -> x > 0, diffs))                        AS step_s,
    toUInt64(round((last_sim_time - first_sim_time) / step_s)) + 1  AS expected,
    expected - records                                              AS missing,
    arrayMax(diffs)                                                 AS max_gap_s
FROM traffic.raw
GROUP BY run_id, approach;

-- Koşu özeti: kayıt/sn, süreklilik ve Spark gecikmesi (adaptif koşuların sistem metrikleri).
CREATE OR REPLACE VIEW traffic.run_summary AS
SELECT
    run_id,
    r.records,
    r.wall_s,
    round(r.records / r.wall_s, 1)              AS records_per_s,
    c.expected,
    c.missing,
    round(100 * r.records / c.expected, 2)      AS completeness_pct,
    m.spark_p50_ms,
    m.spark_p95_ms,
    a.commands_applied,
    a.e2e_p50_ms,
    a.e2e_p95_ms
FROM
(
    SELECT run_id, count() AS records,
           (max(produced_at_ms) - min(produced_at_ms)) / 1000 AS wall_s
    FROM traffic.raw GROUP BY run_id
) AS r
LEFT JOIN
(
    SELECT run_id, sum(expected) AS expected, sum(missing) AS missing
    FROM traffic.continuity GROUP BY run_id
) AS c USING (run_id)
LEFT JOIN
(
    SELECT run_id,
           round(quantile(0.5)(emitted_at_ms - max_produced_at_ms))  AS spark_p50_ms,
           round(quantile(0.95)(emitted_at_ms - max_produced_at_ms)) AS spark_p95_ms
    FROM traffic.metrics GROUP BY run_id
) AS m USING (run_id)
LEFT JOIN
(
    SELECT run_id, count() AS commands_applied,
           round(quantile(0.5)(applied_at_ms - source_produced_at_ms))  AS e2e_p50_ms,
           round(quantile(0.95)(applied_at_ms - source_produced_at_ms)) AS e2e_p95_ms
    FROM traffic.applied GROUP BY run_id
) AS a USING (run_id)
SETTINGS join_use_nulls = 1;  -- komut yoksa gecikme 0 değil NULL görünsün
