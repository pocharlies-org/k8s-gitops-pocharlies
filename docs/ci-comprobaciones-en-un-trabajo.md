# INFRA-2317: un solo trabajo para las comprobaciones pequeñas (diseño, pendiente de architect)

## Línea base

Trabajos de GitHub Actions no saltados por PR (evento `pull_request`), media de las 8 últimas PR fusionadas, medida el 28-12-2026.

| Repo | Trabajos/PR | `comprobaciones` (pasos) | Review aparte | Previsto |
|---|---|---|---|---|
| dgx-infra | 11,9 | alibaba-key-guard, duplicados | juez | 10 |
| dgx-messages | 9 | lint de manifiestos, duplicados, tests-en-ci | PR-Agent | 6 |
| x86-host-runtime-pocharlies | 6 | solo duplicados: no cambia | juez | 5 |
| charlies-harness | 4,9 | gitleaks, roles | PR-Agent | 3 |
| company-roles | 5 | architecture-check, duplicados | juez | 3 |

## La review queda en su trabajo

El juez es consultivo (SC-2331, SC-2742): la puerta lo ignora por el nombre de su job. Como paso del trabajo común, su fallo lo pondría en rojo y su duración retrasaría la puerta. Se queda en `reusable-pr-review.yml`, y el trabajo `Aviso en Telegram` pasa a ser el último paso (`if: always()`, con su condición actual) de cada job de motor. Eso quita un trabajo por PR en todos los repos que usan el reutilizable.

`elegir` (dgx-infra) tampoco entra: produce la matriz de los trabajos pesados, que pasarían a esperar a las comprobaciones.

## Forma

- Una acción compuesta por comprobación compartida en `k8s-gitops-pocharlies/.github/actions/` (duplicados, tests-en-ci, alibaba-key-guard, lint de manifiestos). Un reutilizable no admite pasos propios del repo. El reutilizable de cada una pasa a llamar a su acción, para no tener dos copias.
- Cada repo define un job `comprobaciones` en `.github/workflows/pr-checks.yml`, con un paso por comprobación y `if: ${{ !cancelled() }}`: un fallo no tapa a las demás y el nombre del paso dice cuál es.
- Los pasos que ejecutan código de la PR (tests, architecture-check, roles) van al final.
- El job no tiene `pull-requests: write`. Secretos: solo los de cada paso que los necesita (token de la App de CI en roles).

## La puerta (`company-aprobar`, contrato)

- Hoy exige `duplicados` solo si el tronco tiene `.github/workflows/duplicados.yml`. Borrarlo sin cambiar la puerta quita la exigencia sin avisar.
- Nuevo: si el tronco tiene `pr-checks.yml`, exige en el run de ese workflow sobre el head un paso `duplicados` con conclusión `success`, leído de `actions/runs/{id}/jobs`. Falta o falla: no hay LISTA. Admite la forma vieja.
- El juez no cambia.

## Riesgo

`architecture-check` y los tests de la PR comparten máquina con el resto de pasos, incluido el token de la App de CI de `roles`. El orden lo reduce, no lo elimina.

## Despliegue

1. La puerta en x86-host-runtime-pocharlies.
2. Acciones compuestas y aviso en k8s-gitops-pocharlies.
3. dgx-infra, dgx-messages, charlies-harness y company-roles, borrando en la misma PR los workflows que quedan muertos.
