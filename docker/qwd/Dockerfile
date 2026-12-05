# QWD (Hermes room manager) 容器镜像。
# 源码来自 that-sky-project/that-sky-xysky-udp-room-authority，本仓库只负责构建编排。

FROM node:22-slim AS build

RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# 可复现：CI 或用户可用 tag / commit SHA 覆盖默认分支。
ARG QWD_REV=main
WORKDIR /src
RUN git clone --depth 1 --branch "${QWD_REV}" \
        https://github.com/that-sky-project/that-sky-xysky-udp-room-authority.git .

RUN npm install && npm run build

FROM node:22-slim

WORKDIR /app

COPY --from=build /src/package.json /src/package-lock.json ./
RUN npm install --omit=dev

COPY --from=build /src/dist ./dist
COPY config.yml ./config.yml
COPY entrypoint.sh /usr/local/bin/qwd-entrypoint.sh
RUN chmod +x /usr/local/bin/qwd-entrypoint.sh

EXPOSE 1131

ENTRYPOINT ["/usr/local/bin/qwd-entrypoint.sh"]
