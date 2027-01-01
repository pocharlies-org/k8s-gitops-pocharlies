# ARCHITECTURE.md — k8s-gitops-pocharlies

> El orquestador **app-of-apps** de ArgoCD del cluster y la casa de los workflows reutilizables de CI/CD de la
> compañía. Es la raíz del despliegue: un error aquí afecta a todo el cluster. Escrito por `architect` (SC-1426).

## 1. Clientes y versiones

| cliente | repositorio / ruta | versión desplegada | cómo se despliega |
|---|---|---|---|
| App-of-apps `root` | `kustomization.yaml` raíz → `infra/*.yaml`, `apps/*.yaml`, `legacy/*.yaml`, `bootstrap/app-of-apps.yaml` | `origin/deploy/prod` = be3a010 (medido 30-12-2026; ArgoCD `root` Synced en ese sha) | ArgoCD app `root` (path `.`, `deploy/prod`) |
| Workflows reutilizables | `.github/workflows/reusable-{ci,release,manifest-release,manifest-pr-release,deploy-stg,pr-review,duplicados,alibaba-key-guard,tests-en-ci,image-guard}.yml` | se sirven desde `main`; los consumidores los fijan por SHA de `main` (`@ac96743b…`, `@61bb96d2…`) | cada repo `k8s-*` los llama |

Un solo «cliente»: ArgoCD.

## 2. Dependencias, en ambos sentidos

- **Depende de** — cada repo `k8s-*` y `dgx-infra` (cada `Application` apunta a su repo/rama), charts externos
  (Helm), Vault/external-secrets, runners ARC `arc-k8s` y, para las pruebas de este repo, los runners de GitHub
  (INFRA-2089, §7).
- **Medición de cola** — `ci-queue/ci_queue.py` es la librería canónica de medición de cola y clasificación de
  labels de CI. Ningún otro sitio mide la cola por su cuenta. Encima viven ya (INFRA-550) el exportador
  `ci-queue/exporter.py` (Deployment en ns `monitoring`, métricas `ci_queue_*`) y su Application
  `infra/ci-queue-exporter.yaml`, ambos reutilizando esta librería. El scrape y las alertas están en
  `k8s-observability-pocharlies` (`manifests/arc-scrape.yaml`, `manifests/arc-rules.yaml`).
- **Dependen de él** — **todos los repos de la compañía**: su CI usa `reusable-ci.yml`; el chequeo de contratos es
  `scripts/check-contracts.py` (hook global y respaldo de CI); `docs/ci-cd-gitops-standard.md` es el estándar.
- **Applications que posee este repo (15: las 14 medidas por el CTO + `ci-queue-exporter`)**: `root`, `argocd`, `cert-manager`, `descheduler`,
  `external-dns`, `external-secrets`, `gpu-operator`, `harbor`, `kyverno`, `longhorn`, `metallb`,
  `nfs-warm`, `reflector`, `velero`. Las 14 son **multi-source**: chart Helm externo + `values` de este repo; la
  15.ª, `ci-queue-exporter` (INFRA-550), es **single-source** `path: ci-queue` de este repo, sin chart (Kustomize
  con `configMapGenerator`). Todas con
  `targetRevision: deploy/prod`. Charts medidos: argo-cd 9.5.14, cert-manager v1.20.2, descheduler 0.36.0,
  external-dns 1.21.1, external-secrets 2.5.0, gpu-operator v26.3.1, harbor 1.19.0, kyverno 3.8.1, longhorn 1.13.0,
  metallb 0.15.3, reflector 10.0.65, velero 12.0.1.
- **Tronco**: **`deploy/prod`**. Además **registra** (sin ser dueño de su código) las Applications de ~40 apps de
  otros repos en `apps/*.yaml` y ~30 en `infra/*.yaml` (observability, traefik, arc, keda, kyverno…). `apps-disabled/`
  guarda las desactivadas (`pocharlies-webgui`, `shopify-back-in-stock`, `shopify-sync`, `skirmshop-competitor-crawler`).
  Desde INFRA-987 registra también `jev-cdm` (`apps/jev-cdm.yaml`): `k8s-jev-cdm/` de `k8s-ai-pocharlies`
  en `main`, ns `llm`, `prune: false` (el PVC `ollaya-models` guarda los pesos descargados).
  Desde DGX-2548 registra `dsv41-exl3-weights` (`apps/dsv41-exl3-weights.yaml`): `k8s-dsv41-exl3-weights/` de
  `k8s-ai-pocharlies` en `main`, ns `llm`, sync solo a mano (pesos EXL3 del modo `creative`, en sauvage).
  También `dsv41-exl3-build` (`k8s-dsv41-exl3-build/`, ns `buildkit`, sync solo a mano): compila la imagen de ese motor.
  También `spark-ds41f-sched45-build` (`images/spark-ds41f-sched45/` de k8s-ai, ns `buildkit`, sync solo a mano): compila la imagen de `llm-ds` fuera de `buildkitd-amd64` (INFRA-2147).
  Desde SC-2956 registra `analisis` (`apps/analisis.yaml`): `k8s/` de `k8s-analisis-pocharlies` en `deploy/prod`
  (el pin de imagen lo escribe `reusable-manifest-release`), ns `analisis`, `prune: false`.
  Desde SC-3508 registra `skills-catalog` (`apps/skills-catalog.yaml`): `deploy/` de `k8s-skills-catalog-pocharlies`
  en `deploy/prod` (pin por `reusable-manifest-release`), ns `skills-catalog`, `prune: false`: el MCP `/skills`.

## 3. Stack

| pieza | versión | para qué | no se usa en su lugar |
|---|---|---|---|
| ArgoCD | chart argo-cd 9.5.14 | GitOps (se autogestiona) | Flux |
| Kustomize raíz + `Application` YAML | — | listar apps | ApplicationSet (decisión previa; **pendiente confirmar**) |
| GitHub Actions reutilizables | — | CI/release | pipelines copiados por repo |
| Python 3.12 + PyYAML | CI | `tests/test_*.py` (contrato SRE foundation) | — |

## 4. Componentes compartidos

| concepto | pieza canónica | ruta | quién la usa |
|---|---|---|---|
| CI estándar | `reusable-ci.yml` (inputs `runner`, `run_node`, `run_docker_build`, `images`, `kustomize_paths`…; `docker` y `notify` se quedan en ARC) | `.github/workflows/` | todos los repos k8s |
| Release de imágenes | `reusable-release.yml` | ídem | repos con imagen propia |
| Release de manifiestos | `reusable-manifest-release.yml` | ídem | repos solo-manifiesto |
| Staging | `reusable-deploy-stg.yml` | ídem | repos con overlay `stg` |
| Estándar CI/CD | `docs/ci-cd-gitops-standard.md` | `docs/` | todos |
| Verificación de runners ARC | `scripts/verify_arc_runner_render.sh` | `scripts/` | CI |
| Medición de cola CI | `ci-queue/ci_queue.py` (cliente, clasificador, percentiles, pools) + CLI `scripts/ci_queue_report.py` | `ci-queue/`, `scripts/` | informe de diagnóstico y medición 48 h (INFRA-547/551) |
| Exporter de cola CI | `ci-queue/exporter.py` + `ci-queue/kustomization.yaml` (Deployment, Service, token por generator `GithubAccessToken` de external-secrets — sin PAT) | `ci-queue/`, Application `infra/ci-queue-exporter.yaml` | scrape `ci_queue_*` en ns monitoring → reglas ARC en observability (INFRA-550) |
| Runbooks | evacuar nodo, restore etcd/Velero, unseal de Vault | `docs/runbook-*.md` | operación |
| Comprobación de pines de hostname | `scripts/check_hostname_pin_tolerations.py` | `scripts/` | CI (job de manifiestos) |

**Regla de los values (INFRA-1729): un componente compartido clavado a un hostname con afinidad obligatoria tolera
todo taint que ese nodo pueda adquirir (disk-pressure, y memory-pressure); si no, no se clava.** La escribió el
incidente INFRA-1728 (11-12-2026): ks5-cp-3 entró en DiskPressure con su taint `node.kubernetes.io/disk-pressure:NoSchedule`
y `argocd-repo-server` y `agentgateway-mcp`, clavados a ese hostname con `requiredDuringSchedulingIgnoredDuringExecution`
y sin tolerarlo, se quedaron `Pending` sin alternativa — sin repo-server todas las Applications pasan a `ComparisonError`
y las rutas MCP dan 503. La cumple `scripts/check_hostname_pin_tolerations.py` en el job de manifiestos de la CI: recorre
manifiestos, values de chart y los `helm.values` en línea de las Applications, y falla la PR si encuentra un pin sin la
toleración. Con afinidad PREFERIDA o sin pin no dice nada: ahí el scheduler tiene adónde moverse.

## 5. Cómo se construye aquí

Una app nueva = `apps/<x>.yaml` (o `infra/<x>.yaml`) con su `Application` **y** una línea en `kustomization.yaml`
raíz. Poda (SC-7216): toda Application `automated` cuyo render genere ConfigMap o Secret con sufijo de hash va con
`automated.prune: true` y `syncOptions: PruneLast=true`, y lo que nunca debe morir (PVC, Namespace, datos) lleva en git
la anotación `argocd.argoproj.io/sync-options: Prune=false,Delete=false` (precedente: `frigate`); lo aplica quien añade
el primer generator con hash, en esa misma PR. Sin generators con hash (las apps normales), `prune: false`. La deriva
deliberada en una app `automated` se marca en git con `argocd.argoproj.io/sync-options: Prune=false` y el ticket en un
comentario al lado; sin esa marca no es deriva deliberada.

Retirar un recurso en una app con `prune: false`: se quita de git por PR y se poda con una operación de sync acotada a ese recurso (`operation.sync.prune: true` + `resources`), nunca con `prune` global ni `kubectl delete`; precedente: `hermes-despliegue poda` (SC-1574). El Secret de un ExternalSecret `Owner` se borra con su ES, aunque sea `deletionPolicy: Retain`. Lo creado a mano fuera de ArgoCD no lo poda nadie: borrado nombrado y firmado por el CTO (precedente: `galan-chat-alibaba`, DGX-634). Detalle y pasos: `nota-architect-patron-retiro-sin-mano.md` en DGX-619.

**Nunca** `kubectl delete` de una Application (el finalizer arrastra
workloads y PVC). Cambiar el `targetRevision` o `path` de una app existente (p. ej. `ai.yaml`, pinneada a un SHA con
rollbacks comentados) es un cambio de producción: PR + revisión, y no solo merge. `docs/audit-2026-05-22*` son
fotos históricas, no estado.

## 6. Tests y validaciones

```sh
python3 -m unittest discover -s tests -p 'test_*.py'     # contrato synapse-sre-foundation + librería ci-queue
kustomize build .                                         # reusable-ci con kustomize_paths ". ci-queue"
kustomize build ci-queue                                  # el exporter no cuelga del raíz: la CI lo construye aparte
bash scripts/verify_arc_runner_render.sh
python3 scripts/check_hostname_pin_tolerations.py          # pines de hostname vs. taints (INFRA-1729)
python3 scripts/ci_queue_report.py --org pocharlies-org --days 7   # informe de cola (requiere gh auth)
```
Nº de tests: 105 (medido con `unittest discover` el 2026-11-08; 27 en `tests/test_ci_queue.py`, 12 en
`tests/test_ci_queue_exporter.py` y 1 en `tests/test_ci_queue_pools.py`, herméticos, fixtures en
`tests/fixtures/ci-queue/`).

## 7. CI/CD y despliegue

- `ci.yml` (`ubuntu-latest`, INFRA-2089): `standard` (reusable local, `kustomize_paths: ". ci-queue"`) + `synapse-sre-foundation-contract`.
- `release.yml` (tags / `workflow_dispatch image_tag`): llama a `reusable-ci.yml` local (`ubuntu-latest`) y publica
  (en `arc-k8s`).
- **Qué va a GitHub** (INFRA-2089): las pruebas de PR y de tronco de un repo **público** sin secretos ni red de casa.
  En ARC quedan imágenes, publicación, despliegue, secretos, LAN, `pr-review` y todo repo privado de la org (la guarda
  `scripts/private_runners.py` vive en `main` con los reusables; ver su §4 bis).
- **Cambiar un reusable afecta a ~40 repos a la vez**: los repos que lo llaman por `@main` lo sufren al instante; los
  que lo pinnean por SHA no (p. ej. `ai`, `dgx-synapse-mcp` → `@ac96743b…`).
- Despliegue: merge a `deploy/prod` → app `root` sincroniza (auto) → crea/actualiza Applications. **Validación en
  producción**: `kubectl get applications -n argocd` (todas Synced/Healthy y ninguna `Unknown`); Synced ≠ funcionando
  (`/spec/replicas` en `ignoreDifferences`). Pendiente de ejecutar (sin kubectl).

## 8. Decisiones y trampas

- Esquemas de kubeconform (INFRA-2099): el job `manifests` de `reusable-ci.yml` los guarda con `actions/cache`. Una
  caché no se reescribe, así que cada run guarda una clave nueva y restaura la última (`restore-keys`): con una clave
  fija, los tipos que no sembró el primer run se bajaban de la red siempre.
- README actualizado (Orca 4749): cluster k3s v1.36.2+k3s1 medido el 30-12-2026, nodos reales y org `pocharlies-org`.
- `infra/observability.yaml`, `infra/infra.yaml`, `traefik-*`, `arc*`, `keda`, `renovate`… tienen su
  Application **aquí** pero su código en otros repos (`k8s-observability`, `k8s-infra`, `dgx-infra`).
- `2026-08-14` · postmortem «renombrado y guerras del controlador» (`docs/postmortem-20260814-…md`): dos controladores
  peleando por el mismo recurso; leer antes de renombrar Applications.
- `bootstrap/app-of-apps.yaml` es el arranque manual del `root`; no se aplica en el día a día.
- Versión de actions-runner (INFRA-2055): la sube Dependabot a diario (`.github/dependabot.yml` en `main`, PR contra
  `deploy/prod`). Por eso los values de `infra/arc.yaml` van en `valuesObject` (no lee `values: |`). Los tests no fijan
  versión. La imagen `ci-runner` de Harbor no la sube Dependabot: se reconstruye desde `dgx-infra` y se pinea a mano.
- La lista de pools ARC válidos = los `runnerScaleSetName` de `infra/arc.yaml`; fuente única, no se copia en ningún
  otro sitio. Los runners autoalojados (x86, x86-hermes, nexus-mac…) no están en la lista: el exporter los reconoce
  por `self-hosted` en el `runs-on` del job (`ci_queue.classify_job`, INFRA-1056).
  Excepción mecánica: el exporter monta `ci-queue/pools.txt`, copia DERIVADA (kustomize no lee ficheros fuera de
  su raíz); `tests/test_ci_queue_pools.py` falla si diverge de `infra/arc.yaml` y su mensaje trae el comando. Al
  cambiar un pool, desde la raíz del repo:
  `{ head -3 ci-queue/pools.txt; grep -E '^\s*runnerScaleSetName:' infra/arc.yaml; } > ci-queue/pools.txt.new &&
  mv ci-queue/pools.txt.new ci-queue/pools.txt`.
- `arc-k8s-atlantic` (2026-11-15): segundo scale set de `infra/arc.yaml` con `scaleSetLabels: [arc-k8s]`; atiende el
  mismo `runs-on: arc-k8s` que `arc-k8s` pero fijado a atlantic con `maxRunners: 0` y `minRunners: 0` (8 y 0 al
  crearlo, 4 y 4 hasta el 2026-12-22; los otros 24 van en `arc-k8s`, que excluye atlantic y, desde el 2026-11-16, también sauvage: solo x86;
  desde el mismo día hay además `arc-k8s-sauvage`, ver más abajo). Ningún job pide el nombre `arc-k8s-atlantic`:
  está en `ci-queue/pools.txt` solo porque la lista se deriva de todos los `runnerScaleSetName`. El template de los dos
  debe ser idéntico (lo vigila `tests/test_arc_k8s_atlantic.py`).
- sauvage NO es elegible para `arc-k8s` (2026-11-16, INFRA-1397): `arc-k8s` no tolera `role=edge` ni lo prefiere. La
  re-admisión del 2026-11-15 saturó su md3 (HDD, RAID sda/sdb): 24 arranques en frío a la vez llevaron la utilización
  de ~30 % a 100 % y el iowait de 1 % a 26-31 % en 10 min; la media de 7 días con la que se decidió midió el nodo sin
  runners. Con `arc-k8s` solo en x86 y `arc-k8s-atlantic` solo en atlantic, los pods que no caben esperan en Pending
  (aceptado). `scripts/verify_arc_runner_render.sh` y `tests/test_arc_k8s_atlantic.py` fijan esa política.
- `arc-k8s-sauvage` (2026-11-16, INFRA-1397): tercer scale set de `infra/arc.yaml` con `scaleSetLabels: [arc-k8s-light]`,
  fijado a sauvage con `maxRunners: 16` (12 hasta el 2026-12-28, INFRA-2296; 14 hasta el 2026-12-26, INFRA-2134) y `minRunners: 16` (INFRA-2314, 2026-12-28: todas siempre calientes, antes 0 y cada trabajo pagaba 12-53 s de arranque; `limits.cpu` 8, antes 2, con el request en 100m para ceder ante los servicios del nodo) (el tope lo pone la memoria; desde el 2026-12-26, INFRA-2107, el runner pide 2 GiB, límite 8, para que el pico con pods Terminating quede por debajo del 85 % pedido; antes 83,5 % pedida y 4,25 GiB de pico real por runner; 11 hasta el 2026-12-25, INFRA-2073; 10 hasta el 2026-12-24; 3 hasta el 2026-12-22: el md3 de sauvage es un HDD y 24
  arranques en frío a la vez lo llevaron al 89-100 % de utilización; con los volúmenes en RAM el tope lo pone la memoria). Junto a `arc-k8s-sauvage-docker` y `arc-k8s-despliegue` es el único que tolera `role=edge`. Desde
  el 2026-12-29 (INFRA-2355) son 24 plazas: 0 atlantic + 0 x86 (`arc-k8s` a 0, como atlantic: ubuntu seguía al 45,6 % del tiempo por encima del 90 % de CPU) + 16 sauvage (solo ligeras, sin daemon de Docker) + 8 sauvage con Docker (`minRunners: 3`, `maxRunners: 8`); los ligeros piden `arc-k8s-light`. El request de memoria de `arc-k8s-sauvage` baja a 1Gi para que las 8 plazas con Docker quepan en sauvage. Los jobs propios sin Docker y ligeros (menos de 2 min) tambien piden `arc-k8s-sauvage` en su repo (INFRA-2299, 2026-12-29, una PR por repo); los pesados, con Docker o de imagen/release siguen en `arc-k8s`. Diseño del
  2026-11-16, 31 plazas del `runs-on: arc-k8s`: 4 `arc-k8s-atlantic` (`minRunners: 4`) + 24 `arc-k8s` (solo x86,
  `minRunners: 2`) + 3 `arc-k8s-sauvage` (`minRunners: 0`). Medido 00:06-00:22 CET del 2026-11-16 con 8 / 24 / 8:
  atlantic al 96-99 % de CPU (sus 8 runners ocupados usaban ~15,6 cores; el pod de sesiones quiere ~8 y solo tiene 500m de
  request, así que con contención —CPU pressure 88 %— pierde; los requests de CPU de atlantic ya están al 99 %, así
  que subir el suyo exige mover algo) y md3 de sauvage al 78 % con 6 runners y al 98-100 % con 8 (iowait hasta
  el 15 %, base 26-29 %): de ahí 4 y 3. Como `arc-k8s-atlantic`, está en `ci-queue/pools.txt` solo porque la lista se
  deriva de todos los `runnerScaleSetName`. Sauvage
  registra solo `arc-k8s-light` y no tiene Docker (INFRA-2080): sin initContainers ni `DOCKER_HOST`; `work` y `/tmp` van
  en RAM (INFRA-1906). `arc-k8s-light` lo registran también `arc-k8s` y `arc-k8s-atlantic`, que sí tienen dind
  (`arc-k8s-atlantic` a 0 desde el 2026-12-22 y `arc-k8s` a 0 desde INFRA-2355), así que un
  job que use `docker`, `container:`, `services:`, una action de tipo Docker o `engine: pr-agent` pide `arc-k8s`; con la
  etiqueta ligera fallaría solo al caer en sauvage. `arc-k8s` y `arc-k8s-atlantic` comparten template (lo vigila
  `tests/test_arc_k8s_atlantic.py`); sauvage es el mismo runner sin Docker, con `limits.cpu` 8 y 1 GiB de request de memoria (2 GiB hasta INFRA-2355; `tests/test_arc_k8s_sauvage.py`). Subir cualquiera de los dos topes exige medir
  antes y después (CPU de atlantic y CPU pressure; md3 utilización e iowait), no la media de 7 días.
- `runners-fijos/` (2026-12-30, INFRA-2080): runners de sauvage que no son de ARC. Son StatefulSets cuyos pods no se
  recrean por job: `bucle.sh` ejecuta un job por config JIT de un solo uso, vacia los tmpfs (HOME, `_work`, `/tmp`),
  mata lo que quede y pide otra. ARC crea un pod por job y en sauvage eso cuesta 88-180 s, porque containerd escribe en
  el md3 (HDD) aunque los volumenes vayan en RAM. La clave de la App solo la ve el sidecar `registro`. Lo que un job
  cambie con sudo fuera de los tmpfs dura hasta que el contenedor se recicla (50 jobs). 16 ligeras
  (`arc-k8s-sauvage`, `arc-k8s-light`) y 16 con Docker (`arc-k8s`). La RAM se comparte con `buildkitd-amd64`, que manda: cada
  plaza lee `MemAvailable` del nodo y deja de coger jobs por debajo de 20 GiB + 1 por ordinal; como ultimo recurso cancela
  el job en curso por debajo de 10 + 0,6 por ordinal. En sauvage el kubelet no expulsa por RAM (`evictionHard` sin
  `memory.available`), asi que una PriorityClass no haria este reparto. Los scale sets `arc-k8s-sauvage` y
  `-docker` quedan a 0 y sus cifras de abajo son historia; para volver, sus topes y un `replicas: 0` aqui.
  Las metricas `gha_*` de ARC no los cuentan.
- `arc-k8s-sauvage-docker` (2026-12-26, INFRA-2134): segundo sitio CON Docker de `runs-on: arc-k8s`, fuera de ubuntu;
  `maxRunners: 8` (5 hasta el 2026-12-29, INFRA-2355; 2 hasta el 2026-12-28, INFRA-2325), `minRunners: 3` (0 hasta INFRA-2355), fijado a sauvage. `work`, `/tmp`, `/var/lib/docker` y los externals van en RAM: el
  md3 no aguanta otro dind. `/tmp` es tmpfs de 4 GiB (INFRA-2194; con 1 GiB fallaban jobs de `arc-k8s` que piden 2, que en
  ubuntu usan disco). Plazas: 0 x86 + 16 sauvage ligero + 8 sauvage Docker = 24 (INFRA-2355 sacó de ubuntu las 3 últimas). INFRA-2325 movió 3 de x86 porque ubuntu
  pasaba del 90 % de CPU el 52 % de 6 h (indicador 1 de INFRA-2070); el `dind` pide 1 GiB (antes 4) para que las 5 plazas
  dejen sauvage en torno al 85 % de memoria pedida. **Indicador a vigilar: el 2 de
  INFRA-2070 (RAM disponible de sauvage, umbral 15 %)**; antes de subir el tope, medir ese mínimo con el pool lleno.
  Su egreso al clúster lo da `arc-k8s-cluster-egress` (k8s-infra `networking/arc-runners`), por nombre de scale set.
- `arc-k8s-despliegue` (2026-12-28, INFRA-2307): 2 plazas reservadas para publicar y desplegar, fuera de las 24 de las
  pruebas; `minRunners: 2` y `maxRunners: 2` (siempre calientes), en sauvage, sin Docker y con `work` y `/tmp` en RAM. La
  única etiqueta es su nombre. Lo piden `deploy.yml` de x86-host-runtime y `publicar-version.yml` y
  `pin-harness-ref.yml` de charlies-harness; un job de pruebas no lo pide nunca, y uno que necesite Docker no cabe. Su
  egreso (SSH al x86) lo da `arc-k8s-cluster-egress`, por nombre de scale set.
- Prioridad atlantic > x86 > sauvage en `runs-on: arc-k8s` (2026-11-16): ARC y GitHub no tienen una prioridad explícita
  entre scale sets que comparten etiqueta. Se aproxima con runners calientes y registrados (`min == max` en atlantic,
  `min` 3 en x86 hasta INFRA-2355; sauvage, que solo registra `arc-k8s-light`, tiene `min == max` 16 desde INFRA-2314; en atlantic min = max = 0 desde el 2026-12-22 y en x86 0 desde el 2026-12-29): GitHub da los jobs en cola a los runners libres ya
  registrados, así que atlantic atiende
  primero; con todos ocupados, el desbordamiento va al listener que adquiere el job, sin orden garantizado. Riesgo
  conocido: la memoria en requests de x86 estaba al 97 % y el 2026-11-15 cabían ~14-16 runners de `arc-k8s`; los pods
  por encima quedan Pending (los requests no se tocaron).
- Forks de repos públicos (INFRA-1994): los scale sets de organización (`arc-k8s`, `-atlantic`, `-sauvage`, `-despliegue`, `arc-manifestguard`) montan el hook `ACTIONS_RUNNER_HOOK_JOB_STARTED` del ConfigMap `arc-hook-fork` (k8s-infra `platform/arc/hook-fork.yaml`), que mata el job de un PR de fork; `tests/test_arc_fork_hook.py` impide un scale set de organización sin él. Si el ConfigMap falta, el pod del runner no arranca.
- Límite del exporter de cola (`ci-queue/exporter.py`): `status=queued` solo lista runs SIN ningún job arrancado;
  un job con label sin pool dentro de un run cuyos otros jobs ya corren es invisible. «En cola» se decide por el
  `status` del job, no por `started_at` (la API lo rellena en jobs que nunca tuvieron runner).
- La API de runs de la org (`GET /orgs/{org}/actions/runs`) responde 404 con token de usuario sin permisos de
  admin de Actions: la medición recorre repos (`ci-queue/ci_queue.py`). Con ~6000 runs/semana y 5000 llamadas/h
  de cuota, el diagnóstico de 7 días mide los runs rápidos con `run_started_at` — **aproximación a la baja**
  (un job `needs` o de otro pool dentro de un run rápido no se ve). Los asserts C1/C5 y las ventanas
  `--since/--hours` activan `exact=True`, que pide la API de jobs para todos los runs (~1700 llamadas para 48 h).
- `apps/ai-lab.yaml` (DGX-689): laboratorio de dgx3, FUERA del árbitro de cómputo. Application aparte de `ai` (que lleva los hooks del árbitro): renderiza solo `lab/` de `k8s-ai-pocharlies`, pinneada a un SHA de fusión, sin hooks y con `ignoreDifferences` de `/spec/replicas` solo en `qwen4-lab` (parche de `kustomization.yaml`, DGX-2132: esas réplicas las pone el eje `dgx3_mode`; lo demás del lab solo entra por PR; el panel rechaza el `power` sobre `ai-lab`). `prune: true` en su namespace, que lleva el PV `hf-cache-dgx1-lab-ro` y su PVC (NFS de solo lectura desde dgx1, `Retain`; un prune los retira sin perder datos). Desde DGX-690 `lab/` lleva dos fases: un Job sin GPU de preparación y el Deployment `qwen38-lab` (fase B). Desde DGX-759 (SHA `aa29a9f4`, k8s-ai#135, sobre #134 y #132) arranca con el brazo `hybrid` (el checkpoint FP8 de producción, que la imagen `fc120ece` carga con la edición `FP8_PB_WO` de k8s-ai#129; `replicas: 1`) con KV de 13 GiB, el vigilante de memoria de `serve.sh` cortando con `MemAvailable < 3 GiB` durante 5 lecturas y el MTP de MiaAI (calendario `[[1,4,3],[5,8,1]]`, borrador `greedy`, reducción argmax, vocabulario de 47.172 ids): los pesos del `hybrid` de su copia local en el NVMe de dgx3 (`/srv/ai-lab/models/qwen38fn-mtp-nvidia-fp8-hybrid-7b719225`; ya no por NFS-RDMA desde dgx1, el worker del residente) y la tabla PLE del híbrido ya construida allí por el Job `qwen38-lab-prepare-hybrid`, que sigue leyendo el NFS `hf-cache-dgx1-lab-ro` (INFRA-785), declarado como respaldo; sin guard del SAI (`UPS_GUARD=0`: dgx3 fuera del SAI); la GMU del lab es 0,05 (`--gpu-memory-utilization`), solo la puerta de arranque, que cumple con la cache de la PLE llena (con 0,769 el motor rebotaba al arrancar), sin cambiar el KV ni la memoria real. El primer arranque del `hybrid` con la edición `FP8_PB_WO` no está medido en GPU. Marcha atrás (la única): un PR que devuelve `targetRevision` a `08d44ce8` (el mismo `hybrid` con GMU 0,769) o a `19a0591f` (apagado, `replicas: 0`; no borra nada más). La `source` solo admite `repoURL`, `targetRevision` y `path` (sin `kustomize`). Retirar la carga (Job y Deployment) = PR que vacía `lab/`. Retirar la Application misma = PR que quita `apps/ai-lab.yaml` y su línea en `kustomization.yaml` + poda acotada de `root` sobre `Application/ai-lab` (`operation.sync.prune: true` + `resources`, patrón de §5, precedente `hermes-despliegue poda`): `root` tiene `prune: false` y sin esa poda la Application se queda para siempre. El finalizer arrastra el Pod y el Namespace, no el hostPath `/srv/ai-lab`. Nunca `kubectl delete application`.

## 9. AppProjects: una Application, un proyecto (INFRA-1922)

- **Cada Application tiene su AppProject, con su mismo nombre**, declarado en `infra/appproject-<app>.yaml`
  con `argocd.argoproj.io/sync-wave: "-1"` y listado en `kustomization.yaml`. La definición del AppProject
  vive en `infra/`, separada de donde se declara la Application (`apps/`, `infra/`); ningún repo dueño declara
  su propio AppProject.
- **`default` queda solo para `root`**, la app-of-apps, que conserva destinos y recursos de clúster amplios
  porque instala charts con CRD y webhooks. `other` = ninguna otra Application puede usar `default`.
- **Límites de cada proyecto**: `sourceRepos` con las URLs exactas de sus sources (sin `*`); `destinations`
  con `https://kubernetes.default.svc` y solo los namespaces exactos de sus recursos (sin `*`; `argocd`,
  `kube-system`, `kyverno` y `external-secrets-operator` solo si la Application de verdad tiene recursos allí);
  `clusterResourceWhitelist` vacía, o los recursos de clúster exactos medidos (`{group, kind, name}`), nunca `*`;
  `namespaceResourceWhitelist` con los tipos namespaced medidos más `ReplicaSet`/`Pod` como hijos. Un tipo nuevo
  se añade aquí antes que en el repo dueño; si falta, ArgoCD marca el sync en `Failed`.
- **Repos con token de escritura en el pod de sesión** (`gitWriteSecret` en `proyectos.json`, CM
  `orca/atlantico-proyectos` de `k8s-orca-pocharlies`): su AppProject no admite recursos de clúster distintos de
  `Namespace` (acotado por nombre) ni `Role`/`RoleBinding` en el whitelist. Los repos que despliegan recursos de
  clúster (`dgx-infra`, `k8s-agentgateway-pocharlies`, `k8s-ai-pocharlies`, `k8s-gitops-pocharlies`,
  `k8s-infra-pocharlies`, `k8s-litellm-pocharlies`, `k8s-nova-pocharlies`, `k8s-observability-pocharlies`,
  `k8s-orca-pocharlies`, `k8s-paseo-pocharlies`, `orca-pods`) perdieron el token de escritura del pod
  (INFRA-1922/C7); `k8s-gitops-pocharlies` y `k8s-observability-pocharlies` además exigen PR revisada en sus
  troncos.
- **Alta de una Application nueva**: PR en `k8s-gitops-pocharlies` (`deploy/prod`) con
  `infra/appproject-<app>.yaml` (sync-wave `-1`, mismo nombre que la Application), `apps/<app>.yaml`
  (`spec.project: <app>`) y las dos líneas en `kustomization.yaml`. `tests/test_infra_1922_appprojects.py`
  falla si faltan, si queda una Application en `default` (salvo `root`) o si algún proyecto tiene `*`.
- **Litellm (INFRA-1922/C3/C5)**: `litellm-canary` solo admite `k8s-litellm-pocharlies`, el namespace
  propio `litellm-canary` y los tipos ConfigMap, Service y Deployment, sin recursos de clúster; su Deployment
  no monta `litellm-secrets` ni `litellm-postgres-creds`: corre en `litellm-canary` con sus ExternalSecrets
  copiados (`cluster/litellm-canary/externalsecrets.yaml`) y la ClusterPolicy `litellm-canary-secretos`
  (`cluster/litellm-canary/policy-secretos.yaml`, sin selector de etiqueta) enumera los `secretName`
  permitidos. El Role `gate-imagen-lectura` de los runners vive en `cluster/litellm-canary/rbac-gate-imagen.yaml`.
  `litellm` solo admite su repo, el namespace `litellm`, `Namespace/litellm`
  como único recurso de clúster y los tipos de `litellm`; el `PriorityClass/litellm-casa` y los
  `Role`/`RoleBinding` del watchdog en `llm` y `comfyui` se declaran aquí (`cluster/litellm/`).
- **Observabilidad**: las 9 Applications que creaba `k8s-observability-pocharlies` (`alloy`, `aurora`,
  `aurora-kubectl-agent`, `blackbox-exporter`, `blackbox-exporter-casa`, `blackbox-exporter-sauvage`, `keep`,
  `loki`, `vm`) están declaradas en `apps/` de este repo; `k8s-observability-pocharlies` solo lleva sus
  manifiestos.

Última verificación contra el código: 2026-12-30 · be3a010 (origin/deploy/prod)
