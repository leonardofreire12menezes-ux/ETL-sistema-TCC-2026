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


# ---------------------------------------------------------------------------
# Layouts genéricos (14/11/2026). Não reproduzem nenhum relatório do grupo de teste:
# são padrões comuns em tabelas GHG/GRI em PT, EN e ES, usados para tornar o ETL
# menos dependente dos 11 relatórios de desenvolvimento.
# ---------------------------------------------------------------------------

def _no_ano(doc, ano=2025):
    return {t for t in aceitos(doc) if t[1] == ano}


def test_espanhol_alcance_e_lido_como_escopo():
    doc = documento(
        linha(100, (300, "2024"), (360, "2025")),
        linha(120, (40, "Emisiones (tCO2eq)")),
        linha(140, (40, "Alcance 1"), (300, "1.300"), (360, "1.400")),
        linha(160, (40, "Alcance 3"), (300, "9.500"), (360, "9.900")),
    )
    assert _no_ano(doc) == {("Escopo 1", 2025, 1400.0), ("Escopo 3", 2025, 9900.0)}


def test_alcance_de_audiencia_nao_e_escopo():
    """Em português, 'alcance de 2 milhões' é audiência, não Escopo 2."""
    doc = documento(linha(100, (40, "Nosso alcance 2 milhões de pessoas e 300 tCO2e evitadas")))
    assert _no_ano(doc) == set()


def test_cabecalho_de_anos_com_colunas_de_variacao_e_meta():
    """'Variação' e 'Meta 2030' no cabeçalho não podem anular os anos nem virar 2025."""
    doc = documento(
        linha(100, (300, "2023"), (360, "2024"), (420, "2025"), (480, "Variação"), (560, "Meta 2030")),
        linha(120, (40, "Emissões (tCO2e)")),
        linha(140, (40, "Escopo 1"), (300, "4.001,86"), (360, "4.455,36"), (420, "4.524,83"), (480, "1,6%"), (560, "2.618,64")),
    )
    assert _no_ano(doc) == {("Escopo 1", 2025, 4524.83)}
    assert not any(t[1] == 2030 for t in aceitos(doc))


def test_linha_com_varios_valores_sem_ano_nao_recebe_o_ano_do_documento():
    doc = documento(
        linha(100, (40, "Emissões (tCO2e)")),
        linha(120, (40, "Escopo 1"), (300, "4.001,86"), (360, "4.455,36"), (420, "4.524,83")),
    )
    assert _no_ano(doc) == set()


def test_ano_do_cabecalho_com_chamada_de_nota():
    doc = documento(
        linha(100, (300, "2024"), (360, "2025¹")),
        linha(120, (40, "Emissões (tCO2e)")),
        linha(140, (40, "Escopo 1"), (300, "110"), (360, "120")),
    )
    assert _no_ano(doc, 2025) == {("Escopo 1", 2025, 120.0)}
    assert ("Escopo 1", 2024, 110.0) in aceitos(doc)


def test_unidade_co2_com_hifen():
    doc = documento(
        linha(100, (40, "Emissões (t CO2-eq)"), (300, "2024"), (360, "2025")),
        linha(120, (40, "Escopo 1"), (300, "110"), (360, "120")),
    )
    assert _no_ano(doc) == {("Escopo 1", 2025, 120.0)}


def test_relatorio_em_ingles_usa_virgula_de_milhar():
    doc = documento(
        linha(100, (40, "GHG emissions (tCO2e)"), (300, "2024"), (360, "2025")),
        linha(120, (40, "Scope 1"), (300, "1,234"), (360, "2,345")),
        linha(140, (40, "Scope 3"), (300, "10,000"), (360, "12,500")),
    )
    assert _no_ano(doc) == {("Escopo 1", 2025, 2345.0), ("Escopo 3", 2025, 12500.0)}


def test_relatorio_brasileiro_mantem_virgula_decimal():
    doc = documento(
        linha(100, (40, "Emissões (tCO2e)"), (300, "2024"), (360, "2025")),
        linha(120, (40, "Escopo 1"), (300, "3.510,39"), (360, "3.093,98")),
        linha(140, (40, "Escopo 2"), (300, "101,41"), (360, "35,06")),
    )
    assert _no_ano(doc) == {("Escopo 1", 2025, 3093.98), ("Escopo 2", 2025, 35.06)}


def test_rotulo_em_duas_linhas_com_valores_na_primeira():
    doc = documento(
        linha(100, (300, "2024"), (360, "2025")),
        linha(115, (40, "(tCO2e)")),
        linha(130, (40, "Emissões indiretas provenientes da"), (300, "3.532,72"), (360, "3.109,99")),
        linha(142, (40, "aquisição de energia (Escopo 2)")),
        linha(160, (40, "Emissões diretas (Escopo 1)"), (300, "4.455,36"), (360, "4.524,83")),
    )
    assert _no_ano(doc) == {("Escopo 1", 2025, 4524.83), ("Escopo 2", 2025, 3109.99)}


def test_rotulo_gri_305_sem_a_palavra_escopo():
    doc = documento(
        linha(100, (300, "2024"), (360, "2025")),
        linha(115, (40, "(tCO2e)")),
        linha(130, (40, "Emissões diretas de GEE (GRI 305-1)"), (300, "800"), (360, "900")),
        linha(150, (40, "Emissões indiretas de energia (GRI 305-2)"), (300, "300"), (360, "350")),
        linha(170, (40, "Outras emissões indiretas (GRI 305-3)"), (300, "5.000"), (360, "5.500")),
    )
    assert _no_ano(doc) == {("Escopo 1", 2025, 900.0), ("Escopo 2", 2025, 350.0), ("Escopo 3", 2025, 5500.0)}


def test_tabela_transposta_sem_bordas():
    doc = documento(
        linha(100, (40, "tCO2e"), (300, "Escopo 1"), (380, "Escopo 2"), (460, "Escopo 3")),
        linha(120, (40, "2024"), (300, "800"), (380, "300"), (460, "5.000")),
        linha(140, (40, "2025"), (300, "900"), (380, "350"), (460, "5.500")),
    )
    assert _no_ano(doc) == {("Escopo 1", 2025, 900.0), ("Escopo 2", 2025, 350.0), ("Escopo 3", 2025, 5500.0)}
    item = next(e for e in analisar_documento(doc)["emissoes"] if e["escopo"] == "Escopo 3" and e["ano_referencia"] == 2025)
    # Rastreabilidade: a coordenada é a da célula do valor, não a do cabeçalho.
    assert (item["coordenada_x"], item["coordenada_y"]) == (460, 140)


def test_decimais_com_tres_casas_nao_viram_formato_ingles():
    """Inventários brasileiros publicam fatores como '0,385' e totais como '22.872,344'."""
    from app.etl.transform import formato_numero_documento
    texto = "Fator 0,385 0,412 0,090 0,104 0,075\nEscopo 1 1,385 2,104 71.326,760\nEscopo 2 22.872,344"
    assert formato_numero_documento(texto) is None
    assert formato_numero_documento("Scope 1 1,234 2,345\nScope 3 10,000 12,500 1,234,567.8") == "en"
