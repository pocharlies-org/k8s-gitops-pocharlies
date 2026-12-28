"""INFRA-2055: Dependabot lee infra/arc.yaml con Ruby, donde un escalar `:8080`
sin comillas es un simbolo y descarta el fichero entero sin avisar."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ArcYamlDependabotTest(unittest.TestCase):
    def test_sin_escalares_que_ruby_lea_como_simbolo(self):
        text = (ROOT / "infra/arc.yaml").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"(?m)^\s*(?:- )?(?:[\w./-]+: |- ):\S.*$", text), [])


if __name__ == "__main__":
    unittest.main()
