"""
Spark Structured Streaming isi: traffic.raw -> pencere ortalamalari -> traffic.metrics

- Olay zamani: event_time_ms (docs/contracts.md). Pencere WINDOW_SECONDS, watermark WATERMARK_SECONDS.
- Cikis modu: append. Bir pencere, watermark pencere sonunu gectiginde BIR kez yazilir.
- Her pencerede iki tur kayit uretilir (ayni topic, ayni alanlar):
    * yaklasim kaydi   (approach = K2_N ...)
    * kavsak toplami   (approach = "ALL"), foreachBatch icinde yaklasim kayitlarindan hesaplanir.
  Append modunda ayni (run_id, tls_id, pencere) icin tum yaklasimlar ayni mikro-batch'te kapanir,
  cunku watermark tum sorgu icin tektir.

Ayarlar ortam degiskenlerinden okunur (.env -> docker-compose):
    KAFKA_BOOTSTRAP_INTERNAL, TOPIC_RAW, TOPIC_METRICS, WINDOW_SECONDS, WATERMARK_SECONDS,
    SPARK_SHUFFLE_PARTITIONS, SPARK_STARTING_OFFSETS, SPARK_CHECKPOINT_DIR
"""
import os
import sys
import time

from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.streaming import StreamingQueryListener
from pyspark.sql.types import DoubleType, LongType, StringType, StructField, StructType


def env(name: str, default: str) -> str:
    value = os.getenv(name, "").strip()
    return value if value else default


BOOTSTRAP = env("KAFKA_BOOTSTRAP_INTERNAL", "kafka:9092")
TOPIC_RAW = env("TOPIC_RAW", "traffic.raw")
TOPIC_METRICS = env("TOPIC_METRICS", "traffic.metrics")
WINDOW_SECONDS = int(env("WINDOW_SECONDS", "15"))
WATERMARK_SECONDS = int(env("WATERMARK_SECONDS", "5"))
SHUFFLE_PARTITIONS = env("SPARK_SHUFFLE_PARTITIONS", "3")
STARTING_OFFSETS = env("SPARK_STARTING_OFFSETS", "latest")
CHECKPOINT_DIR = env("SPARK_CHECKPOINT_DIR", "/opt/spark/work-dir/checkpoints/metrics")
# Docker healthcheck bu dosyanın son değişme zamanına bakar (bkz. docker-compose.yml)
HEARTBEAT_FILE = Path(env("SPARK_HEARTBEAT_FILE", "/tmp/spark_job_heartbeat"))

ALL_APPROACH = "ALL"
DECIMALS = 3

# traffic.raw semasi (docs/contracts.md). Fazla alanlar yok sayilir.
RAW_SCHEMA = StructType([
    StructField("run_id", StringType()),
    StructField("scenario", StringType()),
    StructField("control_mode", StringType()),
    StructField("tls_id", StringType()),
    StructField("approach", StringType()),
    StructField("sim_time", DoubleType()),
    StructField("event_time_ms", LongType()),
    StructField("produced_at_ms", LongType()),
    StructField("active_program", StringType()),
    StructField("queue_len", DoubleType()),
    StructField("waiting_time", DoubleType()),
    StructField("mean_speed", DoubleType()),
    StructField("occupancy", DoubleType()),
    StructField("veh_count", DoubleType()),
])

# traffic.metrics alan sirasi (docs/contracts.md)
METRIC_FIELDS = [
    "run_id", "tls_id", "approach", "window_start_ms", "window_end_ms",
    "avg_queue", "avg_wait", "avg_speed", "avg_occupancy",
    "sample_count", "max_produced_at_ms", "emitted_at_ms",
]


def log(msg: str) -> None:
    print(f"[spark_job] {msg}", flush=True)


class Heartbeat(StreamingQueryListener):
    """Sorgu her ilerleme bildirdiğinde (veri yokken de ~10 s'de bir) kalp atışı dosyasına dokunur."""

    def _beat(self) -> None:
        HEARTBEAT_FILE.touch()

    def onQueryStarted(self, event) -> None:
        pass  # okuma konumu ilk ilerlemede kesinlesir; o ana kadar "healthy" sayilmaz

    def onQueryProgress(self, event) -> None:
        self._beat()

    def onQueryIdle(self, event) -> None:
        self._beat()

    def onQueryTerminated(self, event) -> None:
        log(f"sorgu durdu: {event.exception or 'hata yok'}")


def build_spark() -> SparkSession:
    return (
        SparkSession.builder.appName("traffic-metrics")
        .config("spark.sql.shuffle.partitions", SHUFFLE_PARTITIONS)
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.ui.enabled", "false")
        .getOrCreate()
    )


def read_raw(spark: SparkSession) -> DataFrame:
    kafka = (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", BOOTSTRAP)
        .option("subscribe", TOPIC_RAW)
        .option("startingOffsets", STARTING_OFFSETS)
        .option("failOnDataLoss", "false")
        .load()
    )
    parsed = kafka.select(F.from_json(F.col("value").cast("string"), RAW_SCHEMA).alias("r")).select("r.*")
    # Bozuk / eksik mesajlar atlanir
    return (
        parsed.where(
            F.col("event_time_ms").isNotNull()
            & F.col("run_id").isNotNull()
            & F.col("tls_id").isNotNull()
            & F.col("approach").isNotNull()
        )
        .withColumn("event_time", F.expr("timestamp_millis(event_time_ms)"))
    )


def windowed_approaches(raw: DataFrame) -> DataFrame:
    """Yaklasim bazinda pencere ortalamalari + ALL hesabi icin yardimci toplamlar."""
    return (
        raw.withWatermark("event_time", f"{WATERMARK_SECONDS} seconds")
        .groupBy(
            F.window("event_time", f"{WINDOW_SECONDS} seconds"),
            "run_id", "tls_id", "approach",
        )
        .agg(
            F.avg("queue_len").alias("avg_queue"),
            F.avg("waiting_time").alias("avg_wait"),
            F.avg("mean_speed").alias("avg_speed"),
            F.avg("occupancy").alias("avg_occupancy"),
            F.count(F.lit(1)).alias("sample_count"),
            F.max("produced_at_ms").alias("max_produced_at_ms"),
            # Kavsak toplaminin arac sayisina gore agirlikli hizi icin
            F.sum(F.col("mean_speed") * F.col("veh_count")).alias("speed_x_veh"),
            F.sum("veh_count").alias("veh_sum"),
        )
        .select(
            "run_id", "tls_id", "approach",
            F.expr("unix_millis(window.start)").alias("window_start_ms"),
            F.expr("unix_millis(window.end)").alias("window_end_ms"),
            "avg_queue", "avg_wait", "avg_speed", "avg_occupancy",
            "sample_count", "max_produced_at_ms", "speed_x_veh", "veh_sum",
        )
    )


def intersection_totals(approaches: DataFrame) -> DataFrame:
    """Kavsak toplami (approach = ALL), contracts.md'deki kurallarla."""
    return (
        approaches.groupBy("run_id", "tls_id", "window_start_ms", "window_end_ms")
        .agg(
            F.sum("avg_queue").alias("avg_queue"),
            F.sum("avg_wait").alias("avg_wait"),
            F.sum("speed_x_veh").alias("speed_x_veh"),
            F.sum("veh_sum").alias("veh_sum"),
            F.avg("avg_occupancy").alias("avg_occupancy"),
            F.sum("sample_count").alias("sample_count"),
            F.max("max_produced_at_ms").alias("max_produced_at_ms"),
        )
        .withColumn(
            "avg_speed",
            F.when(F.col("veh_sum") > 0, F.col("speed_x_veh") / F.col("veh_sum")),  # arac yoksa null
        )
        .withColumn("approach", F.lit(ALL_APPROACH))
    )


def to_kafka_rows(df: DataFrame, emitted_at_ms: int) -> DataFrame:
    rounded = df
    for c in ("avg_queue", "avg_wait", "avg_speed", "avg_occupancy"):
        rounded = rounded.withColumn(c, F.round(F.col(c), DECIMALS))
    rounded = rounded.withColumn("emitted_at_ms", F.lit(emitted_at_ms).cast(LongType()))
    return rounded.select(
        F.col("tls_id").alias("key"),
        # ignoreNullFields=false: arac yoksa "avg_speed": null olarak yazilsin (alan kaybolmasin)
        F.to_json(F.struct(*METRIC_FIELDS), {"ignoreNullFields": "false"}).alias("value"),
    )


def write_batch(batch: DataFrame, batch_id: int) -> None:
    batch = batch.persist()
    try:
        n_approach = batch.count()
        if n_approach == 0:
            return
        totals = intersection_totals(batch)
        emitted_at_ms = int(time.time() * 1000)
        out = to_kafka_rows(batch.unionByName(totals, allowMissingColumns=True), emitted_at_ms)
        (
            out.write.format("kafka")
            .option("kafka.bootstrap.servers", BOOTSTRAP)
            .option("topic", TOPIC_METRICS)
            .save()
        )
        windows = batch.select("run_id", "tls_id", "window_end_ms").distinct().count()
        log(f"batch={batch_id} yaklasim_kaydi={n_approach} kavsak_toplami={windows}")
    finally:
        batch.unpersist()


def main() -> int:
    log(
        f"bootstrap={BOOTSTRAP} {TOPIC_RAW} -> {TOPIC_METRICS} "
        f"pencere={WINDOW_SECONDS}s watermark={WATERMARK_SECONDS}s offsets={STARTING_OFFSETS} "
        f"checkpoint={CHECKPOINT_DIR}"
    )
    HEARTBEAT_FILE.unlink(missing_ok=True)  # onceki calismadan kalan dosya saglikli gostermesin
    spark = build_spark()
    spark.streams.addListener(Heartbeat())
    query = (
        windowed_approaches(read_raw(spark))
        .writeStream.outputMode("append")
        .foreachBatch(write_batch)
        .option("checkpointLocation", CHECKPOINT_DIR)
        .queryName("traffic_metrics")
        .start()
    )
    query.awaitTermination()
    return 0


if __name__ == "__main__":
    sys.exit(main())
