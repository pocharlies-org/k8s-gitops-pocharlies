#!/usr/bin/env python3
"""Check `tests-en-ci`, estándar de la org (INFRA-1654): ningún test se queda fuera de la CI.

Origen: dgx-messages listaba sus ficheros de pytest a mano en `ci.yml` y uno no corrió nunca; sus arneses de navegador
no estaban en ninguna CI (DGX-1998). Como `duplicados`, solo cuenta lo que AÑADE o TOCA la PR, para que ningún repo
nazca en rojo por una deuda que no es de quien llega. Falla si la PR deja:
  1. un fichero de test (añadido o modificado) que ningún `run:` de `.github/workflows/*.y*ml` ejecuta;
  2. una lista de ficheros de test escrita a mano (>= 3 en una línea) en un workflow que la PR toca.

Qué es un test: `test_*.py`, `*_test.py`, `*.test.*`, `*.spec.*` y los globs de `--patrones` (p. ej.
`tests/messages/*-harness.mjs`). Cuándo lo ejecuta la CI: un comando de un `run:` de los workflows de la cabeza que
llama a un runner de su lenguaje (pytest, unittest, node, vitest, jest, go, npm, make, tox…; no cuenta un
`pip/npm install`) y
  - lo nombra con su ruta, o
  - nombra un directorio que lo contiene, o un script que no es test en ese directorio (un `run-all` que descubre), o
  - no pasa rutas a un runner que descubre solo (`pytest`, `npm test`, `make test`, `tox`…).
Es estático: no ve dentro de un Makefile ni de un script, y eso cuenta como la última regla. Lo que no cubre se excluye
con `--excluir` (globs) y `--motivo` obligatorio; los dos salen en el informe.

Salidas: 0 bien · 1 test fuera de la CI o lista a mano · 2 uso inválido. Informe a stdout y a $GITHUB_STEP_SUMMARY.

Uso:
    tests_en_ci.py --base <sha|''> --head <sha> [--workdir .] [--patrones g,g] [--excluir g,g --motivo "…"]
    # --base vacío: todo el árbol de la cabeza cuenta como tocado (auditoría completa o primer commit).
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from fnmatch import fnmatch
from pathlib import PurePosixPath

PATRONES_DEFECTO = ("test_*.py", "*_test.py", "*.test.*", "*.spec.*")
RUNNERS = {"pytest", "unittest", "node", "vitest", "jest", "mocha", "go", "deno", "bun", "phpunit", "rspec",
           "npm", "pnpm", "yarn", "make", "tox", "nox"}
DESCUBRE_SOLO = {"pytest", "unittest", "vitest", "jest", "mocha", "tox", "nox"}
# Un runner solo ejecuta los ficheros de su lenguaje (`pytest tests/` no corre los `.mjs` de tests/); el resto, todo.
JS = (".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx")
LENGUAJE = {"pytest": (".py",), "unittest": (".py",), "go": (".go",), "node": JS, "vitest": JS, "jest": JS, "mocha": JS,
            "deno": JS, "bun": JS}
INSTALA = re.compile(r"\b(?:pip3?|npm|pnpm|yarn|apt-get|apt|brew|go)\s+(?:install|add|i|get)\b")
RUTA = re.compile(r"[\w.-]*(?:/[\w.*-]*)+|[\w.-]+\.(?:py|m?js|cjs|ts|tsx|jsx|go)")
SHA = re.compile(r"[0-9a-f]{40}")


def git(workdir: str, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=workdir, check=True, capture_output=True, text=True).stdout


def globs(texto: str) -> list[str]:
    return [g.strip() for g in texto.split(",") if g.strip()]


def es_test(ruta: str, patrones: list[str]) -> bool:
    nombre = PurePosixPath(ruta).name
    return any(fnmatch(nombre, p) for p in PATRONES_DEFECTO) or any(fnmatch(ruta, p) for p in patrones)


def comandos(texto: str) -> list[list[str]]:
    """Los comandos simples de los `run:` de un workflow, en palabras: sin comentarios ni otras claves de YAML, con las
    continuaciones `\\` unidas y partidos por `&&`, `||`, `;` y `|`."""
    salida = []
    for ln in re.sub(r"\\\n\s*", " ", texto).splitlines():
        if not ln.strip() or ln.lstrip().startswith("#"):
            continue
        if clave := re.match(r"\s*(?:-\s*)?([\w-]+):(?:\s+(.*))?$", ln):
            if clave[1] != "run":
                continue
            ln = clave[2] or ""
        salida += [c.split() for c in re.split(r"&&|\|\||;|\|", ln) if c.split()]
    return salida


def rutas_de(palabras: list[str]) -> list[str]:
    limpias = (w.strip("\"'") for w in palabras)
    return [w.removeprefix("./").rstrip("/") for w in limpias if RUTA.fullmatch(w)]


def runner(palabras: list[str]) -> str | None:
    if INSTALA.search(" ".join(palabras)):
        return None
    return next((w for w in palabras if w in RUNNERS), None)


def cubierto(test: str, cmds: list[list[str]], patrones: list[str]) -> bool:
    for palabras in cmds:
        if not (quien := runner(palabras)) or not test.endswith(LENGUAJE.get(quien, ("",))):
            continue
        rutas = rutas_de(palabras)
        dirs = [str(PurePosixPath(r).parent) if PurePosixPath(r).suffix else r
                for r in rutas if not es_test(r, patrones)]
        if test in rutas or any(d in ("", ".") or test.startswith(d + "/") for d in dirs):
            return True
        if not rutas and (quien in DESCUBRE_SOLO or "test" in palabras or "--test" in palabras):
            return True
    return False


def listas_a_mano(texto: str, patrones: list[str]) -> list[str]:
    return [" ".join(c)[:160] for c in comandos(texto) if len({r for r in rutas_de(c) if es_test(r, patrones)}) >= 3]


def revisar(workdir: str, base: str, head: str, patrones: list[str], excluir: list[str]) -> tuple[list[str], list[str]]:
    if base:
        tocados = git(workdir, "diff", "--name-only", "--diff-filter=AMR", f"{base}...{head}").split()
    else:
        tocados = git(workdir, "ls-tree", "-r", "--name-only", head).split()
    nombres = git(workdir, "ls-tree", "-r", "--name-only", head, ".github/workflows/").split()
    workflows = {w: git(workdir, "show", f"{head}:{w}") for w in nombres if w.endswith((".yml", ".yaml"))}
    cmds = [c for texto in workflows.values() for c in comandos(texto)]
    excluidos = [t for t in tocados if es_test(t, patrones) and any(fnmatch(t, g) for g in excluir)]
    errores = [f"{t}: ningún job de CI lo ejecuta" for t in tocados
               if es_test(t, patrones) and t not in excluidos and not cubierto(t, cmds, patrones)]
    for w in sorted(set(tocados) & set(workflows)):
        errores += [f"{w}: lista de tests a mano (que la CI los descubra): {ln}" for ln in listas_a_mano(workflows[w], patrones)]
    return errores, excluidos


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--base", required=True)
    p.add_argument("--head", required=True)
    p.add_argument("--workdir", default=".")
    p.add_argument("--patrones", default="")
    p.add_argument("--excluir", default="")
    p.add_argument("--motivo", default="")
    a = p.parse_args()
    if not SHA.fullmatch(a.head) or (a.base and not SHA.fullmatch(a.base)):
        print("tests-en-ci: --base y --head son SHAs completos (base vacía = todo el árbol)", file=sys.stderr)
        return 2
    if globs(a.excluir) and not a.motivo.strip():
        print("tests-en-ci: --excluir sin --motivo: una exclusión sin motivo reabre el agujero", file=sys.stderr)
        return 2
    errores, excluidos = revisar(a.workdir, a.base, a.head, globs(a.patrones), globs(a.excluir))
    alcance = f"{a.base[:7]}...{a.head[:7]}" if a.base else f"todo el árbol de {a.head[:7]}"
    informe = [f"## tests-en-ci ({alcance})", ""]
    informe += [f"- ❌ {e}" for e in errores] or ["- ✅ todo test que toca la PR lo ejecuta algún job de CI"]
    if excluidos:
        informe += ["", f"Excluidos a propósito ({a.motivo.strip()}):", *[f"- {t}" for t in excluidos]]
    texto = "\n".join(informe) + "\n"
    print(texto)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(texto)
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main())
