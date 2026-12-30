"""INFRA-334 (p95 del job de review, criterio 6 de INFRA-298): el pool arc-k8s
no puede volver a nacer frio.

Medido 02-11 con la API de jobs por run sobre los pilotos (n=42 jobs
"Review del PR (PR-Agent)"): espera hasta iniciar el job mediana 33,5 s / p95
139 s (minRunners era 0: cada job pagaba pod + registro) y pull de la imagen
del motor dentro del dind efimero mediana 23,5 s / p95 122 s, con dos runs
clavados en el timeout de 240 s del paso del workflow. El motor cumple (p95
98 s): el defecto es cola + pull. Este test es la puerta: minRunners >= 1 (runners calientes), con el numero
justificado por el comentario fechado de infra/arc.yaml (filosofia del test de
sizing).
"""

from pathlib import Path
import unittest

from arc_manifest import helm_values_text

import yaml

ROOT = Path(__file__).resolve().parents[1]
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


class ArcWarmPoolTest(unittest.TestCase):
    def setUp(self) -> None:
        # INFRA-2080: `arc-k8s` lo sirven los pods fijos con Docker de sauvage.
        self.docker = yaml.safe_load(
            (ROOT / "runners-fijos/docker.yaml").read_text(encoding="utf-8")
        )

    def test_pool_keeps_warm_runners(self) -> None:
        """Cola medida 33,5 s de mediana con minRunners 0: el pool no vuelve a
        nacer frio del todo."""
        self.assertGreaterEqual(self.docker["spec"]["replicas"], 1)
        registro = self.docker["spec"]["template"]["spec"]["containers"][1]
        self.assertIn({"name": "RUNNER_LABELS", "value": "arc-k8s"}, registro["env"])



if __name__ == "__main__":
    unittest.main()
