FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/techscout

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini ./
COPY app ./app
COPY experiments ./experiments
COPY migrations ./migrations
COPY config ./config
COPY examples ./examples
COPY tests ./tests

RUN useradd --create-home techscout \
    && mkdir -p /srv/techscout/var \
    && chown techscout /srv/techscout/var \
    && mkdir -p /var/lib/techscout/evidence \
    && chown techscout /var/lib/techscout/evidence \
    && chmod 700 /var/lib/techscout/evidence
USER techscout
ENV EVIDENCE_DIR=/var/lib/techscout/evidence
# The shop directory is the catalogue database (#556): the demo and the server read jobs write it to
# var/shop-directory (the mounted, writable /srv/techscout/var) with their TECHSCOUT_CATALOG_URL login.
ENV TECHSCOUT_SHOPS_SOURCE=database

EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
