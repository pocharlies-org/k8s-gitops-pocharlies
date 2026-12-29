"""INFRA-549 (P3 de INFRA-400), criterio C3: el dimensionado de arc-k8s se toca
solo con una medida detras, citada en un comentario fechado en la propia
Application. Este test es la puerta: quien cambie maxRunners sin comentario
cerrando el bloque, corta CI.

La medida vigente es la remedicion exacta de INFRA-1093 (02-11, API de jobs
por run: pico ARC 31, p95 212 s): 32 plazas, citadas en el comentario fechado
de infra/arc.yaml. El techo lo pone la capacidad de atlantic + x86
(workload=cpu), no ks5: la rafaga de INFRA-549 e INFRA-123 quedaron sin
efecto con INFRA-960. Subirlo por encima de la capacidad de esos nodos es
cortar CI por otra via. Desde el 2026-11-15 las 32 plazas son 24 en arc-k8s
(maxRunners) + 8 en arc-k8s-atlantic (tests/test_arc_k8s_atlantic.py). Desde el
2026-11-16 (INFRA-1397) diseno final de 31 plazas: arc-k8s (24, min 2) solo
cae en x86 (sauvage fuera: md3 HDD), arc-k8s-atlantic 4 (min 4) y
arc-k8s-sauvage 3 (min 0, tests/test_arc_k8s_sauvage.py). 2026-12-22
(INFRA-1900): arc-k8s en x86 baja de 24 a 12 para dejar hueco de memoria a
litellm en ubuntu durante su rollout, y sube a 15 al salir litellm de x86
(INFRA-1746); atlantic baja a 0 (18 plazas; 25 con sauvage a 10, INFRA-1906). 2026-12-24 (INFRA-1996): x86
baja a 8 y sauvage queda en 11; x86 baja despues a 6 (17 plazas). Sobre la capacidad de x86
ver el riesgo anotado en el bloque 2026-11-16 de infra/arc.yaml.
"""

from pathlib import Path
import re
import unittest

from arc_manifest import helm_values_text

import yaml

ROOT = Path(__file__).resolve().parents[1]
DATED_COMMENT = re.compile(r"#\s*\d{4}-\d{2}-\d{2}\s+\S+")
ISSUE_KEY = re.compile(r"\b[A-Z]+-\d+\b")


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


class ArcK8sSizingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.application = arc_application("arc-k8s")
        self.values_text = helm_values_text("arc-k8s")
        self.values = yaml.safe_load(self.values_text)

    def test_max_runners_is_an_int(self) -> None:
        """0 desde INFRA-2355 (2026-12-29): sus 3 plazas pasan a
        arc-k8s-sauvage-docker, que valida test_arc_k8s_sauvage.py."""
        self.assertIsInstance(self.values["maxRunners"], int)
        self.assertGreaterEqual(self.values["maxRunners"], 0)

    def test_min_runners_is_defined(self) -> None:
        self.assertIn("minRunners", self.values)
        self.assertIsInstance(self.values["minRunners"], int)
        self.assertLessEqual(self.values["minRunners"], self.values["maxRunners"])

    def test_max_runners_carries_a_dated_comment(self) -> None:
        """El bloque de comentarios inmediatamente anterior a maxRunners tiene
        una fecha y una clave de ticket: la medida que justifica el numero."""
        lines = self.values_text.splitlines()
        index = next(
            i for i, line in enumerate(lines) if re.match(r"\s*maxRunners:", line)
        )
        block: list[str] = []
        for offset in range(1, index + 1):
            line = lines[index - offset].strip()
            if not line:
                break
            if not line.startswith("#"):
                break
            block.append(line)
        self.assertTrue(
            block,
            "maxRunners changed without a dated comment citing the "
            "measurement (INFRA-549 / criterio C3)",
        )
        joined = "\n".join(block)
        self.assertTrue(
            DATED_COMMENT.search(joined),
            "the comment above maxRunners must start a block with a date "
            "(# YYYY-MM-DD <who>)",
        )
        self.assertTrue(
            ISSUE_KEY.search(joined),
            "the comment above maxRunners must cite the ticket with the "
            "measurement (e.g. INFRA-547)",
        )

    def test_sizing_cites_the_queue_measurement(self) -> None:
        """El comentario cita INFRA-547, la fuente de las cifras de la cola."""
        index = self.values_text.index("maxRunners:")
        self.assertIn("INFRA-547", self.values_text[:index])

    def test_edge_node_stays_out_of_the_shared_pool(self) -> None:
        """La rafaga no se lanza contra sauvage: arc-k8s no
        tolera role=edge. El 2026-11-15 se probo devolverlo a arc-k8s (con la
        media de 7 dias como unica senal) y 24 arranques en frio llevaron su md3
        (HDD) al 100 % de utilizacion y el iowait al 26-31 % (INFRA-1397,
        2026-11-16)."""
        for name in ("arc-k8s",):
            values = yaml.safe_load(
                helm_values_text(name)
            )
            tolerations = values["template"]["spec"]["tolerations"]
            self.assertTrue(tolerations, name)
            self.assertNotIn(
                "edge",
                [entry.get("value") for entry in tolerations],
                name,
            )


if __name__ == "__main__":
    unittest.main()
