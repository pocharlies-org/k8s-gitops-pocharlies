# PR review: contexto extra (`scripts/review-context.py`)

INFRA-298 / INFRA-330. Genera `.review/context.md`, que lee PR-Agent junto al diff. Solo aporta hechos:
las reglas de contratos siguen en `scripts/check-contracts.py`.

Cinco secciones fijas, en orden: Contratos tocados · Trailers Contract-Change · Consumidores del registry ·
PRs abiertas que solapan · Degradaciones (líneas `Aviso · <fuente>: <motivo>`).

Registry de Synapse, solo lectura y offline (sin `/search/code`, que da 429):

    git clone --no-checkout --depth 1 https://github.com/pocharlies-org/synapse _synapse
    git -C _synapse sparse-checkout set libs/synapse-contracts && git -C _synapse checkout
    python scripts/review-context.py --base origin/main --head HEAD \
        --registry _synapse/libs/synapse-contracts/registry.yaml --out .review/context.md

Además de context.md escribe `contract-findings.json` junto a `--out`: los hallazgos de contrato
deterministas — `value` mutado in situ, sin trailer `Contract-Change` del id y sin bloque `exception` —
con fichero, línea del value en head, valores viejo/nuevo, consumidores y cuerpo del comentario. Es la
señal de entrada del inline publicado por `review-distribute.py` (seguimiento D del arquitecto): el
hallazgo no depende de que el modelo obedezca.

Entorno: `GH_TOKEN` (PRs abiertas). Ya no lee memoria (SC-4304 S5): la sección «Memoria local-ops» se retiró.
Salidas: 0 (también degradado), 2 uso inválido, 4 si una API responde 401/403. `--dry-run` no usa git ni red.
El HTTP (AuthError/Degraded/cliente) es común a los tres scripts del motor: `scripts/review_http.py`.
Tests: `python3 -m unittest tests/test_review_context.py`.

# PR review: configuración de PR-Agent y secretos por repo (INFRA-331)

**`.pr_agent.toml`** (raíz de este repo) es la configuración central de PR-Agent 0.46.0. El workflow
reusable (INFRA-332) la monta como configuración de host del contenedor:
`-v <checkout>/.pr_agent.toml:/app/pr_agent/settings_prod/.secrets.toml:ro`. Sin secretos ni endpoints:
`OPENAI_KEY` (secreto `PR_AGENT_LITELLM_KEY`), `OPENAI__API_BASE` (input `litellm_url`),
`JIRA__JIRA_API_EMAIL` y `JIRA__JIRA_API_TOKEN` (secretos `JIRA_EMAIL`, `JIRA_API_TOKEN`) llegan por entorno.

PR-Agent **no revienta** con un TOML roto: lo salta y sigue con sus valores por defecto (`gpt-5.6`,
`restricted_mode=false`, `auto_describe` encendido). Medido con la imagen fijada. Por eso:

    python3 scripts/check-pr-agent-config.py [--upstream <configuration.toml de v0.46.0>]

Falla (exit 1) si el TOML no parsea, si deriva una decisión (modelo D4, `auto_describe=true` con
`generate_ai_title=false` D5, `auto_review=true` y `auto_improve=true`, `restricted_mode`,
`fallback_models`, `jira.project_keys`), si lleva una credencial o un endpoint, o, con `--upstream`,
si una clave no existe en esa versión. El CI lo corre
contra el fichero upstream fijado por commit y sha256. El workflow que monte el fichero debe correrlo antes
de lanzar PR-Agent.

`auto_improve` va encendido (decisión 5 del CTO): /improve no toca título ni cuerpo de la PR.
`auto_describe` se encendió en F3 (INFRA-334, D5): /describe reescribe el CUERPO; el título se
preserva (la clave Jira `[EPIC-KEY]` la parsean nuestros agentes) porque
`pr_description.generate_ai_title=false` está declarado explícito — con false, `pr_description.py`
publica `title=None` y el provider no toca el título. El workflow lo fija además por entorno
(`GITHUB_ACTION_CONFIG__AUTO_DESCRIBE=true`) y bloquea la config del repo revisado
(`CONFIG__USE_REPO_SETTINGS_FILE=false`, veredicto de security SC-1400/INFRA-1055: PR-Agent ni
siquiera pide el `.pr_agent.toml` del repo por la API del provider).

El inline del hallazgo de contrato NO pasa por PR-Agent: lo publica el CI por la API de GitHub
(`review-context.py` → `review-distribute.py`, marcador `<!--contrato:…-->`, anclado a la línea del
value en head, idempotente entre pushes). La clave `pr_reviewer.inline_key_issues` se retiró del
fichero y del REQUIRED del validador en INFRA-334: en 0.46.0 es inerte en GitHub (el provider no
implementa la verificación que exige `can_verify_inline_comment_publication`; solo bitbucket la
tiene). Por eso `suggestions_score_threshold` vale 1 (el default con
el que nació el fichero; #466 lo bajó a 0 y publicaba todas las sugerencias, también las flojas que
`self_reflect_on_suggestions` puntuaba 0 — ruido en todos los repos `engine: pr-agent`). El filtro de
calidad vuelve a valer; `artifact_instructions` pide ahora al modelo NO repetir el hallazgo como
sugerencia y dejarlo como primer key issue en la tabla de la review.

Equivalencias con los nombres del encargo: «output_language» es `config.response_language = "es-ES"`;
«enable_persistent_comments» es `persistent_comment = true` en `[pr_reviewer]` y `[pr_code_suggestions]`;
`require_ai_usage_from_owner/collaborator` no existe en 0.46.0.

**Secretos por repo** (plan `free`: un secreto de org no llega a los privados):

    scripts/review-distribute-secrets.sh --dry-run --repos k8s-litellm-pocharlies,skirmshop-labels
    scripts/review-distribute-secrets.sh --repos <r1,r2> --from-op k8s-pocharlies/pr-review-ci [--rotate]

Cada juego lo siembra una herramienta (INFRA-1673): `HARBOR_USER` y `HARBOR_PASSWORD` los escribe
`company-repo-alta <repo>` (x86-host-runtime, SC-2468; idempotente: sobre un repo que ya existe solo
escribe los que faltan). No se los pidas al distribuidor: su lista `KNOWN` no los conoce y sale 2 sin
escribir nada — un repo nuevo se quedaba sin review (`pull: rc=3`, check verde).
Reparte `PR_AGENT_LITELLM_KEY`, `JIRA_EMAIL` y `JIRA_API_TOKEN`. `BRAIN_CI_KEY` dejó de repartirse en SC-4304
fase 2 (la review ya no escribe al Brain; ver «Memoria de las reviews en Hindsight»).
`--secrets A,B` elige el juego (los de PR-Agent de arriba o los del juez); el del juez (SC-2182) es
`--secrets LITELLM_JUEZ_KEY,JIRA_JUEZ_EMAIL,JIRA_JUEZ_TOKEN,JIRA_JUEZ_URL`, con nombres propios para no tocar ni rotar
`LITELLM_CI_KEY`, `JIRA_EMAIL` y `JIRA_API_TOKEN`. Valor: variable de entorno del mismo nombre o, con
`--from-op`, el item de 1Password `VAULT/ITEM` leído por Connect (necesita `OP_CONNECT_HOST` y
`OP_CONNECT_TOKEN`; el token va a curl por `-H @fichero` 0600, nunca en su argv). [GOTCHA: el viejo
`--from-vault` apuntaba a Vault, retirado en SC-699; los valores viven en el item
`k8s-pocharlies/pr-review-ci` desde el veredicto de security de SC-1400 (INFRA-1055). Y el endpoint de
lista de Connect no devuelve los campos de los items —el valor de un CONCEALED solo lo da el GET del
item—: el script hace lista → id por título → GET del item (medido 2026-10-31).] Viaja por stdin a
`gh secret set`; nunca se imprime.
Un secreto ya presente no se toca sin `--rotate`, así que reejecutar no cambia nada. Salida: una línea
`repo=… secreto=… estado=… accion=… fuente=…` por par y un `RESUMEN`. Códigos: 0 · 2 uso, repo
inexistente o valor ausente (sin escribir nada) · 4 401/403, o el token no es admin del repo ni tiene
`secrets: write` · 1 otro fallo. Permisos del token de `gh`: `admin` del repo o PAT fine-grained
`Secrets: write` + `Metadata: read` (el exigido por security antes de la oleada, SC-1400; la
comprobación acepta `.permissions.secrets == "write"`, no solo admin).
Tests: `python3 -m unittest tests/test_pr_agent_config.py`.

Key de LiteLLM: alias `pr-agent-ci`, `local-flash` (el residente; DGX-2298, antes `alibaba-q38-flash` por D4), 6 rpm / 240 000 tpm (dos PR a la vez),
separada de `ci-review-bot` (equipo `ci-review`, 3 rpm / 120 000 tpm).

# PR review: el workflow reusable v2 y `inputs.engine` (INFRA-332)

`.github/workflows/reusable-pr-review.yml` tiene dos motores: `juez` (el de por defecto desde SC-2182, en la sección siguiente) y `pr-agent`.
El tercer modo que había (la review del diff con `review.py` sin juicio) se retiró en F4a de INFRA-334 (01-11-2026,
veredicto del arquitecto de INFRA-298): 0 repos lo usaban, medido. `review.py` sobrevive como único emisor del
marcador v3 del juez (`CONTRACT: ci.llm-review-bot.marcador.v3`).
`engine: pr-agent` lo encienden
solo los pilotos, en su `.github/workflows/pr-review.yml`; la lista operativa de esos repos es
`.github/pr-agent-repos.txt` (única: la mide la señal nocturna y la siguen las oleadas de INFRA-334):

    uses: pocharlies-org/k8s-gitops-pocharlies/.github/workflows/reusable-pr-review.yml@main
    with:
      engine: pr-agent

Job `revisar_pr_agent`, en orden: pull de la imagen de Harbor por digest (en segundo plano) → contexto
(`review-context.py` → `.review/context.md`, más «Tickets Jira citados en el PR») → **validación del
fichero montado** (`check-pr-agent-config.py` dentro de la imagen fijada, contra su `configuration.toml`;
si falla, el motor no se lanza y el job queda verde con `status: skipped`) → PR-Agent (`docker run`, el
contexto le llega por `ARTIFACT_PATH` y las instrucciones de `[artifacts]` del `.toml`) → distribución
(`review-distribute.py` con el markdown de `push_outputs`, las etiquetas, el push-ingest y el inline
determinista de `contract-findings.json`) → artefacto `.review/` (14 días) → veredicto.

Permisos del job: `contents: read` + `pull-requests: write`. No `issues: write`: un job llamado que pide un
permiso que el llamador no concede tumba el run entero al arrancar, y la plantilla no lo concede;
`pull-requests: write` cubre comentarios y etiquetas del PR (tabla oficial de permisos de GitHub).

Rojo solo por 401/403 (LiteLLM, GitHub, Harbor, Hindsight) o uso inválido (D3). Sin `PR_AGENT_LITELLM_KEY`, sin
`HARBOR_*`, modelo caído, timeout o config inválida: verde con aviso y `status` `skipped`/`degraded`.
El 401/403 de PR-Agent lo decide `scripts/pr-agent-auth-check.py` (INFRA-620): solo cuentan las líneas de log
ERROR/WARNING/CRITICAL, la excepción adjunta o un traceback crudo entero (hasta el siguiente registro de log; así cuenta un
`BadCredentialsException: 401` del token de GitHub); el volcado DEBUG/INFO del diff y del prompt no (un diff con
`status_code == 401` no es una credencial rota). El formato del log se midió con PR-Agent 0.46 (la del
`PR_AGENT_IMAGE`); si se sube la imagen hay que volver a medirlo.

Defensa contra la config: los valores críticos van también por entorno del contenedor
(`CONFIG__RESTRICTED_MODE`, `GITHUB_ACTION_CONFIG__AUTO_DESCRIBE`, `CONFIG__MODEL`, `CONFIG__FALLBACK_MODELS`,
`OPENAI__API_BASE`, `GITHUB__BASE_URL`, `JIRA__JIRA_SITE`). Medido con la imagen fijada: sin ellos, un
`.pr_agent.toml` en el tronco del repo revisado revierte todos esos valores, incluidos los destinos de las
credenciales; con ellos, ninguno (sí puede cambiar ajustes no críticos, p. ej. `ai_timeout`).

Imagen: `harbor.e-dani.com/homelab/pr-agent:0.46.0-github_action@sha256:42c7833a…` (espejo del manifiesto
linux/amd64). La vigila la entrada `pr-agent` de `dgx-infra ci/update-watch.yaml` (aviso, sin PR automático).

## Tiempo del job `pr-agent`: el pull y el camino crítico (INFRA-334)

El `docker pull` de la imagen arranca en el paso 2 del job y corre en segundo plano
(`Wait for the image pull` solo recoge el rc). Medido sobre los pilotos: **27 s de pull**
(p. ej. run 37003693367, `pull: rc=0 en 27 s`), que solapa con los checkouts. Pre-pull
«imagen ya en el runner» es **estructuralmente imposible** con este pool: en ARC v2
(`gha-runner-scale-set` 0.14.1) el pod del runner es efímero por job y el sidecar `dind`
lo inyecta el chart con args y volúmenes fijos (sin knob para `--registry-mirror` ni para
un volumen en `/var/lib/docker`); no hay store que perdurar entre jobs, y un pre-pull en
initContainer solo movería los 27 s a la cola, que el comando de medida del p95 también
cuenta (`run_started_at` → `updated_at`).

Lo que sí estaba en el camino crítico era el checkout del registry de Synapse: 25–41 s por
job. La causa **no** es el historial del fetch: sin `FRAMEWORK_REPO_TOKEN` en el repo
llamador, `actions/checkout` recibe **404** al resolver el ref de `pocharlies-org/synapse`
(repo privado) y **reintenta con backoff** («Waiting 19 seconds before trying again», medido
en los logs del run 37265193905). Fijar `ref:` no lo evita (el backoff está también en el
fetch de autenticación — medido en runs aislados: el paso seguía en 28–35 s). El fix es la
**puerta determinista** del paso (INFRA-334, delta del architect): sin
`FRAMEWORK_REPO_TOKEN` el paso no se ejecuta (`if: ... && env.FRAMEWORK_REPO_TOKEN != ''`,
con el secret mapeado a `env:` del job — el contexto `secrets` no está disponible en un `if:`
de paso); `review-context.py` anota la fuente en «Degradaciones» y sale 0, igual que con el
checkout fallido. `fetch-depth: 1` se mantiene (el registry se lee como fichero del HEAD).
El p95 del job sobre la muestra vieja era 101–112 s; la evidencia de los 10 runs con la
puerta va en el `50-entrega.md` de INFRA-334 (criterio del CTO, comentario 18462).
El comando de medida es el del spec de INFRA-332 criterio 4, sobre runs del piloto con diff
≤ 120 KB:

    gh api "repos/pocharlies-org/<piloto>/actions/workflows/<WF>/runs?per_page=100" \
      --jq '[.workflow_runs[] | ((.updated_at|fromdate) - (.run_started_at|fromdate))] | sort | .[((length*0.95)|floor)]'

## Puerta del pr-watcher: etiquetas y códigos 6 y 7 (INFRA-353 / INFRA-392)

El `pr-watcher` (`~/.claude/skills/pr-watcher`) es el consumidor de la etiqueta
`changes_required` que pone `review-distribute.py`: solo bloquea la etiqueta **vigente**
(check-run `<job del llamador> / Review del PR (PR-Agent)` con `head_sha` = HEAD y
`success`); sin run del HEAD actual la etiqueta es obsoleta y no hace nada. Salidas:
**6** = bloqueada por `changes_required` vigente (la review del HEAD pide cambios: no se
fusiona, no se reintentará el merge); **7** = check-runs caído con la etiqueta puesta
(la puerta no pudo comprobar la vigencia: reintento uno, y si vuelve a fallar no fusiona;
la PR queda para el siguiente ciclo y quien la relanza es el consumidor al despertar).
Nunca fusiona por defecto: `merge`/`needs_human`/`unknown` del artefacto no autorizan, solo
dejan aplicar las demás puertas.

## Rollout P6b (INFRA-334): estado, oleadas y [GOTCHA] de la migración

SC-1400/INFRA-1055 (security, 31-10-2026) cerró la dependencia: `PR_AGENT_LITELLM_KEY` regenerada y
repartida a los 2 pilotos (entonces también `BRAIN_CI_KEY`, retirada en SC-4304 fase 2); los valores
viven en el item 1Password `k8s-pocharlies/pr-review-ci`. Sin `JIRA_*` la sección «Tickets Jira citados»
va a Degradaciones.

**[GOTCHA] de la migración** (lo que rompió el camino viejo, medido):

1. **Vault muerto → 1Password Connect.** Vault fue retirado en SC-699: `--from-vault` y
   `VAULT_ADDR/VAULT_TOKEN` ya no existen. Los valores están en el item `k8s-pocharlies/pr-review-ci`
   y se leen por Connect con `--from-op` (patrón DGX-1085). La lista de Connect no devuelve los
   campos: hay que pedir el item completo por id (el script ya lo hace).
2. **Service account de Jira da 401 → usuario normal.** El token de service account no entra por
   `e-dani.atlassian.net` (401 medido) y PR-Agent 0.46.0 solo habla con `{site}.atlassian.net`: la
   cuenta de solo lectura para `JIRA_EMAIL`/`JIRA_API_TOKEN` es un **usuario normal** (INFRA-1058),
   no una cuenta de servicio.
3. **PAT de reparto `secrets: write`.** El reparto masivo usa un PAT fine-grained
   `Secrets: write` + `Metadata: read` (INFRA-1058); `admin` del repo ya no hace falta y la
   comprobación del script acepta `.permissions.secrets == "write"` además de admin. La App
   `pocharlies-ci` no vale (sin permiso Secrets, medido).

**Repos objetivo (medido 2026-10-31 con `gh api` sobre `pocharlies-org`):** `repos-objetivo.txt` —
186 repos activos con la plantilla `.github/workflows/pr-review.yml`, todos ellos llamando a
`reusable-pr-review.yml` (comprobado fichero a fichero). No son los 108 de la épica: esa cifra se midió
en septiembre y la org tiene hoy 215 repos (21 archivados). Excepciones: 21 archivados (sin PR
posible), 8 activos sin plantilla (`crosslink`, `homebrew-tap`, `litellm`, `loki`, `paseo-sync`,
`paseo-tokps`, `qwen38-dgx-spark-audit`, `qwen38-recipe-handover`) y los 3 de la cuenta personal
`pocharlies` (`skirmshop-picqer`, `skirmshop-theme`, `claude-archive-close-tab`: `ubuntu-latest`, no
alcanzan el LiteLLM del cluster — precedente SC-2182). Los 9 repos que llaman al reusable desde otro
fichero tampoco reciben oleada: la plantilla es el criterio.

**Plan de oleadas (10 → 30 → resto), bloqueado hasta INFRA-1058 e INFRA-1059:**

1. **Oleada 1 (10 repos):** `scripts/review-distribute-secrets.sh --repos <10> --from-op
   k8s-pocharlies/pr-review-ci` (secrets: `PR_AGENT_LITELLM_KEY`, `JIRA_EMAIL`, `JIRA_API_TOKEN`;
   sin `BRAIN_CI_KEY`: retirada en SC-4304 fase 2), PR por repo fijando
   `engine: pr-agent` en su `pr-review.yml`, y los 10 añadidos a `.github/pr-agent-repos.txt` en el
   mismo PR (la señal nocturna es la puerta). Comprobación: `gh run list -R pocharlies-org/<repo>
   -w "PR review" -L 5 --json conclusion` sin `failure` por opinión (D3).
2. **Oleada 2 (30):** idéntico, solo si la 1 no pintó `failure`.
3. **Resto (146):** idéntico, solo si la 2 está limpia. Una ola nunca se lanza si la anterior tiene
   `failure` (se para y se informa).

El cambio de `templates/ci/pr-review.yml` al motor nuevo y la retirada de `review.py` (criterio 5) van
DESPUÉS del reparto verificado sobre la lista completa, en PR aparte.

**Qué falta para lanzar la oleada 1:** INFRA-1058 (cuenta Jira `pr-agent-ro` + PAT `secrets: write`,
Request IT). INFRA-1059 (clave de instancia del brain para `BRAIN_CI_KEY`) quedó sin objeto en SC-4304 fase 2.

## Memoria de las reviews en Hindsight (SC-4304 S5)

La review ya NO lee memoria: la sección «Memoria local-ops» de `review-context.py` se retiró (la señal de sus
hits nunca se midió, y el lector del boundary solo sirve knowledge-base). Lo que sí se conserva es la
ESCRITURA. Desde SC-4304 fase 2 es el único destino: el push-ingest al Brain (instancia `local-ops`, `BRAIN_CI_KEY`)
se retiró al cerrar la ventana de doble escritura (2026-11-08 22:00Z):

- `review-distribute.py` hace `POST https://hindsight-writer.hindsight.svc:8443/v1/default/banks/ops/memories`
  con la identidad `pr-review` (banco fijo `ops`, solo escritura). Un documento por PR: `document_id`
  `pr_review:<owner>/<repo>#<pr>` (el escritor lo reescribe a un hash de identidad+id, así que cada review del
  mismo PR reemplaza el anterior), `content` = la review (≤12 KiB), campos de `pr_review.v1` como **tags**
  (`repo:`, `pr:`, `sha:`, `status:`, `rec:`, `security:`; la lista blanca de `metadata` del escritor no los admite).
- Token: secreto de repo `HINDSIGHT_WRITER_TOKEN` (item 1Password `k8s-pocharlies/hindsight-writer-pr-review`,
  campo `token`). Lo reparte security con `review-distribute-secrets.sh` (nombre ya conocido; NO entra en el juego
  por defecto). Llega solo al paso «Distribute the review», con la guarda de fork, por `env:`, nunca por argv.
- TLS verificado con la CA pública del boundary, `scripts/hindsight-writer-ca.crt` (CN `hindsight-boundary-ca`,
  Secret `hindsight-writer-ca-tls` del ns `hindsight`; si se regenera, se vuelve a copiar). Sin redirects.
- Sin token = `sin_clave` (exit 0), 429/5xx/red = `degradado` (exit 0), 401/403 =
  `rechazado` (exit 4, rojo). Sin contenido (review caída) = `omitido`. Se registra como `hindsight_push` en
  `distribute.json` y `review-health.py` lo cuenta como omisión si falla.
- Red: `arc-runners` → 8443 del escritor (NetworkPolicy `hindsight-ingress`, k8s-hindsight-pocharlies#62).
- Aislamiento entre repos: una sola identidad, así que es por convención de `document_id`; quien tenga el token
  puede sobrescribir documentos de `ops`, pero no leer ni escribir en otro banco. Retención de 90 días: pendiente
  (no verificada por banco en Hindsight 1.0.0).

## Señal de salud nocturna (`review-health.yml`, INFRA-333)

`.github/workflows/review-health.yml` (cron 03:17 UTC + `workflow_dispatch`, runner `arc-k8s`) corre
`scripts/review-health.py` sobre cada repo de `.github/pr-agent-repos.txt` (la única lista de los
`engine: pr-agent`; cada oleada de INFRA-334 añade su repo ahí, y `extra_repos` solo vale para un
dispatch puntual). Lee los runs de `PR review` de las últimas 24 h —la ventana la calcula el workflow
(`date -u -d '24 hours ago'`), no hay fecha fija en el YAML— hasta 50, y el artefacto
`pr-review-<pr>-<intento>` de cada uno (`payload.json` + `distribute.json`).

- **Omitido** = sin artefacto dentro de la retención (14 d), `status` ≠ `ok`, o escritura a Hindsight/etiquetas `degradado`
  (Hindsight o GitHub dieron 4xx/5xx) o `rechazado` (401/403). Cuenta una vez por run.
- **Rojo** (job en rojo + aviso al topic `ci`) si omitidos > 20 % de los runs medibles (10 de 50 es verde, 11 es rojo; con
  menos de 50 runs, sobre los que haya) o si el último run terminó en `failure` (credencial rota).
- **No cuentan**: runs sin el motor PR-Agent (`engine: juez`, forks), anteriores a `--since` y sin datos por retención.
- Si no se puede medir (GitHub caído) sale 3, no verde. Es la puerta de cada oleada de INFRA-334.

# PR review: el motor `juez` (SC-2182)

`engine: juez` no revisa el diff: **juzga** que el PR sea correcto y no contradiga los criterios de aceptación de su
ticket de Jira (no que él solo complete el ticket: SC-2208). Es el
motor que sustituye a qa + architect en las historias de la compañía. Nació opt-in y es el **motor por defecto** desde
la etapa (c) de SC-2182 (`tests/test_reusable_pr_review.py -k default_juez`): un llamador que no fija `engine:` lo recibe.
El cambio solo es seguro con la lista medida de repos cubierta (cada repo con los secretos del juez o con
`engine:` fijado, `-k cobertura`); `pr-agent` sigue seleccionable. Para pedirlo explícito:

    uses: pocharlies-org/k8s-gitops-pocharlies/.github/workflows/reusable-pr-review.yml@main
    with:
      engine: juez

Job `Review del PR (juez)` (`revisar_pr_juez`), solo en `pull_request`; el check se llama `<job del llamador> / Review del
PR (juez)`. Un solo motor por evento (`tests/test_reusable_pr_review.py -k un_solo_motor`): `revisar_pr_agent` corre
con `pr-agent`; un motor que no existe pone
rojo el job `Motor de review no valido`. Con `engine: juez` (el de por defecto), `workflow_dispatch` corre la evaluación
(abajo); el `workflow_dispatch` del modo retirado (comentaba el último commit) se fue con él en F4a de INFRA-334.

**Qué lee.** Todo entra por entorno y como datos delimitados con una marca aleatoria por ejecución (el modelo no
obedece nada de lo que haya dentro): los criterios del ticket, el título y la descripción de la PR (hasta 8000
caracteres), el diff y el `ARCHITECTURE.md` **del commit base** (no el
del head: un PR no reescribe las reglas con las que se le juzga). La clave del ticket sale del título, si no de la rama,
si no del cuerpo (proyectos `SC INFRA DGX SKIRM LE OWU ACC`; la primera clave de la primera fuente que cite alguna). Los
criterios son las líneas `- [ ]` del adjunto `00-spec.md` más reciente de la historia o, si no hay, los elementos de la
sección «Criterios de aceptación» de su descripción. Jira, de solo lectura y con la cuenta de servicio del juez (abajo).

**Credenciales propias (SC-2182).** El juez no usa las de PR-Agent (`LITELLM_CI_KEY`, `JIRA_EMAIL`,
`JIRA_API_TOKEN`, que no se tocan): tiene cuatro secretos suyos, opcionales en el reusable y por repo (el plan de la org
es `free`, un secreto de organización no llega a los repos privados), así se rotan o se revocan sin afectar a nadie más.

| secreto | qué es | entra como |
|---|---|---|
| `LITELLM_JUEZ_KEY` | key de LiteLLM del juez, válida para `tooling` y `alibaba-q38-flash` | `REVIEW_LITELLM_KEY` |
| `JIRA_JUEZ_EMAIL` | email de la cuenta de servicio de Jira (solo lectura) | `REVIEW_JIRA_EMAIL` |
| `JIRA_JUEZ_TOKEN` | token de API de esa cuenta de servicio | `REVIEW_JIRA_TOKEN` |
| `JIRA_JUEZ_URL` | base `https://api.atlassian.com/ex/jira/CLOUDID` de esa cuenta de servicio | `REVIEW_JIRA_URL` |

Una cuenta de servicio no entra por `e-dani.atlassian.net`, sino por la pasarela de Atlassian: auth Basic con email y
token sobre esa base, de la que cuelgan las rutas `/rest/api/3/issue/<clave>` y `/rest/api/3/attachment/content/<id>`
(`tests/test_llm_review_juez.py -k pasarela`). `review.py` ya no tiene URL de Jira por defecto: sin `JIRA_JUEZ_URL`, o sin
cualquiera de los otros tres, el marcador sale `SIN_VEREDICTO` con motivo `sin_credencial` y el comentario nombra los que
faltan. La evaluación (`workflow_dispatch`) usa solo `LITELLM_JUEZ_KEY`.

**Qué decide.** El modelo aporta hechos y el código aplica la regla. Por criterio, el modelo dice `cumple`, con uno de
tres valores (SC-2208):

| `cumple` | en el comentario | cuándo | bloquea |
|---|---|---|---|
| `true` | ✅ | el diff lo cumple, con una línea `fichero:línea` de la versión NUEVA como evidencia; si falta o no está en el diff, ese criterio no cuenta (`sin_evidencia`) | solo sin evidencia |
| `false` | ❌ | el diff lo contradice (con una línea citada que está en el diff), o es una ausencia dentro del alcance de la PR: la PR dice cumplirlo y no lo hace, o es código de este repo que el diff no cubre y que nada sitúa en otra parte (SC-2229, abajo) | sí (`criterio_incumplido`) |
| `"fuera"` | ➖ | lo cumple otro repo, otra PR de la misma historia (lo dicen el título, la descripción o la sección de alcance de la PR), un entregable que solo existe tras la PR (`70-qa.md`, captura del vivo, comentario de Jira, «tras el despliegue»), un fichero recortado del diff, o una comprobación que el criterio sitúa tras el merge; la `nota` dice dónde | no |

Una PR que solo cambia un pin (`targetRevision`, tag o digest de imagen, el SHA de otro repo) y lo que lo describe no
contiene el producto: sus criterios de producto salen ➖ y se juzga la **coherencia** con el ticket y con lo que fija
(el pin que el ticket pide, el comentario de estado que no se contradice, la marcha atrás). Un pin que el ticket no pide
es ❌. Los hallazgos del modelo **no deciden** (SC-2331): el modelo contesta primero a la pregunta «¿el diff es correcto
y cumple las normas del `ARCHITECTURE.md`?» (`hallazgos` va antes que `criterios` en el JSON) y después a la de los
criterios, y lo que dice a la primera va al comentario como `### Observaciones` con su severidad, tipo, `fichero:línea` y
texto, sea ✅, ❌ o ➖ cada criterio. No se les pide cita casada ni se verifican con el fichero completo: son una lectura
para quien revisa. El modelo solo ve el diff: lo que este no muestra (la firma de una función que llama, una constante,
otro fichero) no lo da por roto, y un hallazgo `correccion` que solo se sostiene con un «si» no se escribe. Un criterio no
es ❌ por una sospecha sobre código que el diff no muestra. El tipo se normaliza (minúsculas, sin tildes). Un ❌ por
ausencia cuyo criterio no nombra ningún fichero, test ni el CI del repo (un comando en vivo, un secreto, una ruta servida,
el `nota-*.md` de un ticket) no se demuestra en un diff: es ➖ `no demostrable en el diff: se comprueba fuera de la PR`
(`nombra_algo_del_repo`). Un `NO_PASA`
sin hallazgos del modelo (`sin_clave`, `ticket_inexistente`, `cita_epica`) lleva su motivo como
línea `**[ticket]**` de `### Hallazgos`, para que el maker tenga algo que arreglar. Jira devuelve 404 también cuando
la cuenta de solo lectura no ve el ticket: sale como `ticket_inexistente`.

**Evidencia comprobada por código y alcance declarado** (SC-2229). El modelo no es quien da por buena su propia
evidencia: el código la comprueba y, si no se sostiene, deja de bloquear (el comentario lo dice entre paréntesis).

- *Evidencia.* Un ❌ por contradicción cita `evidencia` (`ruta:línea`) y `cita` (la línea del diff, literal); un hallazgo
  cita `file`, `line` y `cita`. `cita_en_diff` busca la cita (espacios colapsados, sin el `+`/`-`, de `CITA_MIN` = 8
  caracteres como mínimo) en las líneas del diff de ESE fichero. Si no está, el ❌ baja a ➖ (`la cita del modelo no
  esta en el diff`) y el hallazgo pasa a «Observaciones» (`su cita no esta en el diff de ese fichero`). Antes de bajar
  nada, si el fichero SÍ está en el diff (el modelo vio el sitio y copió mal la línea), se le pide UNA vez, para todas las
  citas del juicio a la vez, la línea exacta (`reintentar_citas`: ve solo el diff de esos ficheros; puede contestar vacío);
  la nueva cita la vuelve a comprobar el código, nunca el modelo. Un fichero que el diff toca sin mostrar ninguna línea
  (vacío, borrado sin contenido) no tiene nada que citar: vale su nombre (`sin_lineas`). Un ❌ sin cita
  es una **ausencia** («falta el test de X») y bloquea solo si el criterio es de esta PR (siguiente punto). Un hallazgo sobre
  un fichero que el recorte dejó fuera tampoco bloquea (`fichero recortado, el juez no lo vio`). Un ✅ sigue pidiendo su
  `ruta:línea` visible en el diff, como siempre.
- *Alcance.* La descripción de la PR puede llevar la sección EXACTA `## Alcance de esta PR` (título de nivel 2, sin
  nada más en la línea) con una línea `- C<n>` o `- C<n>: texto` por criterio, con la etiqueta que el comentario da al criterio (`C1`, `C9`,
  `C7b`: la del spec si todos la traen, si no la posición). Se lee hasta el siguiente título; la prosa y las líneas de otra forma se
  ignoran, igual que una etiqueta fuera de la lista, y una sección sin ninguna línea válida es como no declarar alcance.
  `alcance_de_pr` lo lee de forma determinista (`\r\n` incluido). Con alcance, un criterio que no está en él es ➖ (si es
  una ausencia, o un ✅ sin evidencia), **salvo que el diff lo contradiga** con una cita comprobada: el alcance nunca tapa
  una contradicción. Sin la sección el comportamiento es el de siempre: todos los criterios son de la PR. El texto
  de la sección entra al modelo como dato delimitado (bloque `alcance`) y el comentario lista el alcance usado
  (`Alcance declarado en la PR: C1, C3.`, fuera de la primera línea: no cambia la forma del marcador ni el enum `motivos`).
  Quien escribe la sección es el maker: `prompts/maker-flujo.md` de opencode-company la pide con este formato.
- *Recorte.* `recortar` mete primero código y tests (`prioridad_fichero`: 0 código y tests, 1 configuración, 2
  documentación, 3 generado: lockfiles, minificados, snapshots, fixtures, vendor) y conserva el orden del diff; el modelo
  recibe la lista de lo que quedó fuera en el bloque `recortados` y no debe opinar sobre ello ni marcar ❌ un criterio
  cuyo cumplimiento estaría ahí (es ➖). El diff recortado sigue forzando `riesgo=alto`.
- *Entregables posteriores.* Un criterio que pide algo que solo existe después de la PR (un `70-qa.md`, una captura de lo
  servido, un comentario o adjunto de Jira, una medición «tras el despliegue») es ➖ por regla del prompt, no ❌.

**Tickets sin criterios** (SC-2239). Un ticket sin `- [ ]` en su `00-spec.md` ni sección «Criterios» en la descripción es
`sin_criterios`, salvo si es anterior a `SIN_CRITERIOS_DESDE` (2026-10-08T00:00Z, el despliegue de SC-2181, en
`review.py`) y tiene descripción: entonces su resumen y su descripción son **un único criterio** y el veredicto sale de
`decidir`, como siempre; el comentario dice que se juzgó contra la descripción porque no había criterios. Un ticket
posterior al corte, de fecha ausente o ilegible, o antiguo con la descripción vacía sigue siendo `sin_criterios`, que desde SC-2285 es `EN_ESPERA`. La
descripción se recorta a 2000 caracteres (`CRITERIO_MAX`).

| veredicto | cuándo | job |
|---|---|---|
| `PASA` | ningún criterio ❌ y los ✅ con evidencia en el diff (los ➖ no la piden); los hallazgos del modelo no cuentan | verde |
| `NO_PASA` | sin clave de ticket (`sin_clave`), ticket inexistente, ticket de tipo épica (`cita_epica`), criterio ❌ (incumplido) o ✅ sin evidencia | verde («consultivo: no bloquea el merge»); pendiente con `juez=respaldo` |
| `EN_ESPERA` | la PR es un borrador (`borrador`), se declara no lista con una cita literal (`no_lista`) o su ticket no tiene criterios (`sin_criterios`, salvo el respaldo de arriba) | verde y pendiente |
| `SIN_VEREDICTO` | sin credencial (LiteLLM o Jira), Jira o los dos modelos caídos, respuesta del modelo inservible dos veces seguidas, verificación caída | verde y pendiente |

`EN_ESPERA` y `SIN_VEREDICTO` no son culpa de quien abrió el PR ni cuentan como ronda. El juez no conoce `SIN_TICKET`: esa exención es solo de
`company-aprobar` (x86), que en un PR exento ignora este check. Un diff recortado por `max_diff_bytes` fuerza
`riesgo=alto`; la regla determinista de riesgo por ruta vive en `company-aprobar`, no aquí.

**Respuesta inservible.** Una respuesta que no es el JSON pedido (vacía, truncada, sin `criterios`) se pide una vez más
por la misma cadena (`INTENTOS_JUEZ`, el primario y, si cae, el respaldo) antes de dar `SIN_VEREDICTO` con motivo
`respuesta_invalida`; un veredicto válido, aunque sea `NO_PASA`, no se repite, y una caída del modelo no cuenta como
respuesta inservible.

**Fallback.** Cada llamada corta a 90 s como máximo; un timeout cuenta como un 408. Ante timeout, 408, 429, 5xx o
400/401/403/404 del modelo primario (`juez_model`, por defecto `tooling`, el residente local: mientras conteste, nada sale
del cluster) se juzga con `fallback_model` (por defecto `alibaba-q38-flash`); otro 4xx no cae al respaldo, y el respaldo no
tiene respaldo. `model` (`alibaba-q38-flash`) ya no lo lee ningún motor (era el del modo retirado en F4a; se conserva
como superficie de los llamadores) y el juez usa `juez_model`. Con `juez_model == fallback_model` no hay segundo intento. Con el
respaldo, la descripción del ticket, el `00-spec.md` y el `ARCHITECTURE.md` salen también al plan Team de Alibaba, no solo
el diff (revisión de `security` de SC-2181, punto v).

**El marcador v3** (contrato `ci.llm-review-bot.marcador.v3`, marcado en `review.py`; el v2 queda deprecado y el lector lo
sigue leyendo, porque los repos fijados por SHA lo emiten aún). Un comentario por PR, que se actualiza en cada head (también
si el del head anterior era v2), escrito por `github-actions[bot]`; un comentario ajeno con la misma marca no se toca. Su
PRIMERA línea es exactamente

    <!-- llm-review-bot:v3 sha=<40 hex> veredicto=PASA|NO_PASA|EN_ESPERA|SIN_VEREDICTO riesgo=normal|alto juez=primario|respaldo|codigo modelo=<alias>|- motivos=<enum> -->

`juez` dice quién juzgó: `primario` (`juez_model`), `respaldo` (`fallback_model`) o `codigo` (una puerta previa sin LLM, con
`modelo=-`). Un `PASA` nunca lleva `juez=codigo` y `modelo=-` solo va con `juez=codigo`. `motivos` es un enum cerrado
(`MOTIVOS_V3` en `review.py`), nunca texto libre; lo que escribe el modelo o el ticket llega al comentario en una línea y sin
`<`, así que un marcador falso dentro de un hallazgo no cuenta. Bajo `### Hallazgos` va una línea `- ` por cosa que arreglar
(criterio incumplido, sin evidencia, hallazgo bloqueante): es lo que el maker recibe. El lector (`company-aprobar`, x86) y
este escritor comparten `tests/fixtures/juez/marcador-v3.json`, idéntico byte a byte en los dos repos (se comprueba a mano
con `cmp` entre clones, antes de fusionar). Si el comentario no se puede publicar (llamador sin `pull-requests: write`) el
job sale en rojo: un veredicto que nadie puede leer no vale. Revertir este productor devuelve los repos a v2 y el lector
lee los dos; revertir el lector con este productor vivo deja a todos los PRs en modo legado, así que se revierte primero
el productor.

**Un PR desde un fork** no recibe secretos: el job sale en verde sin marcador, y `company-aprobar` sin marcador queda
en su modo legado.

**Evaluación** (`workflow_dispatch` con `engine: juez`, o a mano):

    REVIEW_LITELLM_URL=… REVIEW_LITELLM_KEY=… REVIEW_MODEL=… \
      python3 .github/actions/llm-review/review.py --evalua tests/fixtures/juez --pasadas 3 --max-falsos 0.10

Corre el juez con el modelo real sobre `tests/fixtures/juez/`, `--pasadas` veces. Por pasada imprime los aciertos, los
`NO_PASA`, los `NO_PASA` falsos (los de un caso cuya `clase` no es `real`), cuántos de los casos reales están señalados, con un
`NO_PASA` o con una observación (`n reales = 9/9`) y `verificaciones=<n>`. Sale 0 solo si en todas las pasadas los falsos son menos de `--max-falsos` de los
`NO_PASA` y todos los reales están señalados. Sin `--max-falsos` manda `--umbral N/M` (7/8 por defecto), como antes.

El corpus tiene un directorio por caso con `criterios.md` (el `00-spec.md` del ticket el día del veredicto, o el último si
no se conserva la versión), `diff.patch`, `esperado` (`PASA`, `NO_PASA`, `EN_ESPERA` o `SIN_VEREDICTO`) y, opcionales,
`pr.md` (título, línea en blanco y descripción), `max_bytes` (el tope del diff de ese caso), `clase`, `repo`
(`pocharlies-org/<repo>`, para la regla de otro repositorio; por omisión `evalua`), `borrador` (la PR es un borrador) y
`head/<ruta>` (el fichero completo del head, que lee el verificador). La `clase` es `real` (un defecto de verdad), `no_lista`,
`sin_criterios` o `falso_tecnico`, `falso_recortado`, `falso_evidencia`, `falso_otro_repo`, `falso_renumeracion`; sin ella, un
caso que espera `NO_PASA` es `real` y los demás son `pasa`. Desde SC-2331 un defecto que solo es un hallazgo del modelo espera `PASA` con
`clase real` (la observación es lo que lo señala).

Son 15 casos de SC-2229 (9 `PASA` y 6 `NO_PASA`; cinco de los `PASA` son commits reales de este repo, entre ellos la PR de pin
k8s-gitops-pocharlies#552 (DGX-745), y cuatro son sintéticos porque los reales son de repos privados y este repo es público;
los `NO_PASA` son diffs reales estropeados a propósito) más los 13 de SC-2285, sacados de los veredictos medidos (tres
reales, cuatro falsos técnicos, y uno de cada otra clase). Esos 13 son diffs y descripciones reales de repos privados
sacados de GitHub; los diffs grandes (`falso-recortado-k8s-ai-138`, `falso-evidencia-llm-status-126`, `no-lista-llm-status-122`)
son una selección de sus ficheros, y la descripción es la que tenía la PR al recogerlo, no la del día del veredicto. Un
`SIN_VEREDICTO` cuenta como fallo; la línea de cada pasada cuenta también los falsos `PASA` (un `PASA` donde se esperaba
`NO_PASA`). Cada caso acaba en `bajas=`: lo que las reglas dejaron de bloquear, por clase (`C.alcance:3,C.cita:1`,
`C.repositorio:1`, `C.demostrable:1`), para saber si un fallo es del modelo o de una regla. Tests sin red:
`python3 -m unittest tests.test_llm_review_juez` (un LiteLLM, un Jira y una API de GitHub de pega).

## El juez v3: lo que rodea a la respuesta del modelo (SC-2285)

El modelo local se queda; cambia lo que el código hace antes y después de su respuesta. En 12 horas se midieron 179
veredictos de 73 PRs y solo 16 de los 73 `NO_PASA` eran defectos de la PR. El resto eran PRs que decían no estar
listas, tickets sin criterios, afirmaciones técnicas inventadas, `❌` por ficheros que el recorte no dejó ver y una
renumeración de criterios que desviaba el alcance. La regla de diseño es una sola: una rebaja de `❌` a `➖`, o de
hallazgo a observación solo la hace una regla determinista del código (una cita que no está en el diff, el alcance, la
evidencia no disponible por recorte con `riesgo=alto`). El verificador no rebaja nada: es el mismo modelo que juzgó y,
medido con el modelo real (run 38042710418, 3 pasadas), desbloqueaba defectos reales (`real-llm-status-123`: `PASA` con
`H.verificador:1`).

- Puertas previas, sin LLM (`juez=codigo`). El juez lee `draft`, título y cuerpo de la API de GitHub al juzgar
  (`leer_pr`, con el `github.token`). El payload del evento solo vale si la API falla, y con eso un `rerun` ya no
  juzga una descripción vieja. Un borrador es `EN_ESPERA borrador`, sin Jira ni modelo. Un ticket sin criterios es
  `EN_ESPERA sin_criterios` y el comentario dice que lo arregla el dueño del ticket, no el maker. `sin_clave`,
  `ticket_inexistente` y `cita_epica` siguen siendo `NO_PASA`.
- Etiquetas del spec. Cada criterio conserva la que trae (`C9 ·`, `C7b (…)`, `**C3**`). Si todos la traen y son únicas,
  mandan; si no, la posición `C1..Cn` para todos. El prompt, la respuesta (`"C7b"`, `"7b"`, `7`), `## Alcance de esta PR`
  (`- C7b: …`), las reglas y el comentario usan la misma etiqueta. Declarar `C9` exime al `C9` del spec, no al noveno de
  la lista.
- Otro repositorio. Un criterio que nombra otro repo (`owner/nombre`, `*-pocharlies` o uno de `REPOS_SIN_SUFIJO`, que se
  lee de `.github/pr-review-llamadores.txt`) y nada del de la PR (ni `owner/nombre`, ni el nombre corto, ni sin
  `-pocharlies`) sale `➖ otro repositorio` sin preguntárselo al modelo, y solo si la PR no declara `## Alcance de esta PR`:
  con alcance, lo que queda fuera ya lo trata `aplicar_reglas`, que deja bloquear lo que el diff contradice (un criterio
  puede citar otro repo como fuente de un golden y ser de esta PR: `llm-status-ios` C5 y `dgx-infra`, 6 casos del corpus).
  Todo criterio quitado así sube el marcador a `riesgo=alto` y el comentario lo dice. Va por el nombre: un criterio que no
  lo escribe (solo lo dice la cabecera `Repo:` del spec) no se detecta.
- La PR no está lista. La respuesta admite `pr_no_lista` con una cita de la descripción. Si está literal (con los espacios
  colapsados, de `CITA_MIN` caracteres o más), un `NO_PASA` pasa a `EN_ESPERA no_lista` y sus hallazgos a observaciones. Esa
  cita nunca convierte nada en `PASA`.
- Evidencia no disponible. Un `❌` sin cita (una ausencia) de un criterio de esta PR lleva el campo `fichero`, donde el modelo
  esperaba la evidencia. Si el fichero está recortado, el criterio es `➖ evidencia no disponible (recortado)` y el marcador
  ya dice `riesgo=alto diff_recortado`. Si está fuera del diff, se pide `contents/{ruta}?ref={sha}`: con 404 el `❌` sigue
  bloqueando (ausencia comprobada), con 200 lo mira el verificador (que anota, no desbloquea) y con la API caída el veredicto es `SIN_VEREDICTO
  verificacion_caida`. Sin `fichero`, el `❌` es `➖` solo si el diff tiene algún fichero recortado; si no, bloquea como
  siempre. Un `✅` cuya evidencia está en un fichero recortado tampoco se puede comprobar y sale `➖` con el mismo riesgo alto.
- Verificación con el fichero completo. Lo que iba a bloquear tras las reglas (cada `❌` por contradicción con su cita
  casada, cada hallazgo `bloquea` y los `❌` de ausencia con 200) pasa por una llamada por fichero, con el fichero completo
  del head (hasta `VERIFICA_FICHERO_MAX` = 60000 caracteres) y su hunk, al mismo modelo que juzgó. Se verifican como mucho
  `VERIFICA_MAX_LLAMADAS` = 4 ficheros por veredicto, los de mayor severidad. Nada de lo que dice desbloquea: lo refutado
  (un `confirmado: false`, o una confirmación cuya cita no está literal a ±3 líneas de `linea`) sigue bloqueando y el
  comentario lo anota como «el verificador lo discute: …», para que el maker o quien firme lo lea. Lo no verificado (más
  allá del tope, fichero sobre el tope, 404 por borrado) lleva la marca `sin verificar`. Con el verificador o la API
  caídos y algo pendiente, el veredicto es `SIN_VEREDICTO verificacion_caida`, nunca `PASA`. Un `PASA` no hace llamadas.
  El resumen del job imprime `verificaciones=<n>`.
- Criterio ausente de la respuesta. `evaluar` devuelve `None` si falta uno y el juicio se reintenta. En el último intento,
  los ausentes fuera del alcance declarado valen `➖ el juez no lo evaluó`; si falta uno de esta PR, o no hay alcance, el
  resultado es `SIN_VEREDICTO respuesta_invalida`. `max_tokens_juez(n) = min(8000, 1500 + 350·n)` (14 criterios: 6400).

Color del job (SC-2331, consultivo): ningún veredicto lo pone en rojo, ni `NO_PASA`. Sale rojo (`exit 1`) solo con los fallos de
configuración de siempre o si el comentario no se pudo publicar. El comentario abre con «consultivo: no bloquea el merge»
en su cabecera, y en `EN_ESPERA`, `SIN_VEREDICTO` y el `NO_PASA` del respaldo la primera línea visible del resumen del job y
del comentario es «PENDIENTE — no es una aprobación», con un `::notice::`. El merge lo abren el CI en verde y, con riesgo
alto, qa y security; `company-aprobar` lee el marcador, que ya no es una puerta. El botón verde de la interfaz de GitHub
en un pendiente es el precio asumido.

## Cobertura: qué repos pasan a `juez` y con qué (SC-2182, parte C)

Cambiar el `engine` por defecto del reusable a `juez` afecta a todo repo que lo llama sin fijar `engine:`. Dos listas
medidas (el 2026-10-08, leyendo el árbol de workflows de cada repo, no por búsqueda de código: esa no indexa los
privados) dicen a quién:

- `.github/pr-review-llamadores.txt`: TODOS los repos que llaman a `reusable-pr-review.yml` (176 entre `pocharlies-org`
  y la cuenta `pocharlies`) con su estado, el `engine` que fijan, a qué versión apuntan y su **cobertura**: `secretos`
  (los cuatro del juez como secretos del repo), `pr-agent`, `archivado` (sin
  PR posible), `excluido` (con su motivo en un sexto campo) o `pendiente`. (La cobertura del modo retirado ya no existe:
  F4a de INFRA-334 la quitó del vocabulario; 0 filas la usaban, medido.)
- `.github/pr-review-juez-repos.txt`: los repos donde la compañía abre PRs (`tracker.projects` de `company-options.json`),
  con si llaman ya al reusable. Esos no fijan motor: quedan en `juez`. `skirmshop-picqer` está fuera a
  propósito (cuenta personal, `runner: ubuntu-latest`: no alcanza el LiteLLM del cluster).

**Los cuatro secretos del juez** (SC-2182): `LITELLM_JUEZ_KEY` (key `ci-review-juez`), `JIRA_JUEZ_EMAIL`, `JIRA_JUEZ_TOKEN`
y `JIRA_JUEZ_URL` (cuenta de servicio de Jira de solo lectura). Sus valores están en 1Password (`k8s-pocharlies`:
`litellm-ci-review-juez` y `jira-juez-pr-review`) y se reparten por repo a todos los llamadores activos salvo los tres de
la cuenta personal (`skirmshop-picqer`, `skirmshop-theme`, `claude-archive-close-tab`), que quedan `excluido`: corren en
`ubuntu-latest`, no alcanzan el LiteLLM del cluster y, sin `LITELLM_CI_KEY`, su PR review ya sale en rojo en cualquier PR
desde SC-1916, así que cambiar de motor no cambia nada.

Un repo con la cobertura `pendiente` vería un `SIN_VEREDICTO` rojo con el default en `juez`. El test
`python3 -m unittest tests.test_reusable_pr_review -k cobertura` falla si el default es `juez` y queda alguno. Comprobación
viva, sin escribir nada ni imprimir valores (`estado=ausente` es lo que hay que borrar de la salida):

    scripts/review-distribute-secrets.sh --dry-run --secrets LITELLM_JUEZ_KEY,JIRA_JUEZ_EMAIL,JIRA_JUEZ_TOKEN,JIRA_JUEZ_URL --repos <unión de las dos listas>

Un secreto de organización no vale como cobertura: el plan de la org es `free` y no llega a los repos privados ni a los de
la cuenta personal, así que el reparto es por repo.
