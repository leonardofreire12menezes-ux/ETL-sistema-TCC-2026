"""Limpeza do banco ao fim da suíte.

Os testes de integração gravam relatórios e emissões da "Empresa Teste (pytest)".
Sem esta limpeza, a empresa de teste apareceria no painel e na consulta pública.
"""
import pytest
from sqlalchemy import text

from testes.apoio import NOME_EMPRESA_TESTE


def remover_empresa_teste():
    from app.db.database import SessionLocal

    with SessionLocal() as db:
        id_empresa = db.execute(
            text("select id from empresas where razao_social = :nome"), {"nome": NOME_EMPRESA_TESTE}
        ).scalar()
        if id_empresa is None:
            return
        relatorios = "select id from relatorios where id_empresa = :id"
        emissoes = f"select id from emissoes where id_relatorio in ({relatorios})"
        for comando in (
            f"delete from alertas where id_emissao in ({emissoes})",
            f"delete from linhagens where id_emissao in ({emissoes})",
            f"delete from emissoes where id_relatorio in ({relatorios})",
            f"delete from logs_etl where id_relatorio in ({relatorios})",
            "delete from relatorios where id_empresa = :id",
            "delete from empresas where id = :id",
        ):
            db.execute(text(comando), {"id": id_empresa})
        db.commit()


@pytest.fixture(scope="session", autouse=True)
def limpar_dados_de_teste():
    yield
    try:
        remover_empresa_teste()
    except Exception:
        # Sem banco disponível (testes puramente unitários), não há o que limpar.
        pass
