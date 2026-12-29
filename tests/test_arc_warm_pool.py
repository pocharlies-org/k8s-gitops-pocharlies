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
        # INFRA-2355: el pool `arc-k8s` con Docker fuera de ubuntu es
        # arc-k8s-sauvage-docker; arc-k8s queda a 0 como atlantic.
        self.values = arc_values("arc-k8s-sauvage-docker")

    def test_pool_keeps_warm_runners(self) -> None:
        """Cola medida 33,5 s de mediana con minRunners 0: el pool no vuelve a
        nacer frio del todo."""
        self.assertGreaterEqual(self.values["minRunners"], 1)
        self.assertLessEqual(self.values["minRunners"], self.values["maxRunners"])



if __name__ == "__main__":
    unittest.main()
