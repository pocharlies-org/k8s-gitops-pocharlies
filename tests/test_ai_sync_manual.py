"""DGX-2403 (Dani 21-12): la app `ai` (el residente) solo se sincroniza a mano.

Cada cambio de imagen o args reinicia el residente y borra su caché de prefijos; sin
`automated`, un pin nuevo espera al sync de una persona en vez de aplicarse en horas de uso.
"""
import pathlib
import unittest

import yaml

APP = pathlib.Path(__file__).resolve().parents[1] / "apps" / "ai.yaml"


class AiSyncManualTest(unittest.TestCase):
    def test_ai_no_tiene_sync_automatico(self) -> None:
        app = yaml.safe_load(APP.read_text())
        self.assertEqual(app["metadata"]["name"], "ai")
        self.assertNotIn("automated", app["spec"].get("syncPolicy") or {})


if __name__ == "__main__":
    unittest.main()
