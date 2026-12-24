"""INFRA-1978: estas Applications van en su propio AppProject, atado a su repo y su namespace."""
import pathlib
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _load(rel: str) -> dict:
    return yaml.safe_load((ROOT / rel).read_text())


class AppProjectPorApp(unittest.TestCase):
    def test_app_atada_a_su_repo_y_namespace(self) -> None:
        listed = _load("kustomization.yaml")["resources"]
        for name in ("dgx-messages", "company-crm"):
            with self.subTest(name):
                app = _load(f"apps/{name}.yaml")["spec"]
                project_file = f"infra/appproject-{name}.yaml"
                project = _load(project_file)
                self.assertIn(project_file, listed)
                self.assertEqual(app["project"], project["metadata"]["name"])
                spec = project["spec"]
                namespace = app["destination"]["namespace"]
                self.assertEqual(spec["sourceRepos"], [app["source"]["repoURL"]])
                self.assertEqual(spec["destinations"], [app["destination"]])
                self.assertEqual(spec["clusterResourceWhitelist"],
                                 [{"group": "", "kind": "Namespace", "name": namespace}])


if __name__ == "__main__":
    unittest.main()
