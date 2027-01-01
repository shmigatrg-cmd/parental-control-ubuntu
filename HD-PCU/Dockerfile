# Образ HD-PCU для Homedroid («Modules → Add container») и обычного Docker.
FROM python:3.12-alpine

ENV PYTHONUNBUFFERED=1 \
    HD_PCU_DATA=/var/lib/hd-pcu \
    HD_PCU_HOST=0.0.0.0 \
    HD_PCU_PORT=8787

RUN apk add --no-cache py3-paramiko

WORKDIR /opt/hd-pcu
COPY server.py config.py pctl_client.py sshkey.py healthcheck.py module.json ./

RUN mkdir -p /var/lib/hd-pcu && chmod 700 /var/lib/hd-pcu

VOLUME /var/lib/hd-pcu
EXPOSE 8787

HEALTHCHECK --interval=60s --timeout=10s --start-period=15s --retries=3 \
  CMD python3 /opt/hd-pcu/healthcheck.py || exit 1

CMD ["python3", "/opt/hd-pcu/server.py"]
