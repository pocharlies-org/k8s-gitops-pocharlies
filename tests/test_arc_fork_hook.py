"""INFRA-1994: todo scale set de organizacion monta el hook que mata el job de un PR de fork.

El script vive en k8s-infra-pocharlies/platform/arc/hook-fork.yaml (ConfigMap arc-hook-fork). Un scale
set de organizacion atiende repos publicos, asi que uno nuevo sin el hook ejecutaria PRs de fork.
"""

import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
ORG_URL = "https://github.com/pocharlies-org"


def _org_scale_sets():
    for app in yaml.safe_load_all((ROOT / "infra/arc.yaml").read_text()):
        if not app or app["spec"]["source"].get("chart") != "gha-runner-scale-set":
            continue
        values = yaml.safe_load(app["spec"]["source"]["helm"]["values"])
        if values["githubConfigUrl"].rstrip("/") == ORG_URL:
            yield app["metadata"]["name"], values["template"]["spec"]


class ArcForkHookTest(unittest.TestCase):
    def test_every_org_scale_set_mounts_the_hook(self) -> None:
        pools = dict(_org_scale_sets())
        self.assertIn("arc-k8s", pools)
        for name, spec in pools.items():
            with self.subTest(pool=name):
                runner = next(c for c in spec["containers"] if c["name"] == "runner")
                self.assertIn(
                    {"name": "ACTIONS_RUNNER_HOOK_JOB_STARTED", "value": "/opt/arc-hook-fork/job-started.sh"},
                    runner.get("env", []),
                )
                self.assertIn(
                    {"name": "hook-fork", "mountPath": "/opt/arc-hook-fork", "readOnly": True},
                    runner.get("volumeMounts", []),
                )
                self.assertIn({"name": "hook-fork", "configMap": {"name": "arc-hook-fork"}}, spec.get("volumes", []))


if __name__ == "__main__":
    unittest.main()
