#!/usr/bin/env python3
"""INFRA-1729: un pin OBLIGATORIO a un hostname exige tolerar todo taint que ese
nodo pueda adquirir. Si no se toleran, el componente no se clava: se deja al scheduler.

El 11-12-2026 (INFRA-1728) ks5-cp-3 entró en DiskPressure con su taint
node.kubernetes.io/disk-pressure:NoSchedule. argocd-repo-server y agentgateway-mcp
llevaban nodeAffinity requiredDuringScheduling a kubernetes.io/hostname=ks5-cp-3 y
sólo toleraban not-ready, unreachable y control-plane: los dos quedaron Pending sin
alternativa. Sin repo-server ninguna Application renderiza (ComparisonError en
todas) y las rutas MCP devolvían 503.

Recorre los YAML del repo — manifiestos sueltos, values de chart y los `helm.values`
en línea de las Applications de ArgoCD — y sale con código 1 si encuentra un pin de
hostname sin las toleraciones. Con afinidad PREFERIDA o sin pin no dice nada: ahí el
scheduler tiene adónde moverse y no se produce la caída total.

Uso: check_hostname_pin_tolerations.py [fichero|directorio ...]
Sin argumentos recorre el repo salvo docs/, templates/ y tests/.
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]

# Los taints que el kubelet de un nodo puede ponerle. memory-pressure entra aunque
# no haya disparado nunca: el criterio es "todo taint que ese nodo puede adquirir".
TAINTS = (
    "node.kubernetes.io/disk-pressure",
    "node.kubernetes.io/memory-pressure",
)

EFECTO = "NoSchedule"
EXCLUIDAS = (".git/", "docs/", "templates/", "tests/")
# La ruta del pod spec de un manifiesto de trabajo: no se nombra en el mensaje.
RUTA_POD = ["spec", "template", "spec"]


def tolera(toleration: dict, taint: str) -> bool:
    """¿Esta toleración cubre el taint `taint` (effect NoSchedule)?

    Sin `key` o con `operator: Exists` tolera de forma amplia; con `Equal` hace
    falta que el value coincida con el effect que pone el kubelet.
    """
    if toleration.get("effect") not in (None, "", EFECTO):
        return False
    key = toleration.get("key")
    if key is not None and key != taint:
        return False
    if toleration.get("operator", "Equal") == "Exists":
        return True
    return toleration.get("value") == EFECTO


def toleraciones_aplicables(ancestros: list[dict], raiz: dict) -> list[dict]:
    """Las toleraciones del pod spec (hermanas de `affinity`) o, en values de chart,
    las de la raíz o el bloque `global`, que es como el chart argo-cd las aplica."""
    for ancestro in reversed(ancestros):
        candidate = ancestro.get("tolerations")
        if isinstance(candidate, list):
            return candidate
    for candidate in (raiz.get("tolerations"), (raiz.get("global") or {}).get("tolerations")):
        if isinstance(candidate, list):
            return candidate
    return []


def pines_de_un_bloque(afinidad: dict) -> list[str]:
    """Hostnames fijados con OBLIGATORIEDAD en este bloque de nodeAffinity.

    `matchExpressions` con key kubernetes.io/hostname y `matchFields` con
    metadata.name son las dos formas de clavarse a un nodo concreto. `NotIn`
    excluye nodos y deja alternativas, así que no es un pin.
    """
    required = afinidad.get("requiredDuringSchedulingIgnoredDuringExecution")
    if not isinstance(required, dict):
        return []
    fijados: list[str] = []
    for term in required.get("nodeSelectorTerms") or []:
        if not isinstance(term, dict):
            continue
        expressions = [e for e in (term.get("matchExpressions") or []) if isinstance(e, dict)]
        expressions += [e for e in (term.get("matchFields") or []) if isinstance(e, dict)]
        for expression in expressions:
            field_ref = expression.get("fieldRef")
            key = expression.get("key")
            if key is None and isinstance(field_ref, dict):
                key = field_ref.get("fieldPath")
            if key not in ("kubernetes.io/hostname", "metadata.name"):
                continue
            if expression.get("operator") != "In":
                continue
            fijados.extend(str(valor) for valor in (expression.get("values") or []))
    return fijados


def ruta_legible(ruta: list[str]) -> str:
    if ruta[:3] == RUTA_POD:
        ruta = ruta[3:]
    return ".".join(ruta)


def revisar(
    nodo: dict,
    fichero: Path,
    raiz: dict,
    ancestros: list[dict],
    ruta: list[str],
    componente: str,
) -> list[str]:
    """Violaciones de este nodo y de todo lo que cuelgue de él."""
    ancestros_aqui = ancestros + [nodo]
    violaciones: list[str] = []

    afinidad = nodo.get("affinity")
    if isinstance(afinidad, dict) and isinstance(afinidad.get("nodeAffinity"), dict):
        fijados = pines_de_un_bloque(afinidad["nodeAffinity"])
        if fijados:
            toleradas = toleraciones_aplicables(ancestros_aqui, raiz)
            faltan = [
                taint
                for taint in TAINTS
                if not any(
                    tolera(t, taint) for t in toleradas if isinstance(t, dict)
                )
            ]
            if faltan:
                sufijo = ruta_legible(ruta)
                nombre = f"{componente} ({sufijo})" if sufijo else componente
                violaciones.append(
                    f"{fichero}: {nombre} fija kubernetes.io/hostname="
                    f"{','.join(fijados)} y no tolera {', '.join(faltan)}"
                )

    for clave, valor in nodo.items():
        if isinstance(valor, dict):
            violaciones += revisar(
                valor, fichero, raiz, ancestros_aqui, ruta + [str(clave)], componente
            )
        elif isinstance(valor, list):
            for item in valor:
                if isinstance(item, dict):
                    violaciones += revisar(
                        item, fichero, raiz, ancestros_aqui, ruta + [str(clave)], componente
                    )
        elif clave == "values" and isinstance(valor, str):
            # `helm.values` en línea de una Application: son YAML dentro del YAML.
            try:
                cargado = yaml.safe_load(valor)
            except yaml.YAMLError:
                continue
            if isinstance(cargado, dict):
                violaciones += revisar(cargado, fichero, cargado, [], [], componente)
    return violaciones


def ficheros_yaml(rutas: list[Path]) -> list[Path]:
    encontrados: list[Path] = []
    for ruta in rutas:
        if ruta.is_file():
            encontrados.append(ruta)
            continue
        for candidato in sorted(list(ruta.rglob("*.yaml")) + list(ruta.rglob("*.yml"))):
            try:
                relativa = candidato.relative_to(ROOT)
            except ValueError:
                relativa = candidato
            texto = relativa.as_posix()
            if any(texto.startswith(prefijo) or f"/{prefijo}" in texto for prefijo in EXCLUIDAS):
                continue
            if candidato.is_file():
                encontrados.append(candidato)
    return encontrados


def nombre_documento(documento: dict, fichero: Path) -> str:
    kind = documento.get("kind")
    nombre = (documento.get("metadata") or {}).get("name")
    if kind and nombre:
        return f"{kind}/{nombre}"
    return str(nombre or kind or fichero.name)


def main(argumentos: list[str]) -> int:
    ficheros = ficheros_yaml([Path(a) for a in argumentos] or [ROOT])

    violaciones: list[str] = []
    for fichero in ficheros:
        try:
            documentos = list(yaml.safe_load_all(fichero.read_text(encoding="utf-8")))
        except (yaml.YAMLError, UnicodeDecodeError) as error:
            print(f"AVISO: {fichero}: no se puede leer como YAML ({error})", file=sys.stderr)
            continue
        for documento in documentos:
            if isinstance(documento, dict):
                violaciones += revisar(
                    documento,
                    fichero,
                    documento,
                    [],
                    [],
                    nombre_documento(documento, fichero),
                )

    for violacion in violaciones:
        print(f"VIOLACION: {violacion}")
    if violaciones:
        print(
            f"\n{len(violaciones)} violación(es) de la regla INFRA-1729: un pin obligatorio "
            f"a un hostname debe tolerar {', '.join(TAINTS)}, o no se clava (INFRA-1728)."
        )
        return 1
    print(f"OK: {len(ficheros)} ficheros, cero pines de hostname sin toleración.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
