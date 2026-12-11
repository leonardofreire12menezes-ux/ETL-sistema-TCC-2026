"""Transforma evidências posicionadas em emissões dos Escopos 1, 2 e 3.

Compatível com transformar_documento/documentos e com o load.py fornecido.
Categorias preservam decomposições e metodologias. Não some automaticamente
métodos alternativos de Escopo 2, controle operacional e participação societária,
metas, baseline e valores realizados. Consulte analisar_documento para revisão.
O resultado também preserva `combinados` e `organizacoes_identificadas`.
PDFs com várias organizações não carregam subsidiárias no id_empresa principal.
"""
from __future__ import annotations

import logging
import os
import math
import re
import unicodedata
from collections import Counter, defaultdict
from statistics import median
from decimal import Decimal

logger = logging.getLogger(__name__)
NUMERO = r"(?:\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)"
UNIDADE_BASE = r"(?:(?:kg|kt|Mt|Gg|ton|t)\s*C[O0]\s*[2₂]\s*(?:[-‑]\s*)?(?:eq|e)?|(?:mil?h(?:[oõ]es|[aã]o)\s+de\s+|mil\s+)?toneladas?(?:\s+m[eé]tricas?)?\s+de\s+(?:CO\s*[2₂]\s*(?:equivalente|eq|e)?|di[oó]xido\s+de\s+carbono\s+equivalente))"
# Magnitude pode anteceder a sigla ou a unidade por extenso, em PT/EN.
UNIDADE = (r"(?:(?:mil?h(?:[oõ]es|[aã]o)|mil|million|thousand)\s+(?:de\s+)?(?:t\s*CO\s*[2₂]\s*(?:eq|e)?|(?:metric\s+)?ton(?:ne)?s?(?:\s+of)?\s+CO\s*[2₂]\s*(?:eq|e)?)|"
           r"(?:metric\s+)?ton(?:ne)?s?(?:\s+of)?\s+CO\s*[2₂]\s*(?:eq|e)|" + UNIDADE_BASE + r")")
PADRAO_VALOR_UNIDADE = re.compile(r"(?<![\w.,+\-−])(?P<numero>" + NUMERO + r")(?![\d.,])\s*(?:de\s+)?(?P<unidade>" + UNIDADE + r")(?![A-Za-zÀ-ÿ])", re.I)
PADRAO_UNIDADE = re.compile(UNIDADE, re.I)
PADRAO_NUMERO = re.compile(r"(?<![\w.,+\-−])(?P<numero>" + NUMERO + r")(?![\w.,])")
# Nome do escopo em PT/EN/ES e o código GRI equivalente (305-1, 305-2 e 305-3 são os Escopos 1, 2 e 3).
# "Alcance" só com inicial maiúscula e sem quantidade logo depois: em português "alcance de 2 milhões" é audiência.
ROTULO_ESCOPO = (r"(?:escopos?|scopes?|GRI\s*305\s*[-‑]|(?:emisiones|emiss[oõ]es)\s+de\s+alcances?|"
                 r"(?-i:A)lcances?(?=\s*0?[123](?![\d.,])(?!\s*(?:mil|milh|bilh|%))))")
PADRAO_ESCOPO = re.compile(r"\b" + ROTULO_ESCOPO + r"\s*0?([123])(?!\d)", re.I)
PADRAO_MENCAO_ESCOPO = re.compile(r"\b" + ROTULO_ESCOPO + r"\s*0?([123])(?!\d)((?:\s*(?:,|e|and|y|&|/|\+)\s*(?:" + ROTULO_ESCOPO + r"\s*)?0?[123](?!\d))*)", re.I)
PADRAO_ANO = re.compile(r"(?<![\d.,])(?:19|20)\d{2}(?!\d|[.,]\d)")
# Compensações, remoções, créditos e CO2 biogênico não são emissões dos Escopos 1-3
# (o GHG Protocol reporta o CO2 biogênico separadamente).
EXCLUIDO = re.compile(r"\b(?:evitad\w*|reducoes provenientes|reducoes de emissoes|hcfc-?\d+|hfc-?\d+|escopo 1 provenientes de|evitou|evitar|evitamos|bens\s+de\s+capital|bens\s+e\s+servicos\s+comprados|capital\s+goods|purchased\s+goods|avoided|compens\w*|neutraliz\w*|neutras?|biomassa|offsets?|removidas?|remocoes|sequestro|carbon removal|retirements|creditos? de carbono|carbon credits?|biogen\w*)\b")
META = re.compile(r"\b(?:metas?|targets?|goals?|objetivos?|compromisso|reduzir|reduzir[áa]|ate 20\d\d|emitir ate|emitir no maximo|limite de emissoes)\b")
TABELA_REDUCAO = re.compile(r"\b(?:reducao|reducoes|reduccion|reducciones) de (?:emissoes|emisiones)\b|\bemissions? reductions?\b")
CONTEXTO_GEE = re.compile(r"\b(?:gee|ghg|gei|gases? de efeito estufa|greenhouse gas|gases de efecto invernadero)\b")
BASELINE = re.compile(r"\bbaseline\b|\blinha de base\b|\bano[ -]base\b")
# Qualquer "tCO2e/..." ou "tCO2e por <grandeza>" é intensidade (por MWh, por dólar faturado,
# por colaborador...). "por controle operacional/participação" descreve abordagem, não divisor.
INTENSIDADE = re.compile(r"^\s*(?:/|por\s+(?!controle|participa)\w)", re.I)


def normalizar_texto(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto or "") if not unicodedata.combining(c)).lower()


_SOBRESCRITOS=str.maketrans("", "", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def limpar_texto(texto: str) -> str:
    # Sobrescritos (⁴) são chamadas de nota de rodapé: removidos antes do NFKC, que os
    # transformaria em dígitos colados ao valor ou à unidade ("tCO2e⁴" -> "tCO2e4").
    # Subscritos são preservados pelo NFKC: CO₂ -> CO2.
    texto=(texto or "").translate(_SOBRESCRITOS)
    t=re.sub(r"\s+", " ", unicodedata.normalize("NFKC", texto).replace("\u00ad", "")).strip()
    # Nota de rodape como digito comum colado ao parentese da unidade: "(... CO2eq)15 0.483".
    return re.sub(r"(?i)(co\s*2\s*e(?:q|quivalente)?\s*\))\d{1,2}(?=\s+\d)", r"\1", t)


def normalizar_numero(numero: str, formato: str | None = None):
    """Sem locale explícito, 1.234 é milhar e 0.540 é decimal.

    O formato pode ser 'br' ou 'en' para documentos com separador ambíguo.
    Nunca aceita conversão parcial de um número.
    """
    n = str(numero or "").strip().replace("\u00a0", "").replace(" ", "")
    if not re.fullmatch(NUMERO, n):
        return None
    if formato == "en":
        n = n.replace(",", "")
    elif formato == "br":
        n = n.replace(".", "").replace(",", ".")
    elif "," in n and "." in n:
        n = n.replace(".", "").replace(",", ".") if n.rfind(",") > n.rfind(".") else n.replace(",", "")
    elif n.count(",") > 1:
        n = n.replace(",", "")
    elif "," in n:
        n = n.replace(",", ".")
    elif "." in n:
        partes = n.split(".")
        if partes[0] != "0" and all(len(p) == 3 for p in partes[1:]):
            n = "".join(partes)
    try:
        valor = float(n)
        return valor if math.isfinite(valor) and valor >= 0 else None
    except ValueError:
        return None


def formato_numero_documento(texto: str) -> str | None:
    """Detecta relatórios com números no padrão inglês (1,234.5), contando o documento inteiro.

    Um número isolado como '2,345' é ambíguo; o documento não é. Só devolve 'en' com evidência
    clara; nos demais casos devolve None e vale a regra padrão (vírgula decimal, ponto de milhar).
    """
    fora=r"(?<![\d.,])"; fim=r"(?![\d.,]\d)"
    en_forte=len(re.findall(fora+r"\d{1,3}(?:,\d{3})+\.\d+"+fim,texto))
    br_forte=len(re.findall(fora+r"\d{1,3}(?:\.\d{3})+,\d+"+fim,texto))
    # Milhar nunca começa com zero: '0,385' é decimal brasileiro, e '0.385' decimal inglês.
    en_milhar=len(re.findall(fora+r"[1-9]\d{0,2}(?:,\d{3})+(?![\d.,])",texto))
    br_milhar=len(re.findall(fora+r"[1-9]\d{0,2}(?:\.\d{3})+(?![\d.,])",texto))
    br_decimal=len(re.findall(fora+r"\d+,\d{1,2}(?![\d.,])",texto))
    br_zero=len(re.findall(fora+r"0,\d+(?![\d.,])",texto))
    en_zero=len(re.findall(fora+r"0\.\d+(?![\d.,])",texto))
    en=3*en_forte+en_milhar+en_zero
    br=3*br_forte+br_milhar+br_decimal+br_zero
    return "en" if en>=3 and en>2*br else None


def normalizar_unidade(valor: float, unidade: str):
    original=(unidade or "").strip().replace(" ", "")
    if original.startswith(("mt","MT")):
        raise ValueError("Sigla mt ambígua: confirme se representa metric tonnes antes da conversão; Mt representa megatoneladas.")
    u = normalizar_texto(unidade).replace(" ", "").replace("₂", "2")
    # 'mihões' (erro de digitação comum em relatórios) também é milhão.
    if re.search(r"mil?ho(?:es)?|milhao|mihao|million",u) or original.startswith("Mt"):
        fator = 1_000_000
        # "4.005 milhoes de t" e decimal (4,005 Mt): como milhar daria >1 Gt, inviavel para uma empresa.
        if 1000<=valor<10000 and float(valor).is_integer():valor=valor/1000
    elif u.startswith(("kt", "gg")) or u.startswith("mil") or u.startswith("thousand"):
        fator = 1000
    elif u.startswith("kg"):
        fator = 0.001
    elif u.startswith(("t", "metricton")):
        fator = 1
    else:
        raise ValueError(f"Unidade desconhecida: {unidade}")
    return float(Decimal(str(valor)) * Decimal(str(fator))), "tCO2e"


def classificar_indicador(texto: str) -> str:
    n = normalizar_texto(texto)
    if META.search(n):
        return "meta"
    if BASELINE.search(n):
        return "baseline"
    return "realizado"


def _escopos(texto):
    resultado = set()
    for m in PADRAO_MENCAO_ESCOPO.finditer(texto):
        resultado.add(int(m.group(1)))
        resultado.update(int(v) for v in re.findall(r"0?([123])", m.group(2)))
    return resultado


def _empresa_identificada(texto):
    """Formulários institucionais: razão social acima do nome fantasia/CNPJ."""
    linhas=[limpar_texto(l) for l in texto.splitlines() if l.strip()]
    for i,linha in enumerate(linhas):
        m=re.match(r"^Nome\s+fantasia\s*:\s*(.{2,120})$",linha,re.I)
        if not m:continue
        anteriores=linhas[max(0,i-2):i]
        for nome in reversed(anteriores):
            if (3<=len(nome)<=150 and not re.search(r"invent[aá]rio|relat[oó]rio|https?://|CNPJ|:\s*",nome,re.I)
                    and re.search(r"[A-Za-zÀ-ÿ]{3,}",nome)):
                return nome.rstrip(".")
        return m.group(1)
    return None


def encontrar_empresa(texto: str, nome_arquivo=""):
    identificada=_empresa_identificada(texto)
    if identificada:return identificada
    inicio=limpar_texto(texto[:18000])
    # Identidade editorial explícita precede nomes de fornecedores/auditores.
    m=re.search(r"relat[oó]rio\s+(?:integrado|anual)\s+([A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÿ&+ ]{2,70}?)\s+((?:19|20)\d{2})",inicio,re.I)
    if m and not re.search(r"relat[oó]rio|sustentabilidade|sustainability|integrado|^e\b|^de\b",m.group(1),re.I):return limpar_texto(m.group(1))
    m=re.search(r"(?:Relatório de Sustentabilidade|Relatório Integrado|Annual Report)\s+(?:de\s+)?(?:19|20)\d{2}\s+(?:da|do|of)\s+([A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÿ&]+(?:\s+(?:[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÿ&]+|do|de|da)){0,4})",inicio)
    if m:return limpar_texto(m.group(1))
    marcas=Counter(re.findall(r"\b([A-Z][A-Za-z&]+) sustainability\b",texto[:30000]))
    marcas={n:c for n,c in marcas.items() if n not in {"Environmental","Global","Customer","Our","Corporate"} and c>=2}
    if marcas:return max(marcas,key=marcas.get)
    rodapes=Counter(re.findall(r"\b([A-ZÀ-ÖØ-Þ][A-ZÀ-ÖØ-Þ &]{2,70})\s*\|\s*(?:Painel ASG|ESG|Relatório)",texto[:60000]))
    if rodapes:return rodapes.most_common(1)[0][0].strip()
    for linha in texto.splitlines():
        m = re.match(r"^\s*(?:empresa|company|raz[aã]o social|nome da empresa)\s*:\s*(.{3,120})$", linha, re.I)
        if m:
            return limpar_texto(m.group(1))
    # Razões sociais formadas por nomes próprios, sem capturar uma frase inteira.
    palavra = r"[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÿ0-9&'’\-]*"
    padrao = re.compile(r"(?<!\w)(" + palavra + r"(?:\s+(?:" + palavra + r"|de|da|do|dos|das|e|&)){0,8}\s+(?i:S\.\s*A\.?|Ltda\.?|Limitada|Inc\.?|Corporation|PLC|LLC))(?=\s|$|[,;])")
    nomes = Counter()
    for linha in texto.splitlines():
        for m in padrao.finditer(linha):
            nome = re.sub(r"^(?:A|O|As|Os|The)\s+", "", limpar_texto(m.group(1)).strip(" ,.;"))
            if not re.search(r"\b(?:Lei|Leis|Estatuto|Artigo|Conselho|Norma|Relatório|Asseguração|Assurance|Statement)\b", nome, re.I):
                nomes[nome] += 1
    if nomes:
        return nomes.most_common(1)[0][0]
    m = re.search(r"\[([^\]]{3,70})\]", nome_arquivo)
    if m and normalizar_texto(m.group(1)) in normalizar_texto(texto):
        return m.group(1)
    # Nome em uma apresentação explícita: 'A Braskem está ...'.
    candidatos = re.findall(r"\b[Aa]\s+([A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÿ&-]+(?:\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÿ&-]+){0,3})\s+(?:j[aá]\s+)?(?:est[aá]|busca|apresenta|atua|possui|possua|apoia|é)(?!\w)", texto[:60000])
    # "e" (conjunção) não é verbo: "Soluções para a Vida e referência" não apresenta a empresa "Vida".
    invalidos = {"companhia", "empresa", "organizacao", "administracao", "tabela", "figura", "sgs"}
    candidatos = [c for c in candidatos if normalizar_texto(c) not in invalidos]
    return Counter(candidatos).most_common(1)[0][0] if candidatos else "Não identificada"


# Vocabulário de navegação/relato, não uma lista de empresas.
_TERMOS_EDITORIAIS=set(normalizar_texto("relatorio relatorios report reports annual anual integrado integrated sustentabilidade sustainability destaques highlights esg asg gri sasb ods onu iso ghg ipcc cdp sbti tcfd issb introducao introduction metodologia methodology indice index sumario menu inicio home pagina page paginas pages resultados results referencias references anexos appendix apendice avisos legais legal disclaimer inventario inventory carbono carbon clima climate climatica climaticas climatic plano planos plan acao estrategia strategy conteudo contents medida unidade legenda versao revisao contabilizacao reporte governance gestao overview emissao emissoes emissions escopo escopos scope scopes co2 co2e tco2e gee overview global customer summary auditoria auditorias auditor independente independent assurance asseguracao verificacao verification limitada limited declaracao statement conclusao conclusion agua water residuos waste energia energy nosso nossa nossos nossas consumo total desempenho temas materiais materialidade dados data fonte source").split())
_TERMOS_EDITORIAIS.update("environmental outros outras other categoria categorias indicador indicadores percentual porcentagem fonte fontes nota notas quantidade ano exercicio programa brasileiro protocol protocolo controle operacional participacao societaria transparencia compromissos conteudo".split())
_MARCADORES_RELATORIO=set("relatorio relatorios report reports annual anual integrado integrated sustentabilidade sustainability environmental destaques highlights esg asg".split())
_PROVEDORES_META={"adobe","indesign","acrobat","microsoft word","microsoft powerpoint","canva","illustrator","photoshop","ilovepdf","pdf library"}


def _chave_empresa(nome):
    return re.sub(r"\s+"," ",re.sub(r"[^a-z0-9 ]"," ",normalizar_texto(nome))).strip()


def _limpar_marca_visual(texto):
    texto=limpar_texto(texto).strip(" |:;—–-•.")
    if len(texto)>110 or len(texto.split())>12:return None
    texto=re.sub(r"\b(?:19|20)\d{2}\b|\b\d+\b"," ",texto)
    # Uma inscrição como 'ACME | Relatório ESG 2025' preserva a marca.
    partes=re.split(r"\s*[|•]\s*",texto)
    for parte in partes:
        palavras=parte.split()
        chaves=[_chave_empresa(w) for w in palavras]
        if all(c in _TERMOS_EDITORIAIS or c in {"de","da","do","dos","das","e","of","the","and","a","o"} for c in chaves):continue
        mantidas=[w for w in palavras if _chave_empresa(w) not in _MARCADORES_RELATORIO]
        while mantidas and _chave_empresa(mantidas[0]) in {"de","da","do","e","of","the"}:mantidas.pop(0)
        while mantidas and _chave_empresa(mantidas[-1]) in {"de","da","do","e","of","the"}:mantidas.pop()
        candidato=" ".join(mantidas).strip(" ,.;:-")
        if not 2<=len(candidato)<=85 or len(candidato.split())>8:continue
        letras=sum(c.isalpha() for c in candidato)
        if letras<2 and not (letras>=1 and any(c.isdigit() for c in candidato)):continue
        if re.search(r"[\t\n@/=<>]|https?:|www\.",candidato):continue
        if re.search(r"\([A-Z]{2}\)$",candidato):continue
        key=_chave_empresa(candidato)
        if re.fullmatch(r"[1-4][TQSH]\d{2,4}|FY\d{2,4}",candidato,re.I):continue
        if key in _TERMOS_EDITORIAIS or any(p in key for p in _PROVEDORES_META):continue
        if len(candidato.split())>1:
            tokens=re.findall(r"[A-Za-zÀ-ÿ&]+",candidato)
            if any(t[0].islower() and normalizar_texto(t) not in {"de","da","do","dos","das","e","of","the","and"} for t in tokens):continue
        return candidato
    return None


def _dominio_institucional(uri):
    from urllib.parse import urlsplit
    try:
        if uri.lower().startswith("mailto:"):
            host=uri.split("@",1)[-1].split("?",1)[0].lower()
            caminho=""
        else:
            parsed=urlsplit(uri);host=(parsed.hostname or "").lower();caminho=parsed.path.lower()
    except (ValueError,IndexError):return None
    partes=host.strip(".").split(".")
    if len(partes)<2:return None
    import ipaddress
    try:
        ipaddress.ip_address(host)
        return None
    except ValueError:pass
    sufixo=".".join(partes[-2:])
    indice=-3 if sufixo in {"com.br","net.br","org.br","co.uk","com.au","co.jp"} else -2
    if len(partes)<abs(indice):return None
    marca=partes[indice]
    # Plataformas e provedores não identificam a organização inventariante.
    if not any(c.isalpha() for c in marca) or len(marca)<2:return None
    if marca in {"www","ri","esg","http","https","com","net","br","gmail","outlook","hotmail","yahoo","google","facebook","instagram","linkedin","youtube","twitter","x","adobe","un","gov","org","bit","tinyurl"}:return None
    return host,marca,caminho


_ACENTOS={"a":"aáàâãä","e":"eéèêë","i":"iíìîï","o":"oóòôõö","u":"uúùûü","c":"cç","n":"nñ"}


def _padrao_sem_acento(palavra):
    """Regex que casa a palavra com ou sem acentos: 'solvi' casa 'Solví'."""
    return "".join(f"[{_ACENTOS[c]}{_ACENTOS[c].upper()}]" if c in _ACENTOS else re.escape(c)
                   for c in palavra.lower())


def identificar_empresa(documento):
    """Cruza ficha institucional, marca editorial, margens, OCR, links e metadados.

    Retorna evidências e confiança. Um domínio isolado ou um autor de PDF não
    bastam para criar uma empresa. Não consulta nem altera cadastros no banco.
    """
    paginas=documento.get("paginas",[])
    texto="\n".join(p.get("texto_nativo") or p.get("texto","") for p in paginas)
    explicita=documento.get("nome_empresa")
    ficha=_empresa_identificada(texto)
    candidatos={}
    def adicionar(nome,tipo,pagina=None,origem="nativo",confianca=None,**extra):
        nome=limpar_texto(nome).strip(" ,;")
        # Ponto final só sai quando não faz parte da sigla societária (S.A., Ltda., Inc.).
        if nome.endswith(".") and not re.search(r"\b(?:S\.\s*A|Ltda|Inc|Corp|Co|Cia)\.$",nome,re.I):
            nome=nome.rstrip(".")
        key=_chave_empresa(nome)
        if not key or key in {"nao identificada","nao identificado"}:return
        item=candidatos.setdefault(key,{"nome":nome,"tipos":set(),"paginas":set(),"evidencias":[]})
        item["tipos"].add(tipo)
        if pagina is not None:item["paginas"].add(pagina)
        ev={"origem":tipo,"pagina":pagina,"metodo":origem,"texto":nome,**extra}
        if confianca is not None:ev["confianca_ocr"]=confianca
        if ev not in item["evidencias"]:item["evidencias"].append(ev)
        # Preferir a grafia nativa às versões de OCR/URL.
        if origem=="nativo" and tipo in {"legado","institucional","informada"}:item["nome"]=nome
    if explicita:adicionar(explicita,"informada")
    if ficha:adicionar(ficha,"institucional")
    legado=encontrar_empresa(texto,documento.get("nome_arquivo",""))
    if legado!="Não identificada":adicionar(legado,"legado")
    # Corpo sem margens: repetição do rodapé não conta como confirmação no corpo.
    corpos=[]
    for p in paginas:
        altura=p.get("altura_pagina")
        blocos=p.get("blocos") or []
        if altura and blocos:
            corpos.extend(b.get("texto","") for b in blocos if altura*.16<(b.get("y0",0)+b.get("y1",0))/2<altura*.84)
        else:corpos.append(p.get("texto_nativo") or p.get("texto",""))
        for pista in p.get("pistas_identidade",[]):
            origem=pista.get("origem","nativo");conf=pista.get("confianca_ocr")
            if origem!="nativo" and (conf is None or conf<80):continue
            nome=_limpar_marca_visual(pista.get("texto",""))
            if not nome:continue
            for regiao in pista.get("regioes",[]):
                adicionar(nome,regiao,p.get("pagina"),origem,conf,bbox=[pista.get(k) for k in ("x0","y0","x1","y1")])
    corpo=_chave_empresa("\n".join(corpos))
    texto_completo=_chave_empresa(texto)
    # Domínios só entram com a marca também escrita no documento.
    for p in paginas:
        for link in p.get("links",[]):
            d=_dominio_institucional(link.get("uri",""))
            if not d:continue
            host,marca,caminho=d
            achados=list(re.finditer(r"(?<!\w)"+re.escape(marca)+r"(?!\w)",normalizar_texto(texto),re.I))
            if not achados:continue
            grafias=re.findall(r"(?<!\w)"+_padrao_sem_acento(marca)+r"(?!\w)",texto,re.I)
            nome=Counter(grafias).most_common(1)[0][0] if grafias else marca
            adicionar(nome,"dominio",p.get("pagina"),"link",dominio=host)
            if re.search(r"relator|sustent|annual|report|(?:^|/)esg(?:/|$)",caminho):
                adicionar(nome,"link_relatorio",p.get("pagina"),"link",dominio=host,caminho=caminho)
    meta=documento.get("metadados_pdf") or {}
    for campo in ("author","title","subject"):
        nome=_limpar_marca_visual(meta.get(campo,""))
        if nome:adicionar(nome,"metadados",origem="metadados",campo=campo)
    pesos={"informada":1000,"institucional":500,"legado":80,"capa":30,"contracapa":25,
           "cabecalho":18,"rodape":18,"lateral":8,"dominio":25,"link_relatorio":12,"metadados":20}
    avaliados=[]
    for key,item in candidatos.items():
        tipos=item["tipos"]
        repeticoes=len(re.findall(r"(?<!\w)"+re.escape(key)+r"(?!\w)",corpo)) if key else 0
        score=sum(pesos.get(t,0) for t in tipos)+min(20,max(0,len(item["paginas"])-1)*5)
        if repeticoes:
            score+=14;tipos.add("corpo")
        # Marca confirmada pelo domínio do próprio relatório e repetida ao longo do texto
        # (ex.: "Solví" 32 vezes + solvi.com): evidência forte de identidade.
        if "dominio" in tipos and repeticoes>=8:
            score+=min(30,repeticoes)
            item["evidencias"].append({"origem":"corpo","ocorrencias":repeticoes,"texto":item["nome"]})
        if any(e.get("metodo")=="nativo" and e["origem"] not in {"legado","corpo"} for e in item["evidencias"]):score+=4
        if any((e.get("confianca_ocr") or 0)>=85 for e in item["evidencias"]):score+=8
        if "dominio" in tipos and ({"capa","contracapa"}&tipos) and repeticoes:score+=35
        if {"capa","contracapa"}<=tipos:score+=15
        if len(item["paginas"])>=3 and {"cabecalho","rodape"}&tipos:score+=30
        if re.search(r"\bS\.?\s*A\.?$|Ltda\.?$|Corporation$|Inc\.?$",item["nome"],re.I):score+=12
        # Metadados/uma palavra isolada em OCR não são identidade suficiente.
        if tipos<={"metadados","corpo"}:score=min(score,45)
        # Repetir uma inscrição não prova que seja uma organização: pode ser título.
        if not tipos & {"informada","institucional","legado","dominio"}:
            score=min(score,84)
        item["pontos"]=score;avaliados.append(item)
    avaliados.sort(key=lambda i:(i["pontos"],len(i["nome"])),reverse=True)
    if not avaliados:return {"nome":"Não identificada","confianca":"baixa","requer_revisao":True,"evidencias":[],"candidatos":[]}
    vencedor=avaliados[0]
    # Preserva o nome mais completo já atestado quando a margem contém só a marca.
    if legado!="Não identificada" and _chave_empresa(legado).startswith(_chave_empresa(vencedor["nome"])+" "):
        vencedor["evidencias"].append({"origem":"nome_completo_correspondente","texto":legado})
        vencedor["nome"]=legado
    ambiguo=False
    if len(avaliados)>1:
        segundo=avaliados[1];a=_chave_empresa(vencedor["nome"]);b=_chave_empresa(segundo["nome"])
        aliases=a==b or a.startswith(b+" ") or b.startswith(a+" ")
        rival_independente=bool(segundo["tipos"] & {"informada","institucional","legado","dominio"})
        ambiguo=(not aliases and vencedor["pontos"]<500 and vencedor["pontos"]-segundo["pontos"]<12
                 and ("legado" not in vencedor["tipos"] or rival_independente))
    seguro=vencedor["pontos"]>=60 and not ambiguo
    return {"nome":vencedor["nome"] if seguro else "Não identificada",
            "confianca":"alta" if seguro and vencedor["pontos"]>=85 else "media" if seguro else "baixa",
            "requer_revisao":not seguro or vencedor["pontos"]<85,
            "evidencias":vencedor["evidencias"] if seguro else [],
            "motivo":"Evidências concorrentes ou insuficientes." if not seguro else None,
            "candidatos":[{"nome":i["nome"],"pontos":i["pontos"],"origens":sorted(i["tipos"]),"paginas":sorted(i["paginas"])} for i in avaliados[:6]]}


def encontrar_ano_documento(texto: str, nome_arquivo=""):
    # Exercício coberto tem precedência sobre ano de publicação.
    inicio = texto[:12000]
    fiscal=re.search(r"reporting on (?:our |the )?((?:19|20)\d{2}) fiscal year",inicio,re.I)
    if fiscal:return int(fiscal.group(1))
    anos_iniciais=set(PADRAO_ANO.findall(texto[:800]))
    if len(anos_iniciais)==1:return int(next(iter(anos_iniciais)))
    # Título da capa ("Inventário de Emissões de GEE – 2024 – Empresa X") vence "ano-base" de metas.
    titulo=re.search(r"^\W*(?:invent[aá]rio|relat[oó]rio)[^\d]{0,90}?\b((?:19|20)\d{2})\b",texto[:300],re.I)
    if titulo:return int(titulo.group(1))
    for fonte in (nome_arquivo, inicio):
        m = re.search(r"(?:exerc[ií]cio|ano[ -]base|ano de refer[eê]ncia|ano inventariado)\s*[:\-]?\s*((?:19|20)\d{2})", fonte, re.I)
        if m:
            return int(m.group(1))
    votos = Counter(int(m.group(1)) for m in re.finditer(r"(?:relat[oó]rio|invent[aá]rio|report|sustentabilidade)[^\n]{0,90}?\b((?:19|20)\d{2})\b", texto, re.I))
    if votos:
        return votos.most_common(1)[0][0]
    anos_capa = PADRAO_ANO.findall(inicio[:1500])
    if len(set(anos_capa)) == 1:
        return int(anos_capa[0])
    anos_arquivo = PADRAO_ANO.findall(nome_arquivo)
    if len(set(anos_arquivo)) == 1:
        return int(anos_arquivo[0])
    trimestre = re.search(r"\b[1-4]T(\d{2})\b", nome_arquivo, re.I)
    return 2000 + int(trimestre.group(1)) if trimestre else None


def _linhas(pagina):
    # Reconstrói linhas reais a partir das palavras, e não de caixas de bloco.
    palavras = pagina.get("palavras") or [w for l in pagina.get("linhas", []) for w in l.get("palavras", [])]
    if palavras:
        grupos = []
        for w in sorted(palavras, key=lambda w: ((w["y0"]+w["y1"])/2, w["x0"])):
            cy, h = (w["y0"]+w["y1"])/2, max(1, w["y1"]-w["y0"])
            candidatos = [g for g in grupos[-8:] if abs(g["cy"]-cy) <= 0.55*min(h,g["h"])]
            if candidatos:
                g = min(candidatos,key=lambda g:abs(g["cy"]-cy));g["ws"].append(w)
                g["cy"] = median((a["y0"]+a["y1"])/2 for a in g["ws"])
            else:
                grupos.append({"cy":cy,"h":h,"ws":[w]})
        return [_montar_linha(g["ws"]) for g in grupos]
    linhas=[dict(l, texto=limpar_texto(l.get("texto", "")), palavras=[]) for l in pagina.get("linhas", []) if l.get("texto")]
    if linhas:return linhas
    return [{"texto":limpar_texto(t),"palavras":[],"x0":0,"y0":0,"x1":0,"y1":0,"sem_coordenadas":True}
            for t in pagina.get("texto", "").splitlines() if t.strip()]


def _montar_linha(ws):
    ws = sorted(ws,key=lambda w:w["x0"])
    partes, spans, pos = [], [], 0
    for w in ws:
        t=limpar_texto(w["texto"])
        spans.append((pos,pos+len(t),w));partes.append(t);pos+=len(t)+1
    return {"texto":" ".join(partes),"palavras":ws,"spans":spans,
            "x0":min(w["x0"] for w in ws),"y0":min(w["y0"] for w in ws),
            "x1":max(w["x1"] for w in ws),"y1":max(w["y1"] for w in ws)}


def _caixa_match(linha, ini, fim):
    ws=[w for a,b,w in linha.get("spans",[]) if a<fim and b>ini]
    return _montar_linha(ws) if ws else linha


def _metodo(texto):
    n=normalizar_texto(texto)
    for nome, padrao in (("controle operacional",r"controle operacional|operational control"),
                         ("participação societária",r"participacao societaria|equity share"),
                         ("localização",r"localiza[cç][aã]o|location[ -]based|\blb\d*\b"),
                         ("mercado",r"\bmercado\b|market[ -]based|escolha de compra|\bmb\d*\b")):
        if re.search(padrao,n):
            return nome
    return None


# Palavras que, sozinhas após "Escopo N", descrevem abordagem/unidade, não uma categoria.
_SO_METODO=set("abordagem abordagens baseada baseadas baseado base na no em pela pelo de da do metodo metodologia "
               "localizacao mercado location market based controle operacional participacao societaria escolha compra "
               "tco2e tco2 co2e t e total lb mb lb1 mb1 em toneladas toneladas".split())


def _resto_escopo(rotulo):
    """Texto que segue o 'Escopo N' no rótulo: 'Escopo 3 – Emissões financiadas', 'Escopo 3: (01) Compra…'."""
    # Só há categoria com separador explícito logo após o escopo (":", "-", "–", "—" ou "(").
    # "Escopo 3 no Brasil", "(Escopo 2) com base na…" e "Escopo 2 totalizaram" são total.
    m=re.search(r"(?:escopos?|scopes?|alcances?)\s*0?[123](?!\d)\s*(?:[:\-–—]\s*|(?=\())(.*)$",rotulo,re.I)
    if not m:return ""
    resto=limpar_texto(m.group(1)).strip(" |:;,.-–—")
    p=re.match(r"\(([^)]*)\)?\s*(.*)$",resto)
    if p:
        dentro,fora=limpar_texto(p.group(1)),limpar_texto(p.group(2))
        if re.fullmatch(r"0?\d{1,2}",dentro):
            return f"categoria {int(dentro)}"+(f" – {fora}" if fora else "")
        return dentro
    return resto


# Recorte geográfico de um total: "…Escopo 1 no Brasil", "…Escopo 3 na América Latina".
_RECORTE=re.compile(r"\b(?:no|na|nos|nas)\s+(?!(?:Escopo|Scope|GHG|GEE)\b)((?:[A-ZÁ-Ú][A-Za-zÀ-ÿ]+)(?:\s+(?:[A-ZÁ-Ú][A-Za-zÀ-ÿ]+|do|da|de))*)")


def _categoria(rotulo, metodo):
    resto=_resto_escopo(rotulo)
    palavras=re.findall(r"[a-z0-9]+",normalizar_texto(resto))
    recorte=_RECORTE.search(rotulo or "")
    # Rótulos longos são prosa (narrativas), não nome de categoria.
    if resto and len(resto)<=90 and len(palavras)<=12 and not all(p in _SO_METODO for p in palavras):
        categoria=resto
    elif recorte and len(rotulo)<=140:
        # Parcela geográfica de um total, não um segundo total do mesmo ano.
        lugar=re.sub(r"(?:\s+(?:Por|Pela|Pelo|Baseadas?|Baseados?|Abordagem|Total|Emiss\w+))+$","",recorte.group(1))
        categoria=f"recorte: {lugar}"
    else:
        categoria="total"
    if categoria=="total":
        n=normalizar_texto(rotulo)
        for termo,nome in ((r"fugitiv","emissões fugitivas"),(r"combustao estacionaria","combustão estacionária"),
                           (r"combustao movel","combustão móvel"),(r"biogenic","emissões biogênicas"),
                           (r"cadeia de fornecimento|bens e servicos adquiridos","cadeia de fornecimento"),
                           (r"produtos e servicos|uso de produtos vendidos|ativos arrendados","produtos e serviços")):
            if re.search(termo,n):categoria=nome;break
    # 'Escopo 2 (tCO2e)' não é uma decomposição.
    if PADRAO_UNIDADE.fullmatch(categoria) or re.fullmatch(r"(?:LB|MB)\d*|location[ -]based|market[ -]based",categoria,re.I):
        categoria="total"
    return (categoria + (" | " + metodo if metodo else ""))[:240]


def _precisao_publicada(numero, unidade, formato=None):
    """Passo da última casa publicada, convertido para tCO2e.

    Ex.: 23,7 mil tCO2e tem passo 100 tCO2e; 23.704 tCO2e tem passo 1.
    Isso não é incerteza de medição: descreve apenas o arredondamento textual.
    """
    texto=str(numero).strip().replace(" ", "")
    valor=normalizar_numero(texto,formato)
    if valor is None or not unidade:return None
    casas=0
    if "." in texto and "," in texto:
        casas=len(texto)-max(texto.rfind("."),texto.rfind(","))-1
    elif "," in texto and formato!="en" and texto.count(",")==1:
        casas=len(texto.rsplit(",",1)[1])
    elif "." in texto:
        try:
            if float(texto)==valor:casas=len(texto.rsplit(".",1)[1])
        except ValueError:pass
    try:
        fator,_=normalizar_unidade(1,unidade)
        return float(Decimal(str(fator))*(Decimal(10)**(-casas)))
    except ValueError:return None


def _novo(ctx,pagina,caixa,escopo,ano,numero,unidade,rotulo,metodo,tipo,evidencias,motivos=None,contexto_gee=False):
    valor=normalizar_numero(numero,ctx.get("formato_numero"))
    motivos=list(motivos or [])
    if valor is None:motivos.append("Número inválido.")
    if ano is None:motivos.append("Ano de referência não identificado.")
    if escopo is None:motivos.append("Escopo não identificado com segurança.")
    if not unidade:motivos.append("Unidade não identificada com segurança.")
    # 'toneladas de CO2' sob um título 'Emissões de GEE' é CO2 equivalente (todos os gases).
    if unidade and re.search(r"CO\s*[2₂]\s*$",unidade,re.I) and not contexto_gee:
        motivos.append("Valor expresso apenas em CO2: confirmar equivalência em CO2e e natureza do indicador.")
    try:
        normalizado,unidade_normalizada=(normalizar_unidade(valor,unidade) if valor is not None and unidade else (None,None))
    except ValueError as erro:
        normalizado,unidade_normalizada=None,None
        motivos.append(str(erro))
    ws=caixa.get("palavras",[])
    confs=[w.get("confianca_ocr") for w in ws if w.get("origem")=="ocr" and w.get("confianca_ocr") is not None]
    if confs and min(confs)<70:motivos.append("OCR com confiança inferior a 70; conferir o valor e o rótulo.")
    item={**ctx,"pagina":pagina,"escopo":f"Escopo {escopo}" if escopo else None,
          "escopos_candidatos":[f"Escopo {escopo}"] if escopo else [],
          "ano_referencia":ano,"valor_original":valor,"numero_original_texto":numero,
          "precisao_tCO2e":_precisao_publicada(numero,unidade,ctx.get("formato_numero")),"unidade_original":unidade,
          "valor_normalizado":normalizado,"unidade_normalizada":unidade_normalizada,
          "categoria":_categoria(rotulo,metodo),"metodologia":metodo,"tipo_indicador":tipo,
          "trecho":limpar_texto(rotulo),"coordenada_x":caixa.get("x0"),"coordenada_y":caixa.get("y0"),
          "largura":caixa.get("x1",0)-caixa.get("x0",0),"altura":caixa.get("y1",0)-caixa.get("y0",0),
          "status_revisao":"pendente" if motivos else "ok","motivo_revisao":" ".join(motivos) or None,
          "observacao_validacao":" ".join(motivos) or None,"evidencias":evidencias,
          "confianca":"media" if confs or "documento" in str(evidencias) else "alta"}
    item.pop("formato_numero",None)
    if caixa.get("sem_coordenadas"):
        for campo in ("coordenada_x","coordenada_y","largura","altura"):item[campo]=None
    return item


def _ano_celula(texto):
    """Ano de um cabeçalho de coluna, aceitando chamada de nota: '2025', '2025¹', '2025*', '2025(a)'."""
    m=re.fullmatch(r"((?:19|20)\d{2})(?:[*¹²³⁴⁵⁶⁷⁸⁹⁰†‡]+|\([a-z0-9]\))?",(texto or "").strip())
    if not m:
        # Nota de rodapé sobrescrita extraída como dígito comum: '2024³' -> '20243'.
        m=re.fullmatch(r"(20[0-4]\d)[1-9]",(texto or "").strip())
    return int(m.group(1)) if m else None


def _anos_de_cabecalho(palavras, h):
    """Anos que são cabeçalho de coluna, e não parte de um rótulo como 'Meta 2030' ou 'Base 2019'."""
    ordenadas=sorted(palavras,key=lambda v:v["x0"])
    anos=[]
    for i,v in enumerate(ordenadas):
        if _ano_celula(v["texto"]) is None:continue
        anterior=ordenadas[i-1] if i else None
        if (anterior and v["x0"]-anterior["x1"]<h*0.9
                and re.fullmatch(r"\(?(?:metas?|targets?|objetivos?|compromissos?|base|baseline|ano[- ]?base|"
                                 r"linha|at[eé]|by|sbti|net[- ]?zero|horizonte)[:\-–]?",
                                 normalizar_texto(anterior["texto"]))):
            continue
        anos.append(v)
    return anos


def _anos_coluna(linhas, linha, caixa, x_rotulo, x_max=None):
    h=max(1,linha["y1"]-linha["y0"])
    candidatos=[]
    for anterior in linhas:
        gap=linha["y0"]-anterior["y1"]
        if gap < -1 or gap>h*100:continue
        dentro=[v for v in anterior.get("palavras",[])
                if v["x0"]>=x_rotulo and (x_max is None or v["x0"]<=x_max+h*0.7)]
        anos_da_linha=_anos_de_cabecalho(dentro,h)
        if not anos_da_linha:continue
        # Cabeçalho de ano: não usa anos de frases corridas. Texto entre os anos indica prosa;
        # texto antes ou depois do bloco de anos ('Variação %', 'Meta 2030') é outra coluna.
        inicio_anos=min(v["x0"] for v in anos_da_linha)
        fim_anos=max(v["x1"] for v in anos_da_linha)
        entre=[v for v in dentro if v["x0"]>=inicio_anos-h/2 and v["x1"]<=fim_anos+h/2
               and v not in anos_da_linha]
        # A unidade repetida em cada coluna ('2023 (tCO2e)  2024 (tCO2e)') não é prosa.
        resto=PADRAO_UNIDADE.sub(" "," ".join(limpar_texto(v["texto"]) for v in entre))
        if re.search(r"[A-Za-zÀ-ÿ]",resto):continue
        for w in anos_da_linha:
            distancia=min(abs(w["x1"]-caixa["x1"]),abs((w["x0"]+w["x1"]-caixa["x0"]-caixa["x1"])/2))
            if distancia<=h*3.5:candidatos.append((gap,distancia,_ano_celula(w["texto"])))
    if not candidatos:return None
    mais_proximo=min(c[0] for c in candidatos)
    candidatos=[c for c in candidatos if c[0]<=mais_proximo+h]
    candidatos.sort(key=lambda c:c[1])
    if len(candidatos)>1 and abs(candidatos[0][1]-candidatos[1][1])<h*0.2 and candidatos[0][2]!=candidatos[1][2]:return None
    return candidatos[0][2]


def _unidade_proxima(linhas,linha,x0,x1):
    h=max(1,linha["y1"]-linha["y0"])
    candidatos=[]
    for outra in linhas:
        delta=outra["y0"]-linha["y0"]
        if delta < -h*100 or delta>h*3:continue
        ws=[w for w in outra.get("palavras",[]) if w["x1"]>=x0-h and w["x0"]<=x1+h]
        if not ws:continue
        trecho=limpar_texto(" ".join(w["texto"] for w in ws))
        m=PADRAO_UNIDADE.search(trecho)
        if m:
            # Linhas seguintes têm prioridade: descrição da própria linha.
            unidade=m.group(0)
            if not re.search(r"milh|million|thousand|^mil\b",unidade,re.I):
                local=_montar_linha(ws)
                um=PADRAO_UNIDADE.search(local["texto"])
                box=_caixa_match(local,um.start(),um.end())
                tamanho=max(1,box["y1"]-box["y0"])
                magnitudes=[w for l in linhas for w in l.get("palavras",[])
                    if re.fullmatch(r"mil?h(?:[oõ]es|[aã]o)|mil|million|thousand",w["texto"],re.I)
                    and -1<=box["x0"]-w["x1"]<=tamanho*4
                    and abs((w["y0"]+w["y1"]-box["y0"]-box["y1"])/2)<=tamanho*1.5]
                if magnitudes:
                    mag=min(magnitudes,key=lambda w:abs(box["x0"]-w["x1"]))
                    unidade=mag["texto"]+" "+unidade
            candidatos.append((abs(delta)*(1 if delta>=0 else 1.5),unidade,trecho))
    if not candidatos:return None,None
    _,unidade,contexto=min(candidatos,key=lambda c:c[0])
    return unidade,contexto


def _metodo_coluna(linhas,linha,caixa):
    h=max(1,linha["y1"]-linha["y0"])
    candidatos=[]
    for outra in linhas:
        gap=linha["y0"]-outra["y1"]
        if gap < -1 or gap>h*100:continue
        for padrao in (r"controle operacional",r"participa[cç][aã]o societ[aá]ria"):
            for m in re.finditer(padrao,outra["texto"],re.I):
                box=_caixa_match(outra,m.start(),m.end())
                dist=abs((box["x0"]+box["x1"]-caixa["x0"]-caixa["x1"])/2)
                if dist<h*8:candidatos.append((dist+gap*0.08,_metodo(m.group(0))))
    return min(candidatos,key=lambda c:c[0])[1] if candidatos else None


_CONTINUA=re.compile(r"(?:no|na|nos|nas|de|do|da|dos|das|em|e|ao|à|a|o|com|para|por|pela|pelo|of|in|the|and|from|de la|del|y)")


def _rotulo_continuado(linhas, ws_ancora, ancora, h):
    """Rótulo em duas linhas com os valores na primeira e o escopo na segunda.

    Ex.: 'Emissões indiretas provenientes da   3.532,72   3.109,99'
         'aquisição de energia (Escopo 2)'
    Só junta quando a primeira linha claramente continua (termina em preposição/artigo ou a
    segunda começa em minúscula) e não cita escopo. Os números mantêm as coordenadas originais;
    as palavras do rótulo são reposicionadas antes do primeiro valor só para compor a linha.
    """
    rotulo_baixo=sorted(ws_ancora,key=lambda w:w["x0"])
    x_ini=rotulo_baixo[0]["x0"]
    for outra in sorted(linhas,key=lambda l:l["y0"],reverse=True):
        gap=ancora["y0"]-outra["y1"]
        if outra["y0"]>=ancora["y0"] or gap<-h*0.3:continue
        if gap>h*1.2:break
        cima=sorted((w for w in outra.get("palavras",[]) if w["x1"]>=x_ini-h),key=lambda w:w["x0"])
        if not cima or PADRAO_ESCOPO.search(" ".join(w["texto"] for w in cima)):return None
        numeros=[w for w in cima if _CELULA_NUMERICA.match(limpar_texto(w["texto"])) and w["x0"]>rotulo_baixo[-1]["x1"]+h]
        rotulo_cima=[w for w in cima if numeros and w["x1"]<=numeros[0]["x0"]]
        if not numeros or not rotulo_cima:return None
        continua=(_CONTINUA.fullmatch(normalizar_texto(rotulo_cima[-1]["texto"]))
                  or re.match(r"[a-zà-ÿ]",rotulo_baixo[0]["texto"]))
        if not continua:return None
        rotulo=rotulo_cima+rotulo_baixo
        largura=sum(w["x1"]-w["x0"]+2 for w in rotulo)
        x=numeros[0]["x0"]-largura-h
        copiados=[]
        for w in rotulo:
            tam=w["x1"]-w["x0"]
            copiados.append({**w,"herdado":True,"x0":x,"x1":x+tam,"y0":outra["y0"],"y1":outra["y1"]})
            x+=tam+2
        return copiados+[w for w in cima if w["x0"]>=numeros[0]["x0"]]
    return None


def _linhas_ancoradas(linhas):
    """A linha do escopo é a referência: outros painéis não mudam seu eixo Y."""
    palavras=[w for l in linhas for w in l.get("palavras",[])]
    resultado=[]
    for linha in linhas:
        for m in PADRAO_ESCOPO.finditer(linha["texto"]):
            ancora=_caixa_match(linha,m.start(),m.end())
            cy=(ancora["y0"]+ancora["y1"])/2
            h=max(1,ancora["y1"]-ancora["y0"])
            ws=[w for w in palavras if abs((w["y0"]+w["y1"])/2-cy)<=h*0.55]
            ws=_painel_da_ancora(ws,ancora,h)
            if ws and not any(_CELULA_NUMERICA.match(limpar_texto(w["texto"])) and w["x0"]>ancora["x1"] for w in ws):
                juntada=_rotulo_continuado(linhas,ws,ancora,h)
                if juntada:ws=juntada
            if ws:resultado.append(_montar_linha(ws))
    resultado.extend(_linhas_herdadas(linhas))
    resultado.extend(_linhas_total_herdadas(linhas))
    return resultado


def _escopos_do_titulo(texto):
    """Escopos citados num título; o nome explícito ('Scope 2') prevalece sobre o código GRI,
    porque relatórios trocam o código por engano ('Scope 2 … (GRI 305-3)')."""
    sem_gri=re.sub(r"GRI\s*305\s*[-‑]\s*\d",r" ",texto,flags=re.I)
    return _escopos(sem_gri) or _escopos(texto)


def _linhas_total_herdadas(linhas):
    """Linha 'Total' cujo escopo está só no título da tabela.

    Ex.: título 'Direct greenhouse gas emissions (Scope 1) (tCO2e)', linhas por gás
    (CO2, CH4, N2O…) e, no fim, 'Total  43,438  45,144  43,401'. Sobe pelo mesmo painel até o
    título (linha com um único escopo e sem valores); para em outro 'Total', em uma linha de
    valores com escopo próprio ou em um espaço vertical grande (fim da tabela).
    A linha devolvida junta o título aos valores, que mantêm as coordenadas originais.
    """
    resultado=[]
    for linha in linhas:
        ws=sorted(linha.get("palavras",[]),key=lambda w:w["x0"])
        if not ws or PADRAO_ESCOPO.search(linha["texto"]):continue
        h=max(1,median(w["y1"]-w["y0"] for w in ws))
        # 'Total' pode vir depois de texto de outra coluna na mesma altura, e uma linha pode ter
        # dois 'Total' (tabelas lado a lado). Cada um vai do 'Total' até o último número antes de
        # o texto recomeçar.
        segmentos=[]
        for i,w in enumerate(ws):
            if normalizar_texto(w["texto"])!="total" or (i and w["x0"]-ws[i-1]["x1"]<=h*2):continue
            seg=[w]
            for v in ws[i+1:]:
                if (any(_CELULA_NUMERICA.match(limpar_texto(s["texto"])) for s in seg)
                        and not _CELULA_NUMERICA.match(limpar_texto(v["texto"]))):break
                seg.append(v)
            segmentos.append(seg)
        for painel in segmentos:
            texto=" ".join(limpar_texto(w["texto"]) for w in painel)
            if not PADRAO_NUMERO.search(texto) or re.search(r"\bintensi|\bpor\b|/",normalizar_texto(texto)):continue
            x0=painel[0]["x0"];x1=painel[-1]["x1"]
            titulo=None;limite_y=linha["y0"]
            for outra in sorted((l for l in linhas if l["y1"]<=linha["y0"]+1 and l is not linha),
                                key=lambda l:l["y0"],reverse=True):
                if limite_y-outra["y1"]>h*4:break
                cab=[w for w in outra.get("palavras",[]) if w["x1"]>=x0-h and w["x0"]<=x1]
                if not cab:continue
                limite_y=outra["y0"]
                texto_cab=" ".join(limpar_texto(w["texto"]) for w in cab)
                if re.match(r"\s*total\b",texto_cab,re.I):break
                if PADRAO_ESCOPO.search(texto_cab):
                    escopos=_escopos_do_titulo(texto_cab)
                    if len(escopos)==1 and not re.search(r"\d{2,}[.,]\d",texto_cab):titulo=cab
                    break
            if not titulo:continue
            # Só o rótulo do escopo e a abordagem; códigos GRI ficam de fora para não somar escopos.
            titulo=[w for w in titulo if not re.fullmatch(r"\(?(?:GRI|305-\d\)?)",limpar_texto(w["texto"]),re.I)]
            y0,y1=painel[0]["y0"],painel[0]["y1"]
            largura=sum(w["x1"]-w["x0"]+2 for w in titulo)
            x=x0-largura-h*0.5
            copiados=[]
            for w in sorted(titulo,key=lambda w:w["x0"]):
                tam=w["x1"]-w["x0"]
                copiados.append({**w,"herdado":True,"x0":x,"x1":x+tam,"y0":y0,"y1":y1})
                x+=tam+2
            resultado.append(_montar_linha(copiados+painel))
    return resultado


# Linha de valores cujo rótulo é só a abordagem: "Por localização 14.468 20.700 15.215".
_ROTULO_ABORDAGEM=re.compile(r"^\s*[-–•]?\s*(?:(?:por|pela|abordagem|m[eé]todo|baseadas?|baseados?|com base)\s+)*"
                             r"(?:(?:na|no|em|de)\s+)?(?:localiza[cç][aã]o|mercado|escolha de compra|"
                             r"location[ -]based|market[ -]based)\b",re.I)


def _linhas_herdadas(linhas):
    """Linhas de valores que herdam o escopo do cabeçalho logo acima.

    Ex.: 'Total de emissões absolutas de Escopo 2 (tCO2e)' sem números e, abaixo,
    'Por localização 14.468 20.700 15.215'. A linha devolvida junta o rótulo do
    cabeçalho (que traz escopo, unidade e recorte, como 'no Brasil') aos valores,
    na mesma altura da linha de valores.
    """
    resultado=[]
    for linha in linhas:
        ws=sorted(linha.get("palavras",[]),key=lambda w:w["x0"])
        if not ws or PADRAO_ESCOPO.search(linha["texto"]):continue
        h=max(1,median(w["y1"]-w["y0"] for w in ws))
        for painel in _paineis(ws,h):
            texto=" ".join(limpar_texto(w["texto"]) for w in painel)
            if not _ROTULO_ABORDAGEM.match(texto) or not PADRAO_NUMERO.search(texto):continue
            x0=painel[0]["x0"];x1=painel[-1]["x1"]
            cabecalho=None
            for outra in sorted(linhas,key=lambda l:l["y0"],reverse=True):
                gap=linha["y0"]-outra["y1"]
                if gap<-1:continue
                if gap>h*4:break
                cab=[w for w in outra.get("palavras",[]) if w["x1"]>=x0-h and w["x0"]<=x1]
                texto_cab=" ".join(limpar_texto(w["texto"]) for w in cab)
                if len(_escopos(texto_cab))==1 and PADRAO_ESCOPO.search(texto_cab):
                    # Só cabeçalho de rótulo (sem valores) define o escopo das linhas abaixo.
                    if not re.search(r"\d{2,}[.,]\d",texto_cab):cabecalho=cab
                    break
            if not cabecalho:continue
            y0,y1=painel[0]["y0"],painel[0]["y1"]
            largura=sum(w["x1"]-w["x0"]+2 for w in cabecalho)
            # Coordenadas só servem para ordenar a linha: o cabeçalho vai inteiro antes
            # do rótulo da abordagem, mesmo que isso dê x negativo.
            x=x0-largura-h*0.5
            copiados=[]
            for w in sorted(cabecalho,key=lambda w:w["x0"]):
                tam=w["x1"]-w["x0"]
                copiados.append({**w,"herdado":True,"x0":x,"x1":x+tam,"y0":y0,"y1":y1})
                x+=tam+2
            resultado.append(_montar_linha(copiados+painel))
    return resultado


def _rotulo_quebrado(linhas, linha, x_min):
    """Início de rótulo quebrado na linha de cima: '… Emissões biogênicas de CO2 no' / 'Escopo 3 …'.

    Só conta quando a linha de cima termina em preposição/artigo, sinal de que a frase continua.
    """
    h=max(1,linha["y1"]-linha["y0"])
    for outra in linhas:
        gap=linha["y0"]-outra["y1"]
        # Linha imediatamente acima (as caixas podem se sobrepor em tabelas compactas).
        if outra is linha or outra["y0"]>=linha["y0"] or gap>h*1.5:continue
        ws=sorted((w for w in outra.get("palavras",[]) if w["x0"]>=x_min-h),key=lambda w:w["x0"])
        if ws and re.fullmatch(r"(?:no|na|nos|nas|de|do|da|dos|das|em|e|ao|à|of|in|the)",normalizar_texto(ws[-1]["texto"])):
            return " ".join(w["texto"] for w in ws[-8:])
    return ""


def _titulo_tabela(linhas, linha, x_min):
    """Título/cabeçalho da tabela à qual a linha pertence.

    Sobe até o cabeçalho de anos mais próximo (linha com ano isolado ou poucas palavras)
    no mesmo painel e devolve esse cabeçalho mais as linhas logo acima dele.
    """
    h=max(1,linha["y1"]-linha["y0"])
    acima=sorted((l for l in linhas if l["y1"]<=linha["y0"]+1 and linha["y0"]-l["y0"]<=h*40),
                 key=lambda l:l["y0"],reverse=True)
    for i,l in enumerate(acima):
        ws=[w for w in l.get("palavras",[]) if w["x1"]>=x_min-h]
        anos=[w for w in ws if re.fullmatch(r"(?:19|20)\d{2}",limpar_texto(w["texto"]))]
        if not anos or (len(anos)<2 and len(ws)>12):continue
        partes=[" ".join(w["texto"] for w in ws)]
        for anterior in acima[i+1:]:
            if l["y0"]-anterior["y1"]>h*2.5:break
            palavras_titulo=[w["texto"] for w in anterior.get("palavras",[]) if w["x1"]>=x_min-h]
            # Título de tabela é curto; parágrafo de texto corrido não entra. Linha sem nada neste
            # painel (só texto de outra coluna da página) também encerra o título.
            if not palavras_titulo or len(palavras_titulo)>12:break
            partes.append(" ".join(palavras_titulo))
            l=anterior
        return " ".join(reversed(partes))
    return ""


_CELULA_NUMERICA=re.compile(r"^(?:"+NUMERO+r"|[-–—]|n/?d|n\.?a\.?)$",re.I)


def _numero_do_rotulo(ws, i):
    """O '1' de 'Escopo 1' (ou de 'Scope 1', 'Alcance 1', 'GRI 305-1') é parte do rótulo, não uma célula."""
    return i>0 and bool(re.fullmatch(r"(?:escopos?|scopes?|alcances?|categoria|category|cat\.?)",
                                     normalizar_texto(limpar_texto(ws[i-1]["texto"]))))


def _paineis(ws, h):
    """Divide as palavras de uma linha em painéis lado a lado (ver _painel_da_ancora)."""
    ws=sorted(ws,key=lambda w:w["x0"])
    cortes=[0]
    for i in range(1,len(ws)):
        anterior,atual=ws[i-1],ws[i]
        if (atual["x0"]-anterior["x1"]>h*2.5 and _CELULA_NUMERICA.match(limpar_texto(anterior["texto"]))
                and not _numero_do_rotulo(ws,i-1)
                and re.match(r"[A-Za-zÀ-ÿ(]",limpar_texto(atual["texto"]))
                and not _CELULA_NUMERICA.match(limpar_texto(atual["texto"]))):
            cortes.append(i)
    cortes.append(len(ws))
    return [ws[a:b] for a,b in zip(cortes,cortes[1:]) if ws[a:b]]


def _painel_da_ancora(ws, ancora, h):
    """Corta a linha em painéis lado a lado e devolve só o painel do rótulo do escopo.

    Relatórios em duas colunas trazem, na mesma altura, 'Escopo 1 7.857 29.198 …' e
    'Outras emissões indiretas - Escopo 3 2.081.948 …'. Um novo painel começa quando,
    depois de uma célula numérica, há um espaço largo e a próxima palavra é texto.
    """
    ws=sorted(ws,key=lambda w:w["x0"])
    cortes=[0]
    for i in range(1,len(ws)):
        anterior,atual=ws[i-1],ws[i]
        lacuna=atual["x0"]-anterior["x1"]
        if (lacuna>h*2.5 and _CELULA_NUMERICA.match(limpar_texto(anterior["texto"]))
                and not _numero_do_rotulo(ws,i-1)
                and re.match(r"[A-Za-zÀ-ÿ(]",limpar_texto(atual["texto"]))
                and not _CELULA_NUMERICA.match(limpar_texto(atual["texto"]))):
            cortes.append(i)
    cortes.append(len(ws))
    cx=(ancora["x0"]+ancora["x1"])/2
    for a,b in zip(cortes,cortes[1:]):
        trecho=ws[a:b]
        if trecho and trecho[0]["x0"]-1<=cx<=trecho[-1]["x1"]+1:
            return trecho
    return ws


def _coluna_gas(linhas,linha,caixa):
    h=max(1,caixa["y1"]-caixa["y0"])
    candidatos=[]
    for l in linhas:
        gap=linha["y0"]-l["y1"]
        if gap < -1 or gap>h*100:continue
        for w in l.get("palavras",[]):
            nome=limpar_texto(w["texto"]).strip("()")
            if not re.fullmatch(r"CO2|CH4|N2O|SF6|HFCs|Biomassa|Total",nome,re.I):continue
            distancia=abs((w["x0"]+w["x1"]-caixa["x0"]-caixa["x1"])/2)
            if distancia<h*2:candidatos.append((distancia+gap*0.03,nome.lower()))
    return min(candidatos,key=lambda c:c[0])[1] if candidatos else None


def _tabelas_por_linha(ctx,pagina,linhas):
    itens=[]
    texto_pagina=normalizar_texto(pagina.get("texto", ""))
    anexo=bool(re.search(r"tabela\s+anexa|figura\s+anexa",texto_pagina))
    comparativo=bool(re.search(r"variacao.*emiss|emiss.*variacao",texto_pagina))
    gases=bool(re.search(r"CO2\s+CH4\s+N2O",pagina.get("texto", ""),re.I))
    unidade_nome=re.search(r"(?:por GEE|de GEE)\s+d[ao]\s+([A-Z][A-Z0-9-]{1,12})",pagina.get("texto", ""))
    for linha in _linhas_ancoradas(linhas):
        texto=linha["texto"]
        matches=list(PADRAO_ESCOPO.finditer(texto))
        # Rótulos conjuntos nunca são repartidos artificialmente. O mesmo escopo citado duas vezes
        # ("GRI 305-1 Emissões diretas (Escopo 1)") continua sendo um rótulo de um escopo só.
        if not matches or len({m.group(1) for m in matches})!=1:continue
        escopos_linha=_escopos(texto)
        if not escopos_linha:continue
        combinado=len(escopos_linha)>1
        scope=matches[0]
        box_scope=_caixa_match(linha,scope.start(),scope.end())
        h=max(1,box_scope["y1"]-box_scope["y0"])
        x0=box_scope["x0"]
        # Descarta o painel à esquerda de uma grande lacuna.
        anteriores=[w for w in linha.get("palavras",[]) if w["x1"]<=x0]
        limite=linha["x0"]
        for a,b in zip(anteriores,anteriores[1:]+[{'x0':x0}]):
            if b['x0']-a['x1']>h*3:limite=b['x0']
        ws=[w for w in linha.get("palavras",[]) if w["x0"]>=limite-1]
        if not ws:continue
        # Em linhas que herdaram o título, as palavras copiadas têm x fictício; o cabeçalho
        # de anos e o título da tabela são procurados a partir das células reais.
        reais=[w for w in ws if not w.get("herdado")]
        limite_celulas=min(w["x0"] for w in reais) if reais and len(reais)<len(ws) else limite
        local=_montar_linha(ws);sm=PADRAO_ESCOPO.search(local["texto"])
        if not sm:continue
        fim_rotulo=(PADRAO_MENCAO_ESCOPO.search(local["texto"]).end() if combinado
                    else max(m.end() for m in PADRAO_ESCOPO.finditer(local["texto"])))
        texto_local=local["texto"]
        numeros=[m for m in PADRAO_NUMERO.finditer(texto_local,fim_rotulo)
                 if (not re.fullmatch(r"(?:19|20)\d{2}",m.group())
                     or PADRAO_UNIDADE.match(texto_local[m.end():].lstrip()))
                 # '(01)' e 'Categoria 4' numeram a categoria do rótulo; não são valores.
                 and not (texto_local[m.start()-1:m.start()]=="(" and texto_local[m.end():m.end()+1]==")")
                 and not re.search(r"(?:categoria|category|cat\.)\s*$",texto_local[:m.start()],re.I)]
        titulo_tabela=normalizar_texto(_titulo_tabela(linhas,linha,limite_celulas)+" "+_rotulo_quebrado(linhas,linha,limite))
        # Tabela inteira de CO2 biogênico, remoções ou intensidade: as linhas dizem só "Escopo 1".
        if EXCLUIDO.search(titulo_tabela) or re.search(r"\bintensidade\b|\bintensity\b|\bintensidad\b",titulo_tabela):
            continue
        # Tabela de redução (GRI 305-5): 'Escopo 1  259.702,0' é a diferença entre anos, não a emissão.
        if TABELA_REDUCAO.search(titulo_tabela):
            continue
        # Sem palavras posicionadas não há associação confiável de colunas.
        for m in numeros:
            depois=local["texto"][m.end():]
            if re.match(r"\s*%",depois):continue
            caixa=_caixa_match(local,m.start(),m.end())
            antes=local["texto"][:m.start()]
            # Referências GRI, notas e números em prosa não são células.
            if re.search(r"(?:GRI|p[aá]gina|tabela|figura)\s*$",antes,re.I):continue
            palavras_antes=[w for a,b,w in local["spans"] if b<=m.start()]
            anterior=palavras_antes[-1] if palavras_antes else None
            gap=caixa["x0"]-anterior["x1"] if anterior else 0
            ano_alinhado=_anos_coluna(linhas,linha,caixa,limite_celulas,max(_caixa_match(local,n.start(),n.end())["x1"] for n in numeros))
            if gap<h*1.2 and ano_alinhado is None:continue
            if combinado and ano_alinhado is None:continue
            if re.search(r"\btier\b|\bgwp\b|\bfatores? de emissao\b",normalizar_texto(antes)):continue
            unidade_match=PADRAO_UNIDADE.match(depois.lstrip())
            unidade=unidade_match.group(0) if unidade_match else None
            contexto_unidade=""
            if unidade_match and INTENSIDADE.match(depois.lstrip()[unidade_match.end():]):continue
            if not unidade:unidade,contexto_unidade=_unidade_proxima(linhas,linha,limite,caixa["x1"])
            if not unidade:continue
            if re.search(r"\bintensidade\b|\bintensity\b",normalizar_texto(antes+" "+(contexto_unidade or ""))):continue
            if contexto_unidade:
                mu=PADRAO_UNIDADE.search(contexto_unidade)
                if mu and INTENSIDADE.match(contexto_unidade[mu.end():]):continue
            if re.search(r"dados confiaveis|periodo do inventario|metodologia aplicada|requisitos aplicaveis|reducao acumulada",normalizar_texto(antes)):continue
            coluna=_coluna_gas(linhas,linha,caixa) if gases else None
            if gases and coluna not in (None,"total"):continue
            if EXCLUIDO.search(normalizar_texto(antes+" "+(contexto_unidade or ""))):continue
            # Numeração isolada (nota/GRI) sem cabeçalho numérico não vira emissão.
            ano=ano_alinhado
            anos_rotulo={int(a) for a in PADRAO_ANO.findall(antes)}
            if ano is None and len(anos_rotulo)==1:ano=next(iter(anos_rotulo))
            tipo=classificar_indicador(antes)
            origem_ano="cabeçalho da coluna/linha"
            # O ano do documento só vale para um valor isolado. Numa linha com várias colunas sem
            # cabeçalho de ano reconhecido, qualquer escolha seria um palpite (e costuma pegar o ano errado).
            colunas_valor=[n for n in numeros if not re.match(r"\s*%",local["texto"][n.end():])]
            if ano is None and tipo=="realizado" and len(colunas_valor)<=1:
                ano=ctx["ano_documento"];origem_ano="período do documento"
            metodo=_metodo(antes) or _metodo_coluna(linhas,linha,caixa)
            # Rótulo termina antes do primeiro valor, não incorpora outra coluna.
            primeiro=numeros[0].start() if numeros else m.start()
            rotulo=local["texto"][:primeiro].strip()
            trecho=f"{rotulo} | {m.group()} {unidade} | ano {ano}"
            if metodo:trecho+=f" | {metodo}"
            if combinado:
                item=_item_combinado(ctx,pagina,caixa,escopos_linha,ano,m.group(),unidade,trecho)
                item["metodologia"]=metodo
                item["tipo_indicador"]=tipo
                item["categoria"]="total combinado"+(" | "+metodo if metodo else "")
                itens.append(item)
                continue
            item=_novo(ctx,pagina["pagina"],caixa,int(sm.group(1)),ano,m.group(),unidade,trecho,metodo,tipo,
                       {"escopo":"rótulo da mesma linha","ano":origem_ano,
                        "unidade":"na célula" if unidade_match else "descrição/cabeçalho próximo"},
                       contexto_gee=bool(CONTEXTO_GEE.search(titulo_tabela+" "+normalizar_texto(contexto_unidade or ""))))
            item["categoria"]=_categoria(rotulo,metodo)
            motivos=[]
            if not unidade_match and ano_alinhado is None and ("%" in antes or re.search(r"foram calculad|sao calculad",normalizar_texto(antes))):
                motivos.append("Escopo citado em texto corrido próximo a uma tabela; confirmar associação do valor à categoria.")
            if anexo:
                nome_unidade=unidade_nome.group(1) if unidade_nome else "não identificada"
                item["categoria"]=(f"unidade: {nome_unidade} | "+item["categoria"])[:240]
                motivos.append("Indicador de unidade/instalação: confirmar limites organizacionais antes da carga.")
            if comparativo:motivos.append("Tabela comparativa com variações: confirmar o ano e a natureza da coluna.")
            if gases and coluna is None:motivos.append("Tabela por gás: coluna total não identificada com segurança.")
            if motivos:
                item["status_revisao"]="pendente"
                item["motivo_revisao"]=item["observacao_validacao"]=" ".join(filter(None,[item["motivo_revisao"],*motivos]))
            itens.append(item)
    return itens


def _tabelas_transpostas(ctx,pagina,linhas):
    """Tabela sem bordas com os escopos nas colunas e os anos nas linhas.

        tCO2e   Escopo 1   Escopo 2   Escopo 3
        2024        800        300      5.000
        2025        900        350      5.500

    A coluna é dada pela posição x do cabeçalho do escopo; o ano, pela primeira célula da linha.
    """
    itens=[]
    for cab in linhas:
        mencoes=list(PADRAO_ESCOPO.finditer(cab["texto"]))
        if len(mencoes)<2 or len({m.group(1) for m in mencoes})!=len(mencoes):continue
        colunas=[]
        for i,m in enumerate(mencoes):
            fim=mencoes[i+1].start() if i+1<len(mencoes) else len(cab["texto"])
            colunas.append((int(m.group(1)),_caixa_match(cab,m.start(),m.end()),cab["texto"][m.start():fim]))
        h=max(1,median(c[1]["y1"]-c[1]["y0"] for c in colunas))
        # Cabeçalho de colunas: escopos separados por espaço largo, sem números entre eles.
        caixas=[c[1] for c in colunas]
        if any(b["x0"]-a["x1"]<h*1.5 for a,b in zip(caixas,caixas[1:])):continue
        if re.search(r"\d{2,}[.,]\d",cab["texto"]):continue
        contexto=normalizar_texto(cab["texto"]+" "+_titulo_tabela(linhas,cab,cab["x0"]))
        if EXCLUIDO.search(contexto) or re.search(r"\bintensidade\b|\bintensity\b",contexto):continue
        unidade_cab=PADRAO_UNIDADE.search(cab["texto"])
        unidade,contexto_unidade=(unidade_cab.group(0),cab["texto"]) if unidade_cab else _unidade_proxima(linhas,cab,cab["x0"],cab["x1"])
        if not unidade:continue
        if contexto_unidade:
            mu=PADRAO_UNIDADE.search(contexto_unidade)
            if mu and INTENSIDADE.match(contexto_unidade[mu.end():]):continue
        x_primeira=min(c["x0"] for c in caixas)
        anterior_y=cab["y1"]
        for linha in sorted((l for l in linhas if l["y0"]>cab["y0"]+h*0.5),key=lambda l:l["y0"]):
            if linha["y0"]-anterior_y>h*3:break
            ws=sorted(linha.get("palavras",[]),key=lambda w:w["x0"])
            if not ws:continue
            ano=_ano_celula(limpar_texto(ws[0]["texto"]))
            if ano is None or ws[0]["x1"]>x_primeira-h:
                if PADRAO_ESCOPO.search(linha["texto"]):break
                continue
            anterior_y=linha["y1"]
            for escopo,caixa_cab,texto_cab in colunas:
                cx=(caixa_cab["x0"]+caixa_cab["x1"])/2
                largura=max(caixa_cab["x1"]-caixa_cab["x0"],h*2)
                celulas=[w for w in ws[1:] if abs((w["x0"]+w["x1"])/2-cx)<=largura*0.75
                         and re.fullmatch(NUMERO,limpar_texto(w["texto"]))]
                if len(celulas)!=1:continue
                w=celulas[0];numero=limpar_texto(w["texto"])
                metodo=_metodo(texto_cab)
                caixa=_montar_linha([w])
                trecho=f"{limpar_texto(texto_cab)} | {numero} {unidade} | ano {ano}"
                if metodo:trecho+=f" | {metodo}"
                item=_novo(ctx,pagina["pagina"],caixa,escopo,ano,numero,unidade,trecho,metodo,
                           classificar_indicador(contexto),
                           {"escopo":"cabeçalho da coluna","ano":"primeira célula da linha",
                            "unidade":"cabeçalho da tabela" if unidade_cab else "descrição/cabeçalho próximo"})
                item["categoria"]=_categoria(texto_cab,metodo)
                itens.append(item)
    return itens


def _narrativas(ctx,pagina,linhas):
    itens=[]
    # Blocos nativos preservam parágrafos sem unir painéis lado a lado.
    blocos=pagina.get("blocos") or [l for l in linhas if l.get("texto")]
    for bloco in blocos:
        bruto=bloco.get("texto", "")
        texto=limpar_texto(bruto)
        # Matrizes e listas numéricas são tratadas por coordenadas, não por prosa.
        if bruto.count("\n")>=3 and len(list(PADRAO_NUMERO.finditer(texto)))>=4:continue
        if not _escopos(texto):
            if len(re.findall(r"[A-Za-zÀ-ÿ]{2,}",texto))<5:continue
            if not re.search(r"emiss|emiti|totaliz|registr|participa[cç][aã]o|operacional",texto,re.I):continue
        if re.search(r"tabela\s+anexa|figura\s+anexa",pagina.get("texto", ""),re.I):continue
        valores=list(PADRAO_VALOR_UNIDADE.finditer(texto))
        if not valores:continue
        escopos=_escopos(texto)
        origem_escopo="mesmo parágrafo"
        if not escopos:
            cabecalhos=[]
            for l in linhas:
                if l["y1"]>bloco.get("y0",0)+1:continue
                # Herança só de título explícito e específico, não de legenda de gráfico.
                if re.match(r"^\s*(?:\d+(?:\.\d+)*\.?\s*)?Emiss[oõ]es\s+(?:de|do)\s+Escopo\s+0?[123]\s*$",l["texto"],re.I):
                    cabecalhos.append(l)
                # "A emissão total de GEE neste escopo é de 288,06 tCO2e" sob o título "Escopo 2 - Emissões Indiretas".
                elif re.search(r"\b(?:neste|deste|nesse|desse) escopo\b|\bthis scope\b",texto,re.I) and \
                     re.match(r"^\s*(?:\d+(?:\.\d+)*\.?\s*)?(?:Escopo|Scope)\s+0?[123]\b(?:\s*[-–:]\s*[^\d]{0,60})?\s*$",l["texto"],re.I):
                    cabecalhos.append(l)
            if cabecalhos:
                escopos=_escopos(max(cabecalhos,key=lambda l:l["y0"])["texto"])
                origem_escopo="título explícito da seção na página"
        if len(escopos)!=1:continue
        for i,m in enumerate(valores):
            depois=texto[m.end():valores[i+1].start() if i+1<len(valores) else len(texto)]
            if INTENSIDADE.match(depois):continue
            if re.match(r"^\s*(?:considerando|considering|incluindo|including)\b",depois,re.I):continue
            inicio=valores[i-1].end() if i else 0
            antes=texto[inicio:m.start()]
            contexto=antes+" "+depois[:80]
            if EXCLUIDO.search(normalizar_texto(contexto)):continue
            if re.search(r"\bcategor\w*\s*\d{1,2}\b",normalizar_texto(contexto)):continue
            # Variação, não total: "aumento de cerca de 157% (183,61 t CO2e)", "redução ... foi de 58% (177,49 t)".
            if re.search(r"\d\s*%\s*\(\s*$",antes) or re.search(r"\b(?:aumento|reducao|diminuicao|queda|variacao|increase|decrease|reduction)\b[^.]{0,60}$",normalizar_texto(antes[-90:])):continue
            tipo=classificar_indicador(contexto)
            mascarado=PADRAO_VALOR_UNIDADE.sub(" ",texto)
            anos={int(a) for a in PADRAO_ANO.findall(mascarado)}
            ano=next(iter(anos)) if len(anos)==1 else ctx["ano_documento"] if not anos and tipo=="realizado" else None
            if len(anos)>1:
                _a_antes=PADRAO_ANO.findall(PADRAO_VALOR_UNIDADE.sub(" ",antes))
                if _a_antes:ano=int(_a_antes[-1])
            elif len(anos)==1 and ano is not None:
                # Ano que so aparece depois de um percentual ("queda de 42,76% em 2024") e o ano da comparacao, nao do valor.
                _ma=PADRAO_ANO.search(depois)
                if _ma and not PADRAO_ANO.search(PADRAO_VALOR_UNIDADE.sub(" ",antes)) and re.search(r"\d\s*%",depois[:_ma.start()]):
                    ano=None
            metodo=_metodo(depois[:75]) or _metodo(antes[-75:])
            if metodo is None:
                contexto_posterior=" ".join(l["texto"] for l in linhas
                    if l["y0"]>=bloco.get("y1",0)-1 and l["y0"]<=bloco.get("y1",0)+35)
                if re.match(r"^operacional\b",contexto_posterior,re.I) and re.search(r"por controle\s*$",texto[:m.end()]+depois,re.I):
                    metodo="controle operacional"
            item=_novo(ctx,pagina["pagina"],bloco,next(iter(escopos)),ano,m.group("numero"),m.group("unidade"),texto,metodo,tipo,
                       {"escopo":origem_escopo,"ano":"parágrafo" if anos else "período do documento","unidade":"explícita junto ao número"},
                       ["Anos concorrentes no parágrafo."] if len(anos)>1 else [])
            item["categoria"]=_categoria(texto[:valores[0].start()],metodo)
            itens.append(item)
    return itens


def _escopo_vizinho_diferente(paginas,cache,item):
    """O número aceito está numa linha cujo rótulo de escopo mais próximo (a própria linha ou as 2 de
    cima) é OUTRO escopo: o rótulo foi herdado de linha errada (tabelas de duas colunas)."""
    try:
        num=str(item.get("numero_original_texto") or "").strip()
        if not num or len(re.sub(r"\D","",num))<4:return False
        pg=item.get("pagina")
        if pg not in cache:
            pag=next((p for p in paginas if p.get("pagina")==pg),None)
            cache[pg]=_linhas(pag) if pag else []
        ls=cache[pg]
        alvo=int(str(item.get("escopo"))[-1])
        for k,l in enumerate(ls):
            if num not in l["texto"]:continue
            antes=l["texto"][:l["texto"].index(num)]
            proprios=set(re.findall(r"escopo\s*0?([123])\b",antes,re.I))
            if proprios:
                if str(alvo) in proprios:return False
                if len(proprios)==1:return True
                return False
            if k>0:
                cima=ls[k-1]["texto"]
                achados=set(re.findall(r"escopo\s*0?([123])\b",cima,re.I))
                # Linha de cima só de rótulo ("Escopo 3 (tCO2e)"), com um único escopo diferente.
                if len(achados)==1 and str(alvo) not in achados and not PADRAO_NUMERO.search(re.sub(r"escopo\s*0?[123]|co\s*2|co₂","",cima,flags=re.I)):
                    return True
            return False
    except Exception:
        return False
    return False


def _resumo_rpe(ctx,pagina,linhas):
    """Quadro-resumo da ferramenta do Programa Brasileiro GHG Protocol / Registro Público de Emissões.
    Linha 'Total' do bloco em tCO2e (a última antes das tabelas 'desagregadas'). Colunas conforme o
    cabeçalho: E1 | E2 localização | [E2 escolha de compra] | E3 [| Total]."""
    texto=pagina.get("texto","")
    if not (re.search(r"resumo das emiss|reporte (?:ao|programa brasileiro) ghg protocol",texto,re.I)
            and re.search(r"escopo\s*3",texto,re.I)):
        return []
    cabecalho=None;total=None
    for l in linhas:
        if re.search(r"desagregad",l["texto"],re.I):break
        if re.search(r"escopo\s*1",l["texto"],re.I) and re.search(r"escopo\s*3",l["texto"],re.I):cabecalho=l["texto"]
        m=re.match(r"^\s*Total\s+((?:(?:\d[\d.,]*|-)\s*){3,8})$",l["texto"])
        if m and cabecalho:total=(l,m.group(1).split(),cabecalho)
    if not total:return []
    linha,toks,cab=total
    if re.search(r"escopo\s*3\W+total",cab,re.I) and len(toks)==4:cols=(toks[0],toks[1],toks[2])
    elif len(toks)==3:cols=(toks[0],toks[1],toks[2])
    elif len(toks) in (4,8):t=toks[-4:];cols=(t[0],t[1],t[3])
    else:return []
    m=re.search(r"Ano (?:do invent[aá]ri\w*|de reporte)\s*:?\s*((?:19|20)\d{2})",texto,re.I)
    ano=int(m.group(1)) if m else _ano_pagina(ctx,pagina)
    itens=[]
    for escopo,metodo,tok in ((1,None,cols[0]),(2,"localização",cols[1]),(3,None,cols[2])):
        if tok=="-":continue
        item=_novo(ctx,pagina["pagina"],linha,escopo,ano,tok,"tCO2e",linha["texto"],metodo,"realizado",
                   {"escopo":"coluna da tabela padrão RPE","ano":"ano do inventário" if m else "período do documento","unidade":"cabeçalho tCO2e"},[])
        item["categoria"]="total"
        if item.get("valor_normalizado") is not None:
            item["status_revisao"]="ok"
            item["origem_regra"]="rpe"
            itens.append(item)
    return itens


def _ano_pagina(ctx, pagina):
    """Prioriza período explícito, sem usar datas de publicação/assinatura."""
    texto=pagina.get("texto", "")
    m=re.search(r"ano inventariado\s*:\s*((?:19|20)\d{2})",texto,re.I)
    if m:return int(m.group(1))
    for linha in texto.splitlines()[:5]:
        m=re.match(r"\s*Invent[aá]rio(?: de Emiss[oõ]es(?: de GEE)?)?\s*[-–:]?\s*((?:19|20)\d{2})\b",linha,re.I)
        if m:return int(m.group(1))
    return ctx["ano_documento"]


def _caixa_celula(tabela, linha, coluna):
    celulas=tabela.get("celulas",[])
    if linha>=len(celulas) or coluna>=len(celulas[linha]):return None
    box=celulas[linha][coluna]
    if not box:return None
    return {"x0":box[0],"y0":box[1],"x1":box[2],"y1":box[3]}


def _texto_cabecalho(tabela, linha, coluna):
    """Respeita células mescladas por suas caixas, sem propagar entre painéis."""
    dados=tabela["dados"]
    alvo=_caixa_celula(tabela,linha,coluna)
    if alvo is None:return []
    x=(alvo["x0"]+alvo["x1"])/2
    textos=[]
    for i in range(linha+1):
        for j,valor in enumerate(dados[i]):
            if not valor:continue
            caixa=_caixa_celula(tabela,i,j)
            if caixa and caixa["x0"]-1<=x<=caixa["x1"]+1:
                textos.append(limpar_texto(valor))
    return textos


def _rotulos_antes_tabela(pagina, tabela, linhas):
    bbox=tabela.get("bbox")
    if not bbox:return ""
    candidatas=[l for l in linhas if l["y1"]<=bbox[1]+1
                and l["y1"]>=bbox[1]-140 and l["x1"]>=bbox[0] and l["x0"]<=bbox[2]]
    return "\n".join(l["texto"] for l in candidatas)


def _tabelas_com_escopos_nas_colunas(ctx,pagina,linhas):
    """Lê totais da matriz GEE × Escopos, somente no painel CO2 equivalente.

    Não soma CO2, CH4 e N2O em toneladas de gás nem confunde emissões
    biogênicas, remoções ou categorias com o total inventariado.
    """
    itens=[]
    for tabela in pagina.get("tabelas",[]):
        if tabela.get("estrategia")!="lines":continue
        dados=tabela.get("dados",[])
        if not dados:continue
        for i,linha in enumerate(dados):
            if not any(re.fullmatch(r"total(?: geral)?",limpar_texto(v or ""),re.I) for v in linha[:2]):continue
            for j,valor in enumerate(linha):
                numero=limpar_texto(valor or "")
                if not re.fullmatch(NUMERO,numero):continue
                # O escopo precisa estar no cabeçalho da própria coluna.
                candidatos=[]
                for k in range(i):
                    if j>=len(dados[k]) or not dados[k][j]:continue
                    cab=limpar_texto(dados[k][j])
                    if len(_escopos(cab))==1 and PADRAO_ESCOPO.search(cab):
                        candidatos.append((k,cab))
                if not candidatos:continue
                k,rotulo=max(candidatos,key=lambda c:c[0])
                cabecalhos=_texto_cabecalho(tabela,k,j)
                contexto=" | ".join(cabecalhos)
                unidade=PADRAO_UNIDADE.search(contexto)
                if not unidade:continue
                if re.search(r"biog[eê]nic|remo[cç][oõ]es|intensidade",contexto,re.I):continue
                caixa=_caixa_celula(tabela,i,j)
                if caixa is None:continue
                # Usa as palavras da célula para manter confiança de OCR.
                caixa["palavras"]=[w for l in linhas for w in l.get("palavras",[])
                    if caixa["x0"]<=(w["x0"]+w["x1"])/2<=caixa["x1"]
                    and caixa["y0"]<=(w["y0"]+w["y1"])/2<=caixa["y1"]]
                prefixo=_rotulos_antes_tabela(pagina,tabela,linhas)
                metodo=_metodo(rotulo)
                if metodo is None:
                    # Um único limite organizacional explícito acima da matriz.
                    metodos={_metodo(m.group()) for m in re.finditer(
                        r"controle operacional|participa[cç][aã]o societ[aá]ria",prefixo,re.I)}
                    if len(metodos)==1:metodo=next(iter(metodos))
                anos=set()
                for cab in cabecalhos:
                    if re.fullmatch(r"(?:19|20)\d{2}",cab):anos.add(int(cab))
                ano=next(iter(anos)) if len(anos)==1 else _ano_pagina(ctx,pagina) if not anos else None
                trecho=f"Total | {rotulo} | {numero} {unidade.group()} | {metodo or 'abordagem não explicitada'}"
                motivos=[]
                if metodo is None:
                    motivos.append("Abordagem/limite organizacional não explicitado no cabeçalho; confirmar antes da carga.")
                elif next(iter(_escopos(rotulo)))==2 and metodo not in {"localização","mercado"}:
                    motivos.append("Confirmar abordagem do Escopo 2: cabeçalho não informa localização ou mercado.")
                item=_novo(ctx,pagina["pagina"],caixa,next(iter(_escopos(rotulo))),ano,numero,unidade.group(),
                           trecho,metodo,"realizado",
                           {"escopo":"cabeçalho da coluna na matriz",
                            "unidade":"cabeçalho mesclado do painel CO2 equivalente",
                            "valor":"célula da linha Total","ano":"período explícito da página/documento"},motivos)
                item["categoria"]=_categoria("",metodo)
                item["origem_indicador"]="total da matriz por escopo"
                itens.append(item)
    return itens


def _item_combinado(ctx,pagina,caixa,escopos,ano,numero,unidade,trecho):
    item=_novo(ctx,pagina["pagina"],caixa,None,ano,numero,unidade,trecho,None,"realizado",
               {"escopo":"conjunto explicitamente informado no documento",
                "ano":"cabeçalho da coluna histórica","unidade":"título do quadro"})
    nomes=[f"Escopo {e}" for e in sorted(escopos)]
    motivo="Valor conjunto de "+" e ".join(nomes)+"; não é possível repartir entre escopos sem dados adicionais."
    anteriores=(item.get("motivo_revisao") or "").replace("Escopo não identificado com segurança.","").strip()
    if anteriores:motivo+=" "+anteriores
    item.update(escopos_candidatos=nomes,escopo_combinado=" + ".join(nomes),
                status_revisao="pendente",motivo_revisao=motivo,observacao_validacao=motivo,
                categoria="total combinado",origem_indicador="série histórica de escopos combinados")
    return item


def _quadros_anuais_sem_bordas(linhas):
    """Cabeçalhos anuais alinhados: descoberta por geometria, sem desenho de bordas."""
    tabelas=[]
    for linha in linhas:
        runs=[];run=[]
        for w in sorted(linha.get("palavras",[]),key=lambda w:w["x0"]):
            if re.fullmatch(r"(?:19|20)\d{2}",w["texto"]):run.append(w)
            else:
                if len(run)>=2:runs.append(run)
                run=[]
        if len(run)>=2:runs.append(run)
        for ws in runs:
            centros=[(w["x0"]+w["x1"])/2 for w in ws]
            passo=median(b-a for a,b in zip(centros,centros[1:]))
            if passo<=0:continue
            limites=[centros[0]-passo/2]+[(a+b)/2 for a,b in zip(centros,centros[1:])]+[centros[-1]+passo/2]
            y0=min(w["y0"] for w in ws);y1=max(w["y1"] for w in ws)
            tabelas.append({"estrategia":"inferida","bbox":[limites[0],y0,limites[-1],y1],
                            "dados":[[w["texto"] for w in ws]],
                            "celulas":[[[limites[j],y0,limites[j+1],y1] for j in range(len(ws))]]})
    return tabelas


def _candidatos_nao_associados(ctx,pagina,conhecidos):
    """Não confunde falta de associação com falta de leitura.

    Valores com unidade explícita que não puderam ser classificados ficam
    preservados com evidência para revisão. Nunca entram automaticamente na carga.
    """
    pendentes=[];ignorados=[]
    chaves={(i.get("pagina"),round(i["valor_normalizado"],6)) for i in conhecidos if i.get("valor_normalizado") is not None}
    blocos=pagina.get("blocos") or _linhas(pagina)
    for bloco in blocos:
        texto=limpar_texto(bloco.get("texto", ""))
        for m in PADRAO_VALOR_UNIDADE.finditer(texto):
            if re.search(r"\b(?:escopos?|scopes?|categoria)\s*$",texto[:m.start()],re.I):continue
            contexto=texto[max(0,m.start()-160):min(len(texto),m.end()+100)]
            escopos=_escopos(contexto)
            ano_set={int(a) for a in PADRAO_ANO.findall(PADRAO_VALOR_UNIDADE.sub(" ",contexto))}
            ano=next(iter(ano_set)) if len(ano_set)==1 else None
            item=_novo(ctx,pagina["pagina"],bloco,next(iter(escopos)) if len(escopos)==1 else None,
                       ano,m.group("numero"),m.group("unidade"),contexto,None,classificar_indicador(contexto),
                       {"valor":"unidade explícita em bloco de texto","associação":"não resolvida"},
                       ["Candidato preservado: confirmar associação entre valor, escopo, ano, categoria e limites."])
            chave=(item["pagina"],round(item["valor_normalizado"],6) if item["valor_normalizado"] is not None else (None,item.get("valor_original"),item.get("unidade_original")))
            if chave in chaves:continue
            chaves.add(chave)
            item["escopos_candidatos"]=[f"Escopo {e}" for e in sorted(escopos)]
            item["origem_indicador"]="candidato sem associação"
            sufixo=texto[m.end():]
            excluido=EXCLUIDO.search(normalizar_texto(contexto)) or INTENSIDADE.match(sufixo)
            if excluido:
                item["status_revisao"]="ignorado"
                item["motivo_revisao"]=item["observacao_validacao"]="Intensidade, compensação, remoção ou emissão evitada; não é emissão absoluta reportada."
                ignorados.append(item)
            else:pendentes.append(item)
    return pendentes,ignorados


def _series_combinadas(ctx,pagina,linhas):
    """Reconhece séries anuais conjuntas sem fabricar valores individuais."""
    itens=[]
    palavras=[w for l in linhas for w in l.get("palavras",[])]
    for tabela in [*pagina.get("tabelas",[]),*_quadros_anuais_sem_bordas(linhas)]:
        if tabela.get("estrategia") not in {"lines","inferida"}:continue
        dados=tabela.get("dados",[])
        for i,row in enumerate(dados):
            validos=[(j,int(limpar_texto(v))) for j,v in enumerate(row)
                     if re.fullmatch(r"(?:19|20)\d{2}",limpar_texto(v or ""))]
            if len(validos)<2 or len(validos)!=sum(bool(v) for v in row):continue
            caixa_ano=_caixa_celula(tabela,i,validos[0][0])
            if not caixa_ano:continue
            h=max(1,caixa_ano["y1"]-caixa_ano["y0"])
            titulos=[]
            for l in linhas:
                # Recorta o painel da série: a prosa lateral não altera a unidade.
                ws=[w for w in l.get("palavras",[]) if tabela["bbox"][0]-h<=w["x0"]<=tabela["bbox"][2]+h]
                if not ws:continue
                local=_montar_linha(ws)
                if (0<=caixa_ano["y0"]-local["y1"]<=h*4 and PADRAO_UNIDADE.search(local["texto"])
                        and not PADRAO_VALOR_UNIDADE.search(local["texto"])
                        and re.search(r"emiss",local["texto"],re.I)):
                    titulos.append(local)
            if not titulos:continue
            titulo=max(titulos,key=lambda l:l["y0"])
            if EXCLUIDO.search(normalizar_texto(titulo["texto"])):continue
            if re.search(r"intensidade|intensity|/",normalizar_texto(titulo["texto"])):continue
            unidade=PADRAO_UNIDADE.search(titulo["texto"]).group()
            # A menção de conjunto mais próxima acima do quadro delimita a série.
            mencoes=[]
            for l in linhas:
                if l["y0"]>titulo["y0"]:continue
                for m in PADRAO_MENCAO_ESCOPO.finditer(l["texto"]):
                    es=_escopos(m.group())
                    if len(es)>1:mencoes.append((l["y0"],es))
            if not mencoes:continue
            escopos=max(mencoes,key=lambda m:m[0])[1]
            for j,ano in validos:
                box=_caixa_celula(tabela,i,j)
                candidatos=[w for w in palavras
                    if box["x0"]<=(w["x0"]+w["x1"])/2<=box["x1"]
                    and box["y1"]<=w["y0"]<=box["y1"]+h*3
                    and re.fullmatch(NUMERO,limpar_texto(w["texto"]))]
                if not candidatos:continue
                w=min(candidatos,key=lambda w:w["y0"])
                caixa={**w,"palavras":[w]}
                trecho=f"{titulo['texto']} | {ano} | {w['texto']} | Escopos {' e '.join(map(str,sorted(escopos)))}"
                itens.append(_item_combinado(ctx,pagina,caixa,escopos,ano,w["texto"],unidade,trecho))
    return itens


def _deduplicar(itens):
    vistos={}
    for item in itens:
        chave=(item["nome_empresa"],item["escopo"],item["ano_referencia"],item["categoria"],item["tipo_indicador"],
               round(item["valor_normalizado"],6) if item["valor_normalizado"] is not None else (None,item.get("valor_original"),item.get("unidade_original")))
        if chave not in vistos:
            vistos[chave]=item
        elif item["status_revisao"]=="ok" and vistos[chave]["status_revisao"]!="ok":
            vistos[chave]=item
        else:
            paginas=vistos[chave].setdefault("paginas_repetidas",[])
            if item["pagina"]!=vistos[chave]["pagina"] and item["pagina"] not in paginas:paginas.append(item["pagina"])
    resultado=list(vistos.values())
    # Uma repetição sem abordagem não vira outro total quando há evidência
    # mais específica do mesmo valor, empresa, escopo, ano e tipo.
    especificos=defaultdict(list)
    for item in resultado:
        if item.get("metodologia") and item["valor_normalizado"] is not None:
            k=(item["nome_empresa"],item["escopo"],item["ano_referencia"],item["tipo_indicador"],round(item["valor_normalizado"],6))
            especificos[k].append(item)
    filtrados=[]
    for item in resultado:
        k=(item["nome_empresa"],item["escopo"],item["ano_referencia"],item["tipo_indicador"],
           round(item["valor_normalizado"],6) if item["valor_normalizado"] is not None else None)
        if item["categoria"]=="total" and not item.get("metodologia") and especificos.get(k):
            for destino in especificos[k]:
                paginas=destino.setdefault("paginas_repetidas",[])
                if item["pagina"]!=destino["pagina"] and item["pagina"] not in paginas:paginas.append(item["pagina"])
            continue
        filtrados.append(item)
    resultado=filtrados
    representacoes=defaultdict(list)
    for item in resultado:
        if item["status_revisao"]=="ok" and item["valor_normalizado"] is not None:
            chave=(item["nome_empresa"],item["escopo"],item["ano_referencia"],item["categoria"],item["tipo_indicador"])
            representacoes[chave].append(item)
    remover=set()
    for grupo in representacoes.values():
        # Do mais preciso ao menos preciso. Não escolhe entre precisões iguais.
        ordenados=sorted(grupo,key=lambda i:i.get("precisao_tCO2e") or float("inf"))
        for idx,grosso in enumerate(ordenados):
            passo=grosso.get("precisao_tCO2e")
            if not passo:continue
            for fino in ordenados[:idx]:
                if id(fino) in remover:continue
                passo_fino=fino.get("precisao_tCO2e")
                if not passo_fino or passo_fino>=passo:continue
                diferenca=abs(Decimal(str(grosso["valor_normalizado"]))-Decimal(str(fino["valor_normalizado"])))
                # Um empate na fronteira não é reconciliado automaticamente.
                if diferenca < Decimal(str(passo))/2:
                    fino.setdefault("representacoes_equivalentes",[]).append({
                        "pagina":grosso["pagina"],"numero_original_texto":grosso.get("numero_original_texto"),
                        "unidade_original":grosso["unidade_original"],"valor_normalizado":grosso["valor_normalizado"],
                        "passo_arredondamento_tCO2e":passo})
                    remover.add(id(grosso))
                    break
    resultado=[i for i in resultado if id(i) not in remover]
    grupos=defaultdict(list)
    for item in resultado:
        if item["status_revisao"]=="ok":
            grupos[(item["nome_empresa"],item["escopo"],item["ano_referencia"],item["categoria"],item["tipo_indicador"])].append(item)
    remover=set()
    for chave,grupo in grupos.items():
        # Mesmo valor publicado em duas páginas com arredondamento diferente
        # (71.326,760 × 71.326,761 ou 608,7 mil × 608.745): mantém o mais preciso.
        grupo.sort(key=lambda i:(i.get("precisao_tCO2e") or float("inf")))
        for i,base in enumerate(grupo):
            if id(base) in remover:continue
            for outro in grupo[i+1:]:
                if id(outro) in remover:continue
                a,b=Decimal(str(base["valor_normalizado"])),Decimal(str(outro["valor_normalizado"]))
                passo=Decimal(str(max(base.get("precisao_tCO2e") or 0,outro.get("precisao_tCO2e") or 0)))
                if abs(a-b)<=max(abs(a)*Decimal("0.0001"),passo/2):
                    base.setdefault("representacoes_equivalentes",[]).append({
                        "pagina":outro["pagina"],"numero_original_texto":outro.get("numero_original_texto"),
                        "unidade_original":outro["unidade_original"],"valor_normalizado":outro["valor_normalizado"]})
                    remover.add(id(outro))
    resultado=[i for i in resultado if id(i) not in remover]
    grupos={k:[i for i in g if id(i) not in remover] for k,g in grupos.items()}
    for grupo in grupos.values():
        if len(grupo)>1:
            for item in grupo:
                item["status_revisao"]="pendente"
                item["motivo_revisao"]=item["observacao_validacao"]="Valores divergentes para o mesmo escopo, ano, categoria e tipo; revisar antes da carga."
    totais={(i["nome_empresa"],i["escopo"],i["ano_referencia"],i["tipo_indicador"])
            for i in resultado if i["categoria"].split(" | ")[0]=="total"}
    for item in resultado:
        chave=(item["nome_empresa"],item["escopo"],item["ano_referencia"],item["tipo_indicador"])
        if item["categoria"].split(" | ")[0]!="total" and chave in totais and item["status_revisao"]=="ok":
            item["status_revisao"]="pendente"
            item["motivo_revisao"]=item["observacao_validacao"]="Parcela de um total do mesmo escopo/ano; confirmar categoria e evitar dupla contagem na carga."
    return resultado


def analisar_documento(documento: dict) -> dict:
    paginas=documento.get("paginas",[])
    texto="\n".join(p.get("texto_nativo") or p.get("texto", "") for p in paginas)
    nome=documento.get("nome_arquivo", "")
    identidade=identificar_empresa(documento)
    ctx={"nome_empresa":identidade["nome"],
         "ano_documento":documento.get("ano_documento") or encontrar_ano_documento(texto,nome),
         "nome_arquivo":nome,"caminho_arquivo":documento.get("caminho_arquivo"),
         "hash_md5":documento.get("hash_md5"),
         "formato_numero":documento.get("formato_numero") or formato_numero_documento(texto)}
    itens,avisos,combinados,ignorados=[],[],[],[]
    empresa_principal=ctx["nome_empresa"]
    empresa_atual=empresa_principal
    organizacoes=[]
    formato_gen=None
    for pagina in sorted(paginas,key=lambda p:p.get("pagina",0)):
        identificada=_empresa_identificada(pagina.get("texto", ""))
        if identificada:empresa_atual=identificada
        contexto={**ctx,"nome_empresa":empresa_atual}
        if empresa_atual not in organizacoes:organizacoes.append(empresa_atual)
        linhas=_linhas(pagina)
        # Sumário/índice: "Escopo 2 ........ 19" é número de página, não emissão.
        _t=pagina.get("texto","")
        if re.search(r"^\W*(?:sum[aá]rio|[ií]ndice|contents)\b",_t[:400],re.I|re.M) and \
           sum(bool(re.search(r"[A-Za-zÀ-ÿ)​]\s*\.*\s*\d{1,3}\s*$",l["texto"])) for l in linhas)>=max(8,len(linhas)//2):
            continue
        novos=_tabelas_com_escopos_nas_colunas(contexto,pagina,linhas)
        novos.extend(_tabelas_por_linha(contexto,pagina,linhas))
        novos.extend(_tabelas_transpostas(contexto,pagina,linhas))
        novos.extend(_narrativas(contexto,pagina,linhas))
        rpe=_resumo_rpe(contexto,pagina,linhas)
        if rpe:
            # Tabela padrão do Registro Público de Emissões: fonte mais confiável da página.
            valor_rpe={(i["escopo"],i["ano_referencia"]):i["valor_normalizado"] for i in rpe}
            def _igual(a,b):return a is not None and b is not None and abs(a-b)<=max(0.01,abs(b)*1e-4)
            ja_ok=set()
            for i in novos:
                k=(i.get("escopo"),i.get("ano_referencia"))
                if i.get("status_revisao")=="ok" and k in valor_rpe:
                    if _igual(i.get("valor_normalizado"),valor_rpe[k]):ja_ok.add(k)
                    else:i["status_revisao"]="pendente"
            novos.extend(i for i in rpe if (i["escopo"],i["ano_referencia"]) not in ja_ok)
        for item in novos:
            if normalizar_texto(empresa_atual)!=normalizar_texto(empresa_principal):
                item["status_revisao"]="pendente"
                motivo="PDF com múltiplas organizações: vincular este indicador à empresa indicada antes da carga."
                item["motivo_revisao"]=item["observacao_validacao"]=" ".join(filter(None,[item["motivo_revisao"],motivo]))
        # Modo genérico: só acrescenta o que as regras principais não acharam nesta página.
        try:
            if os.environ.get('TCC_SEM_GENERICO'):raise ImportError
            from .generico import extrair_genericos, detectar_formato_numero
            if formato_gen is None:formato_gen=detectar_formato_numero(texto) or False
            # Um escopo só conta como achado se os aceitos não repetem (ano, categoria) com valores diferentes.
            _vistos={}
            for i in novos:
                if i.get("status_revisao")=="ok":
                    _vistos.setdefault(i.get("escopo"),{}).setdefault((i.get("ano_referencia"),i.get("categoria")),set()).add(i.get("valor_normalizado"))
            escopos_achados={e for e,d in _vistos.items() if all(len(v)==1 for v in d.values())}
            for g in extrair_genericos({**contexto,"formato_numero":contexto.get("formato_numero") or formato_gen or None},pagina,linhas):
                ano_ok={(i.get("escopo"),i.get("ano_referencia")) for i in novos if i.get("status_revisao")=="ok"}
                if g.get("escopo") not in escopos_achados or (g.get("escopo"),g.get("ano_referencia")) not in ano_ok:novos.append(g)
        except ImportError:pass
        except Exception:logger.exception("Falha no modo genérico (ignorada)")
        itens.extend(novos)
        conjuntos=[i for i in novos if i.get("escopo_combinado")]
        # Estes registros já foram acrescentados a itens; são segregados no retorno.
        itens=[i for i in itens if not i.get("escopo_combinado")]
        conjuntos.extend(_series_combinadas(contexto,pagina,linhas))
        combinados.extend(conjuntos)
        sem_associacao,descartados=_candidatos_nao_associados(contexto,pagina,[*novos,*conjuntos])
        itens.extend(sem_associacao)
        ignorados.extend(descartados)
        if pagina.get("erro_extracao"):avisos.append(f"Página {pagina['pagina']}: {pagina['erro_extracao']}")
        avisos.extend(f"Página {pagina['pagina']}: {a}" for a in pagina.get("avisos_extracao",[]))
    itens=_deduplicar(itens)
    # O modo genérico leu o ano da coluna; o pendente da regra com o mesmo valor, escopo e página (ano assumido) é redundante.
    _gen={(i["escopo"],round(i["valor_normalizado"],6),i["pagina"]) for i in itens if i.get("origem_regra")=="generico" and i.get("valor_normalizado") is not None}
    itens=[i for i in itens if i.get("origem_regra")=="generico" or i["status_revisao"]=="ok" or i.get("valor_normalizado") is None
           or (i["escopo"],round(i["valor_normalizado"],6),i["pagina"]) not in _gen]
    # Nota/frase que declara outro ano ("Em 2023, ... totalizaram X") ou parcela ("associadas às atividades corporativas"):
    # o ano atribuído e o escopo total não são confiáveis; vai para revisão.
    _cache_linhas={}
    for i in itens:
        if i["status_revisao"]!="ok":continue
        tr=normalizar_texto(i.get("trecho") or "")
        anos_tr={int(a) for a in re.findall(r"\bem ((?:19|20)\d{2})\b",tr)}
        bruto=limpar_texto(i.get("trecho") or "")
        vo=re.sub(r"\D","",str(i.get("valor_original") or "").split("e")[0].rstrip("0").rstrip(".")) if i.get("valor_original") is not None else ""
        pos=-1
        for _m in PADRAO_NUMERO.finditer(bruto):
            if vo and re.sub(r"\D","",_m.group()).rstrip("0")==vo.rstrip("0"):
                pos=_m.start();break
        variacao=pos>0 and (re.search(r"\d\s*%\s*\(\s*$",bruto[:pos]) or re.search(
            r"\b(?:aumento|reducao|diminuicao|queda|variacao|increase|decrease|reduction)\b[^.]{0,60}$",normalizar_texto(bruto[max(0,pos-90):pos])))
        fragmento=pos>=0 and bruto[:pos].strip()=="(" and bool(re.search(r"\bem compara|houve|ja em",tr))
        # Só o rótulo explícito "Categoria do Escopo N": partes somáveis ("Escopo 1 (combustão...)") continuam aceitas.
        categoria_parcial=bool(re.search(r"\bcategoria d[oe] escopo\b",tr)) and "total" not in tr
        outro_escopo=_escopo_vizinho_diferente(paginas,_cache_linhas,i)
        if variacao or fragmento or categoria_parcial or outro_escopo or (anos_tr and i.get("ano_referencia") not in anos_tr) or re.search(r"\b(?:associad\w* (?:as|a) atividades|parcela|participacao de \d)",tr):
            i["status_revisao"]="pendente"
            i.setdefault("motivos_revisao",[]).append("Trecho declara outro ano ou uma parcela das emissões; conferir.")
    # Mantém os combinados separados e também visíveis entre os pendentes.
    unicos={}
    for item in combinados:
        chave=(item["nome_empresa"],tuple(item["escopos_candidatos"]),item["ano_referencia"],item["valor_normalizado"],item.get("metodologia"))
        unicos.setdefault(chave,item)
    combinados=list(unicos.values())
    itens.extend(combinados)
    if combinados:avisos.append(f"{len(combinados)} indicadores de escopos combinados reconhecidos; não são separáveis para o load atual.")
    if len(organizacoes)>1:avisos.append("PDF com múltiplas organizações. Indicadores das demais empresas foram preservados como pendentes, sem vinculá-los à empresa principal.")
    aceitos=[i for i in itens if i["status_revisao"]=="ok"]
    pendentes=[i for i in itens if i["status_revisao"]=="pendente"]
    if identidade["requer_revisao"]:avisos.append("Identidade da empresa requer conferência; consulte identificacao_empresa e suas evidências antes de criar/vincular cadastros.")
    if not aceitos and not pendentes:
        avisos.append("Documento lido sem indicadores absolutos compatíveis identificados. Isso não prova ausência de emissões; confira tabelas/imagens e avisos de OCR.")
    com_texto=sum(bool(p.get("texto", "").strip()) for p in paginas)
    com_erro=sum(bool(p.get("erro_extracao")) for p in paginas)
    status_leitura="falha" if not com_texto else "parcial" if com_erro else "concluida"
    identificados=aceitos+pendentes
    if status_leitura=="falha":mensagem="Não foi possível recuperar texto das páginas; confira OCR, senha e erros de extração."
    elif identificados:mensagem=f"PDF lido: {len(identificados)} indicadores identificados, {len(aceitos)} prontos para carga e {len(pendentes)} para revisão."
    else:mensagem="PDF lido; não foram identificados indicadores absolutos pelos métodos disponíveis. Confira gráficos e anexos de indicadores."
    return {"nome_empresa":ctx["nome_empresa"],"identificacao_empresa":identidade,"ano_documento":ctx["ano_documento"],
            "leitura":{"status":status_leitura,"paginas_total":len(paginas),"paginas_com_texto":com_texto,"paginas_com_erro":com_erro},
            "status_processamento":"erro_leitura" if status_leitura=="falha" else "lido_com_indicadores" if identificados else "lido_sem_indicadores",
            "mensagem":mensagem,"indicadores":identificados,
            "resumo":{"identificados":len(identificados),"prontos_carga":len(aceitos),"pendentes":len(pendentes),"combinados":len(combinados)},
            "emissoes":aceitos,"pendentes":pendentes,"ignorados":ignorados,"combinados":combinados,
            "organizacoes_identificadas":organizacoes,"avisos":avisos}


def transformar_documento(documento: dict, *, incluir_diagnostico=False) -> list[dict] | dict:
    """Carga antiga: lista de aceitos. API: incluir_diagnostico=True preserva o resultado completo."""
    resultado=analisar_documento(documento)
    for aviso in resultado["avisos"]:logger.warning(aviso)
    if resultado["pendentes"]:logger.warning("%s: %s candidatos pendentes; consulte analisar_documento().",documento.get("nome_arquivo"),len(resultado["pendentes"]))
    return resultado if incluir_diagnostico else resultado["emissoes"]


def transformar_documentos(documentos: list) -> list[dict]:
    emissoes=[]
    print("\n========== TRANSFORMAÇÃO ==========\n")
    for documento in documentos:
        r=analisar_documento(documento);emissoes.extend(r["emissoes"])
        print(f"{documento.get('nome_arquivo')}: {len(r['emissoes'])} aceitos; {len(r['pendentes'])} pendentes.")
        for aviso in r["avisos"]:print(f"  AVISO: {aviso}")
        for item in r["pendentes"]:
            print(f"  Página {item['pagina']}: {item['escopo']} | {item['valor_original']} {item['unidade_original']} | {item['motivo_revisao']}")
    print(f"Total de indicadores aceitos: {len(emissoes)}")
    return emissoes
