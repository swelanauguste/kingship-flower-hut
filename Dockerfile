FROM python:3.14-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DJANGO_DEBUG=false \
    SQLITE_PATH=/data/db.sqlite3 \
    MEDIA_ROOT=/app/media \
    GEOIP_DATABASE_PATH=/geoip/City.mmdb

WORKDIR /app
COPY requirements.production.txt ./
RUN pip install --no-cache-dir -r requirements.production.txt \
    && groupadd --gid 10001 flowerhunt \
    && useradd --uid 10001 --gid flowerhunt --no-create-home --shell /usr/sbin/nologin flowerhunt \
    && mkdir -p /data /backups /geoip /app/media /app/staticfiles \
    && chown -R flowerhunt:flowerhunt /data /backups /geoip /app
COPY --chown=flowerhunt:flowerhunt . .
RUN chmod +x /app/deploy/entrypoint.sh
USER flowerhunt
EXPOSE 8000
ENTRYPOINT ["/app/deploy/entrypoint.sh"]
CMD ["gunicorn", "--config", "deploy/gunicorn.conf.py", "config.wsgi:application"]
