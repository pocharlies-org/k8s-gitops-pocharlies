"""INFRA-2080: los runners fijos de sauvage no se recrean por job y no escriben
en su HDD. Aqui lo que romperia eso, o abriria la clave de la App a un job."""

import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "runners-fijos"


def deployment(fichero):
    return yaml.safe_load((DIR / fichero).read_text(encoding="utf-8"))


def arc_values(name):
    for app in yaml.safe_load_all((ROOT / "infra/arc.yaml").read_text(encoding="utf-8")):
        if app and app["metadata"]["name"] == name:
            return app["spec"]["source"]["helm"]["valuesObject"]
    raise AssertionError(name)


class RunnersFijosTest(unittest.TestCase):
    PARES = (("ligeros.yaml", "arc-k8s-sauvage"), ("docker.yaml", "arc-k8s-sauvage-docker"))

    def test_todo_emptydir_va_en_ram(self):
        for fichero, _ in self.PARES:
            for v in deployment(fichero)["spec"]["template"]["spec"]["volumes"]:
                if "emptyDir" in v:
                    with self.subTest(fichero=fichero, volumen=v["name"]):
                        self.assertEqual(v["emptyDir"].get("medium"), "Memory")

    def test_solo_registro_ve_la_clave_de_la_app(self):
        for fichero, _ in self.PARES:
            spec = deployment(fichero)["spec"]["template"]["spec"]
            con_clave = [
                c["name"]
                for c in spec.get("initContainers", []) + spec["containers"]
                if any(m["name"] == "app" for m in c.get("volumeMounts", []))
            ]
            self.assertEqual(con_clave, ["registro"])
            self.assertIs(spec["automountServiceAccountToken"], False)
            self.assertFalse(spec.get("shareProcessNamespace", False))

    def test_mismas_imagenes_que_arc(self):
        for fichero, pool in self.PARES:
            ours = deployment(fichero)["spec"]["template"]["spec"]
            arc = arc_values(pool)["template"]["spec"]
            self.assertEqual({c["image"] for c in ours["containers"]}, {arc["containers"][0]["image"]})
            self.assertEqual(
                [c["image"] for c in ours.get("initContainers", [])],
                [c["image"] for c in arc.get("initContainers", [])],
            )

    def test_hook_de_forks(self):
        for fichero, _ in self.PARES:
            runner = deployment(fichero)["spec"]["template"]["spec"]["containers"][0]
            self.assertIn(
                {"name": "ACTIONS_RUNNER_HOOK_JOB_STARTED", "value": "/opt/arc-hook-fork/job-started.sh"},
                runner["env"],
            )
            self.assertIn(
                {"name": "hook-fork", "mountPath": "/opt/arc-hook-fork", "readOnly": True},
                runner["volumeMounts"],
            )

    def test_el_total_de_plazas_no_cambia(self):
        for (fichero, pool), total in zip(self.PARES, (12, 12)):
            fijas = deployment(fichero)["spec"]["replicas"]
            self.assertEqual(fijas + arc_values(pool)["maxRunners"], total, pool)


if __name__ == "__main__":
    unittest.main()
