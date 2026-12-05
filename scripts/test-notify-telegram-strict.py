#!/usr/bin/env python3
"""Self-check del guard de credenciales de notify-telegram (INFRA-1669).

El reusable pasa `strict: 'false'` con la intención de que un aviso perdido no
tumbar un job; el guard de `faltan token o chat_id` lo ignoraba y devolvía 1
siempre, dejando el job notify en rojo en los repos sin los secretos
TELEGRAM_CI_* / OPENCLAW_TELEGRAM_* (plan free) en cada run cancelado.

Se ejecuta solo, sin tocar Telegram:
    python3 scripts/test-notify-telegram-strict.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".github" / "actions" / "notify-telegram" / "notify_telegram.py"

# Grupo silenciado: con credenciales presentes el script baja por el camino
# normal sin llamar a la API (el aviso queda en el resumen del job).
GRUPO = '-1003975290449'


def correr(**extra) -> subprocess.CompletedProcess:
    entorno = {k: v for k, v in os.environ.items()
               if not k.startswith(('NOTIFY_', 'GITHUB_OUTPUT', 'GITHUB_STEP_SUMMARY'))}
    entorno['NOTIFY_TEXT'] = 'aviso de prueba'
    entorno.update({k: v for k, v in extra.items() if v is not None})
    return subprocess.run([sys.executable, str(SCRIPT)],
                          capture_output=True, text=True, env=entorno)


class TestGuardCredenciales(unittest.TestCase):
    def test_sin_credenciales_strict_false_sale_0_con_warning(self):
        r = correr(NOTIFY_STRICT='false')
        self.assertEqual(r.returncode, 0, f'stdout={r.stdout} stderr={r.stderr}')
        self.assertIn('::warning::faltan token o chat_id', r.stderr)
        self.assertNotIn('::error::', r.stderr)

    def test_sin_credenciales_strict_true_sigue_fallando(self):
        r = correr(NOTIFY_STRICT='true')
        self.assertEqual(r.returncode, 1)
        self.assertIn('::error::faltan token o chat_id', r.stderr)

    def test_sin_credenciales_sin_strict_es_stricto_por_defecto(self):
        r = correr()
        self.assertEqual(r.returncode, 1)
        self.assertIn('::error::faltan token o chat_id', r.stderr)

    def test_con_credenciales_no_dispara_el_guard(self):
        # Camino feliz: con token y chat el guard no interfiere; el grupo
        # silenciado lo deja salir 0 sin red.
        r = correr(NOTIFY_TOKEN='123:abc', NOTIFY_CHAT_ID=GRUPO, NOTIFY_STRICT='false')
        self.assertEqual(r.returncode, 0, f'stdout={r.stdout} stderr={r.stderr}')
        self.assertNotIn('faltan token o chat_id', r.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
