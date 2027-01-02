"""INFRA-1978: estas Applications van en su propio AppProject, atado a su repo y su namespace."""
import pathlib
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent


# Los tipos namespaced que cada repo usa hoy; ampliarlo es una decisión revisada.
BASE = {"Service", "apps/Deployment", "batch/Job", "external-secrets.io/ExternalSecret",
        "networking.k8s.io/NetworkPolicy",
        "apps/ReplicaSet", "Pod"}  # hijos: sin ellos no salen en el árbol de ArgoCD
KINDS = {
    "dgx-messages": BASE | {"ConfigMap", "ServiceAccount", "traefik.io/IngressRoute",
                            "policy/PodDisruptionBudget"},  # MSG-99: dos copias
    "company-crm": BASE,
}


def _load(rel: str) -> dict:
    return yaml.safe_load((ROOT / rel).read_text())


class AppProjectPorApp(unittest.TestCase):
    def test_app_atada_a_su_repo_y_namespace(self) -> None:
        listed = _load("kustomization.yaml")["resources"]
        for name, kinds in KINDS.items():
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
                self.assertEqual(
                    {f"{r['group']}/{r['kind']}".lstrip("/") for r in spec["namespaceResourceWhitelist"]}, kinds)


if __name__ == "__main__":
    unittest.main()
