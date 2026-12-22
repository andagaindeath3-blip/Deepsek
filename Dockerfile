FROM golang:1.26.5-bookworm AS cli-build
ENV GOBIN=/out
RUN mkdir -p /out && go install github.com/thevibeworks/deepseek-cli/cmd/deepseek@latest

FROM node:22-bookworm-slim AS web-provider-build
ARG DEEPSEEK_PROVIDER_COMMIT=f29e0de85fbe433c6d371b2649df9f0366f007f8
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /src
RUN git clone https://github.com/booleamu/deepseek-mcp-server.git . && git checkout ${DEEPSEEK_PROVIDER_COMMIT} && node --input-type=module -e 'import fs from "node:fs"; const p="src/web-client.ts"; let s=fs.readFileSync(p,"utf8"); const nl=String.fromCharCode(10); const before=["        const data = await res.json();","        if (data.code === 0 && data.data?.biz_data?.user?.token) {"].join(nl); const after=["        const responseText = await res.text();","        let data;","        try { data = JSON.parse(responseText); } catch {","          console.error(`[DeepSeek MCP] Login HTTP ${res.status}; content-type=${res.headers.get(String.fromCharCode(99,111,110,116,101,110,116,45,116,121,112,101)) || String.fromCharCode(117,110,107,110,111,119,110)}; response-bytes=${Buffer.byteLength(responseText)}; response-not-json`);","          continue;","        }","        if (data.code === 0 && data.data?.biz_data?.user?.token) {"].join(nl); if (!s.includes(before)) throw new Error("login response parser anchor not found"); fs.writeFileSync(p,s.replace(before,after));' && npm ci && npm run build && npm prune --omit=dev

FROM node:22-bookworm-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=10000 DEEPSEEK_CONFIG_DIR=/tmp/deepseek-config DEEPSEEK_STATE_DIR=/tmp/deepseek-state DEEPSEEK_WEB_PROVIDER_ENTRY=/opt/deepseek-web-provider/dist/index.js
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv && rm -rf /var/lib/apt/lists/* && python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir "psycopg[binary]>=3.2,<4"
ENV PATH="/opt/venv/bin:${PATH}"
COPY --from=cli-build /out/deepseek /usr/local/bin/deepseek
COPY --from=web-provider-build /src/dist /opt/deepseek-web-provider/dist
COPY --from=web-provider-build /src/node_modules /opt/deepseek-web-provider/node_modules
RUN ln -s /opt/deepseek-web-provider/node_modules /opt/node_modules
WORKDIR /app
COPY http_server.py /app/http_server.py
EXPOSE 10000
CMD ["python", "/app/http_server.py"]
