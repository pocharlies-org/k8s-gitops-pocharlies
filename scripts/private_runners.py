#!/usr/bin/env python3
"""Un repo privado de la organización no usa runners de GitHub (INFRA-2089): los cobra, y su presupuesto es 0.

Uso: private_runners.py <directorio de workflows>. Los reusables solo lo llaman en privados de `pocharlies-org`.
No ve un privado que no use `duplicados` ni `reusable-ci`, ni un runner pedido por `matrix`.
"""

import os
import re
import sys
from pathlib import Path

LABEL = r"(ubuntu|macos|windows)-(latest|[0-9])"
LINE = re.compile(r"^[^#]*\b(runs-on|runner):.*" + LABEL)


def violations(workflows: Path) -> list[str]:
    files = sorted([*workflows.glob("*.yml"), *workflows.glob("*.yaml")])
    return [
        f"{path.name}:{number}: {line.strip()}"
        for path in files
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if LINE.search(line)
    ]


def main(argv: list[str]) -> int:
    if not argv or not Path(argv[0]).is_dir():
        return 0
    found = violations(Path(argv[0]))
    if os.environ.get("RUNNER_ENV") == "github-hosted":
        found.insert(0, "este job corre en un runner de GitHub")
    for item in found:
        print(f"::error::repo privado con runner de GitHub: {item}. Usa arc-k8s.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
