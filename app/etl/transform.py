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
import math
import re
import unicodedata
from collections import Counter, defaultdict
from statistics import median
from decimal import Decimal

logger = logging.getLogger(__name__)
NUMERO = r"(?:\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)"
UNIDADE_BASE = r"(?:(?:kg|kt|Mt|Gg|t)\s*CO\s*[2₂]\s*(?:eq|e)?|(?:milh(?:[oõ]es|[aã]o)\s+de\s+|mil\s+)?toneladas?(?:\s+m[eé]tricas?)?\s+de\s+(?:CO\s*[2₂]\s*(?:equivalente|eq|e)?|di[oó]xido\s+de\s+carbono\s+equivalente))"
# Magnitude pode anteceder a sigla ou a unidade por extenso, em PT/EN.
UNIDADE = (r"(?:(?:milh(?:[oõ]es|[aã]o)|mil|million|thousand)\s+(?:de\s+)?(?:t\s*CO\s*[2₂]\s*(?:eq|e)?|(?:metric\s+)?ton(?:ne)?s?(?:\s+of)?\s+CO\s*[2₂]\s*(?:eq|e)?)|"
           r"(?:metric\s+)?ton(?:ne)?s?(?:\s+of)?\s+CO\s*[2₂]\s*(?:eq|e)|" + UNIDADE_BASE + r")")
PADRAO_VALOR_UNIDADE = re.compile(r"(?<![\w.,+\-−])(?P<numero>" + NUMERO + r")(?![\d.,])\s*(?:de\s+)?(?P<unidade>" + UNIDADE + r")(?![A-Za-zÀ-ÿ])", re.I)
PADRAO_UNIDADE = re.compile(UNIDADE, re.I)
PADRAO_NUMERO = re.compile(r"(?<![\w.,+\-−])(?P<numero>" + NUMERO + r")(?![\w.,])")
PADRAO_ESCOPO = re.compile(r"\b(?:escopos?|scopes?)\s*0?([123])(?!\d)", re.I)
PADRAO_MENCAO_ESCOPO = re.compile(r"\b(?:escopos?|scopes?)\s*0?([123])(?!\d)((?:\s*(?:,|e|and|&|/|\+)\s*(?:(?:escopos?|scopes?)\s*)?0?[123](?!\d))*)", re.I)
PADRAO_ANO = re.compile(r"(?<![\d.,])(?:19|20)\d{2}(?!\d|[.,]\d)")
# Compensações, remoções, créditos e CO2 biogênico não são emissões dos Escopos 1-3
# (o GHG Protocol reporta o CO2 biogênico separadamente).
EXCLUIDO = re.compile(r"\b(?:evitad\w*|avoided|compens\w*|neutraliz\w*|offsets?|removidas?|remocoes|sequestro|carbon removal|retirements|creditos? de carbono|carbon credits?|biogen\w*)\b")
META = re.compile(r"\b(?:metas?|targets?|goals?|objetivos?|compromisso|reduzir|reduzir[áa]|ate 20\d\d|emitir ate|emitir no maximo|limite de emissoes)\b")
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
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", texto).replace("\u00ad", "")).strip()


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


def normalizar_unidade(valor: float, unidade: str):
    original=(unidade or "").strip().replace(" ", "")
    if original.startswith("mt"):
        raise ValueError("Sigla mt ambígua: confirme se representa metric tonnes antes da conversão; Mt representa megatoneladas.")
    u = normalizar_texto(unidade).replace(" ", "").replace("₂", "2")
    if "milhoes" in u or "milhao" in u or "million" in u or u.startswith("mt"):
        fator = 1_000_000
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
    m=re.search(r"(?:escopos?|scopes?)\s*0?[123](?!\d)\s*(?:[:\-–—]\s*|(?=\())(.*)$",rotulo,re.I)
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


def _novo(ctx,pagina,caixa,escopo,ano,numero,unidade,rotulo,metodo,tipo,evidencias,motivos=None):
    valor=normalizar_numero(numero,ctx.get("formato_numero"))
    motivos=list(motivos or [])
    if valor is None:motivos.append("Número inválido.")
    if ano is None:motivos.append("Ano de referência não identificado.")
    if escopo is None:motivos.append("Escopo não identificado com segurança.")
    if not unidade:motivos.append("Unidade não identificada com segurança.")
    if unidade and re.search(r"CO\s*[2₂]\s*$",unidade,re.I):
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


def _anos_coluna(linhas, linha, caixa, x_rotulo, x_max=None):
    h=max(1,linha["y1"]-linha["y0"])
    candidatos=[]
    for anterior in linhas:
        gap=linha["y0"]-anterior["y1"]
        if gap < -1 or gap>h*100:continue
        for a,b,w in anterior.get("spans",[]):
            if not re.fullmatch(r"(?:19|20)\d{2}",w["texto"]):continue
            # Cabeçalho de ano: não usa anos de frases corridas.
            anos_da_linha=[v for v in anterior["palavras"]
                           if re.fullmatch(r"(?:19|20)\d{2}",v["texto"])
                           and v["x0"]>=x_rotulo and (x_max is None or v["x0"]<=x_max+h*0.7)]
            if not anos_da_linha:continue
            inicio_anos=min(v["x0"] for v in anos_da_linha)
            vizinhos=[v for v in anterior["palavras"]
                      if abs((v["y0"]+v["y1"])/2-(w["y0"]+w["y1"])/2)<h/2
                      and v["x0"]>=inicio_anos-h/2 and (x_max is None or v["x0"]<=x_max+h*0.7)]
            if any(re.search(r"[A-Za-zÀ-ÿ]",v["texto"]) for v in vizinhos):continue
            distancia=min(abs(w["x1"]-caixa["x1"]),abs((w["x0"]+w["x1"]-caixa["x0"]-caixa["x1"])/2))
            if distancia<=h*3.5:candidatos.append((gap,distancia,int(w["texto"])))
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
                    if re.fullmatch(r"milh(?:[oõ]es|[aã]o)|mil|million|thousand",w["texto"],re.I)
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
            if ws:resultado.append(_montar_linha(ws))
    resultado.extend(_linhas_herdadas(linhas))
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
                copiados.append({**w,"x0":x,"x1":x+tam,"y0":y0,"y1":y1})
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
            # Título de tabela é curto; parágrafo de texto corrido não entra.
            if len(palavras_titulo)>12:break
            partes.append(" ".join(palavras_titulo))
            l=anterior
        return " ".join(reversed(partes))
    return ""


_CELULA_NUMERICA=re.compile(r"^(?:"+NUMERO+r"|[-–—]|n/?d|n\.?a\.?)$",re.I)


def _paineis(ws, h):
    """Divide as palavras de uma linha em painéis lado a lado (ver _painel_da_ancora)."""
    ws=sorted(ws,key=lambda w:w["x0"])
    cortes=[0]
    for i in range(1,len(ws)):
        anterior,atual=ws[i-1],ws[i]
        if (atual["x0"]-anterior["x1"]>h*2.5 and _CELULA_NUMERICA.match(limpar_texto(anterior["texto"]))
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
        # Rótulos conjuntos nunca são repartidos artificialmente.
        if len(matches)!=1:continue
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
        local=_montar_linha(ws);sm=PADRAO_ESCOPO.search(local["texto"])
        if not sm:continue
        fim_rotulo=PADRAO_MENCAO_ESCOPO.search(local["texto"]).end() if combinado else sm.end()
        texto_local=local["texto"]
        numeros=[m for m in PADRAO_NUMERO.finditer(texto_local,fim_rotulo)
                 if (not re.fullmatch(r"(?:19|20)\d{2}",m.group())
                     or PADRAO_UNIDADE.match(texto_local[m.end():].lstrip()))
                 # '(01)' e 'Categoria 4' numeram a categoria do rótulo; não são valores.
                 and not (texto_local[m.start()-1:m.start()]=="(" and texto_local[m.end():m.end()+1]==")")
                 and not re.search(r"(?:categoria|category|cat\.)\s*$",texto_local[:m.start()],re.I)]
        titulo_tabela=normalizar_texto(_titulo_tabela(linhas,linha,limite)+" "+_rotulo_quebrado(linhas,linha,limite))
        # Tabela inteira de CO2 biogênico, remoções ou intensidade: as linhas dizem só "Escopo 1".
        if EXCLUIDO.search(titulo_tabela) or re.search(r"\bintensidade\b|\bintensity\b",titulo_tabela):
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
            ano_alinhado=_anos_coluna(linhas,linha,caixa,limite,max(_caixa_match(local,n.start(),n.end())["x1"] for n in numeros))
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
            if ano is None and tipo=="realizado":ano=ctx["ano_documento"];origem_ano="período do documento"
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
                        "unidade":"na célula" if unidade_match else "descrição/cabeçalho próximo"})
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
            if cabecalhos:
                escopos=_escopos(max(cabecalhos,key=lambda l:l["y0"])["texto"])
                origem_escopo="título explícito da seção na página"
        if len(escopos)!=1:continue
        for i,m in enumerate(valores):
            depois=texto[m.end():valores[i+1].start() if i+1<len(valores) else len(texto)]
            if INTENSIDADE.match(depois):continue
            inicio=valores[i-1].end() if i else 0
            antes=texto[inicio:m.start()]
            contexto=antes+" "+depois[:80]
            if EXCLUIDO.search(normalizar_texto(contexto)):continue
            tipo=classificar_indicador(contexto)
            mascarado=PADRAO_VALOR_UNIDADE.sub(" ",texto)
            anos={int(a) for a in PADRAO_ANO.findall(mascarado)}
            ano=next(iter(anos)) if len(anos)==1 else ctx["ano_documento"] if not anos and tipo=="realizado" else None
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
         "hash_md5":documento.get("hash_md5"),"formato_numero":documento.get("formato_numero")}
    itens,avisos,combinados,ignorados=[],[],[],[]
    empresa_principal=ctx["nome_empresa"]
    empresa_atual=empresa_principal
    organizacoes=[]
    for pagina in sorted(paginas,key=lambda p:p.get("pagina",0)):
        identificada=_empresa_identificada(pagina.get("texto", ""))
        if identificada:empresa_atual=identificada
        contexto={**ctx,"nome_empresa":empresa_atual}
        if empresa_atual not in organizacoes:organizacoes.append(empresa_atual)
        linhas=_linhas(pagina)
        novos=_tabelas_com_escopos_nas_colunas(contexto,pagina,linhas)
        novos.extend(_tabelas_por_linha(contexto,pagina,linhas))
        novos.extend(_narrativas(contexto,pagina,linhas))
        for item in novos:
            if normalizar_texto(empresa_atual)!=normalizar_texto(empresa_principal):
                item["status_revisao"]="pendente"
                motivo="PDF com múltiplas organizações: vincular este indicador à empresa indicada antes da carga."
                item["motivo_revisao"]=item["observacao_validacao"]=" ".join(filter(None,[item["motivo_revisao"],motivo]))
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
