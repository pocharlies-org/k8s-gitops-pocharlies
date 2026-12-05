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

    def test_no_suppressions_is_zero(self) -> None:
        result = run_counter({"vulnerabilities": []}, {"Results": [{"Vulnerabilities": []}]})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "0")


def trivy_070_entry(vulnerability_id: str | None) -> dict:
    """One `ExperimentalModifiedFindings` entry in the shape Trivy v0.70.0 writes.

    Measured on run 47466135551 (synapse v2026.12.04.1, INFRA-1675): the entry's
    top-level keys are exactly Finding, Source, Statement, Status, Type — the id
    lives nested in `Finding`, never flat.
    """
    finding: dict = {
        "PkgID": "tar@7.5.24",
        "PkgName": "tar",
        "PkgPath": "usr/local/lib/node_modules/npm/node_modules/tar/package.json",
        "InstalledVersion": "7.5.24",
        "FixedVersion": "8.0.0",
        "Severity": "HIGH",
    }
    if vulnerability_id is not None:
        finding["VulnerabilityID"] = vulnerability_id
    return {
        "Type": "vulnerability",
        "Status": "ignored",
        "Statement": "tar 7.5.24 sin fix compatible (SC-7080)",
        "Source": "/tmp/release-security-evidence/trivy-policy.trivyignore.yaml",
        "Finding": finding,
    }


class TrivyNestedFindingShapeTest(unittest.TestCase):
    """Regression guard for SC-7229: Trivy 0.70 nests the id under `Finding`.

    The gate read `finding.VulnerabilityID || finding.RuleID || finding.ID` flat,
    so with the real 0.70 shape the id was always empty and every release with an
    approved suppression died on `unapproved suppressed Trivy finding: unknown`.
    """

    def test_nested_id_in_the_policy_counts(self) -> None:
        result = run_counter(
            {"vulnerabilities": [{"id": "CVE-2026-140251"}]},
            {"Results": [{"ExperimentalModifiedFindings": [trivy_070_entry("CVE-2026-140251")]}]},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "1")

    def test_nested_id_outside_the_policy_names_the_id(self) -> None:
        # Fails closed, and says WHICH id — not "unknown".
        result = run_counter(
            {"vulnerabilities": [{"id": "CVE-2026-140251"}]},
            {"Results": [{"ExperimentalModifiedFindings": [trivy_070_entry("CVE-SNEAKY")]}]},
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unapproved suppressed Trivy finding: CVE-SNEAKY", result.stderr)

    def test_unidentifiable_suppression_says_so(self) -> None:
        # No id flat nor nested: the gate must say it cannot identify the
        # suppression, pointing at PkgPath and FixedVersion, not "unknown".
        result = run_counter(
            {"vulnerabilities": [{"id": "CVE-2026-140251"}]},
            {"Results": [{"ExperimentalModifiedFindings": [trivy_070_entry(None)]}]},
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cannot identify suppressed Trivy finding", result.stderr)
        self.assertIn("usr/local/lib/node_modules/npm/node_modules/tar/package.json", result.stderr)
        self.assertIn("8.0.0", result.stderr)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
