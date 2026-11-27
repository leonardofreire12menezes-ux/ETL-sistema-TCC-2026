"""Apoio aos testes que usam o banco: garante uma empresa própria de teste.

Antes, os testes dependiam de existir a empresa de id 1 no banco. Agora cada
execução usa (ou cria, uma única vez) a "Empresa Teste (pytest)".
"""
from datetime import datetime, timezone
from functools import lru_cache

from app.db.database import SessionLocal
from app.db.models import Empresa, Setor

NOME_EMPRESA_TESTE = "Empresa Teste (pytest)"


@lru_cache(maxsize=1)
def id_empresa_teste() -> int:
    agora = datetime.now(timezone.utc)
    with SessionLocal() as db:
        empresa = db.query(Empresa).filter(Empresa.razao_social == NOME_EMPRESA_TESTE).first()
        if empresa:
            return empresa.id
        setor = db.query(Setor).filter(Setor.nome == "Teste").first()
        if setor is None:
            setor = Setor(nome="Teste", codigo="TESTE", descricao="Setor usado pelos testes automatizados.",
                          data_criacao=agora, data_modificacao=agora)
            db.add(setor)
            db.flush()
        empresa = Empresa(razao_social=NOME_EMPRESA_TESTE, id_setor=setor.id,
                          data_criacao=agora, data_modificacao=agora)
        db.add(empresa)
        db.commit()
        return empresa.id
