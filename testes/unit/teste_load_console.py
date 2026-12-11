"""O load.py não pode quebrar quando o console é cp1252 e o texto traz acento combinado (U+0301).

Regressão: no Windows, o print de "Relatório criado: Relatório..." levantava UnicodeEncodeError,
a carga o tratava como dado inválido e descartava a emissão (422 "não foi possível concluir a carga").
"""
import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def test_load_imprime_acento_combinado_com_console_cp1252():
    codigo = (
        "import app.etl.load\n"
        "print('Relatório criado: Relato\\u0301rio de Sustentabilidade 2025.pdf')\n"
    )
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
    r = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, env=env, capture_output=True, timeout=60)
    saida = r.stdout.decode("cp1252", errors="replace")
    assert r.returncode == 0, r.stderr.decode("cp1252", errors="replace")[-400:]
    assert "Relat" in saida
