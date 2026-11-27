from pathlib import Path
import pymupdf

from app.etl.extract import extrair_pdf
from app.etl.transform import transformar_documento
from app.etl.load import executar_carga

from app.db.database import SessionLocal
from app.db.models import Empresa, Relatorio, Emissao

def test_etl_completo():
    print("\n" + "=" * 80)
    print("TESTE DE CAIXA-BRANCA - ETL COMPLETO")
    print("=" * 80)

    # 1. PDF DE TESTE
    caminho = Path("testes/unit/pdf_teste.pdf")

    print("\n[1] Utilizando PDF de teste:")
    print(f"{caminho}")

    assert caminho.exists()

    print("PDF encontrado com sucesso.")
    print(f"Nome: {caminho.name}")
    print(f"Tamanho: {caminho.stat().st_size} bytes")

    # 2. EXTRACT
    print("\n" + "-" * 80)
    print("ETAPA 1 - EXTRACT")
    print("-" * 80)

    print("[2] Executando extrair_pdf()...")

    documento = extrair_pdf(caminho)

    print("Documento extraído com sucesso.")
    print(f"Nome: {documento['nome_arquivo']}")
    print(f"MD5: {documento['hash_md5']}")
    print(f"Páginas: {documento['quantidade_paginas']}")

    assert isinstance(documento, dict)
    assert documento["nome_arquivo"] == caminho.name
    assert documento["quantidade_paginas"] == 1
    assert documento["hash_md5"]

    print("\nVerificações do EXTRACT:")
    print("Documento retornado como dicionário: OK")
    print("Nome do arquivo identificado: OK")
    print("MD5 calculado: OK")
    print("Quantidade de páginas identificada: OK")

    # 3. TRANSFORM
    print("\n" + "-" * 80)
    print("ETAPA 2 - TRANSFORM")
    print("-" * 80)

    print("[3] Executando transformar_documento()...")

    emissoes = transformar_documento(documento)

    print(f"Emissões identificadas: {len(emissoes)}")

    for indice, emissao in enumerate(emissoes, start=1):
        print(f"\nEmissão {indice}:")
        print(f"Empresa: {emissao['nome_empresa']}")
        print(f"Escopo: {emissao['escopo']}")
        print(f"Ano: {emissao['ano_referencia']}")
        print(
            f"Valor original: "
            f"{emissao['valor_original']} "
            f"{emissao['unidade_original']}"
        )
        print(
            f"Valor normalizado: "
            f"{emissao['valor_normalizado']} "
            f"{emissao['unidade_normalizada']}"
        )
        print(f"Página: {emissao['pagina']}")

    assert isinstance(emissoes, list)
    assert len(emissoes) == 3

    print("\nVerificações do TRANSFORM:")
    print("Resultado retornado como lista: OK")
    print("3 emissões identificadas: OK")

    escopos = {emissao["escopo"] for emissao in emissoes}

    assert "Escopo 1" in escopos
    assert "Escopo 2" in escopos
    assert "Escopo 3" in escopos

    print("Escopo 1 identificado: OK")
    print("Escopo 2 identificado: OK")
    print("Escopo 3 identificado: OK")

    assert all(
        emissao["ano_referencia"] == 2025
        for emissao in emissoes
    )

    print("Ano de referência identificado: OK")

    assert all(
        emissao["unidade_normalizada"] == "tCO2e"
        for emissao in emissoes
    )

    print("Unidades normalizadas para tCO2e: OK")

    # 4. BANCO DE DADOS
    print("\n" + "-" * 80)
    print("PREPARAÇÃO PARA O LOAD")
    print("-" * 80)

    print("[4] Abrindo conexão com o banco de dados...")

    db = SessionLocal()

    try:

        # ------------------------------------------------------
        # Localizar empresa existente
        # ------------------------------------------------------

        print("\n[5] Procurando uma empresa existente no banco...")

        from testes.apoio import id_empresa_teste

        empresa = db.get(Empresa, id_empresa_teste())

        assert empresa is not None

        print("Empresa encontrada:")
        print(f"ID: {empresa.id}")
        print(f"Razão social: {empresa.razao_social}")

        # ======================================================
        # 5. LOAD
        # ======================================================

        print("\n" + "-" * 80)
        print("ETAPA 3 - LOAD")
        print("-" * 80)

        print("[6] Executando executar_carga()...")

        # Fecha a sessão antes do LOAD porque
        # executar_carga() abre sua própria sessão.
        db.close()
        db = None

        resultado_load = executar_carga(
            emissoes,
            empresa.id
        )

        print("\nResultado do LOAD:")
        print(f"Relatórios: {resultado_load['relatorios']}")
        print(f"Emissões inseridas: {resultado_load['emissoes_inseridas']}")
        print(f"Emissões já existentes: {resultado_load['emissoes_existentes']}")
        print(f"Status: {resultado_load['status']}")

        assert resultado_load["status"] == "sucesso"
        assert resultado_load["relatorios"] == 1
        # O load é idempotente: na 1ª execução insere 3; nas seguintes reconhece as 3.
        assert resultado_load["emissoes_inseridas"] + resultado_load["emissoes_existentes"] == 3

        print("\nVerificações do LOAD:")
        print("Status de sucesso: OK")
        print("Relatório processado: OK")
        print("3 emissões processadas: OK")

        # ======================================================
        # 6. VERIFICAÇÃO NO BANCO
        # ======================================================

        print("\n" + "-" * 80)
        print("VERIFICAÇÃO FINAL NO BANCO")
        print("-" * 80)

        print("[7] Abrindo nova conexão com o banco...")

        db = SessionLocal()

        relatorio = (
            db.query(Relatorio)
            .filter(
                Relatorio.hash_md5 == documento["hash_md5"]
            )
            .first()
        )

        assert relatorio is not None

        print("Relatório encontrado no banco: OK")
        print(f"ID: {relatorio.id}")
        print(f"Arquivo: {relatorio.nome_arquivo}")
        print(f"MD5: {relatorio.hash_md5}")

        # ------------------------------------------------------
        # Consultar emissões
        # ------------------------------------------------------

        emissoes_banco = (
            db.query(Emissao)
            .filter(
                Emissao.id_relatorio == relatorio.id
            )
            .all()
        )

        assert len(emissoes_banco) == 3

        print("\nEmissões encontradas no banco:")

        for emissao in emissoes_banco:
            print(
                f"- {emissao.valor_normalizado} "
                f"{emissao.unidade_normalizada}"
            )

        print("\nQuantidade de emissões no banco: OK")

        # ======================================================
        # 7. RESULTADO
        # ======================================================

        print("\n" + "=" * 80)
        print("RESULTADO FINAL")
        print("=" * 80)

        print("EXTRACT    → OK")
        print("TRANSFORM  → OK")
        print("LOAD       → OK")
        print("POSTGRESQL → OK")

        print("\nTESTE ETL COMPLETO APROVADO")

    finally:
        if db is not None:
            db.close()

    print("=" * 80)

# Cenário negativo - ETL com arquivo inexistente
def test_etl_completo_arquivo_inexistente():
    print("\n" + "=" * 80)
    print("TESTE DE CAIXA-BRANCA - ETL CENÁRIO NEGATIVO")
    print("=" * 80)

     # 1. ARQUIVO INEXISTENTE
    caminho = Path("testes/unit/pdf_que_nao_existe.pdf")

    print("\n[1] Utilizando arquivo inexistente:")
    print(f"{caminho}")

    assert not caminho.exists()

    print("Arquivo não encontrado, conforme esperado: OK")

     # 2. EXTRACT
 
    print("\n" + "-" * 80)
    print("ETAPA 1 - EXTRACT")
    print("-" * 80)

    print("[2] Tentando executar extrair_pdf()...")

    try:
        extrair_pdf(caminho)

        assert False, (
            "O sistema deveria gerar uma exceção "
            "para um arquivo inexistente."
        )

    except FileNotFoundError:
        print("FileNotFoundError capturado corretamente: OK")

    # 3. TRANSFORM E LOAD NÃO DEVEM SER EXECUTADOS
    print("\n" + "-" * 80)
    print("VALIDAÇÃO DO FLUXO")
    print("-" * 80)

    print(
        "A falha ocorreu durante o EXTRACT, "
        "portanto não existem dados para o TRANSFORM."
    )

    print("TRANSFORM não executado: OK")

    print(
        "Sem dados transformados, o LOAD também "
        "não deve ser executado."
    )

    print("LOAD não executado: OK")

    # 4. RESULTADO
    print("\n" + "=" * 80)
    print("RESULTADO FINAL")
    print("=" * 80)

    print("Arquivo inexistente → detectado")
    print("EXTRACT → FileNotFoundError")
    print("TRANSFORM → não executado")
    print("LOAD → não executado")

    print("\nTESTE ETL CENÁRIO NEGATIVO APROVADO")
    print("=" * 80)