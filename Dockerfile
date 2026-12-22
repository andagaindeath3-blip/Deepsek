FROM golang:1.26.5-bookworm AS cli-build
ENV GOBIN=/out
RUN mkdir -p /out && go install github.com/thevibeworks/deepseek-cli/cmd/deepseek@latest

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=10000 \
    DEEPSEEK_CONFIG_DIR=/tmp/deepseek-config \
    DEEPSEEK_STATE_DIR=/tmp/deepseek-state
COPY --from=cli-build /out/deepseek /usr/local/bin/deepseek
RUN pip install --no-cache-dir "psycopg[binary]>=3.2,<4" "PyJWT[crypto]>=2.10,<3"
WORKDIR /app
COPY http_server.py /app/http_server.py
EXPOSE 10000
CMD ["python", "/app/http_server.py"]
