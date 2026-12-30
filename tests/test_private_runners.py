"""INFRA-2089: un repo privado de la org no pide runners de GitHub.

Run: python3 -m unittest tests/test_private_runners.py
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "private_runners.py"


def guard(job: str, env: str = "self-hosted") -> int:
    with tempfile.TemporaryDirectory() as workflows:
        Path(workflows, "ci.yml").write_text(f"jobs:\n  t:\n    {job}\n", encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(SCRIPT), workflows], env={**os.environ, "RUNNER_ENV": env}, capture_output=True
        ).returncode


class PrivateRunnersTest(unittest.TestCase):
    def test_github_runners_fail(self) -> None:
        self.assertEqual(guard("runs-on: ubuntu-latest"), 1)
        self.assertEqual(guard("runner: ubuntu-24.04"), 1)
        self.assertEqual(guard("runs-on: arc-k8s", env="github-hosted"), 1)
        self.assertEqual(guard("runs-on: ubuntu-slim"), 1)
        self.assertEqual(guard("with: { runner: ubuntu-latest }"), 1)
        self.assertEqual(guard("u: { runs-on: ubuntu-latest }"), 1)
        self.assertEqual(guard("runs-on:\n      - ubuntu-latest"), 1)
        self.assertEqual(guard("runs-on:\n    - ubuntu-latest"), 1)
        self.assertEqual(guard("runs-on:\n      labels: ubuntu-latest"), 1)

    def test_arc_and_comments_pass(self) -> None:
        self.assertEqual(guard("# runs-on: ubuntu-latest"), 0)
        self.assertEqual(guard("runs-on: arc-k8s"), 0)
        self.assertEqual(guard("runs-on:\n      - arc-k8s\n    env:\n      IMAGE: ubuntu-24.04"), 0)

    def test_house_rule_requires_the_guard(self) -> None:
        cases = {
            "uses: ./.duplicados-framework/.github/actions/duplicados": ("run: true", "does not run the private-repo runner guard"),
            "default: arc-k8s": ("default: ubuntu-latest", "hard-codes a GitHub-hosted runner"),
        }
        for old, (new, message) in cases.items():
            with tempfile.TemporaryDirectory() as copy:
                for part in (".github", "scripts"):
                    shutil.copytree(ROOT / part, Path(copy, part))
                target = Path(copy, ".github/workflows/reusable-duplicados.yml")
                target.write_text(target.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
                result = subprocess.run(
                    [sys.executable, str(Path(copy, "scripts/check-workflow-pins.py"))], capture_output=True, text=True
                )
                self.assertIn(message, result.stderr)


if __name__ == "__main__":
    unittest.main()
