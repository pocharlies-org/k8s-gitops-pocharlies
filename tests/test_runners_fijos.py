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
        umbral = dict(
            re.findall(
                r'^(COGE|VUELVE|CORTA|COGE_IO|VUELVE_IO|COGE_CARGA|VUELVE_CARGA)="(\d+ \d+)"',
                trozo,
                re.M,
            )
        )
        self.assertEqual(
            set(umbral),
            {"COGE", "VUELVE", "CORTA", "COGE_IO", "VUELVE_IO", "COGE_CARGA", "VUELVE_CARGA"},
        )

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

    def test_npm_cache_en_ram(self):
        # INFRA-2480: la cache de npm estaba en el overlay (/home/runner/.npm, md3) y
        # actions/setup-node hacia tar de ella en cada job. HOME (/ram/home) es tmpfs.
        for fichero, _ in self.PARES:
            runner = deployment(fichero)["spec"]["template"]["spec"]["containers"][0]
            env = {e["name"]: e.get("value") for e in runner["env"]}
            with self.subTest(fichero=fichero):
                self.assertEqual(env["npm_config_cache"], "/ram/home/.npm")
                self.assertEqual(env["HOME"], "/ram/home")
                self.assertTrue(any(m["mountPath"] == "/ram/home" for m in runner["volumeMounts"]))

    def test_freno_por_io_y_carga_cede_antes_en_las_ultimas_plazas(self):
        guion = (DIR / "bucle.sh").read_text(encoding="utf-8")
        trozo = guion[guion.index('MEMINFO="') : guion.index("avisado=\n")]

        def respira(psi, carga, plaza, cual='respira "$COGE_IO" "$COGE_CARGA"'):
            with tempfile.NamedTemporaryFile("w", suffix="psi") as p, tempfile.NamedTemporaryFile(
                "w", suffix="loadavg"
            ) as c:
                p.write(
                    "some avg10=0.00 avg60=0.00 avg300=0.00 total=0\n"
                    f"full avg10={psi} avg60=0.00 avg300=0.00 total=0\n"
                )
                p.flush()
                c.write(f"{carga} 20.00 20.00 1/1000 12345\n")
                c.flush()
                env = {
                    **os.environ,
                    "MEMINFO": "/dev/null",
                    "PRESION_IO": p.name,
                    "CARGA": c.name,
                    "HOSTNAME": f"runner-fijo-ligero-{plaza}",
                }
                return subprocess.run(["bash", "-c", f"{trozo}\n{cual}"], env=env, check=False).returncode == 0

        # Límites de COGE: plaza 0 psi<=10,0 % y load1<=96,0; plaza 15 psi<=4,0 % y load1<=66,0.
        self.assertTrue(respira("9.9", "95.9", 0))
        self.assertFalse(respira("10.1", "20.0", 0))
        self.assertFalse(respira("0.0", "96.1", 0))
        self.assertTrue(respira("3.9", "65.9", 15))
        self.assertFalse(respira("4.1", "20.0", 15))
        self.assertFalse(respira("0.0", "66.1", 15))
        # Tras pausar se exige VUELVE (más estricto): plaza 0 psi<=6,0 y load1<=70,0.
        for p in (0, 15):
            cual = 'respira "$VUELVE_IO" "$VUELVE_CARGA"'
            self.assertTrue(respira("5.9" if p == 0 else "2.9", f"{70 - p}.0", p, cual))
            self.assertFalse(respira("6.1", "20.0", 0, cual))
            self.assertFalse(respira("0.0", f"{71 - p}.0", p, cual))
            # El umbral de pausa siempre es más permisivo que el de vuelta.
            psi = "9.0" if p == 0 else "3.5"
            self.assertTrue(respira(psi, f"{95 - 30 * (p == 15)}.0", p))
            self.assertFalse(respira(psi, f"{95 - 30 * (p == 15)}.0", p, cual))


if __name__ == "__main__":
    unittest.main()
