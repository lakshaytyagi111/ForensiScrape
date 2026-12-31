# Built from the top folder, so that the licences are included:  docker compose build
# What gets in is listed in backend/Dockerfile.dockerignore
FROM python:3.11.18-slim-trixie@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 FLASK_ENV=production LISTEN_HOST=0.0.0.0

WORKDIR /app

# app/make_secrets.py gives the keys to this number
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY LICENSE NOTICE THIRD_PARTY_NOTICES /usr/share/licenses/forensiscrape/
COPY backend/ .

EXPOSE 5000
USER 10001

# "live" and not "ready": starting again would not help when the database or Tor is down
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --start-interval=2s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:5000/health/live', timeout=4)"]

CMD ["python", "wsgi.py"]
