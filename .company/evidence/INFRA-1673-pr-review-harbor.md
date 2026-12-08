# Evidencia INFRA-1673 — pr-review: siembra de HARBOR_* atribuida a la herramienta equivocada

Rama `INFRA-1673-pr-review-harbor` sobre `origin/main` (c646ddf) de `pocharlies-org/k8s-gitops-pocharlies`.
Ejecutado en el worktree del repo, `python3` 3.11.2 (pod company-0).

## Reproducción (antes del arreglo)

```
$ bash scripts/review-distribute-secrets.sh --repos dummy --secrets HARBOR_USER
ERROR: secreto desconocido: HARBOR_USER
rc=2
```

La plantilla (`templates/ci/pr-review.yml`, tronco) mandaba ese comando para
`HARBOR_USER`/`HARBOR_PASSWORD`; su `KNOWN` (línea 42) no los acepta → sale 2 sin escribir,
el repo nuevo se queda sin secretos Harbor y el reusable escribe `pull: rc=3` con check verde.

## Test que falla antes y pasa después

`tests/test_pr_review_harbor_seed.py` (nuevo). Antes del arreglo: `FAILED (failures=5)`
(solo pasaba el contrato del distribuidor). Después:

```
$ python3 -m unittest tests.test_pr_review_harbor_seed tests.test_reusable_pr_review \
    tests.test_preflight_harbor_secrets tests.test_review_distribute tests.test_pr_agent_config
Ran 110 tests in 23.915s
OK (skipped=1)
```

## Suite completa

```
$ python3 -m unittest discover -s tests
Ran 446 tests in 79.817s
FAILED (errors=1, skipped=1)
```

El único error es `test_release_image_linkage_runtime.setUpClass`:
`TypeError: TarFile.extract() got an unexpected keyword argument 'filter'` — preexistente,
ajeno a esta PR: el pod tiene Python 3.11.2 y `filter=` exige ≥3.11.4; la CI del repo
correrá un Python más nuevo. Ningún fichero de esta PR lo toca.

## Duplicados

```
$ ~/.local/libexec/x86-host-runtime/company-duplicados
clones en el árbol: 0 — Sin duplicación nueva.
```

## Criterios de aceptación

- C1 (`grep -n -A2 HARBOR templates/ci/pr-review.yml`): la línea HARBOR dice
  «los siembra `company-repo-alta <repo>` (x86-host-runtime, SC-2468) … NO
  review-distribute-secrets.sh»; el bloque del distribuidor ya no contiene HARBOR.
- C2 (`grep -n "sin HARBOR_USER" .github/workflows/reusable-pr-review.yml`): el
  `::warning::` de rc=3 (línea 378) incluye «siembralos con company-repo-alta <repo>».
- C3 (`grep -n -A6 "Secretos por repo" docs/ci-pr-review.md` y
  `grep -n -A6 "Required Secrets" docs/ci-cd-gitops-standard.md`): ambos reparten los
  juegos — HARBOR_* por `company-repo-alta <repo>`, el juego del motor y del juez por
  `review-distribute-secrets.sh` (su `KNOWN`).
