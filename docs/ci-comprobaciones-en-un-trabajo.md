# INFRA-2317: un solo trabajo para las comprobaciones pequeñas (diseño, pendiente de architect)

## Línea base

Trabajos de GitHub Actions no saltados por PR (evento `pull_request`), media de las 8 últimas PR fusionadas, medida el 28-12-2026.

| Repo | Trabajos/PR | `comprobaciones` (pasos) | Review aparte | Previsto |
|---|---|---|---|---|
| dgx-infra | 11,9 | alibaba-key-guard, duplicados | juez | 10 |
| dgx-messages | 9 | lint de manifiestos y contratos, duplicados, tests-en-ci | PR-Agent | 6 |
| x86-host-runtime-pocharlies | 6 | solo duplicados: no cambia | juez | 5 |
| charlies-harness | 4,9 | sin `pr-checks.yml`: gitleaks pasa a paso de «Plugin · validar y probar»; roles sigue en su trabajo | PR-Agent | 3 |
| company-roles | 5 | architecture-check, duplicados | juez | 3 |

## La review queda en su trabajo

El juez es consultivo (SC-2331, SC-2742): la puerta lo ignora por el nombre de su job. Como paso del trabajo común, su fallo lo pondría en rojo y su duración retrasaría la puerta. Se queda en `reusable-pr-review.yml`, y el trabajo `Aviso en Telegram` pasa a ser el último paso (`if: always()`, con su condición actual) de cada job de motor. Eso quita un trabajo por PR en todos los repos que usan el reutilizable.

`elegir` (dgx-infra) tampoco entra: produce la matriz de los trabajos pesados, que pasarían a esperar a las comprobaciones.

## charlies-harness

- `company-roles vs plugin/roles` sigue en `roles-fuente.yml` sin cambios: la puerta lo excluye por el nombre de su check y dentro de un job común se formaría un ciclo. Es el único trabajo pequeño que queda.
- gitleaks pasa a ser un paso de «Plugin · validar y probar» (`ci.yml`), antes de cualquier paso que ejecute código de la PR, con `fetch-depth: 0` (ya lo tiene) para mirar todo el historial. Él y los demás pasos llevan `if: !cancelled()`: ningún fallo tapa a otro. Se borra el job `secretos`.
- Lectores del check `Secretos · gitleaks` por nombre: ninguno (búsqueda en la organización y en las dos copias de la puerta, 28-12-2026).
- INFRA-2316 cambia el mismo `ci.yml`: se trae su cambio del tronco antes de tocarlo.

## Forma

- Una acción compuesta por comprobación compartida en `k8s-gitops-pocharlies/.github/actions/` (duplicados, tests-en-ci, alibaba-key-guard, lint de manifiestos y contratos, aviso de Telegram). El reutilizable de cada una la llama por `./`, no por `@main`, para respetar a quien lo fija por SHA. Scripts por `$GITHUB_ACTION_PATH`. La acción de duplicados conserva la guarda de repos privados. `check-workflow-pins.py` revisa también las acciones.
- Cada repo define un job `comprobaciones` (`runs-on: arc-k8s-sauvage`) en `.github/workflows/pr-checks.yml`, un paso por comprobación, con el patrón `id` + `!cancelled()` + paso `Resumen` de DGX-2550/2552. Los pasos que ejecutan código de la PR van al final. Sin `pull-requests: write`.
- dgx-messages: se inventaría `standard` entero (incluido `Contract surface` y el aviso de fallo en PR) y el job lo cubre; el push a `main` conserva su lint.
- El aviso de Telegram de la review es una sola acción, último paso de cada job de motor, con `!cancelled()` y `continue-on-error`.
- Se actualizan plantillas y `ARCHITECTURE.md`.

## La puerta (contrato, dos copias: x86-host-runtime y `charlies-harness/plugin/bin`)

- Se declara el detector si el tronco tiene `duplicados.yml`, o un `pr-checks.yml` con `uses: …/.github/actions/duplicados@main`.
- Lo satisface el check `duplicados` en SUCCESS, o el paso `duplicados` en `success`, declare el tronco lo que declare (así la PR de migración puede dar LISTA).
- El paso se lee solo del run `pull_request` más reciente de `pr-checks.yml` sobre el head, job `comprobaciones`, en `actions/runs/{id}/jobs`. Falta o falla: no hay LISTA.
- `.github/actions/*` entra en `RIESGO_RUTAS`, con su test, para no perder el veredicto de security.
- El juez no cambia.

## Pendiente

- `.github/actions/*` en `RIESGO_RUTAS` es un control nuevo (SC-2353): solo lo añade Dani. Hasta que lo pida, un cambio que toque solo una acción no exige veredicto de security. architect lo puso como bloqueante y security opina que debe entrar antes de fusionar las acciones.
- La acción de lint de manifiestos y contratos, y los `pr-checks.yml` de dgx-infra, dgx-messages y company-roles, van después de instalar la puerta nueva.

## Riesgo

`architecture-check` y los tests de la PR comparten máquina con el resto de pasos. El orden lo reduce, no lo elimina.

## Despliegue

1. La puerta en sus dos copias, instalada antes de borrar ningún `duplicados.yml`.
2. Acciones compuestas y aviso en k8s-gitops-pocharlies.
3. dgx-infra, dgx-messages y company-roles, borrando en la misma PR los workflows que quedan muertos.
