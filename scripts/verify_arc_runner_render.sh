#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MANIFEST="${ROOT}/infra/arc.yaml"
CHART="oci://ghcr.io/actions/actions-runner-controller-charts/gha-runner-scale-set"
CHART_VERSION="0.14.1"

command -v helm >/dev/null 2>&1 || {
  echo "helm is required to verify the ARC render" >&2
  exit 1
}
python3 -c 'import yaml' >/dev/null 2>&1 || {
  echo "PyYAML is required to verify the ARC render" >&2
  exit 1
}

tmpdir="$(mktemp -d)"
trap 'rm -rf "${tmpdir}"' EXIT

python3 - "${MANIFEST}" "${tmpdir}" <<'PY'
from pathlib import Path
import re
import sys

import yaml

if not __debug__:
    raise SystemExit("ARC render validation requires Python assertions enabled")

manifest = Path(sys.argv[1])
output = Path(sys.argv[2])
applications = {
    document["metadata"]["name"]: document
    for document in yaml.safe_load_all(manifest.read_text(encoding="utf-8"))
    if isinstance(document, dict) and document.get("kind") == "Application"
}

for name in (
    "arc-openclaw",
    "arc-k8s",
    "arc-k8s-atlantic",
    "arc-k8s-sauvage",
    "arc-skills-eval",
    "arc-manifestguard",
    "arc-llm-cache",
):
    application = applications[name]
    source = application["spec"]["source"]
    assert source["targetRevision"] == "0.14.1"
    values = source["helm"]["valuesObject"]
    assert "containerMode" not in values, (
        f"{name}: containerMode must stay unset when the pod template is customized"
    )
    (output / f"{name}.values.yaml").write_text(yaml.safe_dump(values), encoding="utf-8")
PY

for release in arc-openclaw arc-k8s arc-k8s-atlantic arc-k8s-sauvage arc-skills-eval arc-manifestguard arc-llm-cache; do
  helm template "${release}" "${CHART}" \
    --version "${CHART_VERSION}" \
    --namespace arc-runners \
    --values "${tmpdir}/${release}.values.yaml" \
    > "${tmpdir}/${release}.rendered.yaml"
done

python3 - "${tmpdir}" <<'PY'
from pathlib import Path
import re
import sys

import yaml

if not __debug__:
    raise SystemExit("ARC render validation requires Python assertions enabled")

root = Path(sys.argv[1])
dind_image = "docker.io/library/docker:29.7.1-dind@sha256:e8faad5a8dc5279dff929afc5449f2791736912fff9f99351d742db2fad01b4c"
expected_selector = {"kubernetes.io/arch": "amd64"}
# arc-k8s (INFRA-960, 2026-10-28): pool CPU dedicado (workload=cpu: atlantic +
# ubuntu). Los ks5-cp-* pierden el puesto de destino por defecto.
expected_selector_shared = {"kubernetes.io/arch": "amd64", "workload": "cpu"}
expected_antiaffinity_labels = {
    "app.kubernetes.io/component": "runner",
    "app.kubernetes.io/part-of": "gha-runner-scale-set",
}


class RunnerRef:
    """La versión la sube Dependabot: se comprueba la forma (oficial y con digest)."""

    def __init__(self, name: str) -> None:
        self.name = name

    def __eq__(self, other: object) -> bool:
        return bool(re.fullmatch(self.name + r"@sha256:[0-9a-f]{64}", str(other)))


runner_image = RunnerRef(r"ghcr\.io/actions/actions-runner:\d+\.\d+\.\d+")
# INFRA-1419: el contenedor `runner` de los tres scale sets del pool arc-k8s lleva el entorno del CI
# dentro; la imagen la construye build-ci-runner.yml de dgx-infra y se pinea a mano.
ci_runner_image = RunnerRef(r"harbor\.lan\.e-dani\.com/homelab/ci-runner")


def rendered_runner_set(release: str) -> dict:
    documents = [
        document
        for document in yaml.safe_load_all(
            (root / f"{release}.rendered.yaml").read_text(encoding="utf-8")
        )
        if isinstance(document, dict)
    ]
    matches = [document for document in documents if document.get("kind") == "AutoscalingRunnerSet"]
    assert len(matches) == 1, f"{release}: expected one AutoscalingRunnerSet, got {len(matches)}"
    return matches[0]


def validate_common(
    release: str,
    expected_max: int,
    *,
    edge_fallback: bool,
    selector: dict,
    hard_pinned_by_selector: bool = False,
    hostname_pinned: bool = False,
    edge_tolerated: bool = False,
    control_plane_lock_only: bool = False,
) -> tuple[dict, dict]:
    runner_set = rendered_runner_set(release)
    assert runner_set["spec"]["maxRunners"] == expected_max
    pod_spec = runner_set["spec"]["template"]["spec"]
    assert pod_spec["nodeSelector"] == selector
    # Solo los scale sets de atlantic (2026-11-15) y sauvage (2026-11-16) se
    # fijan por hostname en el nodeSelector; el resto elige el nodo por
    # etiqueta de pool.
    assert ("kubernetes.io/hostname" in pod_spec["nodeSelector"]) is hostname_pinned

    ks5_term = {
        "matchExpressions": [
            {"key": "node-pool", "operator": "In", "values": ["ks5-nvme"]}
        ]
    }
    if hard_pinned_by_selector:
        # arc-skills-eval (SC-3635, security 2026-10-29): el nodeSelector
        # node-pool=ovh-heavy es el candado duro (atlantic es el unico nodo con
        # la etiqueta y no lleva taint): sin nodeAffinity y sin tolerations.
        # Que el job haga cola si atlantic cae es el comportamiento querido.
        assert "nodeAffinity" not in pod_spec.get("affinity", {})
        assert not pod_spec.get("tolerations")
    elif edge_fallback:
        # arc-openclaw (SC-2019): KS5 solo PREFERIDO (el required no fija pool: si
        # no cabe en ks5, desborda a ubuntu en vez de quedar Pending) y sin
        # tolerar role=edge (sauvage, md3 saturado).
        # SC-6076 (2026-11-19): el required solo excluye control-plane (los
        # ks5-cp-* no llevan taint y dos runners de este pool saturaron
        # ks5-cp-3, incidente Keep NODE-20064).
        node_affinity = pod_spec["affinity"]["nodeAffinity"]
        assert node_affinity["requiredDuringSchedulingIgnoredDuringExecution"] == {
            "nodeSelectorTerms": [
                {
                    "matchExpressions": [
                        {
                            "key": "node-role.kubernetes.io/control-plane",
                            "operator": "DoesNotExist",
                        }
                    ]
                }
            ]
        }
        node_preferences = node_affinity[
            "preferredDuringSchedulingIgnoredDuringExecution"
        ]
        assert node_preferences == [{"weight": 100, "preference": ks5_term}]
        assert {
            "effect": "NoSchedule",
            "key": "role",
            "operator": "Equal",
            "value": "edge",
        } not in pod_spec["tolerations"]
    elif hostname_pinned:
        # arc-k8s-atlantic (2026-11-15; 4 desde 2026-11-16): los runners de atlantic. El
        # hostname va en el nodeSelector; el required de los control planes se
        # conserva como en arc-k8s y no hace falta tolerar role=edge.
        # arc-k8s-sauvage (2026-11-16, INFRA-1397): los 3 runners de sauvage.
        # Mismo esquema, pero ESTE es el unico scale set que tolera el taint
        # role=edge de sauvage (edge_tolerated=True).
        assert pod_spec["affinity"]["nodeAffinity"] == {
            "requiredDuringSchedulingIgnoredDuringExecution": {
                "nodeSelectorTerms": [
                    {
                        "matchExpressions": [
                            {
                                "key": "node-role.kubernetes.io/control-plane",
                                "operator": "DoesNotExist",
                            }
                        ]
                    }
                ]
            }
        }
        edge_toleration = {
            "effect": "NoSchedule",
            "key": "role",
            "operator": "Equal",
            "value": "edge",
        }
        assert (edge_toleration in pod_spec["tolerations"]) is edge_tolerated
    elif control_plane_lock_only:
        # arc-manifestguard (INFRA-1407): pool CPU con el doble candado sobre los
        # control planes (los ks5-cp-* no llevan taint) y SIN excluir atlantic:
        # aqui si lo queremos, es el nodo con holgura. Sin tolerations: sauvage
        # queda fuera por su taint role=edge.
        assert pod_spec["affinity"]["nodeAffinity"] == {
            "requiredDuringSchedulingIgnoredDuringExecution": {
                "nodeSelectorTerms": [
                    {
                        "matchExpressions": [
                            {
                                "key": "node-role.kubernetes.io/control-plane",
                                "operator": "DoesNotExist",
                            }
                        ]
                    }
                ]
            }
        }
        assert not pod_spec.get("tolerations")
    else:
        # arc-k8s (INFRA-960, 2026-10-28): pool CPU dedicado — nodeSelector
        # workload=cpu y nodeAffinity required que excluye los control planes:
        # ks5-cp-* no llevan taint y los 16 runners los saturaban (115-120 %
        # CPU), dejando los jobs de skirmshop-labels fuera de su timeout.
        # 2026-11-15: atlantic sale de este scale set (required NotIn por
        # hostname; sus 8 plazas son arc-k8s-atlantic).
        # 2026-11-16 (INFRA-1397): sauvage tampoco es elegible. La re-admision
        # del 11-15 saturo md3 (HDD) con 24 arranques en frio; sin toleration de
        # role=edge ni nodeAffinity preferida, el unico nodo elegible es x86.
        assert pod_spec["affinity"]["nodeAffinity"] == {
            "requiredDuringSchedulingIgnoredDuringExecution": {
                "nodeSelectorTerms": [
                    {
                        "matchExpressions": [
                            {
                                "key": "node-role.kubernetes.io/control-plane",
                                "operator": "DoesNotExist",
                            },
                            {
                                "key": "kubernetes.io/hostname",
                                "operator": "NotIn",
                                "values": ["atlantic"],
                            },
                        ]
                    }
                ]
            },
        }
        assert {
            "effect": "NoSchedule",
            "key": "role",
            "operator": "Equal",
            "value": "edge",
        } not in pod_spec["tolerations"]

    pod_anti_affinity = pod_spec["affinity"]["podAntiAffinity"]
    assert "requiredDuringSchedulingIgnoredDuringExecution" not in pod_anti_affinity
    terms = pod_anti_affinity["preferredDuringSchedulingIgnoredDuringExecution"]
    assert len(terms) == 1
    assert terms[0]["weight"] == 100
    pod_affinity_term = terms[0]["podAffinityTerm"]
    assert pod_affinity_term["topologyKey"] == "kubernetes.io/hostname"
    assert pod_affinity_term["labelSelector"]["matchLabels"] == expected_antiaffinity_labels
    return runner_set, pod_spec


def scheduler_eligible(pod_spec: dict, labels: dict[str, str]) -> bool:
    if any(labels.get(key) != value for key, value in pod_spec["nodeSelector"].items()):
        return False
    # Un nodo con taint role=edge (hoy solo sauvage) exige tolerarlo. Antes esto
    # no se modelaba y la matriz daba sauvage=True para cualquier pool: al dejar
    # de tolerarlo, el render habria seguido "verde" mintiendo.
    if labels.get("role") == "edge" and not any(
        t.get("key") == "role" and t.get("value") == "edge"
        for t in pod_spec.get("tolerations", [])
    ):
        return False
    node_affinity = pod_spec["affinity"].get("nodeAffinity")
    if node_affinity is None:
        return True
    required = node_affinity.get("requiredDuringSchedulingIgnoredDuringExecution")
    if required is None:
        # Solo preferred (arc-openclaw): no excluye ningun nodo.
        return True
    terms = required["nodeSelectorTerms"]
    return any(
        all(
            (
                expression["operator"] == "In"
                and labels.get(expression["key"]) in expression["values"]
            )
            or (
                expression["operator"] == "DoesNotExist"
                and expression["key"] not in labels
            )
            or (
                expression["operator"] == "NotIn"
                and labels.get(expression["key"]) not in expression["values"]
            )
            for expression in term["matchExpressions"]
        )
        for term in terms
    )


_, openclaw_spec = validate_common(
    "arc-openclaw", 2, edge_fallback=True, selector=expected_selector
)
assert [container["name"] for container in openclaw_spec["containers"]] == ["runner"]
assert openclaw_spec.get("initContainers", []) == []
assert openclaw_spec.get("volumes", []) == []
openclaw_runner = openclaw_spec["containers"][0]
assert openclaw_runner["image"] == runner_image
assert openclaw_runner["imagePullPolicy"] == "IfNotPresent"
assert not openclaw_runner.get("securityContext", {}).get("privileged", False)
assert "DOCKER_HOST" not in {item["name"] for item in openclaw_runner.get("env", [])}

shared_set, shared_spec = validate_common(
    "arc-k8s", 6, edge_fallback=False, selector=expected_selector_shared
)
# arc-k8s conserva su etiqueta de scale set (el nombre) y no declara labels
# extra: los que comparten el label `arc-k8s` son los scale sets de atlantic y
# sauvage.
assert shared_set["spec"]["runnerScaleSetLabels"] == ["arc-k8s", "arc-k8s-light"]

# arc-k8s-atlantic (2026-11-15): runners fijados a atlantic con la etiqueta
# arc-k8s (scaleSetLabels -> spec.runnerScaleSetLabels), de modo que
# `runs-on: arc-k8s` lo casa igual que al scale set compartido.
# 2026-11-16 (INFRA-1397): minRunners = maxRunners = 4 (eran 8: con 8 ocupados
# atlantic quedaba al 96-99 % de CPU y el pod de sesiones perdia). Atlantic es la primera
# prioridad del pool: sus runners calientes y registrados siempre libres, a los
# que GitHub da primero los jobs en cola (no hay prioridad explicita en ARC).
# 2026-12-22: 4 -> 0, con 4 el nodo volvio al 99 % de CPU.
expected_selector_atlantic = {
    "kubernetes.io/arch": "amd64",
    "kubernetes.io/hostname": "atlantic",
}
atlantic_set, atlantic_spec = validate_common(
    "arc-k8s-atlantic",
    0,
    edge_fallback=False,
    selector=expected_selector_atlantic,
    hostname_pinned=True,
)
assert atlantic_set["spec"]["runnerScaleSetLabels"] == ["arc-k8s", "arc-k8s-light"]
assert atlantic_set["spec"]["runnerScaleSetName"] == "arc-k8s-atlantic"
assert atlantic_set["spec"]["minRunners"] == 0
assert atlantic_set["spec"]["minRunners"] == atlantic_set["spec"]["maxRunners"]
# Mismo pod que arc-k8s salvo la colocacion: DinD, limites, MTU, sidecar.
# Unica excepcion (SC-6845, 27-11): los REQUESTS de cpu del runner y de DinD son
# reales solo en atlantic (500m y 250m frente a 100m y 50m), porque sus 4 runners
# calientes comparten nodo con supervisor-0 y orca-atlantic-0 (SC-6795). Se compara sin
# `resources` y despues se fijan aqui los valores de atlantic: la divergencia
# es solo esa, ni memoria ni limites. tests/test_arc_k8s_atlantic.py espeja.
def _strip_resources(containers):
    return [{k: v for k, v in c.items() if k != "resources"} for c in containers]

for key in ("initContainers", "containers", "volumes"):
    if key == "volumes":
        assert atlantic_spec[key] == shared_spec[key], key
    else:
        assert _strip_resources(atlantic_spec[key]) == _strip_resources(shared_spec[key]), key

def _requests_of(spec, kind, name):
    return next(c["resources"]["requests"] for c in spec[kind] if c["name"] == name)

assert _requests_of(atlantic_spec, "containers", "runner")["cpu"] == "500m"
assert _requests_of(atlantic_spec, "initContainers", "dind")["cpu"] == "250m"
assert _requests_of(shared_spec, "containers", "runner")["cpu"] == "100m"
assert _requests_of(shared_spec, "initContainers", "dind")["cpu"] == "50m"
for name, kind in (("runner", "containers"), ("dind", "initContainers")):
    atl_req = _requests_of(atlantic_spec, kind, name)
    shared_req = _requests_of(shared_spec, kind, name)
    atl_lim = next(c["resources"]["limits"] for c in atlantic_spec[kind] if c["name"] == name)
    shared_lim = next(c["resources"]["limits"] for c in shared_spec[kind] if c["name"] == name)
    assert atl_lim == shared_lim, name
    for field in shared_req:
        if field != "cpu":
            assert atl_req[field] == shared_req[field], (name, field)

# arc-k8s-sauvage (2026-11-16, INFRA-1397): 11 runners fijados a sauvage, con la
# etiqueta arc-k8s, sin runners calientes (ultimo recurso del pool). Es el unico
# scale set que tolera role=edge. El tope fue 3 por su md3 (HDD); con los volumenes
# en RAM lo pone la memoria. 0 + 6 + 11 = 17 (INFRA-1996, 2026-12-24). La prioridad
# atlantic > x86 > sauvage se aproxima con runners calientes: min 0 / min 6 / 0.
expected_selector_sauvage = {
    "kubernetes.io/arch": "amd64",
    "kubernetes.io/hostname": "sauvage",
}
sauvage_set, sauvage_spec = validate_common(
    "arc-k8s-sauvage",
    11,
    edge_fallback=False,
    selector=expected_selector_sauvage,
    hostname_pinned=True,
    edge_tolerated=True,
)
assert sauvage_set["spec"]["runnerScaleSetLabels"] == ["arc-k8s-light"]
assert sauvage_set["spec"]["runnerScaleSetName"] == "arc-k8s-sauvage"
assert sauvage_set["spec"]["minRunners"] == 0
# Prioridad por calentamiento: atlantic (min == max, tope que su CPU aguanta) y
# x86 calientes, sauvage frio. INFRA-1424 subio x86 a 6: la oleada del CI de
# dgx-infra ya son 13 jobs y atlantic no puede crecer de 4 sin quedarse al
# 96-99 % (INFRA-1397), asi que el resto del calentamiento va al x86.
assert atlantic_set["spec"]["minRunners"] == atlantic_set["spec"]["maxRunners"]
assert (
    shared_set["spec"]["minRunners"]
    > atlantic_set["spec"]["minRunners"]
    == sauvage_set["spec"]["minRunners"]
)
assert shared_set["spec"]["minRunners"] == 6
assert sauvage_spec["tolerations"] == [
    {"effect": "PreferNoSchedule", "key": "pool", "operator": "Equal", "value": "dev"},
    {"effect": "NoSchedule", "key": "role", "operator": "Equal", "value": "edge"},
]
assert (
    shared_set["spec"]["maxRunners"]
    + atlantic_set["spec"]["maxRunners"]
    + sauvage_set["spec"]["maxRunners"]
    == 17
)
# INFRA-1906 (2026-12-22): el resto del template lo compara
# tests/test_arc_k8s_sauvage.py; aqui, que helm no pierde los volumenes que
# mantienen a los runners fuera del HDD de sauvage.
assert [c["name"] for c in sauvage_spec["initContainers"]] == ["dind", "warm-pr-agent"]
sauvage_volumes = {volume["name"]: volume for volume in sauvage_spec["volumes"]}
assert sauvage_volumes["work"]["emptyDir"] == {"medium": "Memory", "sizeLimit": "5Gi"}
assert sauvage_volumes["tmp"]["emptyDir"] == {"medium": "Memory", "sizeLimit": "1Gi"}
assert sauvage_volumes["docker-data"]["emptyDir"] == {"medium": "Memory", "sizeLimit": "3Gi"}
assert sauvage_volumes["dind-externals"]["image"]["reference"] == "la-pone-kustomization.yaml"

# arc-skills-eval (SC-3635, security 2026-10-29): evaluacion de skills externas
# (codigo de terceros en DinD). Fijado duro a atlantic; el egress lo acota la
# NetworkPolicy arc-skills-eval-egress (k8s-infra), no este render.
expected_selector_skills_eval = {
    "kubernetes.io/arch": "amd64",
    "node-pool": "ovh-heavy",
}
_, skills_eval_spec = validate_common(
    "arc-skills-eval",
    2,
    edge_fallback=False,
    selector=expected_selector_skills_eval,
    hard_pinned_by_selector=True,
)
assert [container["name"] for container in skills_eval_spec["containers"]] == ["runner"]
assert [container["name"] for container in skills_eval_spec["initContainers"]] == [
    "init-dind-externals",
    "dind",
]
skills_eval_runner = skills_eval_spec["containers"][0]
assert skills_eval_runner["image"] == runner_image
skills_eval_env = {item["name"] for item in skills_eval_runner.get("env", [])}
assert "DOCKER_HOST" in skills_eval_env
skills_eval_dind = skills_eval_spec["initContainers"][1]
assert skills_eval_dind["image"] == dind_image
assert "--mtu=1230" in skills_eval_dind["args"]
assert skills_eval_dind["securityContext"]["privileged"] is True

# arc-manifestguard (INFRA-1407, P1 de INFRA-1405): el pool del guard de manifiestos. Su
# privilegio (leer CRDs) vive en k8s-infra platform/arc/rbac-manifestguard.yaml; este render fija
# que la identidad del runner es ESA y no otra, y que el pool sigue sin DinD.
expected_selector_manifestguard = {
    "kubernetes.io/arch": "amd64",
    "workload": "cpu",
}
manifestguard_set, manifestguard_spec = validate_common(
    "arc-manifestguard",
    2,
    edge_fallback=False,
    selector=expected_selector_manifestguard,
    control_plane_lock_only=True,
)
assert manifestguard_set["spec"]["runnerScaleSetName"] == "arc-manifestguard"
assert manifestguard_set["spec"]["minRunners"] == 0
assert "runnerScaleSetLabels" not in manifestguard_set["spec"]
# La identidad: el SA lo posee ArgoCD (k8s-infra platform/arc/rbac-manifestguard.yaml). Si el
# chart volviera a crear su `*-gha-rs-no-permission`, el privilegio caería en una identidad que
# nadie revisó.
manifestguard_docs = [
    document
    for document in yaml.safe_load_all(
        (root / "arc-manifestguard.rendered.yaml").read_text(encoding="utf-8")
    )
    if isinstance(document, dict)
]
assert [
    document["kind"]
    for document in manifestguard_docs
    if document.get("kind") == "ServiceAccount"
] == [], "arc-manifestguard: con template.spec.serviceAccountName el chart no debe crear SA"
assert manifestguard_spec["serviceAccountName"] == "arc-manifestguard-cr-reader"
# Sin DinD: nada privilegiado en este pool (el guard renderiza y valida, no construye).
assert [container["name"] for container in manifestguard_spec["containers"]] == ["runner"]
assert manifestguard_spec.get("initContainers", []) == []
# INFRA-1994: el unico volumen es el hook contra PRs de fork (lo vigila tests/test_arc_fork_hook.py).
assert [volume["name"] for volume in manifestguard_spec["volumes"]] == ["hook-fork"]
manifestguard_runner = manifestguard_spec["containers"][0]
assert manifestguard_runner["image"] == runner_image
assert manifestguard_runner["imagePullPolicy"] == "IfNotPresent"
assert not manifestguard_runner.get("securityContext", {}).get("privileged", False)
assert "DOCKER_HOST" not in {item["name"] for item in manifestguard_runner.get("env", [])}

# arc-llm-cache (INFRA-1814, 19-12-2026): pool del calentamiento del digest de omnivoice en
# nvidia-dgx. Su privilegio (create/get/delete pods en `llm`) vive en k8s-infra
# platform/arc/rbac-llm-cache-warm.yaml; este render fija que la identidad del runner es ESA y no
# otra, que el pool queda acotado al repo dgx-infra y que sigue sin DinD.
llm_cache_set, llm_cache_spec = validate_common(
    "arc-llm-cache",
    2,
    edge_fallback=False,
    selector=expected_selector_manifestguard,
    control_plane_lock_only=True,
)
assert llm_cache_set["spec"]["runnerScaleSetName"] == "arc-llm-cache"
assert llm_cache_set["spec"]["minRunners"] == 0
assert "runnerScaleSetLabels" not in llm_cache_set["spec"]
llm_cache_docs = [
    document
    for document in yaml.safe_load_all(
        (root / "arc-llm-cache.rendered.yaml").read_text(encoding="utf-8")
    )
    if isinstance(document, dict)
]
assert [
    document["kind"]
    for document in llm_cache_docs
    if document.get("kind") == "ServiceAccount"
] == [], "arc-llm-cache: con template.spec.serviceAccountName el chart no debe crear SA"
assert llm_cache_spec["serviceAccountName"] == "arc-llm-cache-warm"
assert [container["name"] for container in llm_cache_spec["containers"]] == ["runner"]
assert llm_cache_spec.get("initContainers", []) == []
assert llm_cache_spec.get("volumes", []) == []
llm_cache_runner = llm_cache_spec["containers"][0]
assert llm_cache_runner["image"] == runner_image
assert llm_cache_runner["imagePullPolicy"] == "IfNotPresent"
assert not llm_cache_runner.get("securityContext", {}).get("privileged", False)
assert "DOCKER_HOST" not in {item["name"] for item in llm_cache_runner.get("env", [])}

eligibility_matrix = {
    # ks5-cp: sin taint y sin workload=cpu — arc-k8s no debe entrar (INFRA-960).
    "ks5-cp": {
        "kubernetes.io/arch": "amd64",
        "kubernetes.io/hostname": "ks5-cp-1",
        "node-role.kubernetes.io/control-plane": "true",
    },
    "atlantic": {
        "kubernetes.io/arch": "amd64",
        "kubernetes.io/hostname": "atlantic",
        "workload": "cpu",
    },
    # atlantic real (SC-3635): lleva la etiqueta del pool ovh-heavy.
    "atlantic-ovh-heavy": {
        "kubernetes.io/arch": "amd64",
        "kubernetes.io/hostname": "atlantic",
        "workload": "cpu",
        "node-pool": "ovh-heavy",
    },
    "sauvage": {
        "kubernetes.io/arch": "amd64",
        "kubernetes.io/hostname": "sauvage",
        "role": "edge",
        "workload": "cpu",
    },
    "ubuntu-gpu": {
        "kubernetes.io/arch": "amd64",
        "kubernetes.io/hostname": "ubuntu",
        "pool": "dev",
        "workload": "cpu",
        "nvidia.com/gpu.present": "true",
    },
    "arm-gpu": {
        "kubernetes.io/arch": "arm64",
        "kubernetes.io/hostname": "dgx3",
        "role": "edge",
        "nvidia.com/gpu.present": "true",
    },
}
# arc-k8s (INFRA-960, 2026-11-16): pool cpu SIN atlantic (required NotIn por
# hostname; sus 4 plazas son arc-k8s-atlantic) y SIN sauvage (no tolera
# role=edge: su md3 HDD se satura con arranques en frio, INFRA-1397): solo
# ubuntu (x86). arc-k8s-atlantic: solo atlantic. arc-k8s-sauvage (11 plazas):
# solo sauvage, el unico que tolera role=edge.
# arc-openclaw: ks5 preferred y required que solo excluye control-plane
# (SC-6076) — cualquier amd64 sin taint fuera de los cp le vale.
# arc-skills-eval (SC-3635): SOLO atlantic (node-pool=ovh-heavy); en cualquier
# otro nodo hace cola. Es el aislamiento pedido, no un defecto.
expected_eligibility = {
    "arc-openclaw": {
        "ks5-cp": False,
        "atlantic": True,
        "atlantic-ovh-heavy": True,
        "sauvage": False,
        "ubuntu-gpu": True,
        "arm-gpu": False,
    },
    "arc-k8s": {
        "ks5-cp": False,
        "atlantic": False,
        "atlantic-ovh-heavy": False,
        "sauvage": False,
        "ubuntu-gpu": True,
        "arm-gpu": False,
    },
    "arc-k8s-atlantic": {
        "ks5-cp": False,
        "atlantic": True,
        "atlantic-ovh-heavy": True,
        "sauvage": False,
        "ubuntu-gpu": False,
        "arm-gpu": False,
    },
    "arc-k8s-sauvage": {
        "ks5-cp": False,
        "atlantic": False,
        "atlantic-ovh-heavy": False,
        "sauvage": True,
        "ubuntu-gpu": False,
        "arm-gpu": False,
    },
    "arc-skills-eval": {
        "ks5-cp": False,
        "atlantic": False,
        "atlantic-ovh-heavy": True,
        "sauvage": False,
        "ubuntu-gpu": False,
        "arm-gpu": False,
    },
    # arc-manifestguard: el pool CPU completo (atlantic + x86), sin control planes y
    # sin sauvage (INFRA-1407).
    "arc-manifestguard": {
        "ks5-cp": False,
        "atlantic": True,
        "atlantic-ovh-heavy": True,
        "sauvage": False,
        "ubuntu-gpu": True,
        "arm-gpu": False,
    },
    # arc-llm-cache: mismo pool CPU que arc-manifestguard (atlantic + x86), sin control
    # planes y sin sauvage (INFRA-1814).
    "arc-llm-cache": {
        "ks5-cp": False,
        "atlantic": True,
        "atlantic-ovh-heavy": True,
        "sauvage": False,
        "ubuntu-gpu": True,
        "arm-gpu": False,
    },
}
for release, runner_spec in (
    ("arc-openclaw", openclaw_spec),
    ("arc-k8s", shared_spec),
    ("arc-k8s-atlantic", atlantic_spec),
    ("arc-k8s-sauvage", sauvage_spec),
    ("arc-skills-eval", skills_eval_spec),
    ("arc-manifestguard", manifestguard_spec),
    ("arc-llm-cache", llm_cache_spec),
):
    for case, labels in eligibility_matrix.items():
        assert scheduler_eligible(runner_spec, labels) is expected_eligibility[
            release
        ][case], (release, case)

assert [container["name"] for container in shared_spec["containers"]] == ["runner"]
assert [container["name"] for container in shared_spec["initContainers"]] == [
    "init-dind-externals",
    "dind",
    "warm-pr-agent",
]
externals_init = shared_spec["initContainers"][0]
assert externals_init["image"] == runner_image
assert externals_init["imagePullPolicy"] == "IfNotPresent"
assert externals_init["command"] == ["cp"]
assert externals_init["args"] == [
    "-r",
    "/home/runner/externals/.",
    "/home/runner/tmpDir/",
]
assert externals_init["resources"] == {
    "requests": {"cpu": "5m", "memory": "32Mi"},
    "limits": {"cpu": "100m", "memory": "128Mi"},
}

shared_runner = shared_spec["containers"][0]
assert shared_runner["image"] == ci_runner_image
assert shared_runner["imagePullPolicy"] == "IfNotPresent"
runner_env = {item["name"]: item.get("value") for item in shared_runner["env"]}
assert runner_env["DOCKER_HOST"] == "unix:///var/run/docker.sock"
# INFRA-972: ephemeral-storage acota lo que un build escribe en md3 (el disco
# raiz que comparte con Harbor); sin limite, kubelet no puede expulsarlo.
# SC-6551 (25-11): limites 4Gi->8Gi y 10Gi->20Gi (el npm ci de un monorepo
# react-native alcanzo 4093.7/4096 MiB y mato al runner dos veces); requests intactos.
assert shared_runner["resources"] == {
    "requests": {"cpu": "100m", "memory": "1Gi", "ephemeral-storage": "2Gi"},
    "limits": {"cpu": "2", "memory": "8Gi", "ephemeral-storage": "20Gi"},
}

dind = shared_spec["initContainers"][1]
assert dind["image"] == dind_image
assert dind["imagePullPolicy"] == "IfNotPresent"
# 2026-09-16: uploads de registry en paralelo (sin --max-concurrent-uploads=1).
# 2026-09-17: --mtu=1230 para igualar la MTU de la red de pods. Sin el, dockerd
# deja el bridge en 1500 y las transferencias grandes del build se cuelgan en
# los nodos cuyo egress no lo rescata por PMTU discovery.
assert dind["args"] == [
    "dockerd",
    "--host=unix:///var/run/docker.sock",
    "--group=$(DOCKER_GROUP_GID)",
    "--mtu=1230",
]
assert dind["restartPolicy"] == "Always"
assert dind["securityContext"]["privileged"] is True
assert dind["resources"] == {
    "requests": {
        "cpu": "50m",
        "memory": "512Mi",
        "ephemeral-storage": "10Gi",
    },
    "limits": {"cpu": "2", "memory": "4Gi", "ephemeral-storage": "40Gi"},
}
# INFRA-334 (p95 del job de review): sidecar que pre-tira la imagen pineada del
# motor pr-agent en el dind del runner. Las tres invariants que no deben perderse:
# sidecar nativo (no bloquea el arranque del runner), acotado (timeout) y
# best-effort (|| true, sin modo de fallo nuevo). Y el digest, en paso con
# PR_AGENT_IMAGE de .github/workflows/reusable-pr-review.yml (main).
warm = shared_spec["initContainers"][2]
assert warm["name"] == "warm-pr-agent"
assert warm["restartPolicy"] == "Always"
assert warm["image"] == runner_image
assert warm["imagePullPolicy"] == "IfNotPresent"
assert warm["command"] == ["bash", "-c"]
warm_script = " ".join(warm["args"])
assert "timeout 240 docker pull" in warm_script
assert "|| true" in warm_script
assert 'DOCKER_HOST=unix:///var/run/docker.sock' in warm_script
warm_env = {item["name"]: item.get("value") for item in warm["env"]}
assert warm_env["PR_AGENT_IMAGE"] == (
    "harbor.e-dani.com/homelab/pr-agent:0.46.0-github_action"
    "@sha256:42c7833a3fbdf354387ab3469fe67c34e11b38f9b90370553398a36b47ad6bc0"
)
assert [vm["name"] for vm in warm["volumeMounts"]] == ["dind-sock"]
assert not warm.get("securityContext", {}).get("privileged", False)
assert {volume["name"] for volume in shared_spec["volumes"]} == {
    "work",
    "dind-sock",
    "dind-externals",
    "hook-fork",
}

print("ARC runner render contract: OK")
PY
