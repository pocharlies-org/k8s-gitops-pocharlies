"""The suppressed-count guard must read the key Trivy actually writes.

Regression guard for SC-7140: the gate counted suppressions from
`result.ModifiedFindings`, but Trivy v0.70.0 (pinned in the workflow) writes
them to `result.ExperimentalModifiedFindings`. So `suppressed_count` was always
0 and the `unapproved suppressed Trivy finding` throw never fired — a
suppression outside the policy slipped through the release gate silently.

This runs the counting snippet extracted verbatim from the workflow against a
report shaped like Trivy's, so it fails if the loop loses either key again.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

# CI runs `python3 -m unittest tests/<this>` from the repo root, where tests/ is
# not on sys.path; add it so the shared _release_snippets helper imports.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _release_snippets import run_node, workflow_snippet  # noqa: E402

COUNTER_MARKER = 'POLICY_FILE="$policy_file" REPORT_FILE="$trivy_report"'

SOURCE = workflow_snippet(COUNTER_MARKER)


def run_counter(policy: dict, report: dict) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory() as tmp:
        policy_file = Path(tmp) / "policy.yaml"
        report_file = Path(tmp) / "report.json"
        policy_file.write_text(json.dumps(policy))
        report_file.write_text(json.dumps(report))
        return run_node(
            SOURCE,
            {"POLICY_FILE": str(policy_file), "REPORT_FILE": str(report_file)},
        )


class TrivySuppressedCountTest(unittest.TestCase):
    def test_counts_suppressions_in_the_experimental_key(self) -> None:
        # The bug: Trivy 0.70 writes here, and the count must reflect it.
        result = run_counter(
            {"vulnerabilities": [{"id": "CVE-A"}, {"id": "CVE-B"}]},
            {"Results": [{"ExperimentalModifiedFindings": [
                {"VulnerabilityID": "CVE-A"}, {"VulnerabilityID": "CVE-B"}]}]},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "2")

    def test_counts_both_keys(self) -> None:
        # Both the legacy and the experimental key are summed, so the fix is a
        # union, not a swap that would drop one when the key is promoted.
        result = run_counter(
            {"vulnerabilities": [{"id": "CVE-A"}, {"id": "CVE-B"}]},
            {"Results": [
                {"ModifiedFindings": [{"VulnerabilityID": "CVE-A"}]},
                {"ExperimentalModifiedFindings": [{"RuleID": "CVE-B"}]},
            ]},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "2")

    def test_suppression_outside_the_policy_fails_closed(self) -> None:
        # Acceptance criterion: a suppression not in the policy tumbles the gate.
        result = run_counter(
            {"vulnerabilities": [{"id": "CVE-A"}]},
            {"Results": [{"ExperimentalModifiedFindings": [{"VulnerabilityID": "CVE-SNEAKY"}]}]},
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unapproved suppressed Trivy finding", result.stderr)

    def test_counts_the_real_070_wrapper_shape(self) -> None:
        # SKIRM-730: the flat fixtures above are not what Trivy v0.70.0 emits. In a
        # real report (release run 47466731749) each entry is a wrapper
        # {Type, Status, Statement, Source, Finding} and the id sits inside Finding,
        # so the gate threw "unapproved suppressed Trivy finding: unknown" on every
        # release whose policy suppresses anything — approved or not.
        def wrapper(vuln_id: str) -> dict:
            return {
                "Type": "vulnerability",
                "Status": "ignored",
                "Statement": "approved in policy",
                "Source": "trivy-policy.trivyignore.yaml",
                "Finding": {"VulnerabilityID": vuln_id, "PkgName": "tar", "InstalledVersion": "7.5.24"},
            }

        result = run_counter(
            {"vulnerabilities": [{"id": "CVE-A"}, {"id": "CVE-B"}]},
            {"Results": [{"ExperimentalModifiedFindings": [wrapper("CVE-A"), wrapper("CVE-B")]}]},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "2")

    def test_nested_suppression_outside_the_policy_names_its_id(self) -> None:
        # Fail closed in the wrapper shape too, and name the CVE instead of "unknown".
        result = run_counter(
            {"vulnerabilities": [{"id": "CVE-A"}]},
            {"Results": [{"ExperimentalModifiedFindings": [
                {"Type": "vulnerability", "Status": "ignored",
                 "Finding": {"VulnerabilityID": "CVE-SNEAKY"}}]}]},
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unapproved suppressed Trivy finding: CVE-SNEAKY", result.stderr)

    def test_unidentifiable_suppression_says_so(self) -> None:
        # SC-7229: a wrapper whose Finding carries no id (flat nor nested) must not
        # die as "unknown": the gate says it cannot identify the suppression and
        # points at PkgPath and FixedVersion.
        result = run_counter(
            {"vulnerabilities": [{"id": "CVE-A"}]},
            {"Results": [{"ExperimentalModifiedFindings": [{
                "Type": "vulnerability", "Status": "ignored", "Statement": "sin id",
                "Source": "trivy-policy.trivyignore.yaml",
                "Finding": {"PkgName": "tar",
                            "PkgPath": "usr/local/lib/node_modules/npm/node_modules/tar/package.json",
                            "InstalledVersion": "7.5.24", "FixedVersion": "8.0.0"},
            }]}]},
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cannot identify suppressed Trivy finding", result.stderr)
        self.assertIn("usr/local/lib/node_modules/npm/node_modules/tar/package.json", result.stderr)
        self.assertIn("8.0.0", result.stderr)

    def test_no_suppressions_is_zero(self) -> None:
        result = run_counter({"vulnerabilities": []}, {"Results": [{"Vulnerabilities": []}]})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "0")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
