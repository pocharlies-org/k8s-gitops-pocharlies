# Cola de CI tras INFRA-2080: relevo de arc-k8s y arc-k8s-sauvage (INFRA-2463)

Fecha: 2026-12-31. Rama `deploy/prod` (la que lee ArgoCD). Encargo de sre INFRA-2463
(origen SC-8058); incidentes CIQ-24873/24923, cola >20 min.

## Causa

El 30-12-2026 el relevo de INFRA-2080 pasó los runners de CI de sauvage a pods fijos y dejó
ARC a 0:

| hora UTC | PR | estado |
| --- | --- | --- |
| 19:03 | #1125 | 24 plazas a pods fijos; ARC a 0 |
| 19:21 | #1126 | 12 + 12 fijos |
| 19:31 | #1127 | 8 + 8 fijos: el relevo con 12 + 12 y buildkitd (35 GiB de tmpfs) dejó sauvage NotReady a las 19:26Z |

Con 16 plazas (8 ligeras + 8 con Docker) y la misma demanda, la cola de `arc-k8s-sauvage`
se disparó: `ci_queue_oldest_queued_job_age_seconds` (exporter de `ci-queue/`, VictoriaMetrics)
marca más de 20 min desde las 20:20Z y llega a **73 min** a las 21:10–21:15Z. `arc-k8s`
quedó por debajo de 36 min en esa franja.

## Medida de capacidad

Estado final de INFRA-2080 en `runners-fijos/` (deploy/prod):

- #1128 (20:34Z): StatefulSets memory-aware en lugar de Deployments.
- #1130/#1131 (21:38/21:42Z): relevo por tandas.
- **#1129 (21:48Z): 16 + 16**. `runner-fijo-ligero` 16 réplicas (etiquetas
  `arc-k8s-sauvage`,`arc-k8s-light`) y `runner-fijo-docker` 16 réplicas (`arc-k8s`), todos
  en sauvage. Son **32 plazas fijas**, 8 más que las 24 de partida de INFRA-2080.
- `bucle.sh` lee `MemAvailable` del nodo y pausa las últimas plazas por debajo de
  20 GiB + 1 GiB por ordinal (vuelven con 23 + ordinal); cancela el job en curso por debajo
  de 10 + 0,6 GiB por ordinal. Los scale sets `arc-k8s-sauvage` y `-docker` siguen a 0.

La corrección queda en k8s-gitops (`runners-fijos/`, deploy/prod), con dueño: épica
INFRA-2080 (Done, Dueño tech-lead; PRs #1125–#1131).

## Evidencia

### Después de #1129 (16 + 16)

Medida exacta con la API de jobs (creación → arranque de cada job), el mismo método que
`docs/ci-queue-diagnosis-2026-10.md`:

```
python3 scripts/ci_queue_report.py --org pocharlies-org \
  --since 2026-12-30T21:30:00Z --hours 20
```

Ventana 2026-12-30T21:30Z → 2026-12-31T17:26Z: 4588 jobs, p50 2 s, p95 174 s, max 1180 s.
Pico de concurrencia en ejecución: 32 (todas las plazas).

| label | jobs | espera max | peor job |
| --- | --- | --- | --- |
| `arc-k8s-sauvage` | 2610 | 1180 s (19,7 min) | `dgx-infra#5063` review (juez), 22:59 → 23:19Z 30-12 |
| `arc-k8s` | 1265 | 715 s (11,9 min) | `synapse#1571` Plugin e2e, 22:56 → 23:08Z 30-12 |
| `arc-k8s-light` | 103 | 356 s (5,9 min) | `dgx-infra` |
| `arc-k8s-despliegue` | — | 321 s (5,4 min) | `x86-host-runtime-pocharlies` |

- Todas las esperas por encima de 9 min son de la noche del 30-12 (22:56–23:19Z), con las 32
  plazas ocupadas y sauvage al 85–92 % de CPU (MemAvailable 33–42 GiB).
- El 31-12 hasta las 17:26Z la espera máxima por hora es 531 s (8,9 min, hora 13 UTC).
- Exporter (edad del job más viejo en cola): `arc-k8s-sauvage` ≤ 11 min entre 21:45Z y
  22:15Z, un scrape de 21 min a las 23:10Z y ≤ 5 min después; `arc-k8s` ≤ 3 min.
- En vivo, 31-12 17:14–18:13Z: 0 jobs en cola (exporter y API de `status=queued`); sauvage
  con 25 pods escuchando y 7 en pausa por RAM (`pausa por RAM` en los logs de `bucle.sh`).
- `kubectl -n arc-runners get sts runner-fijo-docker runner-fijo-ligero`: 16/16 y 16/16,
  ambos con `nodeSelector kubernetes.io/hostname: sauvage`.

### Prueba de la corrección en el repo

```
PYTHONPYCACHEPREFIX=/tmp/py-cache python3 -m unittest tests.test_runners_fijos -v
Ran 6 tests ... OK
```

ArgoCD `runners-fijos`: Synced en `057e6f8`, health Healthy (revisión #1129 desplegada el
2026-12-30T21:48:06Z).

## Límite

El pico de la noche del 30-12 quedó en 19,7 min, al borde de los 20 min y con la CPU de
sauvage al 92 %: la capacidad está justa para esa demanda. Si vuelve a acercarse a 20 min de
forma sostenida, el siguiente escalón es otro nodo CPU, no más plazas en sauvage
(`ARCHITECTURE.md`, `runners-fijos/`).
