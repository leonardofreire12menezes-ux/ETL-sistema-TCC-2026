"""Testes de regressão dos layouts de PDF que o ETL lia mal.

Cada caso reproduz, com coordenadas, um padrão encontrado em relatórios reais:
painéis lado a lado (Mercado Livre), categoria numerada "(01)" (Mercado Livre),
tabela de CO2 biogênico (Suzano), intensidade "por dólar" (Mercado Livre),
crédito de carbono (TIM), meta "Emitir até" (Itaú), o mesmo total publicado com
arredondamentos diferentes (Caixa) e identificação da empresa (Solví).
"""
from app.etl.transform import (
    _padrao_sem_acento,
    analisar_documento,
    encontrar_empresa,
    limpar_texto,
)

ALTURA = 10


def palavra(x, y, texto):
    largura = max(4, len(texto) * 5)
    return {"x0": x, "y0": y, "x1": x + largura, "y1": y + ALTURA, "texto": texto,
            "origem": "nativo", "confianca_ocr": None}


def linha(y, *celulas):
    """Cada célula é (x, texto); o texto da célula é quebrado em palavras."""
    ws = []
    for x, texto in celulas:
        pos = x
        for parte in texto.split():
            w = palavra(pos, y, parte)
            ws.append(w)
            pos = w["x1"] + 3
    return ws


def documento(*linhas_palavras, empresa="Empresa Teste S.A.", ano=2025):
    palavras = [w for ws in linhas_palavras for w in ws]
    texto = "\n".join(" ".join(w["texto"] for w in sorted(ws, key=lambda w: w["x0"])) for ws in linhas_palavras)
    return {
        "nome_arquivo": "teste.pdf", "caminho_arquivo": "teste.pdf", "hash_md5": "hash",
        "nome_empresa": empresa, "ano_documento": ano,
        "paginas": [{"pagina": 1, "texto": texto, "texto_nativo": texto, "palavras": palavras,
                     "linhas": [], "blocos": [], "tabelas": [], "altura_pagina": 900, "largura_pagina": 1200}],
    }


def aceitos(doc):
    return {(e["escopo"], e["ano_referencia"], e["valor_normalizado"]) for e in analisar_documento(doc)["emissoes"]}


def test_paineis_lado_a_lado_na_mesma_linha():
    doc = documento(
        linha(100, (300, "2023"), (360, "2024"), (420, "2025"), (900, "2023"), (960, "2024"), (1020, "2025")),
        linha(120, (40, "(em tCO2e)"), (600, "(em tCO2e)")),
        linha(140, (40, "Emissões diretas - Escopo 1"), (300, "7.857"), (360, "29.198"), (420, "29.284"),
              (600, "Outras emissões indiretas - Escopo 3"), (900, "2.081.948"), (960, "2.675.394"), (1020, "4.001.344")),
    )
    resultado = aceitos(doc)
    assert ("Escopo 1", 2025, 29284.0) in resultado
    assert ("Escopo 3", 2025, 4001344.0) in resultado


def test_categoria_numerada_nao_corta_o_rotulo():
    doc = documento(
        linha(100, (300, "2023"), (360, "2024"), (420, "2025")),
        linha(120, (40, "(em tCO2e)")),
        linha(140, (40, "Escopo 3: (01) Compra de produtos"), (300, "798.970"), (360, "1.032.823"), (420, "1.654.895")),
    )
    itens = analisar_documento(doc)["indicadores"]
    item = next(i for i in itens if i["ano_referencia"] == 2025 and i["escopo"] == "Escopo 3")
    assert item["valor_normalizado"] == 1654895.0
    assert item["categoria"].startswith("categoria 1")


def test_tabela_de_co2_biogenico_nao_vira_escopo_1():
    doc = documento(
        linha(100, (40, "EMISSÕES BIOGÊNICAS DE CO2 (tCO2e)"), (300, "2022"), (360, "2023"), (420, "2024")),
        linha(120, (40, "Escopo 1"), (300, "28.150.492"), (360, "24.454.728"), (420, "22.345.933")),
    )
    assert not any(e[0] == "Escopo 1" for e in aceitos(doc))


def test_intensidade_por_grandeza_qualquer_e_ignorada():
    doc = documento(
        linha(100, (40, "Escopo 3, ao atuar como contratante"), (300, "0,000140 tCO2e por dólar faturado")),
    )
    assert aceitos(doc) == set()


def test_credito_de_carbono_nao_e_emissao():
    doc = documento(
        linha(100, (40, "Resultado considera a compra de créditos de carbono (escopo 1),"), (500, "7 tCO2e")),
    )
    assert aceitos(doc) == set()


def test_meta_emitir_ate_nao_e_realizado():
    doc = documento(
        linha(100, (40, "Escopo 1: Emitir até 14.723 tCO2e de emissões absolutas no Brasil.")),
    )
    assert aceitos(doc) == set()


def test_mesmo_total_com_arredondamento_diferente_nao_e_divergencia():
    pagina_a = documento(linha(100, (40, "Total | Escopo 1"), (400, "71.326,760 toneladas de CO2 equivalente")))
    pagina_b = documento(linha(100, (40, "Total | Escopo 1"), (400, "71.326,761 toneladas de CO2 equivalente")))
    pagina_b["paginas"][0]["pagina"] = 2
    doc = {**pagina_a, "paginas": pagina_a["paginas"] + pagina_b["paginas"]}
    resultado = analisar_documento(doc)
    escopo_1 = [e for e in resultado["emissoes"] if e["escopo"] == "Escopo 1"]
    assert len(escopo_1) == 1
    assert escopo_1[0]["representacoes_equivalentes"]


def test_conjuncao_e_nao_identifica_empresa():
    texto = "o melhor grupo de gestão ambiental de Soluções para a Vida e referência em serviços."
    assert encontrar_empresa(texto) != "Vida"


def test_marca_sem_acento_casa_grafia_com_acento():
    import re
    assert re.fullmatch(_padrao_sem_acento("solvi"), "Solví", re.I)


def test_nota_de_rodape_sobrescrita_nao_cola_no_valor():
    assert limpar_texto("100 tCO2e⁴") == "100 tCO2e"
    assert limpar_texto("CO₂") == "CO2"


def test_recorte_geografico_nao_compete_com_o_total():
    """Itaú: 'Total … Escopo 1¹' (todas as operações) × '… Escopo 1 no Brasil'."""
    doc = documento(
        linha(100, (40, "Escopo 1 | GRI 305-1"), (400, "2023"), (460, "2024"), (520, "2025")),
        linha(120, (40, "Total de emissões absolutas de Escopo 1 no Brasil (tCO2e)"),
              (400, "18.738"), (460, "17.997"), (520, "16.634")),
        linha(140, (40, "Total de emissões absolutas de Escopo 1¹"), (400, "19.208"), (460, "19.405"), (520, "18.387")),
    )
    resultado = aceitos(doc)
    assert ("Escopo 1", 2025, 18387.0) in resultado
    assert ("Escopo 1", 2025, 16634.0) not in resultado


def test_linha_por_localizacao_herda_escopo_do_cabecalho():
    """Itaú: cabeçalho 'Total … Escopo 2 (tCO2e)' sem números e, abaixo, as abordagens."""
    doc = documento(
        linha(100, (40, "Escopo 2 | GRI 305-2"), (400, "2023"), (460, "2024"), (520, "2025")),
        linha(120, (40, "Total de emissões absolutas de Escopo 2 (tCO2e)")),
        linha(135, (40, "Por localização"), (400, "14.468"), (460, "20.700"), (520, "15.215")),
        linha(150, (40, "Por escolha de compra"), (400, "132"), (460, "124"), (520, "0")),
    )
    itens = {(e["escopo"], e["ano_referencia"], e["valor_normalizado"], e["metodologia"])
             for e in analisar_documento(doc)["emissoes"]}
    assert ("Escopo 2", 2025, 15215.0, "localização") in itens
    assert ("Escopo 2", 2025, 0.0, "mercado") in itens
