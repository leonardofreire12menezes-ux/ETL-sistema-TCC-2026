from pathlib import Path

import pytest

from app.db.database import SessionLocal
from app.db.models import Relatorio
from app.etl.extract import calcular_md5, extrair_pdf
from app.etl.pipeline import rodar_pipeline_esg
from testes.apoio import id_empresa_teste


PDF_CORROMPIDO = Path("testes/unit/pdf_corrompido.pdf")


def test_integracao_pdf_corrompido():
    print("\n" + "=" * 80)
    print("TESTE DE INTEGRAÇÃO - CENÁRIO NEGATIVO")
    print("=" * 80)

    print("\n[1] VALIDAÇÃO DO ARQUIVO")
    print("-" * 80)

    assert PDF_CORROMPIDO.exists(), (
        f"Arquivo de teste não encontrado: {PDF_CORROMPIDO}"
    )

    print(f"Arquivo encontrado: {PDF_CORROMPIDO}")

    print("\n[2] EXTRAÇÃO")
    print("-" * 80)

    # A extração precisa falhar de forma controlada (exceção), e não devolver
    # um documento vazio que siga adiante no fluxo.
    with pytest.raises(Exception) as erro:
        extrair_pdf(PDF_CORROMPIDO)

    print(f"Erro controlado: {type(erro.value).__name__}: {erro.value}")

    print("\n[3] PIPELINE COMPLETO")
    print("-" * 80)

    with pytest.raises(Exception):
        rodar_pipeline_esg(id_empresa=id_empresa_teste(), caminho_pdf=str(PDF_CORROMPIDO))

    print("\n[4] BANCO DE DADOS")
    print("-" * 80)

    # Nenhum relatório pode ter sido gravado para o arquivo corrompido.
    with SessionLocal() as session:
        gravado = (
            session.query(Relatorio)
            .filter(Relatorio.hash_md5 == calcular_md5(PDF_CORROMPIDO))
            .first()
        )

    assert gravado is None

    print("Nenhum relatório gravado: OK")
    print("\nCENÁRIO NEGATIVO DE INTEGRAÇÃO APROVADO")
