FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    HOME=/tmp

WORKDIR /app

COPY server/requirements.txt /app/server/requirements.txt
RUN apt-get update && apt-get install -y --no-install-recommends tzdata ffmpeg ca-certificates fonts-liberation fonts-jetbrains-mono fontconfig libatomic1 \
    && pip install --no-cache-dir -r /app/server/requirements.txt \
    && python -m playwright install --with-deps chromium \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

COPY server /app/server
RUN mkdir -p /app/server/vendor/three-0.160.0 \
    && python -c "import base64,hashlib,io,pathlib,tarfile,urllib.request; url='https://registry.npmjs.org/three/-/three-0.160.0.tgz'; data=urllib.request.urlopen(url,timeout=120).read(); expected='sha512-DLU8lc0zNIPkM7rH5/e1Ks1Z8tWCGRq6g8mPowdDJpw1CFBJMU7UoJjC6PefXW7z//SSl0b2+GCw14LB+uDhng=='; actual='sha512-'+base64.b64encode(hashlib.sha512(data).digest()).decode('ascii'); assert actual == expected, 'Three.js package integrity check failed'; root=pathlib.Path('/app/server/vendor/three-0.160.0'); root.mkdir(parents=True,exist_ok=True); archive=tarfile.open(fileobj=io.BytesIO(data),mode='r:gz'); archive.extractall(path=root,filter='data')"
RUN python -c "import hashlib,pathlib,subprocess,urllib.request; url='https://deb.debian.org/debian/pool/main/f/fonts-cascadia-code/fonts-cascadia-code_2407.24-1_all.deb'; data=urllib.request.urlopen(url,timeout=120).read(); expected='4b2e172088c773f401b72f3def1239f875219277ab682b11e89d77de7e7fd792'; actual=hashlib.sha256(data).hexdigest(); assert actual == expected, 'Cascadia Code font package integrity check failed'; path=pathlib.Path('/tmp/fonts-cascadia-code.deb'); path.write_bytes(data); subprocess.run(['dpkg-deb','-x',str(path),'/'],check=True); path.unlink()" \
    && fc-cache -f
RUN mkdir -p /app/web/renders_temp /app/data \
    && groupadd --gid 10001 motionforge \
    && useradd --uid 10001 --gid 10001 --home-dir /tmp --shell /usr/sbin/nologin motionforge \
    && chown -R motionforge:motionforge /app /ms-playwright

USER 10001:10001
EXPOSE 3000
CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "3000", "--workers", "1"]
