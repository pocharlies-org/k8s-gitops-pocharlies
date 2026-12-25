"""Lectura común de infra/arc.yaml para los tests de ARC (INFRA-2055)."""
import re
import textwrap
from pathlib import Path

ARC = Path(__file__).resolve().parents[1] / "infra/arc.yaml"
# La versión la sube Dependabot (.github/dependabot.yml en main): los tests fijan la forma, no el número.
RUNNER_REF = r"ghcr\.io/actions/actions-runner:\d+\.\d+\.\d+@sha256:[0-9a-f]{64}"


def helm_values_text(name: str) -> str:
    """El bloque `valuesObject` de una Application, con sus comentarios."""
    document = next(
        d for d in re.split(r"^---$", ARC.read_text(), flags=re.M)
        if re.search(rf"^  name: {re.escape(name)}$", d, re.M)
    )
    lines = document.split("valuesObject:\n", 1)[1].splitlines(keepends=True)
    indent = len(lines[0]) - len(lines[0].lstrip())
    block = []
    for line in lines:
        if line.strip() and len(line) - len(line.lstrip()) < indent:
            break
        block.append(line)
    return textwrap.dedent("".join(block))
