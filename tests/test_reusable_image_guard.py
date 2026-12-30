"""Tests de reusable-image-guard.yml: la superficie de llamada del guard (INFRA-536 C4).

Run: python3 -m unittest tests.test_reusable_image_guard
Sin red: se lee el YAML del tronco. La lógica de decisión del guard vive en
`scripts/image-guard.py` y se prueba en `tests/test_image_guard.py`; el pinchado de
`uses:` y la no interpolación de `${{ inputs. }}` en `run:` ya los exige
`scripts/check-workflow-pins.py` en CI. Lo que fija este archivo es lo que consume
quien llama al reusable y qa verificó a mano al cerrar la épica (grep de
`workflow_call` sobre el fichero del tronco):

- está declarado como `workflow_call` (C4: guard callable);
- `imagen` es la única entrada obligatoria y las actuales siguen existiendo con su
  default (la superficie es aditiva: un nombre o un default no desaparece);
- el job se llama `image-guard` (el nombre del check que ven los consumidores);
- `HARBOR_USER`/`HARBOR_PASSWORD` están declarados como secretos opcionales del
  `workflow_call` (INFRA-1363: sin declaración se resuelven vacíos y crane no
  puede medir imágenes privadas de Harbor);
- hadolint y crane se invocan como imagen fijada por digest: `check-workflow-pins.py`
  solo alcanza los `uses:`, no los `docker run` del runner arc-k8s, que no las trae;
- hadolint solo falla con errores (`--failure-threshold error`): un warning no
  tumba el guard (Orca 4749, DL4006 en dgx-infra#3197).
"""

from __future__ import annotations

import unittest
from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "reusable-image-guard.yml"
TEXTO = WORKFLOW.read_text(encoding="utf-8")
CUERPO = yaml.safe_load(TEXTO)
JOBS = CUERPO["jobs"]
ENTRADAS = CUERPO[True]["workflow_call"]["inputs"]


class TestEsLlamable(unittest.TestCase):
    def test_declarado_como_workflow_call(self):
        # El criterio C4: un reusable que pierde `workflow_call` deja de ser callable
        # y los consumidores fallan al usarlo. Es el grep que qa midió a mano.
        self.assertIn("workflow_call", CUERPO[True])

    def test_el_job_existe_con_nombre_de_check_estable(self):
        self.assertIn("image-guard", JOBS)
        self.assertEqual(JOBS["image-guard"]["name"], "image-guard")


class TestSuperficieDeEntradas(unittest.TestCase):
    """Las entradas actuales no cambian de nombre ni de obligatoriedad; solo se suma."""

    def test_imagen_es_la_unica_entrada_obligatoria(self):
        requeridas = [n for n, e in ENTRADAS.items() if e.get("required")]
        self.assertEqual(requeridas, ["imagen"])

    def test_entradas_actuales_intactas_con_su_default(self):
        for nombre in ("runner", "dockerfile", "baseline", "modo", "tope",
                       "crecimiento", "plataforma", "nombre", "framework_sha"):
            self.assertIn(nombre, ENTRADAS, f"entrada {nombre} eliminada o renombrada")
            self.assertFalse(ENTRADAS[nombre].get("required", False),
                             f"{nombre} pasó a ser obligatoria")
            self.assertIn("default", ENTRADAS[nombre], f"{nombre} perdió su default")

    def test_defaults_del_plan(self):
        self.assertEqual(ENTRADAS["modo"]["default"], "bloquear")
        self.assertEqual(ENTRADAS["crecimiento"]["default"], 20)
        self.assertEqual(ENTRADAS["tope"]["default"], 0)
        self.assertEqual(ENTRADAS["plataforma"]["default"], "linux/amd64")


class TestSecretosDeRegistry(unittest.TestCase):
    """Credenciales del registry (INFRA-1363): declaradas y opcionales.

    En un workflow llamado, un secreto no declarado se resuelve vacío (SC-2685):
    sin esta declaración el consumidor no puede pasar HARBOR_USER/HARBOR_PASSWORD
    y crane muere en UNAUTHORIZED al medir una imagen privada de Harbor
    (run 43674488640 de skirmshop-labels). Opcionales: la superficie sigue
    siendo aditiva — un consumidor sin secretos mide anónimo como antes.
    """

    def test_secretos_harbor_declarados_y_opcionales(self):
        secretos = CUERPO[True]["workflow_call"].get("secrets", {})
        for nombre in ("HARBOR_USER", "HARBOR_PASSWORD"):
            self.assertIn(nombre, secretos, f"secreto {nombre} no declarado: se resuelve vacío")
            self.assertFalse(secretos[nombre].get("required", False),
                             f"{nombre} pasó a ser obligatorio")


class TestHerramientasFijadasPorDigest(unittest.TestCase):
    """`docker run` del runner arc-k8s: las dos imágenes, fijadas por digest.

    `check-workflow-pins.py` pincha los `uses:`; estos `docker run` no los alcanza
    y el runner no trae hadolint ni crane (skill ci-runners-arc).
    """

    def test_hadolint_fijada_por_digest(self):
        self.assertRegex(TEXTO, r"hadolint/hadolint@sha256:[0-9a-f]{64}")
        self.assertNotIn("hadolint/hadolint:", TEXTO)  # ningún tag mutable

    def test_hadolint_solo_falla_con_errores(self):
        # Sin `--failure-threshold error` hadolint sale 1 con cualquier hallazgo,
        # también un warning: DL4006 (dgx-infra#3197, run 52401710097) tumbó
        # image-guard. Los errores y el tope de tamaño siguen bloqueando.
        self.assertRegex(TEXTO, r"/bin/hadolint --failure-threshold error - < \"\$DOCKERFILE\"")

    def test_crane_fijado_por_digest(self):
        self.assertRegex(TEXTO, r"go-containerregistry/crane@sha256:[0-9a-f]{64}")
        self.assertNotIn("go-containerregistry/crane:", TEXTO)

    def test_crane_recibe_la_config_de_login(self):
        # Medido en skirmshop-labels#274: con el login hecho en el runner, crane
        # seguía anónimo porque el daemon DinD del sidecar no ve ni el $HOME del
        # runner ni $RUNNER_TEMP (runner ARC: workspace=/github/workspace,
        # runner_temp=/github/runner_temp; solo el workspace se comparte). La
        # config tiene que llegar al contenedor por DOCKER_CONFIG montado bajo
        # GITHUB_WORKSPACE.
        self.assertIn("DOCKER_CONFIG", TEXTO)
        self.assertIn("$GITHUB_WORKSPACE/docker-config", TEXTO)
        # La CLI escribe config.json 0600 y crane corre como nonroot: sin chmod
        # el montaje no es legible por el contenedor (medido con job de
        # diagnóstico en skirmshop-labels#274).
        self.assertIn("chmod a+rX", TEXTO)


if __name__ == "__main__":
    unittest.main()
