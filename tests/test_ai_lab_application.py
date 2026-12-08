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
        """DGX-2101 PR-E (k8s-ai-pocharlies#387, retirada): el Job `qwen4-lab-convert-8`, ya corrido, sale de `lab/` a
        `tools/fixtures/lab/qwen4-lab-convert-8-job.yaml` y `lab/` conserva solo el ConfigMap de la receta, asi que
        `kubectl kustomize lab` renderiza 439.460 B con 0 Jobs y `qwen4-lab` vuelve a `replicas: 1` sirviendo el brazo
        `todonv` (artefacto del convert-8, con su MANIFEST.sha256 y su check offline sin fallos). Misma imagen que
        PR-D, sin build ni conversion nueva. La cabida va documentada en el fichero: 64 Gi del lab frente a los 92 Gi
        del `llm/qwen4-35b-a3b`, hoy a `replicas: 0`; si no cupiera, una sola carga en pie (el lab) y la otra apagada
        por GitOps.

        Lo que trajo PR-D (k8s-ai-pocharlies#386, convert-8): el mismo artefacto de convert-7 — imagen
        `d3fe673e9f59-cu1331-121a-p98e93e447631` y los siete parches NVFP4 (0001+0002 mas 0003 embeddings, 0004 control
        de GDN, 0006 router y shared_score, 0007 expertos del borrador MTP, 0008 cabeza de propuesta NVFP4 con cribado
        q4) — pero el Job pasa a `qwen4-lab-convert-8` porque `spec.template` de un Job es inmutable y `backoffLimit: 0`
        no reintenta. Sin imagen nueva, el cambio viaja en el ConfigMap `qwen4-lab-convert`, cuyo `expect-diff` declara
        ahora los nueve norms bf16 del MTP que cambio la radix b5e5f10 (embedding_norm, final_mixer/norm, hidden_norm,
        las cuatro norms de attention de la capa 0, attn_hc/norm y mlp_hc/norm). La conversion NO se repite (el
        artefacto y la n-gram ya estan en el NVMe de dgx3): el relanzamiento va recto al paso de comprobacion. Con el
        Job vivo en `lab/`, `qwen4-lab` pasa a `replicas: 0` (`strategy: Recreate` baja el pod) — una sola carga en el
        nodo, esperado por contrato. Los pines anteriores, citados enteros como vuelta: 0b525b43 (#386, convert-8),
        eae38a02 (#384, convert-7),
        ed869232 (#379, convert-6), 81bc433d (#380, la imagen del dial), 76297d52 (#378, el lab vuelve a 1 con
        --ablate), 1c9a3bc5 (#371, el Job vivo y el lab a 0) y 5e9f7da3 (#370, el envoltorio en bucle, cambiar de brazo
        con `kill -USR1 1`)."""
        self.assertEqual(self.spec["source"]["targetRevision"], "ecd7f14886540405c8b41523a5fa76589bbdd200")
        comments = "\n".join(line for line in self.source_text.splitlines() if line.startswith("#"))
        # Vuelta al pin anterior (convert-8 con el Job vivo y el lab a 0, k8s-ai-pocharlies#386), citado entero.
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

    def test_option_b_replicas_are_owned_by_git_only(self) -> None:
        self.assertNotIn("ignoreDifferences", self.spec)
        self.assertTrue(self.spec["syncPolicy"]["automated"]["selfHeal"])

    def test_no_arbiter_hooks_or_pause_flags(self) -> None:
        self.assertNotIn("argocd.argoproj.io/hook", self.source_text)
        self.assertNotIn("skip-reconcile", self.source_text)

    def test_root_kustomization_includes_application(self) -> None:
        root = yaml.safe_load((ROOT / "kustomization.yaml").read_text(encoding="utf-8"))
        self.assertIn("apps/ai-lab.yaml", root["resources"])


if __name__ == "__main__":
    unittest.main()
