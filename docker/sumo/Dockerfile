# SUMO 1.28.0 + Python araçları. Hem yardımcı betikler (ağ üretimi, deneyler, analiz grafikleri) hem de
# sumo_bridge servisi için ortak temel imaj.
#
# Derleme (repo kök dizininden):  docker compose build sumo
# Kullanım:                        docker compose run --rm sumo python scripts/build_network.py --smoke-test
#
# İnternet yavaşsa wheel dosyaları önceden docker/sumo/wheels/ klasörüne indirilebilir;
# pip önce oraya bakar, bulamazsa PyPI'dan indirir.
FROM python:3.12-slim

# SUMO programlarının ihtiyaç duyduğu sistem kütüphaneleri (ldd ile tespit edildi)
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libexpat1 libx11-6 libxext6 libxrender1 libgl1 libatomic1 \
    && rm -rf /var/lib/apt/lists/*

COPY docker/sumo/wheels/ /tmp/wheels/
RUN pip install --no-cache-dir --retries 10 --timeout 120 --find-links /tmp/wheels \
        eclipse-sumo==1.28.0 sumo-data==1.28.0 \
        sumolib==1.28.0 traci==1.28.0 \
        pyyaml==6.0.4 kafka-python==3.0.13 pyproj==3.8.0 \
        matplotlib==3.11.2 \
    && rm -rf /tmp/wheels

ENV SUMO_HOME=/usr/local/lib/python3.12/site-packages/sumo \
    PROJ_DATA=/usr/local/lib/python3.12/site-packages/sumo/data/proj \
    PROJ_LIB=/usr/local/lib/python3.12/site-packages/sumo/data/proj \
    PYTHONUNBUFFERED=1
ENV PATH="${SUMO_HOME}/bin:${PATH}"

WORKDIR /work
