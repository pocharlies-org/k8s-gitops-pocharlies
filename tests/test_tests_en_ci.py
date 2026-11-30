"""Tests for scripts/tests_en_ci.py: un test que toca la PR y no ejecuta ningún job de CI falla (INFRA-1654).

Run: python3 -m unittest tests/test_tests_en_ci.py

Cada caso monta un git temporal real (base y cabeza) y corre el script como lo hace el reusable. Los casos que pasan
llevan su prueba de no-vacuidad: el mismo árbol con el workflow que no lo cubre SÍ falla.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "tests_en_ci.py"

LISTA_A_MANO = "      - run: python -m pytest -q tests/test_a.py tests/test_b.py tests/test_c.py\n"
DESCUBRE = "      - run: python -m pytest -q -n 2 tests/\n"


def workflow(*pasos: str) -> str:
    return "name: CI\non: pull_request\njobs:\n  t:\n    runs-on: arc-k8s\n    steps:\n" + "".join(pasos)


class Repo:
    def __init__(self, raiz: Path):
        self.raiz = raiz
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@t")
        self.git("config", "user.name", "t")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.raiz, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, ficheros: dict[str, str]) -> str:
        for ruta, texto in ficheros.items():
            (self.raiz / ruta).parent.mkdir(parents=True, exist_ok=True)
            (self.raiz / ruta).write_text(texto)
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "c")
        return self.git("rev-parse", "HEAD")


class TestsEnCi(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Repo(Path(self.tmp.name))
        self.base = self.repo.commit({"tests/test_a.py": "", "tests/test_b.py": "", "tests/test_c.py": ""})

    def tearDown(self):
        self.tmp.cleanup()

    def correr(self, head: str, *extra: str, base: str | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), "--base", self.base if base is None else base,
                               "--head", head, "--workdir", str(self.repo.raiz), *extra],
                              capture_output=True, text=True)

    def test_test_nuevo_fuera_de_la_lista_a_mano_falla(self):
        self.base = self.repo.commit({".github/workflows/ci.yml": workflow(LISTA_A_MANO)})
        head = self.repo.commit({"tests/test_nuevo.py": ""})
        r = self.correr(head)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("tests/test_nuevo.py: ningún job de CI lo ejecuta", r.stdout)

    def test_test_nuevo_bajo_un_directorio_que_descubre_pasa(self):
        self.base = self.repo.commit({".github/workflows/ci.yml": workflow(DESCUBRE)})
        head = self.repo.commit({"tests/test_nuevo.py": ""})
        self.assertEqual(self.correr(head).returncode, 0)
        # No-vacuidad: si el runner apunta a otro directorio, el mismo test falla.
        otro = self.repo.commit({".github/workflows/ci.yml": workflow("      - run: pytest -q otros/\n")})
        self.assertEqual(self.correr(otro).returncode, 1)

    def test_lista_a_mano_solo_cuenta_si_la_pr_toca_el_workflow(self):
        self.base = self.repo.commit({".github/workflows/ci.yml": workflow(LISTA_A_MANO)})
        self.assertEqual(self.correr(self.repo.commit({"README.md": "x"})).returncode, 0)
        tocado = self.repo.commit({".github/workflows/ci.yml": workflow(LISTA_A_MANO, "      - run: echo hola\n")})
        r = self.correr(tocado)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("lista de tests a mano", r.stdout)

    def test_runner_sin_rutas_descubre_solo(self):
        self.base = self.repo.commit({".github/workflows/ci.yml": workflow("      - run: python3 -m pytest -q\n")})
        self.assertEqual(self.correr(self.repo.commit({"pkg/test_x.py": ""})).returncode, 0)

    def test_mencionar_pytest_sin_ejecutarlo_no_cubre(self):
        pasos = "      - name: Install deps + pytest\n        run: python -m pip install pytest==8.4.1\n"
        self.base = self.repo.commit({".github/workflows/ci.yml": workflow(pasos, "      # pytest tests/\n")})
        self.assertEqual(self.correr(self.repo.commit({"tests/test_nuevo.py": ""})).returncode, 1)

    def test_un_runner_no_cubre_otro_lenguaje(self):
        self.base = self.repo.commit({".github/workflows/ci.yml": workflow(DESCUBRE)})
        head = self.repo.commit({"tests/ui/x.test.mjs": ""})
        self.assertEqual(self.correr(head).returncode, 1)

    def test_arnes_por_patron_y_script_que_descubre_su_directorio(self):
        patron = ("--patrones", "tests/ui/*-harness.mjs")
        self.base = self.repo.commit({".github/workflows/ci.yml": workflow(DESCUBRE)})
        head = self.repo.commit({"tests/ui/run-all.mjs": "", "tests/ui/login-harness.mjs": ""})
        r = self.correr(head, *patron)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("tests/ui/login-harness.mjs", r.stdout)
        con_runner = self.repo.commit({".github/workflows/ci.yml": workflow(
            DESCUBRE, "      - run: node tests/ui/run-all.mjs --trozo=${{ strategy.job-index }}/3\n")})
        self.assertEqual(self.correr(con_runner, *patron).returncode, 0)

    def test_excluir_exige_motivo_y_sale_en_el_informe(self):
        self.base = self.repo.commit({".github/workflows/ci.yml": workflow(DESCUBRE)})
        head = self.repo.commit({"e2e/vivo.spec.ts": ""})
        self.assertEqual(self.correr(head, "--excluir", "e2e/*").returncode, 2)
        r = self.correr(head, "--excluir", "e2e/*", "--motivo", "va contra producción")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("va contra producción", r.stdout)
        self.assertIn("e2e/vivo.spec.ts", r.stdout)

    def test_base_vacia_revisa_todo_el_arbol(self):
        head = self.repo.commit({".github/workflows/ci.yml": workflow(LISTA_A_MANO), "tests/test_d.py": ""})
        r = self.correr(head, base="")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("tests/test_d.py", r.stdout)
        self.assertIn("lista de tests a mano", r.stdout)

    def test_sha_invalido_es_uso_invalido(self):
        self.assertEqual(self.correr("main").returncode, 2)


if __name__ == "__main__":
    unittest.main()
