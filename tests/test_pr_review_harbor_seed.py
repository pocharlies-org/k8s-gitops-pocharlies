"""INFRA-1673: la siembra de HARBOR_* se atribuye a company-repo-alta, no al distribuidor.

La plantilla de PR review mandaba repartir HARBOR_USER/HARBOR_PASSWORD con
scripts/review-distribute-secrets.sh, cuya lista KNOWN no los acepta: el comando
sale 2 sin escribir nada y el repo nuevo se queda sin review (`pull: rc=3`, check
verde). La via real es `company-repo-alta <repo>` (x86-host-runtime, SC-2468),
idempotente: sobre un repo que ya existe solo escribe los secretos que faltan.
Estos tests fijan que la plantilla, el aviso del reusable y los runbooks nombran
la cura y no mandan a un comando que sale 2.

Run: python3 -m unittest tests.test_pr_review_harbor_seed
"""
from __future__ import annotations

import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLANTILLA = ROOT / "templates/ci/pr-review.yml"
REUSABLE = ROOT / ".github/workflows/reusable-pr-review.yml"
DISTRIBUIDOR = ROOT / "scripts/review-distribute-secrets.sh"
RUNBOOK = ROOT / "docs/ci-pr-review.md"
ESTANDAR = ROOT / "docs/ci-cd-gitops-standard.md"


def _bloque(texto: str, desde: str, hasta: str) -> str:
    """Lineas entre la primera que contiene `desde` y la primera que contiene `hasta`."""
    lineas = texto.splitlines()
    i = next(k for k, l in enumerate(lineas) if desde in l)
    j = next(k for k, l in enumerate(lineas[i + 1:], i + 1) if hasta in l)
    return "\n".join(lineas[i:j])


class TestDistribuidorNoConoceHarbor(unittest.TestCase):
    def test_el_distribuidor_rechaza_harbor_sin_escribir(self):
        # El contrato que obliga a la documentacion a no mandar aqui: sale 2.
        r = subprocess.run(
            ["bash", str(DISTRIBUIDOR), "--repos", "dummy", "--secrets", "HARBOR_USER"],
            capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("secreto desconocido: HARBOR_USER", r.stderr)


class TestPlantilla(unittest.TestCase):
    def setUp(self):
        self.texto = PLANTILLA.read_text(encoding="utf-8")

    def test_el_juego_del_distribuidor_no_lleva_harbor(self):
        bloque = _bloque(self.texto, "review-distribute-secrets.sh --from-op", "TELEGRAM_CI_BOT_TOKEN")
        self.assertNotIn("HARBOR", bloque)
        # y el arreglo no es borrar la lista: el juego del distribuidor sigue nominado
        self.assertIn("PR_AGENT_LITELLM_KEY", bloque)

    def test_harbor_nombra_la_cura(self):
        # mismo criterio que `grep -n -A2 HARBOR`: la cura a lo sumo 2 lineas despues
        lineas = self.texto.splitlines()
        i = next(k for k, l in enumerate(lineas) if "HARBOR_USER" in l)
        self.assertIn("company-repo-alta", "\n".join(lineas[i:i + 3]))


class TestAvisoReutilizable(unittest.TestCase):
    def test_aviso_rc3_nombra_la_cura(self):
        lineas = [l for l in REUSABLE.read_text(encoding="utf-8").splitlines()
                  if "sin HARBOR_USER" in l and "::warning::" in l]
        self.assertEqual(len(lineas), 1)
        self.assertIn("company-repo-alta", lineas[0])


class TestRunbooks(unittest.TestCase):
    def test_runbook_pr_review_reparte_los_juegos(self):
        texto = RUNBOOK.read_text(encoding="utf-8")
        bloque = _bloque(texto, "Secretos por repo", "Tests:")
        self.assertIn("review-distribute-secrets.sh", bloque)
        self.assertIn("company-repo-alta", bloque)
        self.assertIn("HARBOR", bloque)

    def test_standard_required_secrets_nombra_las_dos_herramientas(self):
        texto = ESTANDAR.read_text(encoding="utf-8")
        i = texto.index("## Required Secrets")
        j = texto.index("## ", i + len("## Required Secrets"))
        bloque = texto[i:j]
        self.assertIn("HARBOR_USER", bloque)
        self.assertIn("company-repo-alta", bloque)


if __name__ == "__main__":
    unittest.main()
