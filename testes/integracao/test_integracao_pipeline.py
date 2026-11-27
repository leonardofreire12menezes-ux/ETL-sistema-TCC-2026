from pathlib import Path

from app.etl.extract import extrair_pdf
from app.etl.transform import transformar_documentos
from app.etl.load import executar_carga
from app.db.database import SessionLocal
from app.db.models import Relatorio, Escopo, Emissao, Linhagem

PDF_TESTE = Path("testes/unit/pdf_teste.pdf")
from testes.apoio import id_empresa_teste

def test_integracao_pipeline_etl():

    print("\n" + "=" * 80)
    print("TESTE DE INTEGRAÇÃO - PIPELINE ETL ESG")
    print("=" * 80)

    # 1. EXTRAÇÃO
    print("\n[1] EXTRAÇÃO")
    print("-" * 80)

    assert PDF_TESTE.exists(), (f"Arquivo de teste não encontrado: {PDF_TESTE}")

    documento = extrair_pdf(PDF_TESTE)

    assert documento is not None
    assert "paginas" in documento
    assert len(documento["paginas"]) > 0

    print("PDF localizado: OK")
    print("Documento extraído: OK")
    print(f"Páginas extraídas: {len(documento['paginas'])}")

    # 2. TRANSFORMAÇÃO
    print("\n[2] TRANSFORMAÇÃO")
    print("-" * 80)

    emissoes = transformar_documentos([documento])

    assert emissoes is not None
    assert len(emissoes) >= 3

    print(f"Emissões identificadas: {len(emissoes)}")

    escopos = {
        emissao["escopo"]
        for emissao in emissoes
    }

    print(f"Escopos encontrados: {escopos}")

    assert "Escopo 1" in escopos
    assert "Escopo 2" in escopos
    assert "Escopo 3" in escopos

    print("Escopo 1 identificado: OK")
    print("Escopo 2 identificado: OK")
    print("Escopo 3 identificado: OK")

    valores = {
        emissao["escopo"]: emissao["valor_normalizado"]
        for emissao in emissoes
    }

    assert valores["Escopo 1"] == 150.0
    assert valores["Escopo 2"] == 200.0
    assert valores["Escopo 3"] == 500.0

    print("Escopo 1 = 150 tCO2e: OK")
    print("Escopo 2 = 200 tCO2e: OK")
    print("Escopo 3 = 500 tCO2e: OK")

    # 3. CARGA
    print("\n[3] CARGA")
    print("-" * 80)

    resultado = executar_carga(
        emissoes,
        id_empresa=id_empresa_teste()
    )

    assert resultado is not None
    assert resultado["status"] == "sucesso"
    assert resultado["relatorios"] >= 1
    assert resultado["emissoes_inseridas"] + resultado["emissoes_existentes"] >= 3

    print("Executar carga: OK")
    print(f"Relatórios processados: {resultado['relatorios']}")
    print(f"Emissões processadas: {resultado['emissoes_inseridas'] + resultado['emissoes_existentes']}")

    # 4. VALIDAÇÃO DA INTEGRAÇÃO COM O BANCO
    print("\n[4] VALIDAÇÃO DO POSTGRESQL")
    print("-" * 80)

    hash_md5 = documento["hash_md5"]

    with SessionLocal() as session:

        # Relatório
        relatorio = (
            session.query(Relatorio)
            .filter(Relatorio.hash_md5 == hash_md5)
            .first()
        )

        assert relatorio is not None

        print(f"Relatório encontrado: " f"{relatorio.nome_arquivo}")
        print(f"ID do relatório: {relatorio.id}")

        # Emissões
        registros_emissao = (
            session.query(Emissao)
            .filter(
                Emissao.id_relatorio == relatorio.id
            )
            .all()
        )

        assert len(registros_emissao) >= 3

        print(f"Emissões encontradas no banco: " f"{len(registros_emissao)}")

        valores_banco = {
            float(emissao.valor_normalizado)
            for emissao in registros_emissao
        }

        assert 150.0 in valores_banco
        assert 200.0 in valores_banco
        assert 500.0 in valores_banco

        print("150 tCO2e encontrado no banco: OK")
        print("200 tCO2e encontrado no banco: OK")
        print("500 tCO2e encontrado no banco: OK")

        # Escopos
        escopos_banco = (
            session.query(Escopo)
            .join(
                Emissao,
                Emissao.id_escopo == Escopo.id
            )
            .filter(
                Emissao.id_relatorio == relatorio.id
            )
            .all()
        )

        nomes_escopos_banco = {
            escopo.nome
            for escopo in escopos_banco
        }

        assert "Escopo 1" in nomes_escopos_banco
        assert "Escopo 2" in nomes_escopos_banco
        assert "Escopo 3" in nomes_escopos_banco

        print("Escopo 1 no banco: OK")
        print("Escopo 2 no banco: OK")
        print("Escopo 3 no banco: OK")

        # Linhagem
        linhagens = (
            session.query(Linhagem)
            .join(
                Emissao,
                Linhagem.id_emissao == Emissao.id
            )
            .filter(
                Emissao.id_relatorio == relatorio.id
            )
            .all()
        )

        assert len(linhagens) >= 3

        print(f"Registros de linhagem encontrados: " f"{len(linhagens)}")

        print("Linhagem dos dados: OK")

    # RESULTADO FINAL
    print("\n" + "=" * 80)
    print("RESULTADO FINAL")
    print("=" * 80)
    print("EXTRAÇÃO → TRANSFORMAÇÃO: OK")
    print("TRANSFORMAÇÃO → LOAD: OK")
    print("LOAD → POSTGRESQL: OK")
    print("RELATÓRIO → EMISSÕES: OK")
    print("EMISSÕES → ESCOPOS: OK")
    print("EMISSÕES → LINHAGEM: OK")
    print("TESTE DE INTEGRAÇÃO APROVADO")
    print("=" * 80)