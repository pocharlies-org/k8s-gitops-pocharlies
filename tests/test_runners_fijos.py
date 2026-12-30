"""INFRA-2080: los runners fijos de sauvage no se recrean por job y no escriben
en su HDD. Aqui lo que romperia eso, o abriria la clave de la App a un job."""

import os
import re
import subprocess
import tempfile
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

    def test_statefulset_y_arc_a_cero(self):
        # Un Deployment crea el pod nuevo con el viejo aun en su job: dos tandas en RAM.
        for fichero, pool in self.PARES:
            self.assertEqual(deployment(fichero)["kind"], "StatefulSet")
            self.assertEqual(arc_values(pool)["maxRunners"], 0, pool)

    def test_con_poca_ram_ceden_antes_las_ultimas_plazas(self):
        guion = (DIR / "bucle.sh").read_text(encoding="utf-8")
        trozo = guion[guion.index('MEMINFO="') : guion.index("avisado=\n")]
        umbral = dict(re.findall(r'^(COGE|VUELVE|CORTA)="(\d+ \d+)"', trozo, re.M))
        self.assertEqual(set(umbral), {"COGE", "VUELVE", "CORTA"})

        def hay(gib, plaza, cual):
            with tempfile.NamedTemporaryFile("w", suffix="meminfo") as f:
                f.write(f"MemTotal: 131853520 kB\nMemAvailable:   {gib * 1048576} kB\n")
                f.flush()
                env = {**os.environ, "MEMINFO": f.name, "HOSTNAME": f"runner-fijo-docker-{plaza}"}
                return subprocess.run(["bash", "-c", f"{trozo}\nhay ${cual}"], env=env, check=False).returncode == 0

        def plazas(gib, cual):
            return sum(hay(gib, p, cual) for p in range(16))

        self.assertEqual([plazas(g, "COGE") for g in (60, 35, 27, 20, 19)], [16, 16, 8, 1, 0])
        self.assertEqual([plazas(g, "CORTA") for g in (19, 13, 9)], [16, 6, 0])
        for p in (0, 15):  # vuelve con mas RAM de la que hace falta para seguir: no oscila
            self.assertFalse(hay(22 + p, p, "VUELVE"))
            self.assertTrue(hay(22 + p, p, "COGE"))


if __name__ == "__main__":
    unittest.main()
