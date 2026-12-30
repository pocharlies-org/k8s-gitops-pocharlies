#!/bin/bash
# Contenedor del runner (PID 1). Un job por config JIT de un solo uso; al acabar
# limpia y pide la siguiente. El pod NO se recrea entre jobs (INFRA-2080): crear
# uno en sauvage cuesta 88-180 s porque containerd escribe en el md3 (HDD).
set -uo pipefail
# -m: sin control de trabajos bash lanza el runner con SIGINT ignorada y un
# runner ocioso no se apagaria al parar el pod.
set -m
R=/home/runner
MAX_JOBS="${MAX_JOBS:-50}"
fin=0; PID=
# Al parar el pod: un runner ocioso se apaga ya; uno con job lo termina antes
# (terminationGracePeriodSeconds).
trap 'fin=1; [ -n "$PID" ] && ! pgrep -x Runner.Worker >/dev/null && pkill -INT -x Runner.Listener' TERM INT

limpia() {
  if [ -n "${DOCKER_HOST:-}" ]; then
    timeout 60 docker ps -aq | xargs -r timeout 60 docker rm -f >/dev/null || return 1
    timeout 120 docker system prune -af >/dev/null || return 1
    # `system prune --volumes` deja los volumenes con nombre.
    timeout 60 docker volume prune -af >/dev/null || return 1
  fi
  # -1 = todo proceso menos quien llama y el PID 1 (este shell). Primero los de root.
  sudo -n kill -9 -1 2>/dev/null; kill -9 -1 2>/dev/null; wait 2>/dev/null
  # Todo esto es tmpfs: limpiar no toca el disco del nodo.
  sudo -n find "$HOME" "$R/_work" "$R/_diag" /tmp -mindepth 1 -delete || return 1
  rm -f "$R/.runner" "$R/.credentials" "$R/.credentials_rsaparams"
  cp /etc/skel/.bashrc /etc/skel/.profile "$HOME"/
}

if [ -n "${DOCKER_HOST:-}" ]; then
  until docker info >/dev/null 2>&1; do sleep 1; done
fi
rm -f /jit/config
n=0
# Tras MAX_JOBS el contenedor sale y el kubelet lo recrea: acota lo que un job
# haya cambiado con sudo fuera de los tmpfs (paquetes, /etc).
while [ "$fin" -eq 0 ] && [ "$n" -lt "$MAX_JOBS" ]; do
  t0=$(date +%s%3N)
  limpia || { echo "limpieza incompleta: salgo y el kubelet recrea el contenedor" >&2; exit 1; }
  t1=$(date +%s%3N); : > /jit/pide
  while [ ! -s /jit/config ] && [ "$fin" -eq 0 ]; do sleep 0.2; done
  [ "$fin" -eq 1 ] && break
  cfg=$(cat /jit/config); rm -f /jit/config; n=$((n+1)); ini=$SECONDS
  echo "$(date -u +%FT%TZ) turno=$n limpieza=$((t1-t0))ms config=$(( $(date +%s%3N)-t1 ))ms"
  ACTIONS_RUNNER_INPUT_JITCONFIG="$cfg" "$R/run.sh" & PID=$!; unset cfg
  while kill -0 "$PID" 2>/dev/null; do wait "$PID"; done; PID=
  [ $((SECONDS-ini)) -lt 5 ] && sleep 5
done
exit 0
