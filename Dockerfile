FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DJANGO_SETTINGS_MODULE=impex.settings

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates postgresql-client \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 impex \
    && useradd --system --uid 10001 --gid impex --create-home --home-dir /home/impex impex \
    && mkdir -p /var/lib/impex/private-documents \
    && chown -R 10001:10001 /var/lib/impex/private-documents

COPY requirements.lock /app/requirements.lock
RUN python -m pip install --no-cache-dir --requirement /app/requirements.lock \
    && python -m pip check

COPY . /app
RUN python -m compileall -q impex identity database

USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=3)" || exit 1

CMD ["sh","-c","exec gunicorn impex.wsgi:application --bind 0.0.0.0:8000 --workers ${WEB_CONCURRENCY:-3} --timeout 60 --graceful-timeout 30 --access-logfile /dev/null --error-logfile - --log-level ${IMPEX_LOG_LEVEL:-info} --forwarded-allow-ips ${GUNICORN_FORWARDED_ALLOW_IPS:-127.0.0.1}"]
