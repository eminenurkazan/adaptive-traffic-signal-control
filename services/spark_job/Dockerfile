# Spark Structured Streaming işi: traffic.raw -> 15 s pencere -> traffic.metrics
# Kafka bağlayıcısı imaja gömülür; container her başladığında Maven'den indirme yapılmaz.
FROM apache/spark:3.5.7-python3

ARG SPARK_VERSION=3.5.7
ARG SCALA_VERSION=2.12
ARG KAFKA_CLIENTS_VERSION=3.4.1
ARG COMMONS_POOL2_VERSION=2.11.1
ARG MAVEN=https://repo1.maven.org/maven2

USER root

ADD --chmod=644 ${MAVEN}/org/apache/spark/spark-sql-kafka-0-10_${SCALA_VERSION}/${SPARK_VERSION}/spark-sql-kafka-0-10_${SCALA_VERSION}-${SPARK_VERSION}.jar /opt/spark/jars/
ADD --chmod=644 ${MAVEN}/org/apache/spark/spark-token-provider-kafka-0-10_${SCALA_VERSION}/${SPARK_VERSION}/spark-token-provider-kafka-0-10_${SCALA_VERSION}-${SPARK_VERSION}.jar /opt/spark/jars/
ADD --chmod=644 ${MAVEN}/org/apache/kafka/kafka-clients/${KAFKA_CLIENTS_VERSION}/kafka-clients-${KAFKA_CLIENTS_VERSION}.jar /opt/spark/jars/
ADD --chmod=644 ${MAVEN}/org/apache/commons/commons-pool2/${COMMONS_POOL2_VERSION}/commons-pool2-${COMMONS_POOL2_VERSION}.jar /opt/spark/jars/

# Checkpoint klasörü: adlandırılmış volume ilk bağlanışta bu sahipliği devralır.
RUN mkdir -p /opt/spark/work-dir/checkpoints && chown -R spark:spark /opt/spark/work-dir

COPY --chown=spark:spark services/spark_job/job.py /app/job.py
COPY --chown=spark:spark services/spark_job/log4j2.properties /app/log4j2.properties

USER spark
WORKDIR /opt/spark/work-dir

ENTRYPOINT ["/bin/sh", "-c", "exec /opt/spark/bin/spark-submit \
  --master \"${SPARK_MASTER:-local[2]}\" \
  --driver-memory \"${SPARK_DRIVER_MEMORY:-1g}\" \
  --conf spark.driver.extraJavaOptions=-Dlog4j.configurationFile=file:/app/log4j2.properties \
  /app/job.py"]
