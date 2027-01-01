"""INFRA-1922: cada Application (menos `root`) en su AppProject, acotado a su repo y sus recursos."""
import pathlib
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _docs(rel):
    return [d for d in yaml.safe_load_all((ROOT / rel).read_text()) if d]


def _load(rel):
    return yaml.safe_load((ROOT / rel).read_text())


def _apps():
    out = {}
    listed = set(_load("kustomization.yaml")["resources"])
    for p in list((ROOT / "apps").glob("*.yaml")) + list((ROOT / "apps-disabled").glob("*.yaml")):
        if p.relative_to(ROOT).as_posix() not in listed:
            continue
        for d in yaml.safe_load_all(p.read_text()):
            if isinstance(d, dict) and d.get("kind") == "Application":
                out[d["metadata"]["name"]] = (p.relative_to(ROOT).as_posix(), d)
    return out


def _projects():
    return {p.stem.removeprefix("appproject-"): (p.relative_to(ROOT).as_posix(), _load(p.relative_to(ROOT).as_posix()))
            for p in (ROOT / "infra").glob("appproject-*.yaml")}


class AppProjectPorAplicacion(unittest.TestCase):
    def test_cada_app_menos_root_en_su_proyecto_declarado(self):
        listed = _load("kustomization.yaml")["resources"]
        apps, proyectos = _apps(), _projects()
        root = next(d for d in yaml.safe_load_all((ROOT / "bootstrap/app-of-apps.yaml").read_text())
                    if isinstance(d, dict) and d.get("kind") == "Application")
        self.assertEqual(root["metadata"]["name"], "root")
        self.assertEqual(root["spec"]["project"], "default",
                         "default queda solo para root (instala charts con CRD y webhooks)")
        for name, (path, app) in sorted(apps.items()):
            with self.subTest(name):
                self.assertEqual(app["spec"]["project"], name, path)
                pf = f"infra/appproject-{name}.yaml"
                self.assertIn(pf, listed)
                self.assertIn(name, proyectos)
                proj = proyectos[name][1]
                self.assertEqual(proj["metadata"]["name"], name)
                self.assertEqual(proj["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"], "-1")
                spec = proj["spec"]
                sources = app["spec"].get("sources") or ([app["spec"]["source"]] if app["spec"].get("source") else [])
                self.assertEqual(set(spec["sourceRepos"]), {s["repoURL"] for s in sources})
                for d in spec["destinations"]:
                    self.assertNotEqual(d["namespace"], "*")
                for w in spec["clusterResourceWhitelist"] + spec["namespaceResourceWhitelist"]:
                    self.assertNotEqual(w["kind"], "*")
                    self.assertNotEqual(w["group"], "*")

    def test_litellm_canary_con_sus_limites_exactos(self):
        spec = _projects()["litellm-canary"][1]["spec"]
        self.assertEqual(spec["sourceRepos"], ["https://github.com/pocharlies-org/k8s-litellm-pocharlies"])
        self.assertEqual(spec["destinations"], [{"server": "https://kubernetes.default.svc", "namespace": "litellm"}])
        self.assertEqual(spec["clusterResourceWhitelist"], [])
        self.assertEqual({(r["group"], r["kind"]) for r in spec["namespaceResourceWhitelist"]},
                         {("", "ConfigMap"), ("", "Service"), ("apps", "Deployment")})

    def test_litellm_sin_priorityclass_ni_rbac_fuera_de_su_namespace(self):
        spec = _projects()["litellm"][1]["spec"]
        self.assertEqual(spec["destinations"], [{"server": "https://kubernetes.default.svc", "namespace": "litellm"}])
        self.assertEqual(spec["clusterResourceWhitelist"], [{"group": "", "kind": "Namespace", "name": "litellm"}])
        kinds = {(r["group"], r["kind"]) for r in spec["namespaceResourceWhitelist"]}
        self.assertIn(("rbac.authorization.k8s.io", "Role"), kinds)
        self.assertIn(("rbac.authorization.k8s.io", "RoleBinding"), kinds)

    def test_cluster_manifests_de_litellm_en_k8s_gitops(self):
        pc = _load("cluster/litellm/priorityclass-litellm-casa.yaml")
        self.assertEqual((pc["kind"], pc["metadata"]["name"]), ("PriorityClass", "litellm-casa"))
        self.assertEqual(pc["value"], 1000000)
        self.assertEqual(pc["preemptionPolicy"], "Never")
        rbac = [d for d in _docs("cluster/litellm/rbac-watchdog.yaml")]
        self.assertEqual(sorted((d["kind"], d["metadata"]["name"], d["metadata"]["namespace"]) for d in rbac), [
            ("Role", "litellm-watchdog-perfil", "comfyui"),
            ("Role", "litellm-watchdog-residente", "llm"),
            ("RoleBinding", "litellm-watchdog-perfil", "comfyui"),
            ("RoleBinding", "litellm-watchdog-residente", "llm")])
        role = next(d for d in rbac if d["kind"] == "Role" and d["metadata"]["name"] == "litellm-watchdog-residente")
        (regla,) = role["rules"]
        self.assertEqual(regla["verbs"], ["get"])
        self.assertEqual(regla["resourceNames"], ["ds41f-tp3-rank0", "ds41f-exl3-rank0"])

    def test_canario_con_sus_propios_secretos_y_politica_de_lista_blanca(self):
        es = {d["metadata"]["name"]: d for d in _docs("cluster/litellm/externalsecrets-canario.yaml")}
        self.assertEqual(set(es), {"litellm-canary-secrets", "litellm-canary-postgres-creds"})
        self.assertEqual({d["secretKey"] for d in es["litellm-canary-secrets"]["spec"]["data"]},
                         {"LITELLM_MASTER_KEY", "OPENROUTER_API_KEY", "CLOUDBLUE_LITELLM_KEY"})
        self.assertEqual({d["secretKey"] for d in es["litellm-canary-postgres-creds"]["spec"]["data"]},
                         {"username", "password"})
        pol = _load("cluster/litellm/policy-secretos-canario.yaml")
        self.assertEqual((pol["kind"], pol["metadata"]["name"]), ("ClusterPolicy", "litellm-canary-secretos"))
        expr = " ".join(e["expression"] for e in pol["spec"]["rules"][0]["validate"]["cel"]["expressions"])
        self.assertIn("litellm-canary-secrets", expr + str(pol["spec"]["rules"][0]["validate"]["cel"]["variables"]))

    def test_observabilidad_ya_no_declara_applications(self):
        """Las 9 Applications de k8s-observability están declaradas en k8s-gitops."""
        for name in ("alloy", "aurora", "aurora-kubectl-agent", "blackbox-exporter", "blackbox-exporter-casa",
                     "blackbox-exporter-sauvage", "keep", "loki", "vm"):
            self.assertIn(name, _apps(), name)

    def test_chart_keep_fijado_a_la_version_que_prueba_observabilidad(self):
        app = _apps()["keep"][1]
        chart = next(s for s in app["spec"]["sources"] if s.get("chart") == "keep")
        self.assertEqual(str(chart["targetRevision"]), "0.1.96",
                         "si cambia, actualiza CHART_APPVERSION en k8s-observability-pocharlies/tests/test_keep_async_ingest.py")


if __name__ == "__main__":
    unittest.main()
