# Isolated, pinned environment for the re-identification notebook (no host Python needed).
FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
COPY notebooks/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --disable-pip-version-check -r /tmp/requirements.txt \
 && useradd --uid 10001 --create-home analyst
USER 10001
WORKDIR /work/notebooks
ENV MPLBACKEND=Agg PYTHONDONTWRITEBYTECODE=1
