FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    HOME=/tmp

WORKDIR /app

COPY server/requirements.txt /app/server/requirements.txt
RUN apt-get update && apt-get install -y --no-install-recommends tzdata ffmpeg ca-certificates fonts-liberation libatomic1 \
    && pip install --no-cache-dir -r /app/server/requirements.txt \
    && python -m playwright install --with-deps chromium \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

COPY server /app/server
RUN mkdir -p /app/server/vendor \
    && python -c "import base64,hashlib,pathlib,urllib.request; url='https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js'; data=urllib.request.urlopen(url,timeout=60).read(); expected='sha384-61S/Nu32S3E5+n+KpCOTb2eRYps6fVKm+9Gz1QBvSePFthb46f063Aa/qe/lykFZ'; actual='sha384-'+base64.b64encode(hashlib.sha384(data).digest()).decode('ascii'); assert actual == expected, 'Three.js integrity check failed'; pathlib.Path('/app/server/vendor/three.module.js').write_bytes(data)"
RUN mkdir -p /app/web/renders_temp /app/data \
    && groupadd --gid 10001 motionforge \
    && useradd --uid 10001 --gid 10001 --home-dir /tmp --shell /usr/sbin/nologin motionforge \
    && chown -R motionforge:motionforge /app /ms-playwright

USER 10001:10001
EXPOSE 3000
CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "3000", "--workers", "1"]
