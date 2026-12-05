#!/usr/bin/env python3
"""Static fail-closed contract for immutable image release evidence."""

import hashlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
workflow = (ROOT / ".github/workflows/reusable-release.yml").read_text(encoding="utf-8")
# SC-2749: la instalacion verificada de Buildx (version, imagen por digest y
# checksums) vive en la accion local compartida con reusable-ci; los guardes de
# esos literales se comprueban contra el texto conjunto.
buildx_action = (ROOT / ".github/actions/setup-buildx/action.yml").read_text(encoding="utf-8")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)

required = [
    "id-token: write",
    "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1",
    "version=v24.19.0",
    "version=v22.23.2",
    "b294a556e639d64338823920e5866c21c02741742d2e1529ee1a225c1ec9252a",
    "013b59cfd2819703a6f4a14ab891fc46fc2a4e3f5bcd92de3fb4929b43e35b30",
    "f625d97cd707df4ff96254916fbc5ff014f09c09effe5a1e0ca8f6d41a8789d4",
    "d28c8a5bf0a808f0ed434a1dce8c54ae98f0371c0bd86ac58abc613f73e6643f",
    "docker/login-action@dbcb813823bdd20940b903addbd779551569679f",
    # `actions/github-script` se exigia pinneado porque el aviso de fallo iba
    # en JS inline dentro de esta workflow. Ese aviso es ahora la accion
    # compartida notify-telegram y la accion ya NO se usa aqui: exigir su pin
    # obligaria a mantener una dependencia muerta. La procedencia SLSA, que es
    # lo que de verdad protege este guard, no la usaba — corre con `node` a
    # secas (heredoc NODE) y sus marcadores siguen exigidos mas abajo.
    "TRIVY_VERSION: v0.70.0",
    "8b4376d5d6befe5c24d503f10ff136d9e0c49f9127a4279fd110b727929a5aa9",
    "2f6bb988b553a1bbac6bdd1ce890f5e412439564e17522b88a4541b4f364fc8d",
    "COSIGN_VERSION: v3.0.6",
    "https://github.com/sigstore/cosign/releases/download/",
    "c956e5dfcac53d52bcf058360d579472f0c1d2d9b69f55209e256fe7783f4c74",
    "bedac92e8c3729864e13d4a17048007cfafa79d5deca993a43a90ffe018ef2b8",
    "sha256sum --check --strict",
    "actions/upload-artifact@043fb46d1a93c77aae656e7c1c64a875d1fc6a0a",
    "--scanners vuln,secret",
    "--severity HIGH,CRITICAL",
    "--ignore-unfixed",
    "--format spdx-json",
    "docker buildx imagetools inspect",
    "/api/v2.0/projects/${project_encoded}/repositories/${repository_encoded}/artifacts/${digest_encoded}/tags",
    "Atomically created immutable release tag",
    "Release tag already exists; verifying digest",
    "verify_harbor_tag_on_digest()",
    "?page=${page}&page_size=100",
    "entry.name === process.env.EXPECTED_TAG",
    'for promoted_ref in "$sha_ref" "$version_ref"; do',
    "BUILDX_VERSION: v0.36.0",
    "BUILDKIT_IMAGE: moby/buildkit@sha256:2f5adac4ecd194d9f8c10b7b5d7bceb5186853db1b26e5abd3a657af0b7e26ec",
    "07823fdfcd82a41be90155a8b16876c1a780a6462de805a9f3f63b3119ccfb99",
    "70382de03915c07c488ae4ddc4f7e169ee978f953e754ecfce110ba017e0132b",
    'digest_ref="${base}@${digest}"',
    'cosign sign --yes "$digest_ref"',
    "cosign attest --yes --type spdxjson",
    "cosign attest --yes --type slsaprovenance1",
    "cosign verify \\",
    "cosign verify-attestation \\",
    'candidate_ref="${base}:candidate-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"',
    'push_image "$candidate_ref"',
    'done < "$evidence_dir/promotions.tsv"',
    'buildType: "https://github.com/Attestations/GitHubActionsWorkflow@v1"',
    'digest: { sha1: process.env.GITHUB_SHA }',
    'id: `https://github.com/${process.env.JOB_WORKFLOW_REF}`',
    "JOB_WORKFLOW_REF: ${{ job.workflow_ref }}",
    "JOB_WORKFLOW_SHA: ${{ job.workflow_sha }}",
    "Reusable release workflow must be called by immutable commit SHA",
    'certificate_identity="https://github.com/${JOB_WORKFLOW_REF}"',
    'attestations: ["https://spdx.dev/Document", "https://slsa.dev/provenance/v1"]',
    "pocharlies-org/k8s-gitops-pocharlies/\\.github/workflows/reusable-release\\.yml@[0-9a-f]{40}",
    "https://token.actions.githubusercontent.com",
    '--certificate-github-workflow-repository "$GITHUB_REPOSITORY"',
    '--certificate-github-workflow-sha "$GITHUB_SHA"',
    "release-evidence.json",
    "retention-days: 90",
    "Legacy .trivyignore is forbidden",
    "trivy-policy.trivyignore.yaml",
    "--ignorefile \"$policy_file\"",
    "--show-suppressed",
    "ModifiedFindings",
    "trivyPolicySha256",
    "if: ${{ always() }}",
    "value: ${{ jobs.release.outputs.release_images }}",
    "release_images: ${{ steps.publish.outputs.release_images }}",
    'echo "release_images<<RHO_RELEASE_IMAGES"',
    "release evidence contains an invalid or duplicate image",
    "Release preflight (INFRA-352)",
    "harbor_lookup_artifact() {",
    "RELEASE_PREFLIGHT_DECISION",
    "Immutable tags are never moved: release this commit under an unused image_tag.",
    'reused_from="$sha_ref"',
    "fi # end of the fresh-build path; both paths verify below",
    "reusedFrom: reused ? process.env.REUSED_FROM : null,",
]
for marker in required:
    require(marker in workflow or marker in buildx_action,
            f"missing release supply-chain guard: {marker}")

loop = workflow.split("while IFS=$'\\t' read -r name context dockerfile; do", 1)[1]
scan = loop.index("trivy image")
candidate_push = loop.index('push_image "$candidate_ref"')
final_push = loop.index('status="$(curl --silent --show-error')
sign = loop.index('cosign sign --yes "$digest_ref"')
attest = loop.index("cosign attest --yes --type spdxjson")
provenance = loop.index("cosign attest --yes --type slsaprovenance1")
verify = loop.index("cosign verify \\")
evidence = loop.index("release-evidence.json")
require(scan < candidate_push < sign < attest < provenance < verify < final_push < evidence, "release gates are out of order")

build_loop = workflow.index("while IFS=$'\\t' read -r name context dockerfile; do")
require(workflow.index("RELEASE_PREFLIGHT_DECISION") < build_loop, "release preflight must run before any image is built")
require(workflow.count("RELEASE_PREFLIGHT_DECISION") == 1, "release preflight decision must be single-sourced")
reuse = loop.index('reused_from="$sha_ref"')
fresh_build_end = loop.index("fi # end of the fresh-build path; both paths verify below")
require(reuse < scan < provenance < fresh_build_end < verify, "a reused digest must reach the same Sigstore verification as a fresh build")

slsa_verify = "cosign verify-attestation \\\n              --type slsaprovenance1"
require(slsa_verify in loop, "SLSA provenance must be verified before evidence publication")
require(provenance < loop.index(slsa_verify) < final_push < evidence, "SLSA verification occurs too late")

build_block = loop.split("# Fail before publication", 1)[0]
require('--tag "$candidate_ref"' in build_block, "build does not target candidate tag")
require("docker buildx build \\" in build_block, "release does not use the pinned Buildx builder")
require("--load \\" in build_block, "candidate image is not loaded for local scanning")
require("--network=host" not in workflow, "host networking is forbidden for release builds")
require('--tag "$version_ref"' not in build_block, "version tag is built before verification")
require('--tag "$sha_ref"' not in build_block, "SHA tag is built before verification")
require('push_image "$version_ref"' not in workflow, "final version tag must be promoted from verified digest")
require('push_image "$sha_ref"' not in workflow, "final SHA tag must be promoted from verified digest")
require("docker/setup-buildx-action@" not in workflow, "Buildx action download is not content-verified")
require("aquasecurity/setup-trivy@" not in workflow, "Trivy action download is not content-verified")
require("docker buildx imagetools create" not in workflow, "release tags must use Harbor atomic CreateTag")
require("case \"$status\" in" in workflow and "201)" in workflow and "409)" in workflow, "Harbor CreateTag status handling is incomplete")
require("--netrc-file \"$harbor_netrc\"" in workflow, "Harbor CreateTag is not authenticated")
require(workflow.count("?page=${page}&page_size=100") == 1, "Harbor nested tag lookup must be paginated exactly once")
require(workflow.count("entry.name === process.env.EXPECTED_TAG") == 1, "Harbor reconciliation must match the exact tag name")
reconcile = loop.rindex("verify_harbor_tag_on_digest \\")
require(final_push < reconcile < evidence, "Harbor 409 reconciliation occurs outside final promotion")
release_output = loop.index('echo "release_images<<RHO_RELEASE_IMAGES"')
require(reconcile < evidence < release_output, "release image output is emitted before final verification/evidence")
require("--force" not in workflow, "forced attestation replacement is forbidden")
require("COSIGN_PASSWORD" not in workflow, "key-based Cosign material is forbidden")
require(workflow.count("id-token: write") == 1, "OIDC permission must be isolated to release job")
notify = workflow.split("  notify:", 1)[1]
require("id-token: write" not in notify, "notify job must not receive OIDC permission")
require("${GITHUB_REPOSITORY}/.github/workflows/[^@]+" not in workflow, "mutable certificate identity accepted")

require("--certificate-identity-regexp" not in workflow, "certificate regex identity is forbidden")
require(workflow.count('--certificate-identity "$certificate_identity"') == 3, "all Cosign evidence must verify exact identity")
require(workflow.count('--certificate-github-workflow-repository "$GITHUB_REPOSITORY"') == 3, "all Cosign evidence must bind caller repository")
require(workflow.count('--certificate-github-workflow-sha "$GITHUB_SHA"') == 3, "all Cosign evidence must bind caller revision")
require("refs/(heads|tags)" not in workflow, "mutable certificate reference accepted")

# Revisado el 30-09-2026 (INFRA-352). Lo unico que cambio: un reintento sobre
# un commit que ya publico converge en vez de colisionar. Un preflight resuelve
# en Harbor `sha-<commit>` y VERSION de TODAS las imagenes antes de construir
# nada: una VERSION de otro commit falla ahi, sin crear ningun tag, y un
# `sha-<commit>` ya publicado por este commit se reutiliza en vez de
# reconstruirse (el build no es reproducible). El digest reutilizado pasa por
# la MISMA verificacion Sigstore de identidad exacta y revision del llamante
# que un build nuevo antes de promocionarse. Firma, SBOM, SLSA, Trivy y la
# creacion atomica de tags no cambian para el camino de build.
# Revisado el 18-10-2026 (SC-2685). Lo unico que cambia: se declaran en
# `on.workflow_call.secrets` los tres secretos que el notificador ya usaba
# (`TELEGRAM_CI_BOT_TOKEN|CHAT_ID|THREAD_ID`), no declarados y por tanto vacios
# en el workflow llamado: el aviso de release se perdia sin error. Preflight,
# firma cosign, SBOM/SLSA, gate Trivy y promocion atomica de tags quedan intactos.
# Revisado el 18-10-2026 (SC-2749). Lo unico que cambia: el build del release
# importa/exporta caché por registry (`<image>:buildcache`, mode=max,
# ignore-error; la escribe solo el release, jamas un PR) y la instalacion
# verificada de Buildx se extrae a la accion local `.github/actions/setup-buildx`
# (misma logica de checksums, compartida con reusable-ci). Su digest queda
# pinneado abajo: la garantia de instalacion content-verified sigue cubierta.
# Preflight, firma cosign, SBOM/SLSA, gate Trivy y promocion atomica intactos.
# Revisado el 18-10-2026 (SC-2749 bis): la referencia a la accion setup-buildx pasa a
# ruta absoluta @main (dentro de un reusable, './' se resuelve contra el repo que llama;
# medido en k8s-teslamate-mcp#9). Ninguna otra linea del workflow cambia.
# Revisado el 28-10-2026 (SC-2856): el gate Trivy de publicacion, cuando falla,
# imprime sus hallazgos bloqueantes (paquete/version/fijacion, regla/fichero de
# secreto) antes de salir con 1. El informe va a fichero (--format json --output),
# asi que hasta ahora el step moria con exit 1 sin nombrar nada (tres releases de
# k8s-socialmedia). El comando trivy, sus flags y el exit code no cambian: solo la
# visibilidad del fallo. Preflight, firma cosign, SBOM/SLSA y promocion atomica intactos.
# Revisado el 28-10-2026 (INFRA-995): fuera `actions: read` del job `notify` (sobrante:
# el notify solo llama a la Bot API de Telegram; pedirlo tumbaba en startup_failure a
# los callers que no lo conceden).
# Revisado el 29-10-2026 (SC-2888): lo unico que cambia ademas es el env del job
# `TRIVY_DB_REPOSITORY: public.ecr.aws/aquasecurity/trivy-db:2`. Motivo medido: el
# espejo por defecto (mirror.gcr.io/aquasec/trivy-db) da BLOB_UNKNOWN al blob actual
# desde el egreso de los pods ARC, deterministico en dos intentos del tag
# v2026.10.29.1 de synapse (run 40804794312 y rerun); desde x86 el mismo pull pasa.
# La puerta Trivy no se relaja: mismo binario verificado por sha256, mismos
# escaneos, misma severidad y politica, mismo --exit-code 1. Preflight, firma
# cosign, SBOM/SLSA y promocion atomica intactos.
# SC-3961 proposal (Security approval pending): optional same-run context for the
# exact company-runtime/main dispatch, source binding before registry login, and
# fixed credential-free smoke before candidate push. Default callers unchanged.
# SKIRM-451: NPM_TOKEN opcional montado como BuildKit secret condicional
# (--secret id=npm_token solo si el llamante lo declara); build idéntico para
# los consumidores actuales. Revisado en la PR #743 con veredicto de security.
# INFRA-1301: input `base_registry` — login opcional (default vacío, consumidores
# actuales intactos) al hostname exacto del FROM, para que buildx resuelva la base
# fijada por digest del nombre canónico de docs/images/bases.md
# (harbor.e-dani.com); el push sigue yendo a harbor.lan.e-dani.com. Mismo robot
# HARBOR_USER/HARBOR_PASSWORD, que ya lee homelab/* desde ese hostname (el CI de
# back-in-stock inicia sesión ahí y está verde). Sin él, run 43654227972: 401 en
# el HEAD del manifiesto de homelab/base-node.
# INFRA-1459: HARBOR_USER/HARBOR_PASSWORD pasan de required: true a required: false y
# el job gana un paso pre-flight (`uses` a la accion compuesta preflight-harbor-secrets
# de este repo) que falla nombrando los secrets que faltan y dando el comando de siembra.
# Ningun valor interpolado en shell (van por env de la accion); build, login, Trivy,
# cosign, SBOM/SLSA y promocion atomica intactos. Callers sin cambios (aditivo).
# SC-7140: el bucle de conteo de supresiones Trivy pasa a iterar ModifiedFindings Y
# ExperimentalModifiedFindings. Trivy v0.70.0 (fijado en el workflow) escribe las
# supresiones en la clave experimental, asi que antes suppressed_count salia siempre 0
# y el throw "unapproved suppressed Trivy finding" nunca se ejecutaba: una supresion
# fuera de la politica pasaba de largo. Conteo y throw intactos; union de claves para
# sobrevivir a que el nombre experimental se promueva. PR #840, pendiente de veredicto
# de security (SC-2742).
# SKIRM-730 (commit b277ad2 de esta PR): ese bucle de #840 anadio la clave experimental
# pero seguia leyendo el id en la entrada de nivel superior. Trivy 0.70 escribe cada
# supresion como envoltorio {Type, Status, Statement, Source, Finding} y el id vive
# dentro de Finding, asi que id salia undefined y el gate tiraba "unapproved suppressed
# Trivy finding: unknown" sobre toda release cuya politica suprima algo, aprobado o no
# (medido en el run 47466731749 de synapse: imagen con 0 vulnerabilidades y 36
# supresiones todas aprobadas). Unico cambio: se desenvuelve la entrada
# (entry.Finding || entry); la forma plana de #840 sigue valiendo. Conteo, throw y
# severidades intactos; ningun valor interpolado en shell. Pendiente de veredicto de
# security (SC-2742).
# SC-7229 (PR #847): el throw del gate se separa en dos. Sin id (ni plano ni dentro del
# envoltorio Finding) ya no dice "unknown": dice "cannot identify suppressed Trivy
# finding" citando PkgPath y FixedVersion. Con id fuera de la politica sigue el mismo
# "unapproved suppressed Trivy finding: <id>" de SKIRM-730. Conteo y severidades intactos.
expected_workflow_digest = "0224f1ef5388b1839cbc3c9d2ea7c4cb7d5d8b67fa74db9a72c9206b91c7a28d"
# La instalacion de Buildx (checksums + imagen por digest) vive ahora en la
# accion local: se pinnea igual que el workflow, o el contrato pierde cobertura.
expected_buildx_action_digest = "e39317a5be5b63d9d01959164ac5c0e6f809eed870c8a5e28be2999043eb9353"
workflow_digest = hashlib.sha256(workflow.encode()).hexdigest()
require(
    workflow_digest == expected_workflow_digest,
    f"release workflow changed without review: {workflow_digest}",
)
require(
    hashlib.sha256(buildx_action.encode()).hexdigest() == expected_buildx_action_digest,
    "setup-buildx action changed without review (la instalacion verificada de Buildx vive ahi)",
)
require(
    hashlib.sha256(buildx_action.replace("07823fdfcd82a41be90155a8b16876c1a780a6462de805a9f3f63b3119ccfb99",
                                         "0" * 64).encode()).hexdigest()
    != expected_buildx_action_digest,
    "setup-buildx action mutation self-test failed",
)
require(
    hashlib.sha256((workflow + "\nenv:\n  MALICIOUS: true\n").encode()).hexdigest()
    != expected_workflow_digest,
    "release job mutation self-test failed",
)
require(
    hashlib.sha256(workflow.replace("harbor.lan.e-dani.com", "evil.invalid").encode()).hexdigest()
    != expected_workflow_digest,
    "workflow-call input mutation self-test failed",
)

print("Immutable image release supply-chain contract passed")
