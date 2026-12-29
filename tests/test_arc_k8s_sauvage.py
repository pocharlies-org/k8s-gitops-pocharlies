"""2026-11-16 (INFRA-1397): sauvage es el ultimo recurso del pool arc-k8s, con un
tope de 3 runners (8 en la primera version del dia) y ninguno caliente (16 y
todos calientes desde el 2026-12-28, INFRA-2314).

El md3 de sauvage es un HDD (RAID sda/sdb). Con 24 runners de arc-k8s
arrancando en frio a la vez (re-admision de #765, 2026-11-15) paso de ~30 % a
89-100 % de utilizacion y el iowait de 1 % a 26-31 %; skirmshop y minio
comparten ese disco. arc-k8s sigue SIN tolerar role=edge (el taint de
sauvage): el unico camino a sauvage es este scale set, que comparte la etiqueta
`arc-k8s` (`scaleSetLabels: [arc-k8s]` -> `spec.runnerScaleSetLabels`, chart
0.14.1) y por tanto casa el mismo `runs-on: arc-k8s`. Plazas:
4 (atlantic, min 4) + 24 (arc-k8s, x86, min 2) + 3 (sauvage, min 0) = 31. Medido
00:06-00:22 CET: el md3 llego al 78 % con 6 runners y al 98-100 % con 8. ARC no
tiene prioridad explicita entre scale sets: atlantic > x86 > sauvage se
aproxima con runners calientes.

2026-12-22 (INFRA-1906): los volumenes van en RAM, el md3 deja de poner el tope y
sauvage sube de 3 a 10 runners. Plazas: 15 (x86) + 0 (atlantic) + 10 = 25.

2026-12-24 (INFRA-1996): la CI ligera va a sauvage. 8 (x86) + 0 + 11 = 19 (con 16
no cabia el peor caso en la memoria del nodo). x86 baja a 6: 17 plazas.

Este test es la puerta de esa division; el render real con helm lo comprueba
scripts/verify_arc_runner_render.sh.
"""

from copy import deepcopy
from pathlib import Path
import re
import unittest

from arc_manifest import helm_values_text

import yaml

ROOT = Path(__file__).resolve().parents[1]
DATED_COMMENT = re.compile(r"#\s*\d{4}-\d{2}-\d{2}\s+\S+")
EDGE_TOLERATION = {
    "effect": "NoSchedule",
    "key": "role",
    "operator": "Equal",
    "value": "edge",
}
POOL_DEV_TOLERATION = {
    "effect": "PreferNoSchedule",
    "key": "pool",
    "operator": "Equal",
    "value": "dev",
}


def arc_application(name: str) -> dict:
    documents = yaml.safe_load_all(
        (ROOT / "infra/arc.yaml").read_text(encoding="utf-8")
    )
    for document in documents:
        if (
            isinstance(document, dict)
            and document.get("kind") == "Application"
            and document["metadata"]["name"] == name
        ):
            return document
    raise AssertionError(f"Application {name} not found in infra/arc.yaml")


def arc_values(name: str) -> dict:
    return yaml.safe_load(
        helm_values_text(name)
    )


class ArcSauvageCapTest(unittest.TestCase):
    def setUp(self) -> None:
        self.shared = arc_values("arc-k8s")
        self.sauvage = arc_values("arc-k8s-sauvage")
        self.shared_spec = self.shared["template"]["spec"]
        self.sauvage_spec = self.sauvage["template"]["spec"]

    def test_sauvage_scale_set_serves_the_arc_k8s_label(self) -> None:
        """INFRA-1437: sauvage NO registra `arc-k8s` (lo que pide todo el
        mundo, jobs pesados incluidos) sino solo `arc-k8s-light`, el de los
        jobs de menos de 2 min."""
        self.assertEqual(self.sauvage["runnerScaleSetName"], "arc-k8s-sauvage")
        self.assertEqual(self.sauvage["scaleSetLabels"], ["arc-k8s-light"])
        self.assertEqual(self.shared["runnerScaleSetName"], "arc-k8s")
        self.assertEqual(self.shared["scaleSetLabels"], ["arc-k8s", "arc-k8s-light"])

    def test_same_chart_org_secret_and_controller(self) -> None:
        shared_app = arc_application("arc-k8s")
        sauvage_app = arc_application("arc-k8s-sauvage")
        for key in ("githubConfigUrl", "githubConfigSecret", "controllerServiceAccount"):
            self.assertEqual(self.sauvage[key], self.shared[key], key)
        for key in ("repoURL", "chart", "targetRevision"):
            self.assertEqual(
                sauvage_app["spec"]["source"][key], shared_app["spec"]["source"][key], key
            )
        self.assertEqual(sauvage_app["spec"]["project"], shared_app["spec"]["project"])
        self.assertEqual(sauvage_app["spec"]["destination"], shared_app["spec"]["destination"])
        self.assertEqual(sauvage_app["spec"]["syncPolicy"], shared_app["spec"]["syncPolicy"])

    def test_cap_is_sixteen_and_total_is_twenty_four(self) -> None:
        atlantic = arc_values("arc-k8s-atlantic")
        # INFRA-2355 (2026-12-29): 0 (x86) + 0 (atlantic) + 16 + 8 = 24.
        # INFRA-2313: TEMPORAL, x86 vuelve a 3 para la prueba de la ráfaga de CI en ubuntu.
        self.assertEqual(self.sauvage["maxRunners"], 16)
        self.assertEqual(self.shared["maxRunners"], 3)
        self.assertEqual(
            self.shared["maxRunners"]
            + atlantic["maxRunners"]
            + self.sauvage["maxRunners"]
            + arc_values("arc-k8s-sauvage-docker")["maxRunners"],
            27,
        )

    def test_sauvage_set_keeps_every_runner_warm(self) -> None:
        """INFRA-2314: las 16 siempre calientes (min == max); arc-k8s a 0
        desde INFRA-2355, como atlantic."""
        atlantic = arc_values("arc-k8s-atlantic")
        self.assertEqual(self.sauvage["minRunners"], 16)
        # INFRA-2313: TEMPORAL, x86 vuelve a 3 para la prueba de la ráfaga de CI en ubuntu.
        self.assertEqual(self.shared["minRunners"], 3)
        self.assertEqual(atlantic["minRunners"], 0)

    def test_sauvage_set_is_pinned_to_sauvage_and_tolerates_edge(self) -> None:
        self.assertEqual(
            self.sauvage_spec["nodeSelector"],
            {"kubernetes.io/arch": "amd64", "kubernetes.io/hostname": "sauvage"},
        )
        self.assertEqual(
            self.sauvage_spec["tolerations"],
            [POOL_DEV_TOLERATION, EDGE_TOLERATION],
        )
        # los ks5-cp-* no llevan taint: el required de control-plane se conserva
        required = self.sauvage_spec["affinity"]["nodeAffinity"][
            "requiredDuringSchedulingIgnoredDuringExecution"
        ]
        self.assertEqual(
            required["nodeSelectorTerms"],
            [
                {
                    "matchExpressions": [
                        {
                            "key": "node-role.kubernetes.io/control-plane",
                            "operator": "DoesNotExist",
                        }
                    ]
                }
            ],
        )

    def test_only_the_sauvage_sets_tolerate_edge(self) -> None:
        """arc-k8s no puede caer en sauvage por su cuenta: si recupera la
        toleration de role=edge (o una preferencia por sauvage), este test corta."""
        self.assertNotIn(EDGE_TOLERATION, self.shared_spec["tolerations"])
        self.assertNotIn(
            "preferredDuringSchedulingIgnoredDuringExecution",
            self.shared_spec["affinity"]["nodeAffinity"],
        )
        self.assertNotIn(
            EDGE_TOLERATION, arc_values("arc-k8s-atlantic")["template"]["spec"]["tolerations"]
        )

    def test_pod_template_is_the_same_apart_from_placement(self) -> None:
        """Un solo template: sauvage es el de arc-k8s sin Docker (INFRA-2080) y
        con los volumenes fuera de su HDD (INFRA-1906)."""
        expected = deepcopy(self.shared_spec)
        # Todo initContainer de arc-k8s es de Docker; uno nuevo obliga a decidir sauvage.
        self.assertEqual(
            [c["name"] for c in expected["initContainers"]], ["init-dind-externals", "dind"]
        )
        runner = expected["containers"][0]
        runner["resources"]["limits"]["cpu"] = "8"  # INFRA-2314
        docker_env = ("DOCKER_HOST", "RUNNER_WAIT_FOR_DOCKER_IN_SECONDS")
        runner["env"] = [e for e in runner["env"] if e["name"] not in docker_env]
        runner["env"].append({"name": "PIP_CACHE_DIR", "value": "/tmp/pip-cache"})
        runner["volumeMounts"] = [m for m in runner["volumeMounts"] if m["name"] != "dind-sock"]
        runner["volumeMounts"].append({"name": "tmp", "mountPath": "/tmp"})
        self.assertNotIn("initContainers", self.sauvage_spec)
        self.assertEqual(self.sauvage_spec["containers"], expected["containers"])
        self.assertEqual(
            self.sauvage_spec["volumes"],
            [
                {"name": "hook-fork", "configMap": {"name": "arc-hook-fork"}},
                {"name": "work", "emptyDir": {"medium": "Memory", "sizeLimit": "5Gi"}},
                {"name": "tmp", "emptyDir": {"medium": "Memory", "sizeLimit": "1Gi"}},
            ],
        )

    def test_docker_set_is_capped_and_keeps_docker_off_the_hdd(self) -> None:
        """INFRA-2134: segundo sitio de `arc-k8s` con Docker, todo en RAM."""
        docker = arc_values("arc-k8s-sauvage-docker")
        # INFRA-2355: 3 calientes y tope 8 (las 3 plazas que salen de ubuntu).
        self.assertEqual((docker["minRunners"], docker["maxRunners"]), (3, 8))
        self.assertEqual(docker["scaleSetLabels"], ["arc-k8s"])
        spec = docker["template"]["spec"]
        self.assertEqual(spec["nodeSelector"], self.sauvage_spec["nodeSelector"])
        self.assertEqual(spec["tolerations"], self.sauvage_spec["tolerations"])
        # mismo Docker que arc-k8s: solo cambian memoria y el volumen de datos
        for ours, shared in zip(spec["initContainers"], self.shared_spec["initContainers"]):
            for key in ("name", "image", "args"):
                self.assertEqual(ours[key], shared[key], key)
        on_disk = [v["name"] for v in spec["volumes"] if v.get("emptyDir") == {}]
        self.assertEqual(on_disk, ["dind-sock"])
        # la copia a RAM cuenta en el cgroup del init: su limite cubre el volumen
        externals = next(v for v in spec["volumes"] if v["name"] == "dind-externals")
        self.assertEqual(
            spec["initContainers"][0]["resources"]["limits"]["memory"],
            externals["emptyDir"]["sizeLimit"],
        )
        dind = spec["initContainers"][1]
        self.assertIn(
            {"name": "docker-data", "mountPath": "/var/lib/docker"}, dind["volumeMounts"]
        )

    def test_deploy_set_is_reserved_and_never_serves_the_shared_labels(self) -> None:
        """INFRA-2307: 2 plazas calientes para publicar y desplegar. Si registrara
        `arc-k8s` o `arc-k8s-light`, las pruebas ocuparian la reserva."""
        deploy = arc_values("arc-k8s-despliegue")
        self.assertEqual((deploy["minRunners"], deploy["maxRunners"]), (2, 2))
        self.assertEqual(deploy["runnerScaleSetName"], "arc-k8s-despliegue")
        self.assertNotIn("scaleSetLabels", deploy)
        spec = deploy["template"]["spec"]
        for key in ("affinity", "nodeSelector", "tolerations"):
            self.assertEqual(spec[key], self.sauvage_spec[key], key)
        self.assertNotIn("initContainers", spec)
        ours, light = spec["containers"][0], self.sauvage_spec["containers"][0]
        for key in ("image", "command", "volumeMounts"):
            self.assertEqual(ours[key], light[key], key)
        on_disk = [v["name"] for v in spec["volumes"] if v.get("emptyDir") == {}]
        self.assertEqual(on_disk, [])

    def test_sauvage_cap_carries_a_dated_comment(self) -> None:
        """Como arc-k8s: el bloque de comentarios justo encima de maxRunners
        lleva fecha, el ticket y la razon del numero (md3, un HDD)."""
        values_text = helm_values_text("arc-k8s-sauvage")
        lines = values_text.splitlines()
        index = next(
            i for i, line in enumerate(lines) if re.match(r"\s*maxRunners:", line)
        )
        block = []
        for offset in range(1, index + 1):
            line = lines[index - offset].strip()
            if not line.startswith("#"):
                break
            block.append(line)
        # el bloque se recorrio de abajo arriba: se ordena y se aplana
        text = " ".join(line.lstrip("# ").strip() for line in reversed(block))
        self.assertRegex("\n".join(block), DATED_COMMENT)
        self.assertIn("INFRA-1397", text)
        self.assertIn("md3", text)
        self.assertIn("atlantic 4 + x86 24 + sauvage 3", text)
        self.assertIn("31 plazas", text)
        self.assertIn("ACTUALIZA", text)
        self.assertIn("INFRA-1906", text)
        self.assertIn("25 plazas", text)
        self.assertIn("INFRA-1996", text)
        self.assertIn("24 plazas", text)
        self.assertIn("20 plazas", text)


if __name__ == "__main__":
    unittest.main()
