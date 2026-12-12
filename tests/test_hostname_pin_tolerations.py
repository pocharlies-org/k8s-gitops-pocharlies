from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "scripts/check_hostname_pin_tolerations.py"
FIXTURES = ROOT / "tests/fixtures/hostname-pins"

# INFRA-1728 (11-12-2026): ks5-cp-3 entró en DiskPressure con su taint
# node.kubernetes.io/disk-pressure:NoSchedule. argocd-repo-server y
# agentgateway-mcp llevaban nodeAffinity OBLIGATORIA a ese hostname y no lo
# toleraban: los dos Pending, el GitOps entero y las rutas MCP caídas.
TAINTS_OBLIGATORIOS = (
    "node.kubernetes.io/disk-pressure",
    "node.kubernetes.io/memory-pressure",
)


def comprobar(*rutas: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(CHECKER), *[str(ruta) for ruta in rutas]],
        capture_output=True,
        text=True,
    )


class ComprobacionPinHostnameTest(unittest.TestCase):
    def test_a_rechaza_pin_sin_toleration_de_disk_pressure(self) -> None:
        """C2(a): el caso del incidente, en manifiesto suelto y en values helm."""
        resultado = comprobar(FIXTURES / "pin-sin-toleration.yaml")
        salida = resultado.stdout + resultado.stderr
        self.assertNotEqual(resultado.returncode, 0, salida)
        self.assertIn("argocd-repo-server", salida)
        self.assertIn("agentgateway-mcp", salida)
        for taint in TAINTS_OBLIGATORIOS:
            self.assertIn(taint, salida)

    def test_b_acepta_pin_con_disk_pressure_y_memory_pressure(self) -> None:
        """C2(b): el mismo pin, con los dos taints tolerados."""
        resultado = comprobar(FIXTURES / "pin-con-toleraciones.yaml")
        self.assertEqual(
            resultado.returncode,
            0,
            resultado.stdout + resultado.stderr,
        )

    def test_c_acepta_afinidad_preferida_o_sin_pin(self) -> None:
        """C2(c): ahí el scheduler tiene adónde moverse — no hay caída total."""
        resultado = comprobar(FIXTURES / "afinidad-preferida-o-sin-pin.yaml")
        self.assertEqual(
            resultado.returncode,
            0,
            resultado.stdout + resultado.stderr,
        )

    def test_el_trunk_no_tiene_violaciones(self) -> None:
        """C3: sin argumentos la comprobación recorre todo el repo."""
        resultado = comprobar()
        self.assertEqual(
            resultado.returncode,
            0,
            resultado.stdout + resultado.stderr,
        )

    def test_la_comprobacion_esta_enganchada_a_la_ci(self) -> None:
        """Como la del render de ARC: se ejecuta en el job de manifiestos."""
        self.assertTrue(CHECKER.is_file())
        workflow = (ROOT / ".github/workflows/reusable-ci.yml").read_text()
        self.assertIn("scripts/check_hostname_pin_tolerations.py", workflow)


if __name__ == "__main__":
    unittest.main()
