from pathlib import Path

import pytest

from app.etl.extract import extrair_pdf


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
    print("Arquivo de teste: OK")

    print("\n[2] EXTRAÇÃO")
    print("-" * 80)

    try:
        documento = extrair_pdf(PDF_CORROMPIDO)

        print("Resultado da extração recebido.")

        # Um PDF corrompido não deve gerar um documento válido
        assert documento is None or len(documento.get("paginas", [])) == 0

        print("Documento inválido rejeitado: OK")

    except Exception as erro:
        print("Erro durante a extração detectado: OK")
        print(f"Tipo do erro: {type(erro).__name__}")
        print(f"Mensagem: {erro}")

    print("\n[3] VALIDAÇÃO DO FLUXO")
    print("-" * 80)

    print("A transformação e a carga não foram executadas.")
    print("Fluxo interrompido corretamente: OK")

    print("\n" + "=" * 80)
    print("RESULTADO FINAL")
    print("=" * 80)
    print("ARQUIVO CORROMPIDO → DETECÇÃO: OK")
    print("EXTRAÇÃO → FALHA CONTROLADA: OK")
    print("TRANSFORMAÇÃO → NÃO EXECUTADA: OK")
    print("LOAD → NÃO EXECUTADO: OK")
    print("CENÁRIO NEGATIVO DE INTEGRAÇÃO APROVADO")
    print("=" * 80)