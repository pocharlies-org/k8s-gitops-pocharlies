import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
# DGX-690 (G1 del architect): `spec.source.kustomize` (patches, commonLabels, images, namePrefix) lo aplica Argo al
# render igual que un `labels:` en lab/kustomization.yaml, que el contrato de k8s-ai ya prohibe (comentario 28759):
# la misma puerta trasera un nivel mas arriba y fuera de lo que ve ese contrato.
SOURCE_KEYS = {"repoURL", "targetRevision", "path"}


def source_violations(spec: dict) -> list[str]:
    out = [f"spec.source.{key}: no se admite, solo repoURL, targetRevision y path" for key in sorted(set(spec["source"]) - SOURCE_KEYS)]
    out += [f"spec.source.{key}: falta" for key in sorted(SOURCE_KEYS - set(spec["source"]))]
    if "sources" in spec:
        out.append("spec.sources: una sola fuente")
    return out


class AiLabApplicationTest(unittest.TestCase):
    """DGX-689: el laboratorio de dgx3 es una Application aparte de `ai`, sin hooks del arbitro."""

    def setUp(self) -> None:
        self.source_text = (ROOT / "apps/ai-lab.yaml").read_text(encoding="utf-8")
        self.application = yaml.safe_load(self.source_text)
        self.spec = self.application["spec"]

    def test_renders_only_lab_of_k8s_ai_pinned_to_a_commit(self) -> None:
        self.assertEqual(self.application["metadata"]["name"], "ai-lab")
        source = self.spec["source"]
        self.assertEqual(source["repoURL"], "https://github.com/pocharlies-org/k8s-ai-pocharlies")
        self.assertEqual(source["path"], "lab")
        # Un SHA, no una rama: cambiar el laboratorio tiene que ser un PR aqui.
        self.assertRegex(source["targetRevision"], r"^[0-9a-f]{40}$")

    def test_lab_serves_the_allfp4_with_the_abdir_recipe_and_documented_rollback(self) -> None:
        """10-12: 0fe162ad (k8s-ai-pocharlies#405, DGX-2132) = la ruta 2 del down [256, 8192] solo hasta T=6 (sliced-K en
        T=7-8), imagen p5dbbc5a6e0db; el lab sigue a 0. Vuelta: `93675d4ce56cfca4f4fef121f5b156b3292b74b8`.

        10-12: 93675d4c (k8s-ai-pocharlies#402, DGX-2132) = el parche 0010 (rutas de decode de las hyper-connections tras
        INFERNIX_TMP_HC_*) e infernix_linear_bench en la imagen, y el envoltorio que limpia el motor huerfano antes de cada
        arranque; el lab sigue a 0. Vuelta: `834d97068e51e0b9cdef14c8ee19316d7003bcb5`.

        08-12: 834d9706 (k8s-ai-pocharlies#397, DGX-2132) = Infernix upstream 89497340 con los parches 0001-0009 por
        digest, los selectores de vuelta del envoltorio y fuera el FastQ-RHT16 publicado y los brazos sin artefacto; el lab
        sigue a 0. Vuelta: `1d4a6aabca78265c4a365de545fe407c80fa4d0e`.

        08-12: 1d4a6aab (k8s-ai-pocharlies#394, DGX-2101 F4) = la ventana del router corrió (qwen4-lab-window-1, trazas
        en /srv/ai-lab/results/dgx2101-f4-1/) y se retira a tools/fixtures/lab/: ningún Job en lab/, el lab sigue a 0 y
        dgx3 queda libre para el despliegue de producción (DGX-2066). El prune borra el Job antes de su TTL. Vuelta:
        `a21334caeaf6002c163a5a515c1b62f61de4cab5`.

        08-12: a21334ca (k8s-ai-pocharlies#392, DGX-2101 F4) = la ventana del router: el Job `qwen4-lab-window-1` (motor
        Infernix con una GPU + driver python, emptyDir compartido) traza la gema con el router bf16 (dgx2101-prf-1) y el
        todonv con el router NVFP4 (dgx2101-prb-1) con `--route-trace` y compara el top-k. Plazo 2 h; el lab sigue a 0.
        convert-10 sale por prune (ya corrió). Tras la ventana, otro pin retira el Job antes de su TTL de 24 h. Vuelta:
        `e3776a63c9a92402e94d458c14afff67f216ad33`.

        08-12: e3776a63 (k8s-ai-pocharlies#393, DGX-2101 F4) = `qwen4-lab-convert-10` reanuda la gema de convert-9 con
        la misma revision `dgx2101-prf-1`: no reconvierte (el artefacto ya esta), repite la comprobacion offline con el
        router y el shared_score del MTP declarados (la radix b5e5f10 los cambia) y escribe check.json y
        MANIFEST.sha256. El lab sigue a 0. Vuelta: `2b6ddb967c3eb32ac35b980400d7438a8f08481c`.

        08-12: 2b6ddb96 (k8s-ai-pocharlies#389, DGX-2101 F4) = el Job `qwen4-lab-convert-9` convierte en dgx3, sin GPU,
        la gema del todonv con ROUTER vacio (router y shared_score en su padre BF16; revision `dgx2101-prf-1`), la mitad
        bf16 de la pareja que traza el run_window frente al todonv. El Deployment del lab baja a `replicas: 0` (una
        carga en dgx3) y pierde la label `dgx-infra/dgx3-window` de SC-7461: es el selector con el que el eje dgx3_mode
        de dgx-infra sube a 1 los Deployments de la ventana creative. Aplicar este pin BAJA el pod del lab. Vuelta:
        `f766077f652ad863db1361b33698b087e03f0edc`.

        SC-7461 (08-12): el pin avanza a `f766077f` (k8s-ai-pocharlies#390). Unico cambio: el Deployment del lab
        lleva la label `dgx-infra/dgx3-window: "true"` en `metadata.labels`, que lo excluye de la regla vmalert
        `KubernetesDeploymentUnavailable` (el lab repliega a menudo y cada rollout disparaba su Request IT; causa
        SC-7357). El pod template no cambia, asi que aplicar este pin NO reinicia el pod del lab (cargar Infernix pasa
        de 15 min). Vuelta: `67d68365bd13c559ed868d5f4a9f843cdfd9291e`.

        DGX-2101 PR-F (k8s-ai-pocharlies#388, parche 0006): el pin avanza a `67d68365` (imagen
        `d3fe673e9f59-cu1331-121a-pc582dfa40f5b`, pineada por tag y digest dentro de `lab/qwen4-lab.yaml` de k8s-ai),
        que integra el 0006 del router NVFP4: el `offloaded_sparse_moe` recibe sus logits FP32 contiguos y el motor
        arranca con el brazo `todonv`. Se retira la marcha atras de k8s-gitops#916, provocada por el `route requires
        contiguous FP32 logits and I32/FP32 outputs` que el 0006 arregla. Vuelta: `81bc433d` (k8s-ai#380).

        DGX-2101 (marcha atras, 08-12): el pin vuelve a `81bc433d` (k8s-ai#380, imagen
        `d3fe673e9f59-cu1331-121a-p129452b70305`), la ultima que arrancaba el motor, porque la imagen
        `p98e93e447631` del set de parches fusionado no sirve NINGUN brazo: con el `todonv` de PR-E el motor sale con
        `offloaded_sparse_moe: route requires contiguous FP32 logits and I32/FP32 outputs` (igual con `spec mtp` que con
        `spec dflash2`) y con el `allfp4` que servia antes, `projection_fp32: out must be FP32 [sum N, T]`. El
        `check_artifact.py` offline no lo detecta: no ejercita la carga. Devolver el lab a la imagen sana es para que
        DGX-2100 y su #385 tengan nodo mientras se biseca el set de parches (candidato: el 0006 del router NVFP4). El
        artefacto `…-es-nvfp4-q4-dgx2101-prb-1` y sus MANIFEST quedan en el NVMe; los selectores del host vuelven a
        `allfp4`/`dflash2`/`nvfp4`. Vuelta adelante: `ecd7f14886540405c8b41523a5fa76589bbdd200`.

        Lo que trajo PR-E (k8s-ai-pocharlies#387, convert-8 cerrado): el mismo artefacto y la misma imagen
        `d3fe673e9f59-cu1331-121a-p98e93e447631` de convert-8, pero el Job `qwen4-lab-convert-8` ya corrio (Complete en
        90 s, reanuda: reusa el artefacto del convert-7, `check_artifact.py` con `failures: []`) y sale de `lab/` a
        `tools/fixtures/lab/qwen4-lab-convert-8-job.yaml`; `lab/qwen4-lab.yaml` vuelve a `replicas: 1` con el brazo
        `todonv` (el artefacto `…-es-nvfp4-q4-dgx2101-prb-1`). Sin build nuevo: el cambio es retirar el Job y subir las
        replicas. Aplicar este pin sube el pod del lab (`strategy: Recreate`, 64 Gi de RAM de host) con el llm de
        produccion a `replicas: 0` — una sola carga en dgx3, esperado por contrato. Los pines anteriores, citados
        enteros como vuelta: 0b525b43 (#386, convert-8), eae38a02 (#384, convert-7), ed869232 (#379, convert-6),
        81bc433d (#380, la imagen del dial), 76297d52 (#378, el lab vuelve a 1 con --ablate), 1c9a3bc5 (#371, el Job
        vivo y el lab a 0) y 5e9f7da3 (#370, el envoltorio en bucle, cambiar de brazo con `kill -USR1 1`)."""
        self.assertEqual(self.spec["source"]["targetRevision"], "eb0ed13e18e6871b31863c7168e0ce388c940225")
        comments = "\n".join(line for line in self.source_text.splitlines() if line.startswith("#"))
        # Vuelta al pin anterior (DGX-2210, qwen38-lab-lora-2, k8s-ai-pocharlies#414), citado entero.
        self.assertIn("4f2a9d47ab2a60b4de3a9d6918b98ee61181c3a8", comments)
        # Vuelta al pin anterior (DGX-2210, qwen38-lab-lora-1, k8s-ai-pocharlies#411), citado entero.
        self.assertIn("83866c676fc34e2a23dac89865ed9b0600078dee", comments)
        # Vuelta al pin anterior (DGX-2132, el 0010 hasta T=6, k8s-ai-pocharlies#405), citado entero: el pin de DGX-2210
        # (k8s-ai-pocharlies#411) solo añade el Job del piloto LoRA de triaje, que corre en la ventana sin LLM de dgx3.
        self.assertIn("0fe162ad8e2484c35c7da10747453cda7f80dc01", comments)
        # Vuelta al pin anterior (el 0010 con la ruta 2 hasta T=8, k8s-ai-pocharlies#402), citado entero.
        self.assertIn("93675d4ce56cfca4f4fef121f5b156b3292b74b8", comments)
        # Vuelta al pin anterior (Infernix 89497340 + 0001-0009, k8s-ai-pocharlies#397), citado entero.
        self.assertIn("834d97068e51e0b9cdef14c8ee19316d7003bcb5", comments)
        # Vuelta al pin anterior (la ventana del router retirada, k8s-ai-pocharlies#394), citado entero.
        self.assertIn("1d4a6aabca78265c4a365de545fe407c80fa4d0e", comments)
        # Vuelta al pin anterior (la ventana del router, k8s-ai-pocharlies#392), citado entero.
        self.assertIn("a21334caeaf6002c163a5a515c1b62f61de4cab5", comments)
        # Vuelta al pin anterior (convert-10, la comprobación de la gema, k8s-ai-pocharlies#393), citado entero.
        self.assertIn("e3776a63c9a92402e94d458c14afff67f216ad33", comments)
        # Vuelta al pin anterior (convert-9 y el lab a 0, k8s-ai-pocharlies#389), citado entero.
        self.assertIn("2b6ddb967c3eb32ac35b980400d7438a8f08481c", comments)
        # Vuelta al pin anterior (SC-7461, la label dgx3-window del lab, k8s-ai-pocharlies#390), citado entero.
        self.assertIn("f766077f652ad863db1361b33698b087e03f0edc", comments)
        # Vuelta al pin anterior (la label dgx3-window del lab, k8s-ai-pocharlies#390, SC-7461), citado entero.
        self.assertIn("67d68365bd13c559ed868d5f4a9f843cdfd9291e", comments)
        # Vuelta adelante al pin retirado (PR-E, brazo todonv e imagen p98e93e447631), citado entero.
        self.assertIn("ecd7f14886540405c8b41523a5fa76589bbdd200", comments)
        # Vuelta al pin anterior (convert-8, nueve norms del MTP en el expect-diff, k8s-ai-pocharlies#386), citado entero.
        self.assertIn("0b525b43fc295bfc49e67c1d25c596aa26fcefc2", comments)
        # Vuelta al pin anterior (convert-7, parches con apply_patch.py, k8s-ai-pocharlies#384), citado entero.
        self.assertIn("eae38a02d5e56b11e5d7601555001cb677a7f797", comments)
        # Vuelta al pin anterior (convert-6, imagen p98e93e447631, k8s-ai-pocharlies#379), citado entero.
        self.assertIn("ed8692326bffc8534b151cdacc5caab349cc40ad", comments)
        # Vuelta al pin anterior (la imagen del dial, manifiestos sin cambio, k8s-ai-pocharlies#380), citado entero.
        self.assertIn("81bc433db85166403fca5ce20dd9f789883bb737", comments)
        self.assertIn("DGX-2066", comments)
        self.assertIn("DGX-2095", comments)
        self.assertIn("DGX-2100", comments)
        self.assertIn("DGX-2101", comments)
        # Vuelta al pin anterior (el lab vuelve a 1 con --ablate, Job a tools/fixtures/lab, k8s-ai-pocharlies#378), citado entero.
        self.assertIn("76297d52ba261a070e543a054ce3b85266442083", comments)
        # Vuelta al pin anterior (Job qwen4-lab-abdir-1 vivo en lab/ + lab a 0, k8s-ai-pocharlies#371), citado entero.
        self.assertIn("1c9a3bc53710416075078ef7182ff152cc58625a", comments)
        # Vuelta al pin anterior (el envoltorio en bucle, cambiar de brazo con `kill -USR1 1`, k8s-ai-pocharlies#370), citado entero.
        self.assertIn("5e9f7da3eac24950be26335551596d90628615a7", comments)
        # Vuelta al pin anterior (Job qwen4-lab-convert-4 + lab a 0 mientras el Job, k8s-ai-pocharlies#361), citado entero.
        self.assertIn("b17968979d65b7dbfa84ea1a19f2bb11a5844282", comments)
        # Vuelta al pin anterior (convert rama es + prompts-es, k8s-ai-pocharlies#360), citado entero.
        self.assertIn("eecfb35cbc456e6572c077c45a635c317fc89045", comments)
        # Vuelta al pin anterior (abdir, k8s-ai-pocharlies#359), citado entero.
        self.assertIn("2d7591cf637431ccb3096a1d45111e03d771afb2", comments)
        # Vuelta al pin anterior (lab a 1 con el todo-NVFP4, k8s-ai-pocharlies#350 + #358), citado entero.
        self.assertIn("e07462ea52e0e2dfe3d1df22f4040f78dcbf62a5", comments)
        # Vuelta documentada al pin anterior (Job qwen4-lab-limpieza-3, k8s-ai-pocharlies#355 + #356), citado entero.
        self.assertIn("284f1152ca2a29640763891507e1f24417892c4a", comments)
        # Vuelta al Job qwen4-lab-limpieza-2 (k8s-ai-pocharlies#354), citado entero.
        self.assertIn("a90058158dc7a3421fcdcf84828695e175c47f2f", comments)
        # Vuelta al Job qwen4-lab-limpieza-1 (k8s-ai-pocharlies#351 + #353), citado entero.
        self.assertIn("a88cb31caf42945fc6ec69168a576120b6dd925e", comments)
        self.assertIn("ae4a9f6a825e171e5ab4bbb9a2e839e7c8ee3b4c", comments)
        # Vuelta al Job -1 (k8s-ai-pocharlies#347) y al lab de Infernix con el motor encendido (#346), citados enteros.
        self.assertIn("d8ef96de531f3f8343510ad1db737d9f0ed560fc", comments)
        self.assertIn("3884d79bdf265bd78d3f52293a149215e25aa424", comments)
        self.assertIn("6e217ba70f0a72445fe43d54dbc4d36d63a9bfa4", comments)
        # Apagar / vuelta atras: el lab de vLLM con `replicas: 0` (DGX-2066), citado entero en un comentario.
        self.assertIn("5203665d3f1ba67c1b0dd4123872d53d7d35fa1f", comments)

    def test_source_is_only_repo_revision_and_path(self) -> None:
        self.assertEqual(source_violations(self.spec), [])
        self.assertEqual(set(self.spec["source"]), SOURCE_KEYS)

    def test_negative_source_cannot_carry_a_transform(self) -> None:
        for extra in (
            {"kustomize": {"patches": [{"patch": "- op: add\n  path: /metadata/annotations/argocd.argoproj.io~1hook\n  value: PreSync"}]}},
            {"kustomize": {"commonLabels": {"gpu.dgx-infra/role": "resident"}}},
            {"kustomize": {"images": ["docker.io/vllm/vllm-openai:latest"]}},
            {"kustomize": {"namePrefix": "qwen38-flash-next-"}},
            {"directory": {"recurse": True}},
            {"helm": {"values": "a: b"}},
            {"plugin": {"name": "x"}},
        ):
            bad = source_violations({**self.spec, "source": {**self.spec["source"], **extra}})
            self.assertTrue(any(next(iter(extra)) in v for v in bad), extra)
        missing = {key: value for key, value in self.spec["source"].items() if key != "path"}
        self.assertTrue(any("path" in v and "falta" in v for v in source_violations({**self.spec, "source": missing})))
        self.assertTrue(any("sources" in v for v in source_violations({**self.spec, "sources": [self.spec["source"]]})))

    def test_lives_outside_the_arbiter_namespace(self) -> None:
        self.assertEqual(self.spec["destination"]["namespace"], "ai-lab")

    def test_qwen4_lab_replicas_belong_to_the_dgx3_axis(self) -> None:
        """DGX-2132: las replicas de qwen4-lab las pone dgx3_mode; el ignore va por el patch raiz (reemplaza el del fichero)."""
        self.assertNotIn("ignoreDifferences", self.spec)
        self.assertTrue(self.spec["syncPolicy"]["automated"]["selfHeal"])
        self.assertIn("RespectIgnoreDifferences=true", self.spec["syncPolicy"]["syncOptions"])
        root = yaml.safe_load((ROOT / "kustomization.yaml").read_text(encoding="utf-8"))
        ops = [op for p in root["patches"] if p["target"].get("name") == "ai-lab" for op in yaml.safe_load(p["patch"])]
        self.assertIn({"op": "add", "path": "/spec/ignoreDifferences/-", "value": {
            "group": "apps", "kind": "Deployment", "name": "qwen4-lab", "namespace": "ai-lab",
            "jsonPointers": ["/spec/replicas"]}}, ops)

    def test_no_arbiter_hooks_or_pause_flags(self) -> None:
        self.assertNotIn("argocd.argoproj.io/hook", self.source_text)
        self.assertNotIn("skip-reconcile", self.source_text)

    def test_root_kustomization_includes_application(self) -> None:
        root = yaml.safe_load((ROOT / "kustomization.yaml").read_text(encoding="utf-8"))
        self.assertIn("apps/ai-lab.yaml", root["resources"])


if __name__ == "__main__":
    unittest.main()
