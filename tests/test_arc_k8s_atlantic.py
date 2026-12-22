"""INFRA-1871 (2026-12-22): atlantic se queda sin runners de CI.

El 22-12 Dani decidio que las sesiones de Orca corran en atlantic con disco
local: el nodo tiene reservados 15.945m/16.000m de CPU y necesita el hueco
para 16 sesiones de 150m y para reiniciar orca-atlantic-0 (prioridad 0). Se
quita la Application `arc-k8s-atlantic` (4 plazas, 760m de request cada una:
runner 500m + sidecar dind 250m + warm-pr-agent 10m); se liberan 3.040m.

Quedan 12 plazas en `arc-k8s` (solo x86, min 6) + 3 en `arc-k8s-sauvage`
(min 0) = 15. No se suben los otros topes: x86 bajo a 12 por memoria
(INFRA-1900) y sauvage tiene el disco saturado. Este test guarda que no
vuelva a colarse un scale set en atlantic y que el pool compartido siga
excluyendo atlantic y sauvage; el render real con helm lo comprueba
scripts/verify_arc_runner_render.sh.
"""

from pathlib import Path
import re
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
DATED_COMMENT = re.compile(r"#\s*\d{4}-\d{2}-\d{2}\s+\S+")
EDGE_TOLERATION = {
    "effect": "NoSchedule",
    "key": "role",
    "operator": "Equal",
    "value": "edge",
}
ATLANTIC_APP = "arc-k8s-atlantic"


def arc_applications() -> dict:
    documents = yaml.safe_load_all(
        (ROOT / "infra/arc.yaml").read_text(encoding="utf-8")
    )
    return {
        document["metadata"]["name"]: document
        for document in documents
        if isinstance(document, dict) and document.get("kind") == "Application"
    }


def arc_application(name: str) -> dict:
    applications = arc_applications()
    if name not in applications:
        raise AssertionError(f"Application {name} not found in infra/arc.yaml")
    return applications[name]


def arc_values(name: str) -> dict:
    return yaml.safe_load(
        arc_application(name)["spec"]["source"]["helm"]["values"]
    )


class ArcAtlanticRemovedTest(unittest.TestCase):
    def setUp(self) -> None:
        self.manifest = (ROOT / "infra/arc.yaml").read_text(encoding="utf-8")
        self.shared = arc_values("arc-k8s")
        self.sauvage = arc_values("arc-k8s-sauvage")
        self.shared_spec = self.shared["template"]["spec"]

    def test_no_atlantic_scale_set_application(self) -> None:
        """La Application se retira entera: un scale set que siga registrado
        en GitHub con la etiqueta arc-k8s recibiria jobs que nunca correria
        (con maxRunners 0 ARC calcula desired = min(min + assigned, 0) = 0)."""
        self.assertNotIn(ATLANTIC_APP, arc_applications())
        self.assertNotIn(f"runnerScaleSetName: {ATLANTIC_APP}", self.manifest)
        self.assertNotIn("kubernetes.io/hostname: atlantic", self.manifest)

    def test_total_capacity_is_fifteen(self) -> None:
        """12 (x86, INFRA-1900) + 3 (sauvage) = 15 plazas (INFRA-1871)."""
        self.assertEqual(self.shared["maxRunners"], 12)
        self.assertEqual(self.sauvage["maxRunners"], 3)
        self.assertEqual(
            self.shared["maxRunners"] + self.sauvage["maxRunners"],
            15,
        )

    def test_shared_pool_is_first_with_warm_runners(self) -> None:
        """Sin atlantic, x86 es el unico pool caliente (6); sauvage, frio."""
        self.assertEqual(self.shared["minRunners"], 6)
        self.assertEqual(self.sauvage["minRunners"], 0)
        self.assertGreater(self.shared["minRunners"], self.sauvage["minRunners"])

    def test_shared_set_excludes_atlantic_and_sauvage(self) -> None:
        """arc-k8s solo puede caer en x86: atlantic sale por el required
        NotIn; sauvage por no tolerar role=edge y sin nodeAffinity preferida
        (24 arranques en frio saturaron su md3, un HDD)."""
        node_affinity = self.shared_spec["affinity"]["nodeAffinity"]
        required = node_affinity["requiredDuringSchedulingIgnoredDuringExecution"]
        expressions = required["nodeSelectorTerms"][0]["matchExpressions"]
        self.assertIn(
            {"key": "kubernetes.io/hostname", "operator": "NotIn", "values": ["atlantic"]},
            expressions,
        )
        self.assertIn(
            {"key": "node-role.kubernetes.io/control-plane", "operator": "DoesNotExist"},
            expressions,
        )
        self.assertNotIn(
            "preferredDuringSchedulingIgnoredDuringExecution",
            node_affinity,
        )
        self.assertNotIn(EDGE_TOLERATION, self.shared_spec["tolerations"])
        self.assertNotIn("kubernetes.io/hostname", self.shared_spec["nodeSelector"])

    def test_removal_carries_a_dated_comment(self) -> None:
        """La reduccion de plazas en arc-k8s lleva fecha y ticket encima de
        maxRunners (misma regla que INFRA-549)."""
        values_text = arc_application("arc-k8s")["spec"]["source"]["helm"]["values"]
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
        joined = "\n".join(block)
        self.assertRegex(joined, DATED_COMMENT)
        self.assertIn("INFRA-1871", joined)
        self.assertIn("15 plazas", joined)


if __name__ == "__main__":
    unittest.main()
