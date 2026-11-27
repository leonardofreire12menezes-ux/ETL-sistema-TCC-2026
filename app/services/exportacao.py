"""Exportação de tabelas em CSV ou JSON (RF10)."""
from __future__ import annotations

import csv
import io
import json

from fastapi.responses import Response


def responder_tabela(linhas: list[dict], formato: str, nome: str) -> Response:
    """Devolve as linhas em CSV (separador ';' e UTF-8 com BOM, abre no Excel) ou JSON."""
    if formato == "json":
        conteudo = json.dumps(linhas, ensure_ascii=False, indent=1)
        return Response(
            conteudo,
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{nome}.json"'},
        )
    saida = io.StringIO()
    if linhas:
        escritor = csv.DictWriter(saida, fieldnames=list(linhas[0].keys()), delimiter=";")
        escritor.writeheader()
        for linha in linhas:
            # Evita que uma célula seja interpretada como fórmula pelo Excel.
            escritor.writerow({
                chave: ("'" + valor if isinstance(valor, str) and valor[:1] in "=+-@" else valor)
                for chave, valor in linha.items()
            })
    return Response(
        "﻿" + saida.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nome}.csv"'},
    )
