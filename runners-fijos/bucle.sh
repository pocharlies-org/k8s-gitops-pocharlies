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

# RAM compartida con buildkitd, que manda (cache en tmpfs de hasta 48 GiB). Cada plaza
# (el ordinal del StatefulSet) pide 1 GiB libre mas que la anterior: segun falta RAM en
# el nodo se pausan de la ultima a la primera, y vuelven solas. El 30-12-2026 sauvage se
# colapso con 16-20 GiB disponibles.
MEMINFO="${MEMINFO:-/proc/meminfo}"
PLAZA="${HOSTNAME##*-}"; [[ $PLAZA =~ ^[0-9]+$ ]] || PLAZA=0
COGE="20 10"    # GiB libres para la plaza 0, y decimas de GiB mas por plaza
VUELVE="23 10"
CORTA="10 6"    # ultimo recurso: cancela el job en curso
hay() {
  local k v libre=0
  while read -r k v _; do [ "$k" = MemAvailable: ] && libre=$((v*10/1048576)); done < "$MEMINFO"
  [ "$libre" -ge $(($1*10 + PLAZA*$2)) ]
}
avisado=
vigila() {
  if pgrep -x Runner.Worker >/dev/null; then
    # shellcheck disable=SC2086
    if [ -z "$avisado" ] && ! hay $CORTA; then
      echo "$(date -u +%FT%TZ) RAM critica: cancelo el job en curso" >&2
      avisado=$SECONDS; pkill -INT -x Runner.Listener
    elif [ -n "$avisado" ] && [ $((SECONDS-avisado)) -gt 30 ]; then
      pkill -KILL -x Runner.Worker; pkill -KILL -x Runner.Listener
    fi
  # shellcheck disable=SC2086
  elif [ -z "$avisado" ] && ! hay $COGE; then
    avisado=$SECONDS; pkill -INT -x Runner.Listener
  fi
}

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
  # shellcheck disable=SC2086
  if ! hay $VUELVE; then
    echo "$(date -u +%FT%TZ) pausa por RAM"
    until hay $VUELVE || [ "$fin" -eq 1 ]; do sleep 2; done
    [ "$fin" -eq 1 ] && break
    echo "$(date -u +%FT%TZ) fin de la pausa"
  fi
  t1=$(date +%s%3N); : > /jit/pide
  while [ ! -s /jit/config ] && [ "$fin" -eq 0 ]; do sleep 0.2; done
  [ "$fin" -eq 1 ] && break
  cfg=$(cat /jit/config); rm -f /jit/config; n=$((n+1)); ini=$SECONDS
  echo "$(date -u +%FT%TZ) turno=$n limpieza=$((t1-t0))ms config=$(( $(date +%s%3N)-t1 ))ms"
  ACTIONS_RUNNER_INPUT_JITCONFIG="$cfg" "$R/run.sh" & PID=$!; unset cfg
  avisado=
  while kill -0 "$PID" 2>/dev/null; do vigila; sleep 1; done; wait "$PID"; PID=
  [ $((SECONDS-ini)) -lt 5 ] && sleep 5
done
exit 0
