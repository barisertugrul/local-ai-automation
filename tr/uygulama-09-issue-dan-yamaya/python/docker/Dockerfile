# Testleri çalıştıran yalıtılmış ortam.
# Konteyner ağsız çalıştığı için pytest imaja önceden kurulur.
FROM python:3.12-slim
RUN pip install --no-cache-dir pytest==9.1.1 \
    && useradd --create-home runner
USER runner
WORKDIR /work
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1
