FROM python:3.12.14-slim-bookworm@sha256:392307d22300de8b5986851a12d9176dfc0fc073e65bf6523ebd7dcbeb23564e
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/opt/chromium HOME=/tmp MIRROR_CLOUD=1
WORKDIR /srv
COPY requirements-cloud.txt .
RUN sed -i 's|http://deb|https://deb|g' /etc/apt/sources.list.d/debian.sources \
 && apt-get update && apt-get install -y --no-install-recommends libatomic1
RUN pip install --no-cache-dir --no-deps -r requirements-cloud.txt \
 && pip check \
 && python -m playwright install --with-deps --only-shell chromium \
 && chmod -R a+rX /opt/chromium \
 && useradd --no-create-home --uid 10001 mirror \
 && install -d -m 0700 -o mirror /state
COPY app app
COPY fixture fixture
COPY validation validation
USER 10001:10001
HEALTHCHECK --interval=10s --timeout=3s --retries=4 CMD ["python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/health',timeout=2).read()"]
CMD ["python","-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8765","--workers","1","--no-proxy-headers","--no-access-log","--timeout-graceful-shutdown","20"]
