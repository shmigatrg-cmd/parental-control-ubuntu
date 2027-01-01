# Образ HD-PCU для Homedroid («Modules → Add container») и обычного Docker.
# База — Alpine с тем же python3, для которого ставятся apk-пакеты py3-paramiko:
# иначе пакеты оказываются в чужом site-packages и импорт cryptography/paramiko падает.
FROM alpine:3.25

ENV PYTHONUNBUFFERED=1 \
    HD_PCU_DATA=/var/lib/hd-pcu \
    HD_PCU_HOST=0.0.0.0 \
    HD_PCU_PORT=8787

RUN apk add --no-cache python3 py3-paramiko py3-cryptography

WORKDIR /opt/hd-pcu
COPY server.py config.py pctl_client.py sshkey.py healthcheck.py ui.html module.json ./

RUN mkdir -p /var/lib/hd-pcu && chmod 700 /var/lib/hd-pcu

VOLUME /var/lib/hd-pcu
EXPOSE 8787

HEALTHCHECK --interval=60s --timeout=10s --start-period=15s --retries=3 \
  CMD python3 /opt/hd-pcu/healthcheck.py || exit 1

CMD ["python3", "/opt/hd-pcu/server.py"]
