# INFRA-2528: herramientas del laboratorio (QEMU y lo que usa el mando). Imagen temporal, sin nada secreto.
# Sin bits setuid/setgid ni capacidades de fichero: la construcción falla si queda alguno.
FROM debian:13-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl genisoimage iproute2 ipxe-qemu jq libcap2-bin \
      openssh-client openssl python3 qemu-system-x86 qemu-utils seabios \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 62528 --user-group --home-dir /tmp --no-create-home --shell /bin/bash lab
RUN find / -xdev -perm /6000 -exec chmod ug-s {} + \
 && { getcap -r / 2>/dev/null | cut -d' ' -f1 | xargs -r -n1 setcap -r; } \
 && test -z "$(find / -xdev -perm /6000)" \
 && test -z "$(getcap -r / 2>/dev/null)"
# 62528 no existe en sauvage: el uid 1000 es su usuario `ubuntu`.
USER 62528:62528
