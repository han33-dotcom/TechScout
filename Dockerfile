FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/techscout

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY config ./config

RUN useradd --create-home techscout \
    && mkdir -p /srv/techscout/var \
    && chown techscout /srv/techscout/var
USER techscout
# The shop directory is the catalogue database (#556): the page and the server read jobs write it to
# var/shop-directory (the mounted, writable /srv/techscout/var) with their TECHSCOUT_CATALOG_URL login.
ENV TECHSCOUT_SHOPS_SOURCE=database

EXPOSE 8010
# Outside a container's own loopback the page needs TECHSCOUT_DEMO_BIND, TECHSCOUT_DEMO_PASSCODE and
# TECHSCOUT_DEMO_ORIGIN (app/scout/server.py settings).
CMD ["python", "-m", "app.scout.server"]
