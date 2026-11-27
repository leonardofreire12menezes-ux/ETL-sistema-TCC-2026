import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import subprocess

import pytest

from app.db.database import SessionLocal
from app.db.models import Relatorio, Emissao


@pytest.fixture
def db():
    session = SessionLocal()

    try:
        yield session
    finally:
        session.close()

def test_caixa_preta_sucesso(db):

    print("\n" + "=" * 80)
    print("TESTE DE CAIXA-PRETA - PROCESSAMENTO DE PDF VÁLIDO")
    print("=" * 80)

    # 1. ENTRADA
    print("\n[1] ENTRADA DO SISTEMA")
    print("-" * 80)

    pdf = Path("testes/unit/pdf_teste.pdf")
    from testes.apoio import id_empresa_teste

    id_empresa = str(id_empresa_teste())

    assert pdf.exists()

    print(f"PDF: {pdf}")
    print(f"ID da empresa: {id_empresa}")
    print("Arquivo de entrada encontrado: OK")

    # 2. EXECUÇÃO EXTERNA DO SISTEMA
    print("\n[2] EXECUTANDO O PIPELINE")
    print("-" * 80)

    comando = [
        sys.executable,
        "-m",
        "app.etl.pipeline",
        id_empresa,
        str(pdf)
    ]

    print("Comando executado:")
    print(" ".join(comando))

    resultado = subprocess.run(
        comando,
        capture_output=True,
        text=True
    )

    print(f"\nCódigo de retorno: {resultado.returncode}")

    print("\nSaída do sistema:")
    print(resultado.stdout)

    if resultado.stderr:
        print("\nMensagens adicionais:")
        print(resultado.stderr)

    assert resultado.returncode == 0

    print("\nPipeline executado com sucesso: OK")

    # 3. VERIFICAÇÃO DA SAÍDA NO BANCO
    print("\n[3] VERIFICANDO RESULTADO NO BANCO")
    print("-" * 80)

    relatorio = (
        db.query(Relatorio)
        .filter(Relatorio.nome_arquivo == pdf.name)
        .order_by(Relatorio.id.desc())
        .first()
    )

    assert relatorio is not None

    print("Relatório encontrado no banco: OK")
    print(f"ID do relatório: {relatorio.id}")
    print(f"Arquivo: {relatorio.nome_arquivo}")

    emissoes = (
        db.query(Emissao)
        .filter(Emissao.id_relatorio == relatorio.id)
        .all()
    )

    print(f"\nEmissões encontradas: {len(emissoes)}")

    assert len(emissoes) == 3

    print("Quantidade de emissões: 3 - OK")

    # 4. VERIFICAÇÃO DOS RESULTADOS ESPERADOS
    print("\n[4] VALIDANDO OS RESULTADOS")
    print("-" * 80)

    valores = {
        emissao.valor_normalizado
        for emissao in emissoes
    }

    unidades = {
        emissao.unidade_normalizada
        for emissao in emissoes
    }

    assert valores == {150.0, 200.0, 500.0}
    assert unidades == {"tCO2e"}

    print("Escopo 1: 150 tCO2e - OK")
    print("Escopo 2: 200 tCO2e - OK")
    print("Escopo 3: 500 tCO2e - OK")
    print("Unidade normalizada: tCO2e - OK")

    # 5. RESULTADO
    print("\n" + "=" * 80)
    print("RESULTADO FINAL")
    print("=" * 80)

    print("PDF válido: OK")
    print("Pipeline executado: OK")
    print("Relatório persistido: OK")
    print("3 emissões persistidas: OK")
    print("Valores esperados: OK")
    print("Unidade tCO2e: OK")

    print("\nTESTE DE CAIXA-PRETA APROVADO")
    print("=" * 80)

# Cenario negativo
def test_caixa_preta_arquivo_inexistente():

    print("\n" + "=" * 80)
    print("TESTE DE CAIXA-PRETA - ARQUIVO INEXISTENTE")
    print("=" * 80)

    # 1. ENTRADA INVÁLIDA
    print("\n[1] ENTRADA DO SISTEMA")
    print("-" * 80)

    arquivo_inexistente = Path(
        "testes/unit/pdf_que_nao_existe.pdf"
    )

    from testes.apoio import id_empresa_teste

    id_empresa = str(id_empresa_teste())

    print(f"Arquivo informado: {arquivo_inexistente}")
    print(f"ID da empresa: {id_empresa}")

    assert not arquivo_inexistente.exists()

    print("Arquivo realmente não existe: OK")

    # 2. EXECUÇÃO EXTERNA
    print("\n[2] EXECUTANDO O PIPELINE")
    print("-" * 80)

    comando = [
        sys.executable,
        "-m",
        "app.etl.pipeline",
        id_empresa,
        str(arquivo_inexistente)
    ]

    print("Comando executado:")
    print(" ".join(comando))

    resultado = subprocess.run(
        comando,
        capture_output=True,
        text=True
    )

    print(f"\nCódigo de retorno: {resultado.returncode}")

    print("\nSaída do sistema:")
    print(resultado.stdout)

    if resultado.stderr:
        print("\nMensagens adicionais:")
        print(resultado.stderr)

    # 3. VALIDAÇÃO DO ERRO
    print("\n[3] VALIDANDO O COMPORTAMENTO DE ERRO")
    print("-" * 80)

    assert resultado.returncode != 0

    print("Código de erro retornado: OK")

    saida = resultado.stdout + resultado.stderr

    assert "Pipeline finalizado com erro." in saida
    assert "não existe" in saida

    print("Mensagem de erro esperada encontrada: OK")

    # 4. RESULTADO
    print("\n" + "=" * 80)
    print("RESULTADO FINAL")
    print("=" * 80)

    print("Arquivo inexistente: OK")
    print("Pipeline rejeitou a entrada: OK")
    print("Código de erro retornado: OK")
    print("Mensagem de erro apresentada: OK")

    print("\nTESTE DE CAIXA-PRETA - ARQUIVO INEXISTENTE APROVADO")
    print("=" * 80)