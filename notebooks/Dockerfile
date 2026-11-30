# Isolated, pinned environment for the re-identification notebook (no host Python needed).
FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b
COPY notebooks/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --disable-pip-version-check -r /tmp/requirements.txt \
 && useradd --uid 10001 --create-home analyst
USER 10001
WORKDIR /work/notebooks
ENV MPLBACKEND=Agg PYTHONDONTWRITEBYTECODE=1
