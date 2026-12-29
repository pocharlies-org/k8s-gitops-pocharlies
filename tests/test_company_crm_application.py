"""INFRA-1793: company-crm pasa a automated y el Job de import no se re-suspende por selfHeal."""
from pathlib import Path
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]


class CompanyCrmApplicationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.application = yaml.safe_load(
            (ROOT / "apps/company-crm.yaml").read_text(encoding="utf-8")
        )

    def test_application_is_automated_selfheal_without_prune(self) -> None:
        # App normal sin generators con hash: selfHeal sin prune (ARCHITECTURE.md §5).
        policy = self.application["spec"]["syncPolicy"]
        self.assertIs(policy["automated"]["selfHeal"], True)
        self.assertIs(policy["automated"]["prune"], False)
        self.assertIn("CreateNamespace=true", policy["syncOptions"])
        self.assertIn("ServerSideApply=true", policy["syncOptions"])

    def test_root_kustomization_includes_application(self) -> None:
        root = yaml.safe_load((ROOT / "kustomization.yaml").read_text(encoding="utf-8"))
        self.assertIn("apps/company-crm.yaml", root["resources"])

    def test_import_job_suspend_ignore_comes_from_the_root_patch(self) -> None:
        # El parche general reemplaza spec.ignoreDifferences; la entrada va en un parche por app.
        self.assertNotIn("ignoreDifferences", self.application["spec"])
        root = yaml.safe_load((ROOT / "kustomization.yaml").read_text(encoding="utf-8"))
        patches = [
            yaml.safe_load(p["patch"])
            for p in root["patches"]
            if p["target"].get("name") == "company-crm"
        ]
        self.assertEqual(len(patches), 1)
        self.assertEqual(
            [op["value"] for op in patches[0] if op["path"] == "/spec/ignoreDifferences/-"],
            [
                {
                    "group": "batch",
                    "kind": "Job",
                    "name": "company-crm-import",
                    "namespace": "company-crm",
                    "jsonPointers": ["/spec/suspend"],
                }
            ],
        )


if __name__ == "__main__":
    unittest.main()
