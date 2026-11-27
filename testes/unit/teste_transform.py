
from app.etl.transform import (
    normalizar_texto,
    limpar_texto,
    normalizar_numero,
    normalizar_unidade,
    classificar_indicador,
    encontrar_empresa,
    encontrar_ano_documento,
    analisar_documento,
    transformar_documento,
)


def criar_documento(texto, nome_arquivo="relatorio_esg_2025.pdf"):
    """Cria um documento fictício para testar a transformação."""
    return {
        "nome_arquivo": nome_arquivo,
        "caminho_arquivo": nome_arquivo,
        "hash_md5": "hash_teste_123",
        "paginas": [
            {
                "pagina": 1,
                "texto": texto,
                "linhas": [
                    {
                        "x0": 50,
                        "y0": 100,
                        "x1": 400,
                        "y1": 112,
                        "texto": linha,
                        "tamanho": 10,
                    }
                    for linha in texto.splitlines()
                    if linha.strip()
                ],
                "altura_pagina": 800,
            }
        ],
    }


def test_normalizar_texto():
    print("\n[TESTE] Normalização de texto")
    resultado = normalizar_texto("EMISSÕES DE CO₂")
    assert resultado == "emissoes de co2"
    print("OK: texto convertido para minúsculas e sem acentos.")


def test_limpar_texto():
    print("\n[TESTE] Limpeza de texto")
    resultado = limpar_texto("  Escopo\u00a01:  100 tCO2e⁴  ")
    assert resultado == "Escopo 1: 100 tCO2e"
    print("OK: espaços e marca de nota de rodapé removidos.")


def test_normalizar_numero():
    print("\n[TESTE] Normalização de números")
    assert normalizar_numero("1.234,56") == 1234.56
    assert normalizar_numero("12.345") == 12345.0
    assert normalizar_numero("1,5") == 1.5
    print("OK: números brasileiros interpretados corretamente.")


def test_normalizar_numero_invalido():
    print("\n[TESTE NEGATIVO] Número inválido")
    assert normalizar_numero("abc") is None
    assert normalizar_numero("") is None
    print("OK: valores inválidos não foram convertidos.")


def test_normalizar_unidades():
    print("\n[TESTE] Conversão para tCO2e")
    casos = [
        (1000, "kgCO2e", 1),
        (25, "tCO2e", 25),
        (2, "ktCO2e", 2000),
        (1.5, "MtCO2e", 1500000),
        (3, "GgCO2e", 3000),
    ]

    for valor, unidade, esperado in casos:
        normalizado, unidade_final = normalizar_unidade(valor, unidade)
        assert normalizado == esperado
        assert unidade_final == "tCO2e"

    print("OK: todas as unidades foram convertidas para tCO2e.")


def test_classificar_indicador():
    print("\n[TESTE] Classificação do indicador")
    assert classificar_indicador("Emissões realizadas") == "realizado"
    assert classificar_indicador("Meta para 2030") == "meta"
    assert classificar_indicador("Baseline 2020") == "baseline"
    # Sem meta nem baseline, o indicador é "realizado"; ano, escopo e unidade
    # ausentes é que enviam o item para revisão (ver test_escopo_ausente_fica_pendente).
    assert classificar_indicador("Emissões de carbono") == "realizado"
    assert classificar_indicador("Escopo 1: Emitir até 14.723 tCO2e") == "meta"
    print("OK: tipos identificados.")


def test_encontrar_empresa_por_rotulo():
    print("\n[TESTE] Identificação da empresa")
    resultado = encontrar_empresa(
        "Empresa: Empresa Teste S.A.\nRelatório de Sustentabilidade 2025"
    )
    assert resultado == "Empresa Teste S.A."
    print(f"OK: empresa identificada: {resultado}")


def test_encontrar_ano_documento():
    print("\n[TESTE] Identificação do ano do relatório")
    resultado = encontrar_ano_documento(
        "Relatório de Sustentabilidade 2025\nAno de referência: 2025"
    )
    assert resultado == 2025
    print(f"OK: ano identificado: {resultado}")


def test_transformar_escopos_1_2_3():
    print("\n[TESTE POSITIVO] Transformação dos Escopos 1, 2 e 3")

    texto = (
        "Empresa: Empresa Teste S.A.\n"
        "Relatório de Sustentabilidade 2025\n"
        "Escopo 1: emissões realizadas em 2025: 100 tCO2e\n"
        "Escopo 2: emissões realizadas em 2025: 200 tCO2e\n"
        "Escopo 3: emissões realizadas em 2025: 300 tCO2e"
    )

    resultado = analisar_documento(criar_documento(texto))
    emissoes = resultado["emissoes"]

    print(f"Empresa: {resultado['nome_empresa']}")
    print(f"Ano do documento: {resultado['ano_documento']}")
    print(f"Emissões aceitas: {len(emissoes)}")
    print(f"Pendentes: {len(resultado['pendentes'])}")
    print(f"Ignorados: {len(resultado['ignorados'])}")

    assert resultado["nome_empresa"] == "Empresa Teste S.A."
    assert resultado["ano_documento"] == 2025
    assert {item["escopo"] for item in emissoes} == {
        "Escopo 1", "Escopo 2", "Escopo 3"
    }
    assert all(item["ano_referencia"] == 2025 for item in emissoes)
    assert all(item["unidade_normalizada"] == "tCO2e" for item in emissoes)
    assert all(item["tipo_indicador"] == "realizado" for item in emissoes)

    print("OK: três escopos identificados e normalizados.")


def test_escopo_ausente_fica_pendente():
    print("\n[TESTE NEGATIVO] Indicador sem escopo")

    documento = criar_documento(
        "Relatório de Sustentabilidade 2025\n"
        "Emissões realizadas em 2025: 100 tCO2e"
    )

    resultado = analisar_documento(documento)

    assert len(resultado["pendentes"]) == 1
    assert "Escopo não identificado" in (
        resultado["pendentes"][0]["motivo_revisao"]
    )
    assert resultado["emissoes"] == []

    print("OK: indicador enviado para revisão por falta de escopo.")


def test_compensacao_e_ignorada():
    print("\n[TESTE NEGATIVO] Exclusão de compensação de carbono")

    documento = criar_documento(
        "Relatório de Sustentabilidade 2025\n"
        "Escopo 1: emissões realizadas em 2025: 100 tCO2e\n"
        "Escopo 2: compensações de carbono realizadas em 2025: 50 tCO2e"
    )

    resultado = analisar_documento(documento)

    assert any(
        item["status_revisao"] == "ignorado"
        for item in resultado["ignorados"]
    )

    print("OK: valor relacionado à compensação foi ignorado.")


def test_documento_sem_indicadores():
    print("\n[TESTE NEGATIVO] Documento sem valores de emissão")

    resultado = analisar_documento(
        criar_documento(
            "Empresa: Empresa Teste S.A.\n"
            "Relatório de Sustentabilidade 2025\n"
            "A empresa apresenta suas iniciativas ambientais."
        )
    )

    assert resultado["emissoes"] == []
    assert resultado["pendentes"] == []
    assert resultado["ignorados"] == []

    print("OK: nenhum indicador foi criado indevidamente.")


def test_transformar_documento_retorna_apenas_emissoes():
    print("\n[TESTE] Interface transformar_documento")

    documento = criar_documento(
        "Relatório de Sustentabilidade 2025\n"
        "Escopo 1: emissões realizadas em 2025: 100 tCO2e"
    )

    resultado = transformar_documento(documento)

    assert isinstance(resultado, list)
    assert len(resultado) == 1
    assert resultado[0]["escopo"] == "Escopo 1"

    print("OK: função retornou somente a lista de emissões aceitas.")
