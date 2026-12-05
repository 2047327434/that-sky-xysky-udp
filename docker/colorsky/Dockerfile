# ColorSky Rust UDP 节点容器镜像。
# 源码来自 that-sky-project/that-sky-colorsky-udp 的 qwd 分支（QWD 节点模式）。
# 一个容器通过 supervisord 运行多个房间进程（默认端口 19133-19162），
# 一个进程 = 一个房间，最多 8 人，与现有 systemd 逐单元布局对等。

FROM rust:1.85-slim AS build

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        git ca-certificates build-essential clang cmake pkg-config \
    && rm -rf /var/lib/apt/lists/*

# qwd 分支才有 QWD 节点适配器；main 是 standalone。
ARG COLORSKY_REV=qwd
WORKDIR /src
RUN git clone --depth 1 --branch "${COLORSKY_REV}" \
        https://github.com/that-sky-project/that-sky-colorsky-udp.git .

RUN cargo build --release

FROM debian:bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends supervisor ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY --from=build /src/target/release/colorsky-udp /usr/local/bin/colorsky-udp
COPY entrypoint.sh /usr/local/bin/colorsky-entrypoint.sh
RUN chmod +x /usr/local/bin/colorsky-entrypoint.sh

ENTRYPOINT ["/usr/local/bin/colorsky-entrypoint.sh"]
