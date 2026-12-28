"""INFRA-1996: los jobs ligeros de los reusables van a `arc-k8s-sauvage` (solo sauvage, INFRA-2296) aunque el llamador pida `arc-k8s` o `arc-k8s-light`;
los pesados (app, docker, PR-Agent) se quedan donde diga `runner`."""

from pathlib import Path
import unittest

import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"
LIGHT = "${{ (inputs.runner == 'arc-k8s' || inputs.runner == 'arc-k8s-light') && 'arc-k8s-sauvage' || inputs.runner }}"
HEAVY = "${{ inputs.runner }}"
# INFRA-2089: con `runner: ubuntu-*`, lo que usa LAN o secretos sigue en ARC.
CI_DOCKER = "${{ github.repository_owner == 'pocharlies-org' && startsWith(inputs.runner, 'ubuntu-') && 'arc-k8s' || inputs.runner }}"
CI_NOTIFY = ("${{ (inputs.runner == 'arc-k8s' || inputs.runner == 'arc-k8s-light' || (github.repository_owner == 'pocharlies-org' && "
             "startsWith(inputs.runner, 'ubuntu-'))) && 'arc-k8s-sauvage' || inputs.runner }}")


def runs_on(name: str) -> dict:
    jobs = yaml.safe_load((WORKFLOWS / f"reusable-{name}.yml").read_text(encoding="utf-8"))["jobs"]
    return {job: spec["runs-on"] for job, spec in jobs.items()}


class ReusableRunnerTest(unittest.TestCase):
    def test_light_and_heavy_jobs(self) -> None:
        expected = {
            "pr-review": {"revisar_pr_agent": HEAVY, "revisar_pr_juez": LIGHT, "evaluar_juez": LIGHT,
                          "motor_invalido": LIGHT, "avisar": LIGHT},
            "ci": {"app": HEAVY, "docker": CI_DOCKER, "manifests": LIGHT, "contracts": LIGHT, "notify": CI_NOTIFY},
            "duplicados": {"duplicados": LIGHT},
            "manifest-release": {"publish": LIGHT, "notify": LIGHT},
            "tests-en-ci": {"tests-en-ci": LIGHT},
            "alibaba-key-guard": {"alibaba-key-guard": LIGHT},
        }
        for name, jobs in expected.items():
            self.assertEqual(runs_on(name), jobs, name)

    def test_notify_skips_cancelled_runs(self) -> None:
        # INFRA-2097: run cancelado, sin aviso; job fallido o con el plazo agotado (`cancelled`), con aviso.
        jobs = yaml.safe_load((WORKFLOWS / "reusable-ci.yml").read_text(encoding="utf-8"))["jobs"]
        condition = jobs["notify"]["if"]
        self.assertTrue(condition.startswith("${{ !cancelled() && ("), condition)
        for job in jobs["notify"]["needs"]:
            for result in ("failure", "cancelled"):
                self.assertIn(f"needs.{job}.result == '{result}'", condition)


if __name__ == "__main__":
    unittest.main()
