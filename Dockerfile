# Skyline Admin Console 容器镜像。
# 说明：Admin 通过 host network + 挂载宿主 systemd D-Bus socket 透传 systemctl，
# 以便继续监控/管理宿主上的 sky-xysky 等服务。生产默认路径为 /opt/xysky-admin，
# 与 app.py 内置默认值保持一致，无需改动代码。

FROM python:3.12-slim

# systemd 提供 systemctl（用于透传宿主 systemd）；tzdata 提供时区。
RUN apt-get update \
    && apt-get install -y --no-install-recommends systemd tzdata \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=Asia/Shanghai \
    ADMIN_DIR=/opt/xysky-admin

WORKDIR ${ADMIN_DIR}

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# 入口脚本负责：可选 TLS 证书、从环境变量读取监听参数并启动 gunicorn。
COPY docker/entrypoint.sh /usr/local/bin/admin-entrypoint.sh
RUN chmod +x /usr/local/bin/admin-entrypoint.sh

EXPOSE 8443

ENTRYPOINT ["/usr/local/bin/admin-entrypoint.sh"]
