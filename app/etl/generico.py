"""Modo genérico tolerante.

As regras de transform.py são calibradas para layouts conhecidos. Em relatórios novos elas
podem não reconhecer nada. Este módulo roda depois delas e procura, linha a linha, rótulos de
escopo seguidos de números, em vários formatos de unidade e de cabeçalho de ano.

Princípio: tudo o que sai daqui é sempre "pendente" (nunca vai direto para a carga). O ganho é
não deixar a pessoa sem pista: o valor aparece com página e trecho para conferência.
"""
from __future__ import annotations

import re

from .transform import (PADRAO_NUMERO, PADRAO_ESCOPO, PADRAO_MENCAO_ESCOPO, EXCLUIDO, META, BASELINE,
                        limpar_texto, normalizar_texto, _novo)

MOTIVO = "Modo genérico: layout não previsto pelas regras principais; conferir valor, escopo, ano e unidade na página."

# "CO subscript 2" aparece quando o PDF tem subscrito como texto (ex.: Microsoft).
_SUBSCRITO = re.compile(r"CO\s*subscript\s*2", re.I)
_TONELADA = r"(?:mt|kt|gg|t|tco2e?)"
# Unidade genérica: tCO2e, kt-CO2, MT CO2e, metric tons of CO2e, tonnes CO2e, tons of CO2 equivalent...
UNIDADE_GEN = re.compile(
    r"(?P<mult>million|milh(?:[oõ]es|[aã]o)|thousand|mil)?\s*"
    r"(?P<u>(?:(?:k|M|G)?t|mt|kt|gg|kg)\s*[-‐ ]?\s*CO\s*[2₂]\s*(?:e|eq)?|(?:mt|kt|t)\s*CO\s+e\b"
    r"|CO\s*[2₂]\s*e?q?\s*,?\s*\(?(?:metric\s+)?(?:tons?|tonnes?)\)?"
    r"|(?:metric\s+)?(?:tons?|tonnes?|toneladas?(?:\s+m[eé]tricas?)?)\s*(?:of|de)?\s*CO\s*[2₂]\s*(?:e|eq|equivalent[e]?)?)",
    re.I)
_RUIDO = re.compile(
    r"\b(?:intensity|intensidade|per\s|por\s|energy|energia|mwh|gwh|kwh|gj|tj|consumption|consumo|cost|custo|"
    r"revenue|receita|employee|funcion|reduc|reducao|target|meta|goal|baseline|percent|water|agua|waste|residuo)\b|%",
    re.I)
_COMBINADO = re.compile(r"(?i)scope\s*[123]\s*(?:,|\+|&|and|e)\s*(?:scope\s*)?[123]|(?:,|and|&)\s*(?:scope\s*)?[123]\s*\(?(?:total|market|location)|\b[123]\s*(?:\+|&)\s*[123]\b")
_ROTULO_TOTAL = re.compile(r"\b(?:total|gross|net|market|location|direct|indirect|emissions?|emissoes|subtotal|bruto|liquido|mercado|localizacao)\b")
_REGIAO = re.compile(r"\b(?:asia|europe|africa|americas?|north|south|latin|emea|apac|region|regiao|china|india|japan|brazil|brasil|us|usa|uk)\b|\bcategor")
_QUEBRA = re.compile(r"(?i)scope\s*[123]\s*[–—-]\s*(?:CO|CH|N\s|N2O|HFC|PFC|SF|NF)|\bcategor|\bcat\.|business travel|viagens? a servi|employee commut|purchased goods|capital goods|upstream|downstream|fuel[- ]and|waste generated|leased assets|franchises|investments|use of sold|\bPPAs?\b")
_ANO = re.compile(r"(?<![\d.,])((?:19|20)\d{2})(?![\d.,])")
_INTERVALO = re.compile(r"(?<![\d.,])(?:19|20)\d{2}\s*[-–/]\s*(?:19|20)?\d{2}(?![\d.,])")
_ANO_FY = re.compile(r"\bFY\s*'?(\d{2})\b", re.I)


def _anos_do_cabecalho(textos):
    """Anos de uma linha de cabeçalho (2024 2023 ... ou FY20 FY21 ...), na ordem em que aparecem."""
    t = " ".join(textos)
    t = _INTERVALO.sub(" ", t)  # "2024-2025" é variação entre anos, não coluna de dados
    anos = [int(a) for a in _ANO.findall(t)]
    if len(anos) < 2:
        anos = [2000 + int(a) for a in _ANO_FY.findall(t)]
    return _sequencia_inicial(anos) if len(anos) >= 2 else []


def _sequencia_inicial(anos):
    """'2022 2023 2024 2025 2030 2035 2050': só os anos consecutivos do começo são colunas de dados; as metas ficam de fora."""
    if len(anos) < 3:
        return anos
    passo = anos[1] - anos[0]
    if abs(passo) != 1:
        return anos
    fim = 1
    while fim < len(anos) and anos[fim] - anos[fim - 1] == passo:
        fim += 1
    return anos[:fim] if fim >= 2 and fim < len(anos) else anos


_NOTA = re.compile(r"\(\d{1,2}\)")


def _numeros(texto):
    texto = _NOTA.sub(" ", texto)
    saida = []
    for m in PADRAO_NUMERO.finditer(texto):
        resto = texto[m.end():m.end() + 2].strip()
        if resto.startswith("%"):
            continue
        saida.append(m)
    return saida


def _unidade(texto):
    m = UNIDADE_GEN.search(texto)
    if not m:
        return None
    return limpar_texto(m.group(0))


def _unidade_para_normalizar(un):
    """Converte a unidade encontrada em algo que normalizar_unidade entende.

    'MT CO2e' / 'mtCO2e' em relatórios corporativos quase sempre é tonelada métrica, mas a sigla
    é ambígua (Mt = megatonelada). Marca para conferência em vez de decidir sozinho.
    """
    u = re.sub(r"[-‐]", " ", un)
    plano = u.replace(" ", "")
    if re.match(r"(?i)^CO[2₂]\s*e?q?\s*,?\s*\(?(?:metric\s+)?(?:tons?|tonnes?)", u):
        return "metric tons CO2e", None
    # "Mt" (M maiúsculo, t minúsculo) é megatonelada; "MT"/"mt" é ambíguo e fica para conferência.
    if re.match(r"^Mt", plano) and not re.match(r"^MT", plano):
        return "Mt CO2e" if False else "million metric tons CO2e", None
    if re.fullmatch(r"(?i)mt\s*CO[2₂]?(?:e|eq)?", plano):
        return "metric tons CO2e", "Sigla MT interpretada como tonelada métrica; confirmar no relatório."
    if re.match(r"(?i)^kt", plano):
        return "kt CO2e", None
    return u, None


def _segmentos(texto):
    """Divide a linha em um segmento por menção de escopo: 'Scope 1 - 67,762 Scope 2 - 24,192' -> 2 segmentos.

    Menções combinadas ('Scope 1 e 2') são descartadas aqui (tratadas por _series_combinadas).
    """
    mencoes = list(PADRAO_MENCAO_ESCOPO.finditer(texto))
    saida = []
    for k, m in enumerate(mencoes):
        if m.group(2).strip():
            continue
        fim = mencoes[k + 1].start() if k + 1 < len(mencoes) else len(texto)
        saida.append((int(m.group(1)), texto[m.start():m.end()], texto[m.end():fim]))
    return saida


def _corrida_numerica(apos):
    """Primeiros números da linha, em sequência; para na primeira palavra de texto corrido."""
    apos = _NOTA.sub(" ", apos)
    primeiro = PADRAO_NUMERO.search(apos)
    if primeiro and re.search(r"[;]|\.\s", apos[:primeiro.start()]):
        return []  # o número está em outra oração ("...escopo 1; 1.325,79 tCO2e do escopo 2")
    saida, fim_ant = [], None
    for m in PADRAO_NUMERO.finditer(apos):
        if saida:
            entre = apos[fim_ant:m.start()]
            if re.search(r"[A-Za-zÀ-ÿ]{3,}", entre):
                break
        elif re.search(r"[A-Za-zÀ-ÿ]{4,}\s+[A-Za-zÀ-ÿ]{4,}\s+[A-Za-zÀ-ÿ]{4,}", apos[:m.start()]):
            break  # números só depois de uma frase longa: não é linha de tabela
        if apos[m.end():m.end() + 2].strip().startswith("%"):
            fim_ant = m.end()
            continue
        saida.append(m)
        fim_ant = m.end()
    return saida


_EN = re.compile(r"\b\d{1,3}(?:,\d{3}){2,}\b|\b\d{1,3}(?:,\d{3})+\.\d+\b")
_BR = re.compile(r"\b\d{1,3}(?:\.\d{3}){2,}\b|\b\d{1,3}(?:\.\d{3})+,\d+\b")
_PALAVRAS_EN = re.compile(r"\b(?:the|and|of|our|emissions|total|report|scope)\b", re.I)
_PALAVRAS_PT = re.compile(r"\b(?:de|da|do|e|nossas?|emiss[õo]es|relat[óo]rio|escopo|para)\b", re.I)


def detectar_formato_numero(texto):
    """'en' (1,234.5), 'br' (1.234,5) ou None. Só usado pelo modo genérico."""
    en, br = len(_EN.findall(texto)), len(_BR.findall(texto))
    if en >= 3 and en > br * 3:
        return "en"
    if br >= 3 and br > en * 3:
        return "br"
    pen, ppt = len(_PALAVRAS_EN.findall(texto)), len(_PALAVRAS_PT.findall(texto))
    if pen > ppt * 3:
        return "en"
    if ppt > pen * 3:
        return "br"
    return None


def extrair_genericos(ctx, pagina, linhas):
    itens = []
    n = len(linhas)
    num_pag = pagina.get("pagina")
    for i, linha in enumerate(linhas):
        texto = _SUBSCRITO.sub("CO2", linha["texto"])
        segs = _segmentos(texto)
        if not any(_corrida_numerica(a) for _, _, a in segs) and PADRAO_ESCOPO.search(texto):
            # Prosa de outra coluna colada ao rótulo ("...(escopos 1, Escopo 2 - Abordagem 1.799,69"):
            # usa só o trecho da coluna onde está o rótulo, separando por espaço horizontal grande.
            coluna = _coluna_do_rotulo(linha)
            if coluna and coluna != texto:
                texto = _SUBSCRITO.sub("CO2", coluna)
                segs = _segmentos(texto)
        if len(segs) >= 2 and any(len(_corrida_numerica(a)) == 1 for _, _, a in segs[:-1]) and not any(
                re.search(r"[-–:]\s*\d", a[:6]) for _, _, a in segs):
            continue  # vários escopos e um número solto entre eles: gráfico achatado, associação incerta
        for escopo, rotulo_escopo, apos in segs:
            # Ruído só vale para o rótulo (antes do primeiro número), não para a prosa vizinha da outra coluna.
            m_num = PADRAO_NUMERO.search(apos)
            rotulo = rotulo_escopo + (apos[:m_num.start()] if m_num else apos)
            norm = normalizar_texto(rotulo)
            if _RUIDO.search(norm) or EXCLUIDO.search(norm) or META.search(norm) or BASELINE.search(norm):
                continue
            if _COMBINADO.search(rotulo):
                continue  # "Scope 1, 2 (market-based), and 3 (total)": soma de escopos, não um escopo só
            nums = _corrida_numerica(apos)
            linhas_dados = [(i, rotulo_escopo + " " + apos, nums)] if nums else []
            # Cabeçalho do escopo sem números ("Scope 2 Emissions"): linhas seguintes com números até o próximo escopo.
            if not nums:
                for j in range(i + 1, min(n, i + 5)):
                    seguinte = _SUBSCRITO.sub("CO2", linhas[j]["texto"])
                    if PADRAO_ESCOPO.search(seguinte):
                        break
                    ns = _corrida_numerica(seguinte)
                    if not ns and "%" in seguinte:
                        break  # linha só de porcentagens: rótulos de gráfico
                    if ns and re.search(r"[A-Za-zÀ-ÿ]{3,}", _NOTA.sub(" ", seguinte)[ns[-1].end():].replace("tCO2e", "")):
                        break  # números seguidos de rótulo: legenda de gráfico, não linha da tabela
                    if ns:
                        rot = normalizar_texto(seguinte[:ns[0].start()])
                        if not _RUIDO.search(rot) and (not rot.strip() or _ROTULO_TOTAL.search(rot)) and not _REGIAO.search(rot):
                            linhas_dados.append((j, texto + " " + seguinte, ns))
                        else:
                            break  # outra quebra (gás, categoria, região): não é o valor deste escopo
                    elif seguinte.lstrip().startswith("(") and len(seguinte) < 30:
                        continue  # só a unidade, ex.: "(MT CO2e)"
                    elif not linhas_dados and j == i + 1 and len(seguinte) < 25:
                        continue  # título quebrado em duas linhas
                    else:
                        break  # texto de outra seção: os números abaixo não são deste título
            for idx, base, ns in linhas_dados:
                itens.extend(_itens_da_linha(ctx, num_pag, linhas, idx, base, ns, escopo))
    achados = {it["escopo"] for it in itens}
    itens.extend(_blocos_empilhados(ctx, num_pag, linhas, achados))
    itens.extend(_narrativa_valor_antes(ctx, pagina, linhas))
    return itens


def _coluna_do_rotulo(linha):
    """Texto do pedaço da linha que começa no último 'Escopo N'/'Scope N' seguido de números,
    cortando o que vem antes de um espaço horizontal grande (outra coluna da página)."""
    ws = linha.get("palavras") or []
    if len(ws) < 3:
        return None
    for k in range(len(ws) - 2, -1, -1):
        if re.fullmatch(r"(?i)scope|escopo", ws[k]["texto"]) and re.match(r"[123]\b", ws[k + 1]["texto"]):
            fim = len(ws)
            for t in range(k + 2, len(ws)):
                h = max(1.0, ws[t]["y1"] - ws[t]["y0"])
                if ws[t]["x0"] - ws[t - 1]["x1"] > 6 * h:
                    fim = t
                    break
            trecho = " ".join(x["texto"] for x in ws[k:fim])
            if PADRAO_NUMERO.search(trecho):
                return limpar_texto(trecho)
    return None


def _blocos_empilhados(ctx, num_pag, linhas, achados):
    """Painel em blocos (comum em relatórios diagramados): título 'SCOPE 1 EMISSIONS', abaixo a
    linha de anos e abaixo os valores, alinhados por coluna. Usa as coordenadas das palavras,
    porque painéis lado a lado misturam as linhas de texto."""
    itens = []
    for i, linha in enumerate(linhas):
        ws = linha.get("palavras") or []
        for k, w in enumerate(ws[:-1]):
            if not re.fullmatch(r"(?i)scope|escopo", w["texto"]):
                continue
            m = re.match(r"\(?([123])\)?\W*$", ws[k + 1]["texto"])
            if not m:
                continue
            escopo = int(m.group(1))
            if escopo in achados or f"Escopo {escopo}" in achados:
                continue
            resto = " ".join(x["texto"] for x in ws[k:k + 4] if x["x0"] - w["x0"] < 200)
            norm = normalizar_texto(resto)
            if _COMBINADO.search(resto) or _RUIDO.search(norm) or EXCLUIDO.search(norm) or META.search(norm):
                continue
            x_ini, x_fim = w["x0"] - 15, w["x0"] + 260
            anos_ws, j_anos = [], None
            for j in range(i, min(len(linhas), i + 5)):
                cand = [x for x in (linhas[j].get("palavras") or []) if x_ini <= x["x0"] <= x_fim
                        and re.fullmatch(r"(?:19|20)\d{2}", x["texto"]) and (j > i or x["x0"] > w["x1"])]
                if len(cand) >= 2:
                    anos_ws, j_anos = cand, j
                    break
            if not anos_ws:
                continue
            anos = [int(x["texto"]) for x in anos_ws]
            if anos != sorted(anos) and anos != sorted(anos, reverse=True):
                continue
            passo = max(10.0, (anos_ws[-1]["x0"] - anos_ws[0]["x0"]) / max(1, len(anos_ws) - 1))
            for j in range(j_anos + 1, min(len(linhas), j_anos + 4)):
                nums = [x for x in (linhas[j].get("palavras") or [])
                        if anos_ws[0]["x0"] - passo / 2 <= (x["x0"] + x["x1"]) / 2 <= anos_ws[-1]["x1"] + passo / 2
                        and PADRAO_NUMERO.fullmatch(x["texto"].rstrip("*"))]
                if not nums:
                    continue
                if len(nums) != len(anos_ws):
                    break
                janela = " ".join(x["texto"] for l in linhas[i:j + 1] for x in (l.get("palavras") or [])
                                  if x_ini <= x["x0"] <= x_fim)
                un = _unidade(_SUBSCRITO.sub("CO2", janela))
                if not un:
                    break
                un_norm, aviso = _unidade_para_normalizar(un)
                for ano, x in zip(anos, nums):
                    numero = x["texto"].rstrip("*")
                    caixa = {"palavras": [], "sem_coordenadas": True, "x0": 0, "y0": 0, "x1": 0, "y1": 0}
                    motivos = [MOTIVO, "Painel em blocos: ano e valor lidos por alinhamento de coluna; conferir."]
                    if aviso:
                        motivos.append(aviso)
                    item = _novo(ctx, num_pag, caixa, escopo, ano, numero, un_norm, janela[:300],
                                 _metodo_gen(janela), "absoluto", ["modo genérico"], motivos)
                    item["status_revisao"] = "pendente"
                    item["confianca"] = "baixa"
                    item["origem_regra"] = "generico"
                    item["quebra"] = False
                    itens.append(item)
                achados.add(escopo)
                break
    return itens


def _itens_da_linha(ctx, num_pag, linhas, i, base, nums, escopo):
    itens = []
    valores = [x.group("numero") for x in nums]
    if len(valores) > 12:
        return itens
    # Unidade: própria linha, depois cabeçalhos acima (até 10 linhas).
    un = _unidade(base)
    origem_un = "linha"
    if not un:
        for j in range(i - 1, max(-1, i - 11), -1):
            un = _unidade(_SUBSCRITO.sub("CO2", linhas[j]["texto"]))
            if un:
                origem_un = "cabecalho"
                break
    if not un:
        return itens
    # Anos: cabeçalho acima com 2+ anos; senão logo abaixo (gráficos); senão ano do documento.
    anos, onde = [], "acima"
    for j in range(i - 1, max(-1, i - 15), -1):
        anos = _anos_do_cabecalho([_SUBSCRITO.sub("CO2", linhas[j]["texto"])])
        if anos:
            break
    if not anos:
        for j in range(i + 1, min(len(linhas), i + 4)):
            anos = _anos_do_cabecalho([linhas[j]["texto"]])
            if anos:
                onde = "abaixo"
                break
    usar_ano_doc = False
    if len(anos) != len(valores):
        if anos and len(valores) > len(anos):
            valores = valores[:len(anos)]
        elif anos and len(valores) < len(anos):
            anos = anos[:len(valores)]
        else:
            usar_ano_doc = True
    un_norm, aviso = _unidade_para_normalizar(un)
    for k, numero in enumerate(valores):
        if re.fullmatch(r"(?:19|20)\d{2}", numero):
            continue
        try:
            v = float(numero.replace(",", ""))
        except ValueError:
            v = None
        if v is not None and v < 10 and float(v).is_integer():
            continue  # dígito de nota de rodapé / número de página, não emissão
        # Em toneladas, valor < 1 é intensidade (t por unidade produzida), não emissão absoluta.
        if v is not None and v < 1 and re.search(r"(?i)^(?:metric\s+)?tons?|^tonnes?|^t\b", un_norm):
            continue
        ano = ctx.get("ano_documento") if usar_ano_doc else anos[k]
        motivos = [MOTIVO]
        quebra = bool(_QUEBRA.search(base))
        if quebra:
            motivos.append("Parece quebra por gás ou categoria, não o total do escopo; conferir.")
        if aviso:
            motivos.append(aviso)
        if usar_ano_doc:
            motivos.append("Ano assumido como o do documento; conferir.")
        elif onde == "abaixo":
            motivos.append("Ano lido da linha abaixo do valor; conferir a ordem das colunas.")
        if origem_un == "cabecalho":
            motivos.append("Unidade lida do cabeçalho da tabela.")
        caixa = {"palavras": [], "sem_coordenadas": True, "x0": 0, "y0": 0, "x1": 0, "y1": 0}
        item = _novo(ctx, num_pag, caixa, escopo, ano, numero, un_norm, base, _metodo_gen(base), "absoluto",
                     ["modo genérico"], motivos)
        item["status_revisao"] = "pendente"
        item["confianca"] = "baixa"
        item["origem_regra"] = "generico"
        item["quebra"] = quebra
        itens.append(item)
    return itens


def _metodo_gen(texto):
    n = normalizar_texto(texto)
    if "market" in n or "mercado" in n or "escolha de compra" in n:
        return "mercado"
    if "location" in n or "localizacao" in n:
        return "localização"
    return None


_NUM_NARR = r"\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?"
_VALOR_ANTES = re.compile(
    r"(?P<n>" + _NUM_NARR + r")\s*(?P<mult>million|milh(?:[oõ]es|[aã]o)|thousand|mil)?\s*"
    r"(?P<u>(?:k|M|G)?t\s*[-‐]?\s*CO\s*[2₂]\s*(?:e|eq)?|(?:metric\s+)?tons?\s+(?:of\s+)?CO\s*[2₂]\s*(?:e|eq)?|tonnes?\s+(?:of\s+)?CO\s*[2₂]\s*(?:e|eq)?"
    r"|toneladas?(?:\s+m[eé]tricas?)?\s+de\s+CO\s*[2₂]\s*(?:e|eq|equivalente)?)"
    r"(?P<meio>[^.;]{0,50}?)\b(?:escopo|scope)\s*(?P<esc>[123])\b(?![\s,]*(?:e|and|&|\+|,)\s*(?:escopo|scope)?\s*[123]\b)"
    r"(?P<cauda>(?:(?!\d)[^.;]){0,90})", re.I)
_ANO_PERTO = re.compile(r"(?<![\d.,])((?:19|20)\d{2})(?![\d.,])")


def _narrativa_valor_antes(ctx, pagina, linhas):
    """Frases com o valor ANTES do escopo: '739,48 tCO2e foram do escopo 1; 1.325,79 tCO2e do escopo 2 (location-based)'."""
    itens = []
    vistos = set()
    # Linhas juntas misturam colunas vizinhas; os blocos nativos preservam o parágrafo. Lê os dois.
    fontes = [" ".join(l["texto"] for l in linhas)] + [limpar_texto(b.get("texto", "")) for b in (pagina.get("blocos") or [])]
    for texto in fontes:
        texto = _SUBSCRITO.sub("CO2", texto)
        for item in _narrativa_valor_antes_texto(ctx, pagina, texto):
            chave = (item["escopo"], item.get("valor_normalizado"))
            if chave not in vistos:
                vistos.add(chave)
                itens.append(item)
    return itens


def _narrativa_valor_antes_texto(ctx, pagina, texto):
    itens = []
    for m in _VALOR_ANTES.finditer(texto):
        meio = normalizar_texto(m.group("meio"))
        if not re.search(r"\b(?:do|da|de|dos|das|no|na|em|foram|foi|for|from|in|of|were|was|para|to|ao)\b", meio):
            continue  # valor colado no rótulo, sem conectivo: típico de gráfico achatado, associação incerta
        if re.search(r"reduc|target|meta|%|intensidade|intensity|\bpor\b|\bper\b|consider|including|incluindo|\btotal", meio):
            continue
        contexto = normalizar_texto(texto[max(0, m.start() - 80):m.end()])
        if EXCLUIDO.search(contexto) or META.search(contexto) or BASELINE.search(contexto):
            continue
        un = limpar_texto(m.group("u"))
        if m.group("mult"):
            un = f"{m.group('mult')} {un}"
        un_norm, aviso = _unidade_para_normalizar(un)
        antes = texto[max(0, m.start() - 220):m.start()]
        anos = _ANO_PERTO.findall(antes)
        ano = int(anos[-1]) if anos else ctx.get("ano_documento")
        motivos = [MOTIVO]
        if not anos:
            motivos.append("Ano assumido como o do documento; conferir.")
        if aviso:
            motivos.append(aviso)
        cauda = normalizar_texto(m.group("cauda") + " " + m.group("meio"))
        metodo = _metodo_gen(cauda)
        caixa = {"palavras": [], "sem_coordenadas": True, "x0": 0, "y0": 0, "x1": 0, "y1": 0}
        item = _novo(ctx, pagina.get("pagina"), caixa, int(m.group("esc")), ano, m.group("n"), un_norm,
                     texto[max(0, m.start() - 20):m.end()], metodo, "absoluto", ["modo genérico"], motivos)
        item["status_revisao"] = "pendente"
        item["confianca"] = "baixa"
        item["origem_regra"] = "generico"
        item["quebra"] = False
        itens.append(item)
    return itens
