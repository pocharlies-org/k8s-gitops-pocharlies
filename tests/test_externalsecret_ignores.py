import re
import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
# SC-7120: con RespectIgnoreDifferences=true, un jq de ignoreDifferences bajo .spec.data[] de un ExternalSecret hace
# que el sync sustituya la lista `data` de git por la viva y una entrada nueva no se aplica. Las apps RID van sin los
# ignores ESO y con ServerSideDiff; el ignore de la forma vieja de 1Password solo va en apps sin RID.


class ExternalSecretIgnoresTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = yaml.safe_load((ROOT / "kustomization.yaml").read_text(encoding="utf-8"))
        self.rid = set()
        for res in self.root["resources"]:
            for doc in yaml.safe_load_all((ROOT / res).read_text(encoding="utf-8")):
                if not isinstance(doc, dict) or doc.get("kind") != "Application":
                    continue
                options = (doc["spec"].get("syncPolicy") or {}).get("syncOptions") or []
                if "RespectIgnoreDifferences=true" in options:
                    self.rid.add(doc["metadata"]["name"])

    def _patch(self, needle: str) -> dict:
        found = [p for p in self.root["patches"] if needle in p["patch"]]
        self.assertEqual(len(found), 1, needle)
        return found[0]

    def test_every_rid_app_drops_the_eso_ignores_and_uses_server_side_diff(self) -> None:
        patch = self._patch("argocd.argoproj.io~1compare-options")
        names = re.compile(patch["target"]["name"])
        self.assertEqual(sorted(n for n in self.rid if not names.fullmatch(n)), [])
        ops = yaml.safe_load(patch["patch"])
        removed = [op["value"] for op in ops if op["op"] == "test"]
        self.assertEqual(sorted(removed), ["ClusterExternalSecret", "ExternalSecret", "PushSecret"])
        self.assertIn({"op": "add", "path": "/metadata/annotations/argocd.argoproj.io~1compare-options",
                       "value": "ServerSideDiff=true"}, ops)

    def test_old_onepassword_form_ignore_never_reaches_a_rid_app(self) -> None:
        patch = self._patch(".data[]?.remoteRef.key")
        names = re.compile(patch["target"]["name"])
        self.assertEqual(sorted(n for n in self.rid if names.fullmatch(n)), [])

    def test_no_global_externalsecret_customization(self) -> None:
        values = (ROOT / "argocd" / "values.yaml").read_text(encoding="utf-8")
        self.assertNotIn("resource.customizations.ignoreDifferences.external-secrets.io_ExternalSecret", values)


if __name__ == "__main__":
    unittest.main()
