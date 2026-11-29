# Build only the independently sanitized, manifest-listed public source tree.
FROM node:24.10.0-bookworm-slim AS node
FROM python:3.12.10-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates tini tzdata && rm -rf /var/lib/apt/lists/*
COPY --from=node /usr/local/bin/node /usr/local/bin/node
WORKDIR /app
COPY .clean-release-source PUBLIC-SOURCE-MANIFEST.json ./
COPY *.py requirements-server.txt requirements-media.txt ./
COPY upstream-v1.2.0/package.json upstream-v1.2.0/ilink-runtime.mjs upstream-v1.2.0/qq-runtime.mjs ./upstream-v1.2.0/
COPY upstream-v1.2.0/src/ ./upstream-v1.2.0/src/
COPY upstream-v1.2.0/console/ ./upstream-v1.2.0/console/
COPY upstream-v1.2.0/personas/linmuwan.md upstream-v1.2.0/personas/dafeiyu.md ./upstream-v1.2.0/personas/
COPY upstream-v1.2.0/stickers/ ./upstream-v1.2.0/stickers/
COPY templates/ ./templates/
COPY cloud/bootstrap.py ./cloud/bootstrap.py
RUN pip install --no-cache-dir -r requirements-server.txt && python cloud/bootstrap.py
ENV YUYI_SERVICE=1 WX_CONSOLE_HOST=0.0.0.0 WX_CONSOLE_PORT=7788 WX_DESKTOP_PYTHON=python TZ=Asia/Shanghai PYTHONUNBUFFERED=1
EXPOSE 7788
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7788/api/health',timeout=3).read()" || exit 1
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-X", "utf8", "service_entry.py"]
