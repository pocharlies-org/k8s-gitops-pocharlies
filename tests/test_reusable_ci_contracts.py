"""INFRA-2317: las reglas de contratos corren en la acción `manifiestos` (job `manifests` y
`comprobaciones`), y en el job `contracts` cuando `manifests` no corre.

Run: python3 -m unittest tests.test_reusable_ci_contracts
Sin red: `curl` y `sha256sum` son de mentira; la «rueda» de PyYAML que entregan es un zip del PyYAML con el que corre el test.
"""
import os
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
JOBS = yaml.safe_load((ROOT / ".github/workflows/reusable-ci.yml").read_text(encoding="utf-8"))["jobs"]
ACCION = yaml.safe_load((ROOT / ".github/actions/manifiestos/action.yml").read_text(encoding="utf-8"))["runs"]["steps"]
NOMBRES = ("Detect CONTRACTS.yaml", "Forbid GitHub runners in private repositories", "Enforce the contract rules")


def paso(job: str, nombre: str) -> dict:
    pasos = ACCION if job == "manifiestos" else JOBS[job]["steps"]
    return next(p for p in pasos if p.get("name") == nombre)


def comun(run: str) -> str:
    """El job trae el comprobador con un checkout; la acción lo lleva consigo. Lo demás tiene que ser igual."""
    run = run.replace('"$GITHUB_ACTION_PATH/../../../scripts/private_runners.py"', ".contracts-checker/scripts/private_runners.py")
    run = run.replace('"$GITHUB_ACTION_PATH/../../../scripts/check-contracts.py"', ".contracts-checker/scripts/check-contracts.py")
    return run.replace("the checker is missing from the action", "the pinned checker could not be fetched")


class ContractStepsTest(unittest.TestCase):
    def test_un_solo_camino_segun_la_entrada(self) -> None:
        self.assertEqual(JOBS["manifests"]["if"], "${{ inputs.run_kustomize }}")
        self.assertEqual(JOBS["contracts"]["if"], "${{ !inputs.run_kustomize }}")
        self.assertEqual(JOBS["manifests"]["steps"][0]["with"]["fetch-depth"], 0)

    def test_los_dos_caminos_hacen_lo_mismo(self) -> None:
        for nombre in NOMBRES:
            accion, contracts = paso("manifiestos", nombre), paso("contracts", nombre)
            self.assertEqual(comun(accion["run"]), comun(contracts["run"]), nombre)
            self.assertEqual(accion.get("env"), contracts.get("env"), nombre)
        for nombre in NOMBRES:
            self.assertIn("!cancelled()", paso("manifiestos", nombre)["if"], nombre)

    def test_un_contrato_roto_pone_en_rojo_los_dos_caminos(self) -> None:
        for job in ("manifiestos", "contracts"):
            for valor, rojo in (("orden.creada", False), ("orden.creada_v2", True)):
                with self.subTest(job=job, valor=valor), tempfile.TemporaryDirectory() as tmp:
                    self.assertEqual(self.corre(paso(job, "Enforce the contract rules")["run"], Path(tmp), valor) != 0, rojo)

    def corre(self, script: str, tmp: Path, valor_en_el_codigo: str) -> int:
        repo, stubs = tmp / "repo", tmp / "bin"
        repo.mkdir(), stubs.mkdir()
        def git(*args: str) -> str:
            return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.hooksPath=/dev/null", *args],
                                  cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
        git("init", "-q")
        (repo / "CONTRACTS.yaml").write_text(yaml.safe_dump({"version": 1, "contracts": [
            {"id": "orden.creada", "kind": "routing-key", "value": "orden.creada", "role": "publisher",
             "files": ["app.py"], "status": "active"}]}), encoding="utf-8")
        (repo / "app.py").write_text('KEY = "orden.creada"\n', encoding="utf-8")
        git("add", "-A"), git("commit", "-qm", "base")
        base = git("rev-parse", "HEAD")
        (repo / "app.py").write_text(f'KEY = "{valor_en_el_codigo}"\n', encoding="utf-8")
        git("commit", "-qam", "cambio", "--allow-empty")
        shutil.copytree(ROOT / "scripts", repo / ".contracts-checker/scripts")
        (repo / ".contracts-checker/.github/actions/manifiestos").mkdir(parents=True)
        with zipfile.ZipFile(tmp / "wheel.zip", "w") as wheel:
            for fuente in Path(yaml.__file__).parent.glob("*.py"):
                wheel.write(fuente, f"yaml/{fuente.name}")
        (stubs / "curl").write_text(f'#!/bin/sh\nwhile [ "$1" != -o ]; do shift; done\ncp "{tmp}/wheel.zip" "$2"\n')
        (stubs / "sha256sum").write_text("#!/bin/sh\ncat > /dev/null\n")
        for stub in stubs.iterdir():
            stub.chmod(0o755)
        env = {**os.environ, "GITHUB_ACTION_PATH": str(repo / ".contracts-checker/.github/actions/manifiestos"), "PATH": f"{stubs}:{os.environ['PATH']}", "RUNNER_TEMP": str(tmp), "GITHUB_EVENT_NAME": "pull_request",
               "PR_BASE_SHA": base, "PR_HEAD_SHA": git("rev-parse", "HEAD")}
        return subprocess.run(["bash", "-c", script], cwd=repo, env=env, capture_output=True).returncode


if __name__ == "__main__":
    unittest.main()
