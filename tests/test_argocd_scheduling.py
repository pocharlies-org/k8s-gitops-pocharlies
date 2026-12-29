from pathlib import Path
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]

# Los seis workloads del chart argo-cd 9.5.14 que despliega esta aplicacion.
COMPONENTES = [
    "server",
    "repoServer",
    "controller",
    "applicationSet",
    "notifications",
    "redis",
]


class ArgocdSchedulingTest(unittest.TestCase):
    """ArgoCD se programa en el pool ks5-nvme, nunca en un nodo concreto.

    SC-7678 (2026-12-11): el pin declarativo de INFRA-171
    (repoServer.affinity.nodeAffinity -> kubernetes.io/hostname In [ks5-cp-3])
    dejó el repo-server Pending 38 min cuando ks5-cp-3 entró en DiskPressure
    (taint node.kubernetes.io/disk-pressure:NoSchedule). Sin repo-server no hay
    render de manifest: ninguna Application sincroniza ni se auto-repara, así
    que un solo pod mal programado tumba todo GitOps.
    """

    def setUp(self) -> None:
        self.values = yaml.safe_load((ROOT / "argocd/values.yaml").read_text())

    def test_pool_seleccionado_sin_fijar_el_nodo(self) -> None:
        self.assertEqual(self.values["global"]["nodeSelector"]["node-pool"], "ks5-nvme")

    def test_toleracion_de_control_plane(self) -> None:
        """Sin esto el siguiente reinicio de cualquier pod de ArgoCD queda Pending:
        ks5-cp-1/2/3 llevan node-role.kubernetes.io/control-plane:NoSchedule desde
        INFRA-1546 y los pods vivos arrancaron antes del taint."""
        self.assertIn(
            {
                "key": "node-role.kubernetes.io/control-plane",
                "operator": "Exists",
                "effect": "NoSchedule",
            },
            self.values["global"]["tolerations"],
        )

    def test_ningun_componente_fija_un_hostname(self) -> None:
        for nombre in COMPONENTES:
            bloque = self.values.get(nombre) or {}
            afinidad = (bloque.get("affinity") or {}).get("nodeAffinity") or {}
            requerido = (
                afinidad.get("requiredDuringSchedulingIgnoredDuringExecution", {})
                .get("nodeSelectorTerms", [])
            )
            claves = [
                expresion["key"]
                for termino in requerido
                for expresion in termino.get("matchExpressions", [])
            ]
            self.assertNotIn(
                "kubernetes.io/hostname",
                claves,
                f"{nombre} no puede fijar un nodo: se queda sin destino cuando ese nodo se tainta",
            )


if __name__ == "__main__":
    unittest.main()
