"""Testes do modo genérico (app/etl/generico.py) e das correções de unidade/formato numérico."""
import pytest

from app.etl import transform
from app.etl.generico import detectar_formato_numero, extrair_genericos


def _doc(texto, nome="relatorio_teste.pdf"):
    return {"nome_arquivo": nome, "paginas": [{"pagina": 1, "texto": texto}]}


def _genericos(texto, ano=2023):
    pagina = {"pagina": 1, "texto": texto}
    linhas = transform._linhas(pagina)
    return extrair_genericos({"ano_documento": ano, "nome_empresa": "Teste", "formato_numero": "en"}, pagina, linhas)


def test_mtco2e_maiusculo_nao_vira_megatonelada():
    with pytest.raises(ValueError, match="amb"):
        transform.normalizar_unidade(376745, "MTCO2e")
    # "Mt" (megatonelada) segue valendo
    assert transform.normalizar_unidade(2, "Mt CO2e")[0] == 2_000_000


def test_tabela_com_anos_fy_e_unidade_no_cabecalho():
    itens = _genericos("Table 1A - GHG emissions by scope (mtCO e)\nOur data FY20 FY21 FY22 FY23\nScope 1 118,100 123,704 139,413 144,960")
    s1 = {i["ano_referencia"]: i["valor_original"] for i in itens if i["escopo"] == "Escopo 1"}
    assert s1 == {2020: 118100.0, 2021: 123704.0, 2022: 139413.0, 2023: 144960.0}
    assert all(i["status_revisao"] == "pendente" for i in itens)  # modo genérico nunca vai direto para a carga


def test_escopo_combinado_e_ignorado():
    itens = _genericos("Metric tons CO2e 2023 2022\nScope 1, 2 (market-based), and 3 (total) 9,867,800 8,737,400")
    assert itens == []


def test_valor_pequeno_e_intensidade_sao_ignorados():
    itens = _genericos("tCO2e 2023 2022\nScope 1 GHG intensity 0.020 0.022\nScope 2 5 7")
    assert itens == []


def test_varios_escopos_na_mesma_linha():
    itens = _genericos("Scope 1 - 67,762 (MTCO2e) Scope 2 - 24,192 (MTCO2e) Scope 3 - 1,392,137 (MTCO2e)", ano=2024)
    por_escopo = {i["escopo"]: i["valor_original"] for i in itens}
    assert por_escopo == {"Escopo 1": 67762.0, "Escopo 2": 24192.0, "Escopo 3": 1392137.0}
    assert all("MT" in (i["motivo_revisao"] or "") for i in itens)  # sigla ambígua sinalizada


def test_frase_valor_antes_do_escopo():
    itens = _genericos("Energy-derived CO2 emissions in fiscal 2024 were 325 kt-CO2 for Scope 1 and 208 kt-CO2 for Scope 2 (market based).", ano=2024)
    por_escopo = {i["escopo"]: i["valor_normalizado"] for i in itens}
    assert por_escopo.get("Escopo 1") == 325_000
    assert por_escopo.get("Escopo 2") == 208_000


def test_detecta_formato_numerico():
    assert detectar_formato_numero("emissions 1,234,567 and 2,345,678 and 3,456,789 total of the report") == "en"
    assert detectar_formato_numero("emissões 1.234.567 e 2.345.678 e 3.456.789 do relatório") == "br"
    assert detectar_formato_numero("12") is None


def test_analisar_documento_em_ingles_le_milhar_com_virgula():
    doc = _doc("Greenhouse gas emissions of the company and the total report\nmetric tons CO2e 2023 2022\nScope 1 emissions 144,960 139,413\nScope 2 emissions 393,134 288,029\n"
               "The total of our emissions in the report is 1,234,567 and 2,345,678 and 3,456,789 and the scope")
    r = transform.analisar_documento(doc)
    valores = {(i["escopo"], i["ano_referencia"]): i["valor_normalizado"] for i in r["emissoes"] + r["pendentes"]}
    assert valores.get(("Escopo 1", 2023)) == 144960.0
    assert valores.get(("Escopo 2", 2023)) == 393134.0


def test_portugues_valor_antes_do_escopo_nao_desloca_atribuicao():
    """Caso B3: '739,48 tCO2e foram do escopo 1; 1.325,79 tCO2e do escopo 2 ...' (valor vem ANTES do rótulo)."""
    texto = ("As emissões absolutas da B3, em 2023, totalizaram 2.679,16 tCO2e. Desse total, 739,48 tCO2e foram do escopo 1; "
             "1.325,79 tCO2e do escopo 2 abordagem de localização (location-based); 259,95 tCO2e do escopo 2 abordagem de escolha "
             "de compra (market-based); e 1.679,73 tCO2e do escopo 3.")
    r = transform.analisar_documento(_doc(texto))
    itens = {(i["escopo"], i["metodologia"]): i["valor_normalizado"] for i in r["emissoes"] + r["pendentes"] if i["escopo"]}
    assert itens[("Escopo 1", None)] == 739.48
    assert itens[("Escopo 2", "localização")] == 1325.79
    assert itens[("Escopo 2", "mercado")] == 259.95
    assert itens[("Escopo 3", None)] == 1679.73
    assert all(i["ano_referencia"] == 2023 for i in r["pendentes"] if i["escopo"])


def test_tabela_simples_em_portugues_com_virgula_decimal():
    """Caso BR Partners: 'Escopo 1 11,36' (vírgula decimal, valores pequenos)."""
    r = transform.analisar_documento(_doc("Inventário agregado BR PARTNERS 2023\n\nEscopo Valor emissões em ton CO2e\n\nEscopo 1 11,36\nEscopo 2 18,94\nEscopo 3 1.667,19\nTotal 1.697,49 ton CO2e\n"))
    valores = {i["escopo"]: i["valor_normalizado"] for i in r["pendentes"] + r["emissoes"] if i["escopo"]}
    assert valores == {"Escopo 1": 11.36, "Escopo 2": 18.94, "Escopo 3": 1667.19}


def test_grafico_achatado_nao_atribui_valor_a_escopo_errado():
    """Caso Embracon: rótulos e valores de um gráfico saem em ordens diferentes no texto. Sem coordenadas, não dá para
    parear com segurança; o correto é não inventar a associação (o valor 48,719 é o total do Escopo 1, não do Escopo 2)."""
    texto = ("Escopo 1 Escopo 2 Escopo 3\n84%\n11%\n5%\n22,024\n371,319\n48,719\nEscopo 3\nEscopo 1\nEscopo 2\n"
             "Tipos de GEE Total de emissões (tCO2e)\nCO₂ 4,773\nHFCs 43,625\nTotal 48,719\n"
             "Emissões de Escopo 1 - 2023 (tCO2e)\nEmissões de Escopo 2 - 2023 (tCO2e)\n")
    r = transform.analisar_documento(_doc(texto))
    atribuidos = [(i["escopo"], i["valor_normalizado"]) for i in r["pendentes"] + r["emissoes"] if i["escopo"]]
    assert ("Escopo 2", 48.719) not in atribuidos
