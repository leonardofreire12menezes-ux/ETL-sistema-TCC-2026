"""Alertas de aumento de emissões (RF08 / UC05 / UC06).

Após cada carga, compara o valor consolidado de cada escopo da empresa com o ano
anterior. Se o aumento percentual ultrapassar o limiar configurado, grava um
registro na tabela `alertas`, vinculado à emissão do ano atual.

Limiar: variável de ambiente ALERTA_LIMIAR_PERCENTUAL (padrão 10).
Severidade: "media" acima do limiar; "alta" acima do dobro do limiar.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Alerta
from app.services.consolidacao import comparaveis, consolidar

TIPO = "aumento_emissao"


def _br(valor, casas=2) -> str:
    """Formata número no padrão brasileiro: 1.234,56."""
    return f"{float(valor):,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def limiar_percentual() -> Decimal:
    try:
        valor = Decimal(os.getenv("ALERTA_LIMIAR_PERCENTUAL", "10"))
    except Exception:
        valor = Decimal(10)
    return valor if valor >= 0 else Decimal(10)


def gerar_alertas(db: Session, id_empresa: int) -> list[dict]:
    """Gera (sem duplicar) os alertas de aumento da empresa e devolve os novos."""
    limiar = limiar_percentual()
    linhas, _ = consolidar(db)
    da_empresa = {(l["escopo"], l["ano"]): l for l in linhas if l["id_empresa"] == id_empresa}
    agora = datetime.now(timezone.utc)
    novos = []

    for (escopo, ano), atual in sorted(da_empresa.items()):
        anterior = da_empresa.get((escopo, ano - 1))
        if anterior is None or anterior["valor"] <= 0 or not comparaveis(atual, anterior):
            continue
        variacao = (Decimal(str(atual["valor"])) - Decimal(str(anterior["valor"]))) / Decimal(str(anterior["valor"])) * 100
        if variacao <= limiar:
            continue

        id_emissao = atual["ids_emissao"][0]
        ja_existe = db.scalar(
            select(Alerta.id).where(Alerta.id_emissao == id_emissao, Alerta.tipo == TIPO)
        )
        if ja_existe:
            continue

        severidade = "alta" if variacao > limiar * 2 else "media"
        descricao = (
            f"{atual['empresa']}: {escopo} subiu {_br(variacao, 1)}% em {ano} "
            f"({_br(anterior['valor'])} → {_br(atual['valor'])} tCO₂e)."
        )
        db.add(Alerta(
            id_emissao=id_emissao, tipo=TIPO, severidade=severidade, descricao=descricao,
            percentual_variacao=round(variacao, 2), limiar=limiar, data_alerta=agora,
            visualizado=False, data_criacao=agora,
        ))
        novos.append({"escopo": escopo, "ano": ano, "variacao_percentual": float(round(variacao, 2)),
                      "severidade": severidade, "descricao": descricao})
    db.commit()
    return novos
