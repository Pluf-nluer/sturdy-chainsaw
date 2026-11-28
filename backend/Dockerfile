# SPDX-License-Identifier: AGPL-3.0-only
ARG PYTHON_IMAGE=python:3.12-slim-bookworm
FROM ${PYTHON_IMAGE}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
LABEL org.opencontainers.image.title="fuzzy-pancake backend" org.opencontainers.image.licenses="AGPL-3.0-only"
WORKDIR /app
COPY --chmod=0644 .env.template /app/.env.template
COPY backend/requirements.txt .
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
    && apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r requirements.txt && useradd --create-home --uid 10001 appuser
COPY --chmod=0644 VERSION /app/VERSION
COPY --chown=appuser:appuser backend/ .
COPY --chown=appuser:appuser fuzcake-data/ /app/fuzcake-data/
COPY --chmod=0644 LICENSE COPYRIGHT *.md /app/
COPY --chown=appuser:appuser documents/ /app/documents/
COPY --chown=appuser:appuser LICENSES/ /app/LICENSES/
RUN mkdir -p /app/staticfiles /app/media /var/lib/cxtra-activity && chown -R appuser:appuser /app/staticfiles /app/media /var/lib/cxtra-activity
USER appuser
RUN FUZZY_PANCAKE_ENV_FILE=/app/.env.template DJANGO_SECRET_KEY=build-only-not-a-runtime-secret DJANGO_TEST_SQLITE=1 python manage.py collectstatic --noinput
EXPOSE 18471
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:18471", "--workers", "2", "--access-logfile", "-", "--access-logformat", "%(m)s %(U)s %(s)s %(b)s", "--error-logfile", "-", "--timeout", "60"]
