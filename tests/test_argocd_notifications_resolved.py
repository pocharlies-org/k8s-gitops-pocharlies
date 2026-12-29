"""SC-5249: el camino de vuelta de las alertas de Keep (SC-5223) no puede romperse en silencio.

Dos cosas se guardan aquí, las dos medidas en vivo el 10-11-2026:

1. Que cada `template.*` y `trigger.*` del bloque `notifications` sea YAML válido. El notifications-controller
   los parsea todos juntos: uno solo mal formado (un `description:` con `: ` sin comillas) tumba el config
   ENTERO y ArgoCD deja de emitir también los `firing` — sin alerta, sin incidente y sin error en el sync,
   porque el fallo es del controller al leer el ConfigMap.
2. Que el resolved sea espejo del firing: mismo `name` y misma `fingerprint`. Keep empareja por huella y la
   regla `argocd-app-degraded` (k8s-observability-pocharlies) cierra el incidente con `resolveOn: all_resolved`,
   agrupando por `app`. Un `fingerprint` que diverja deja la alerta firing para siempre (SC-5203).
"""

import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]

# (plantilla de firing, plantilla de resolved) — el resolved se empareja con el firing por huella.
PARES = [
    ("keep-health-degraded", "keep-health-degraded-resolved"),
    ("keep-sync-failed", "keep-sync-failed-resolved"),
]


def _notifications() -> dict:
    return yaml.safe_load((ROOT / "argocd/values.yaml").read_text())["notifications"]


def _lineas(body: str) -> list[str]:
    """El cuerpo del webhook sin las líneas que SÍ cambian entre firing y resolved. Comparar línea a
    línea es más estricto que comparar claves: `fingerprint` y `labels` ocupan varias líneas y un cambio
    suyo tiene que hacer fallar el test."""
    return [ln.strip() for ln in body.splitlines()
            if ln.strip() and '"status":' not in ln and '"description":' not in ln]


class ArgocdNotificationsParseableTest(unittest.TestCase):
    def test_every_template_and_trigger_is_valid_yaml(self) -> None:
        n = _notifications()
        for bloque in ("templates", "triggers"):
            for clave, valor in n[bloque].items():
                with self.subTest(key=clave):
                    try:
                        yaml.safe_load(valor)
                    except yaml.YAMLError as exc:
                        self.fail(f"{clave} no es YAML válido y deja el notifications-cm sin cargar: {exc}")

    def test_subscriptions_only_reference_existing_triggers(self) -> None:
        n = _notifications()
        declarados = {k[len("trigger."):] for k in n["triggers"]}
        for sub in n["subscriptions"]:
            for trig in sub["triggers"]:
                self.assertIn(trig, declarados, f"suscripción a un trigger inexistente: {trig}")


class ArgocdNotificationsResolvedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.notifications = _notifications()

    def _webhook(self, template: str) -> dict:
        return yaml.safe_load(self.notifications["templates"][f"template.{template}"])["webhook"]["keep"]

    def test_resolved_is_the_mirror_of_firing(self) -> None:
        for firing_tpl, resolved_tpl in PARES:
            with self.subTest(template=resolved_tpl):
                firing, resolved = self._webhook(firing_tpl), self._webhook(resolved_tpl)
                self.assertEqual(firing["method"], resolved["method"])
                self.assertEqual(firing["path"], resolved["path"])
                self.assertEqual(_lineas(firing["body"]), _lineas(resolved["body"]),
                                 f"{resolved_tpl} debe ser espejo de {firing_tpl}: mismo name, mismo "
                                 "fingerprint y mismos labels (Keep empareja el resolved por huella)")
                self.assertIn('"status": "firing"', firing["body"])
                self.assertIn('"status": "resolved"', resolved["body"])
                self.assertIn('"source": ["argocd"]', resolved["body"],
                              "source como lista: sin ella Keep descarta el evento (lane sre-devops, INFRA-405)")

    def test_resolved_trigger_sends_both_and_is_subscribed_to_keep(self) -> None:
        trigger = yaml.safe_load(self.notifications["triggers"]["trigger.on-sync-resolved"])[0]
        self.assertEqual(sorted(trigger["send"]), sorted(t for _, t in PARES))
        self.assertIn("oncePer", trigger,
                      "sin oncePer el dedup del motor se traga el resolved y la alerta queda firing (SC-5223)")
        keep = [s for s in self.notifications["subscriptions"] if s["recipients"] == ["keep"]][0]
        self.assertIn("on-sync-resolved", keep["triggers"])
        firing_when = yaml.safe_load(self.notifications["triggers"]["trigger.on-sync-failed"])[0]["when"]
        self.assertNotEqual(trigger["when"], firing_when,
                            "el resolved no puede disparar con la condición del firing")


class ArgocdNotificationsSyncPausedTest(unittest.TestCase):
    """(SC-5453) El hallazgo de app con el sync pausado (OutOfSync sin automated) no puede
    romperse en silencio: mismo espejo firing/resolved que las de fallo, disparado solo
    cuando la app no se auto-cura, y excluyendo las apps que declaran sync manual a propósito."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.notifications = _notifications()

    def _webhook(self, template: str) -> dict:
        return yaml.safe_load(self.notifications["templates"][f"template.{template}"])["webhook"]["keep"]

    def test_paused_resolved_is_the_mirror_of_firing(self) -> None:
        firing, resolved = self._webhook("keep-sync-paused"), self._webhook("keep-sync-paused-resolved")
        self.assertEqual(firing["path"], resolved["path"])
        self.assertEqual(_lineas(firing["body"]), _lineas(resolved["body"]),
                         "keep-sync-paused-resolved debe ser espejo de keep-sync-paused: mismo name y "
                         "fingerprint (Keep empareja el resolved por huella)")
        self.assertIn('"name": "ArgoCDAppSyncPaused"', firing["body"])
        self.assertIn('"status": "firing"', firing["body"])
        self.assertIn('"status": "resolved"', resolved["body"])
        self.assertIn('"source": ["argocd"]', resolved["body"],
                      "source como lista: sin ella Keep descarta el evento (INFRA-405)")

    def test_paused_trigger_condition_excludes_manual_sync_apps(self) -> None:
        trigger = yaml.safe_load(self.notifications["triggers"]["trigger.on-sync-paused"])[0]
        when = trigger["when"]
        self.assertIn("OutOfSync", when)
        self.assertIn("app.spec.syncPolicy.automated == nil", when)
        # root (app-of-apps, sync manual), shopify-back-in-stock (apps-disabled) y synapse
        # (cutover operator-gated) declaran sync manual: sin excluirlas abrirían un
        # incidente PAUSA permanente y falso en cada cutover (SC-5755).
        # Cada exclusion se comprueba como clausula completa: assertIn("synapse", when) pasaba
        # por substring con synapse2 escrito y sin escribir (INFRA-1679).
        for excluida in ("root", "shopify-back-in-stock", "synapse", "synapse2", "ai"):
            self.assertIn("app.metadata.name != '%s'" % excluida, when)

    def test_paused_triggers_are_subscribed_to_keep(self) -> None:
        keep = [s for s in self.notifications["subscriptions"] if s["recipients"] == ["keep"]][0]
        self.assertIn("on-sync-paused", keep["triggers"])
        self.assertIn("on-sync-paused-resolved", keep["triggers"])


class ArgocdNotificationsOnDeletedTest(unittest.TestCase):
    """(SC-7124) Borrar una app debe resolver en Keep sus alertas: sin este trigger nadie emite el
    resolved (sc7120-rid-test dejó un PAUSA colgado desde el 03-12)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.trigger = yaml.safe_load(_notifications()["triggers"]["trigger.on-deleted"])[0]

    def test_on_deleted_fires_on_deletion_timestamp(self) -> None:
        self.assertEqual(self.trigger["when"], "app.metadata.deletionTimestamp != nil")

    def test_on_deleted_sends_every_resolved(self) -> None:
        self.assertEqual(set(self.trigger["send"]), {
            "keep-sync-failed-resolved", "keep-health-degraded-resolved", "keep-sync-paused-resolved"})

    def test_on_deleted_is_subscribed_to_keep(self) -> None:
        keep = [s for s in _notifications()["subscriptions"] if s["recipients"] == ["keep"]][0]
        self.assertIn("on-deleted", keep["triggers"])


class ArgocdNotificationsDeployedTest(unittest.TestCase):
    """(INFRA-1701) `on-deployed` tiene que esperar al Synced real. Sin la clausula de estado, el aviso
    OutOfSync (última op Succeeded + salud Healthy) consume la clave `oncePer=revision` y el sync manual
    a esa misma revisión queda deduplicado: el item de Orca que espera el sync no se despierta (4e58097b)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.trigger = yaml.safe_load(_notifications()["triggers"]["trigger.on-deployed"])[0]

    def test_deployed_when_requires_synced(self) -> None:
        self.assertIn("app.status.sync.status == 'Synced'", self.trigger["when"],
                      "sin exigir Synced el OutOfSync se come la clave oncePer y el sync manual no avisa (INFRA-1701)")

    def test_deployed_keeps_revision_dedup(self) -> None:
        # oncePer sigue siendo la revisión: una por revisión y estado, sin inundar (SC-2958·D7, SC-7476).
        self.assertIn("app.status.sync.revision", self.trigger["oncePer"])

    def test_deployed_is_subscribed_to_synapse(self) -> None:
        syn = [s for s in _notifications()["subscriptions"] if s["recipients"] == ["synapse"]][0]
        self.assertIn("on-deployed", syn["triggers"])


ANOTACION = "e-dani.com/compute-paused"
OTRA = "argocd.argoproj.io/comparison-options"


class _Expr:
    """El `app` del env de expr, como mapa de mapas. `ausente` = lo que devuelve el motor al indexar una
    clave que no está (nil en `map[string]any`, "" en `map[string]string`)."""

    def __init__(self, datos: dict, ausente):
        self._d, self._ausente = datos, ausente

    def _saca(self, v):
        return _Expr(v, self._ausente) if isinstance(v, dict) else v

    def _busca(self, clave):
        return self._ausente if self._d is None else self._d.get(clave, self._ausente)

    def __getitem__(self, clave):
        return self._saca(self._busca(clave))

    def __getattr__(self, clave):
        if clave.startswith("_"):
            raise AttributeError(clave)
        return self._saca(self._busca(clave))


class ArgocdNotificationsComputePausedTest(unittest.TestCase):
    """(SC-7272) El Degraded de una app con la pausa de compute declarada no tiene que avisar.

    `compute_mode.py` (dgx-infra) pone y quita `e-dani.com/compute-paused` en las Applications de sus
    residentes mientras el árbitro no está ready. Lo que hace falta clavar es qué devuelve expr al indexar
    una clave ausente, porque depende del tipo del mapa y de él depende que el trigger siga avisando:

    - El env real es el Application SIN tipar: argo-cd mete `un.Object` en `vars["app"]`
      (util/notification/settings/settings.go), así que `metadata.annotations` es un `map[string]any` y
      expr devuelve `reflect.Zero(elem)` = nil (vm/runtime/runtime.go, Fetch).
    - Sobre el objeto tipado (`map[string]string`) la clave ausente valdría "" (lo medido por la mesa IT).

    La guarda acepta los dos (`== nil or == ""`), así que dispara con la anotación ausente en cualquiera de
    los dos motores y calla solo cuando está presente. La clausula `annotations == nil` va PRIMERA porque
    indexar sobre nil hace panic a expr (lo recupera vm.Run y lo devuelve como error: el trigger no
    dispara), que es justo el caso de una Application sin ninguna anotación.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.when = yaml.safe_load(_notifications()["triggers"]["trigger.on-health-degraded"])[0]["when"]

    def _dispara(self, annotations, ausente, salud="Degraded") -> bool:
        # Sin anotaciones: en el env tipado ObjectMeta.Annotations existe y es un mapa nil; en el sin
        # tipar la clave sencillamente no está (el apiserver poda los mapas vacíos).
        if annotations is None:
            metadata = {"annotations": None} if ausente == "" else {}
        else:
            metadata = {"annotations": annotations}
        app = _Expr({"metadata": metadata, "status": {"health": {"status": salud}}}, ausente)
        expr = re.sub(r"\bnil\b", "None", self.when)
        try:
            return bool(eval(expr, {"__builtins__": {}}, {"app": app}))  # noqa: S307
        except TypeError:
            return False  # panic de expr al indexar sobre nil => error => el trigger no dispara

    def test_guarda_presente_y_con_la_clave_vacia(self) -> None:
        self.assertIn(f'app.metadata.annotations["{ANOTACION}"] == ""', self.when,
                      "sin la comparación con \"\" el Degraded queda silenciado si el env sale tipado")
        self.assertIn(f'app.metadata.annotations["{ANOTACION}"] == nil', self.when,
                      "sin la comparación con nil el Degraded queda silenciado con el env real (sin tipar)")
        self.assertIn("app.metadata.annotations == nil", self.when,
                      "sin ella, una app SIN anotaciones da error al indexar y deja de avisar")
        self.assertIn("app.status.health.status == 'Degraded'", self.when,
                      "la condición vieja tiene que seguir cumplida (SC-7272 solo estrecha el when)")

    def test_tabla_de_verdad(self) -> None:
        for ausente, motor in ((None, "sin tipar (argo-cd)"), ("", "tipado")):
            with self.subTest(motor=motor):
                self.assertTrue(self._dispara(None, ausente))
                self.assertTrue(self._dispara({}, ausente))
                self.assertTrue(self._dispara({OTRA: "x"}, ausente))
                self.assertFalse(self._dispara({ANOTACION: "true"}, ausente))
                self.assertFalse(self._dispara({ANOTACION: "true"}, ausente, salud="Healthy"))

    def test_resolved_del_degraded_sigue_vivo(self) -> None:
        """La pausa calla el firing, nunca el camino de vuelta: si no, el incidente abierto antes de la
        pausa se queda firing para siempre (SC-5203)."""
        resuelve = {t: set(yaml.safe_load(_notifications()["triggers"][t])[0]["send"])
                    for t in ("trigger.on-sync-resolved", "trigger.on-deleted")}
        for trigger, send in resuelve.items():
            with self.subTest(trigger=trigger):
                self.assertIn("keep-health-degraded-resolved", send)


class ArgocdComputePausedRbacTest(unittest.TestCase):
    """(SC-7272) El RBAC del anotador es el límite de privilegio: no puede ensancharse en silencio, ni
    quedarse fuera del kustomization (root no lo aplicaría — SC-2956)."""

    @classmethod
    def setUpClass(cls) -> None:
        docs = yaml.safe_load_all((ROOT / "argocd/dgx-dashboard-compute-paused-rbac.yaml").read_text())
        cls.piezas = {d["kind"]: d for d in docs if d}

    def test_role_acota_las_tres_apps_y_solo_lee_y_parchea(self) -> None:
        role = self.piezas["Role"]
        self.assertEqual(role["metadata"]["namespace"], "argocd")
        self.assertEqual(role["rules"], [{
            "apiGroups": ["argoproj.io"], "resources": ["applications"],
            "resourceNames": ["ai", "voice", "bge"], "verbs": ["get", "patch"],
        }])

    def test_rolebinding_apunta_al_sa_del_panel(self) -> None:
        binding = self.piezas["RoleBinding"]
        self.assertEqual(binding["metadata"]["namespace"], "argocd")
        self.assertEqual(binding["roleRef"], {
            "apiGroup": "rbac.authorization.k8s.io", "kind": "Role",
            "name": "dgx-dashboard-compute-paused",
        })
        self.assertEqual(binding["subjects"], [{
            "kind": "ServiceAccount", "name": "dgx-dashboard", "namespace": "control-nexus",
        }])

    def test_el_root_lo_aplica(self) -> None:
        listed = yaml.safe_load((ROOT / "kustomization.yaml").read_text())["resources"]
        self.assertIn("argocd/dgx-dashboard-compute-paused-rbac.yaml", listed)


if __name__ == "__main__":
    unittest.main()
