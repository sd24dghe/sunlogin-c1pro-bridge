ARG BASE_IMAGE=python:3.12-slim
FROM ${BASE_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    C1PRO_CONFIG_DIR=/var/lib/c1pro-bridge \
    C1PRO_HOST=0.0.0.0 \
    C1PRO_PORT=8787

WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY src ./src

RUN groupadd --system --gid 10001 c1pro \
    && useradd --system --uid 10001 --gid c1pro \
       --home-dir /var/lib/c1pro-bridge --shell /usr/sbin/nologin c1pro \
    && python -m pip install --no-cache-dir . \
    && install -d -o c1pro -g c1pro -m 0700 /var/lib/c1pro-bridge

USER c1pro

VOLUME ["/var/lib/c1pro-bridge"]
EXPOSE 8787
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('C1PRO_PORT', '8787') + '/healthz', timeout=4)"]

ENTRYPOINT ["c1pro-bridge"]
CMD ["serve"]
