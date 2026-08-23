import re

PADRAO_ESCOPO = re.compile(r"\b(Escopo\s*[123]|Scope\s*[123])\b", re.IGNORECASE)

PADRAO_VALOR_UNIDADE = re.compile(
    r"(?<![\w])(\d{1,3}(?:\.\d{3})*(?:,\d+)?|\d+(?:,\d+)?)\s*"
    r"(tCO2e|t\s*CO2e|tCO₂e|t\s*CO₂e|kgCO2e|kg\s*CO2e|kgCO₂e|kg\s*CO₂e|"
    r"ktCO2e|kt\s*CO2e|ktCO₂e|kt\s*CO₂e|MtCO2e|Mt\s*CO2e|MtCO₂e|Mt\s*CO₂e)\b",
    re.IGNORECASE
)

PADRAO_ANO = re.compile(r"\b20\d{2}\b")

PADRAO_EMPRESA = re.compile(
    r"(?:empresa|company|organização|organization|raz[aã]o\s+social|nome\s+da\s+empresa)\s*[:\-]\s*([^\n\r\|]+)",
    re.IGNORECASE
)

def normalizar_numero(numero: str):
    numero = numero.strip()
    try:
        if "." in numero and "," in numero:
            numero = numero.replace(".", "").replace(",", ".")
        elif "," in numero:
            numero = numero.replace(",", ".")
        elif "." in numero:
            if len(numero.split(".")[-1]) == 3:
                numero = numero.replace(".", "")
        return float(numero)
    except:
        return None

def normalizar_unidade(valor: float, unidade: str):
    un_limpa = unidade.lower().replace(" ", "").replace("₂", "2")
    if un_limpa.startswith("kg"): return valor / 1000, "tCO2e"
    if un_limpa.startswith("kt"): return valor * 1000, "tCO2e"
    if un_limpa.startswith("mt"): return valor * 1000000, "tCO2e"
    return valor, "tCO2e"

def encontrar_ano(texto: str):
    resultado = PADRAO_ANO.search(texto)
    return int(resultado.group()) if resultado else None

def encontrar_empresa(texto: str, nome_arquivo: str = ""):
    match_colchetes = re.search(r"\[(.*?)\]", nome_arquivo)
    if match_colchetes:
        return match_colchetes.group(1).strip()
    if "Engie" in nome_arquivo:
        return "Engie"
        
    resultado = PADRAO_EMPRESA.search(texto)
    if resultado:
        empresa = re.sub(r"\s+", " ", resultado.group(1).strip())
        if empresa and len(empresa) < 40:
            return empresa
    return "Não identificada"

def transformar_documento(documento: dict) -> list[dict]:
    emissoes = []
    ano_doc, emp_doc, escopo_atual, contexto = None, None, None, []

    for pagina in documento["paginas"]:
        texto = pagina["texto"]

        if not emp_doc or emp_doc == "Não identificada":
            emp_doc = encontrar_empresa(texto, documento["nome_arquivo"])
        if not ano_doc:
            ano_doc = encontrar_ano(texto)

        for linha in texto.splitlines():
            linha_limpa = linha.strip()
            if not linha_limpa: continue

            linha_lower = linha_limpa.lower()
            if "escala log" in linha_lower or "total:" in linha_lower or "escala" in linha_lower:
                escopo_atual, contexto = None, []
                continue

            escopo_match = PADRAO_ESCOPO.search(linha_limpa)
            if escopo_match:
                num = re.search(r"[123]", escopo_match.group())
                escopo_atual = f"Escopo {num.group()}" if num else escopo_match.group()
                contexto = [linha_limpa]
            elif escopo_atual:
                contexto.append(linha_limpa)
                contexto = contexto[-5:]

            if not escopo_atual: continue

            texto_contexto = " ".join(contexto)
            if "escala log" in texto_contexto.lower():
                escopo_atual, contexto = None, []
                continue

            val_un_match = PADRAO_VALOR_UNIDADE.search(texto_contexto)
            if not val_un_match: continue

            valor = normalizar_numero(val_un_match.group(1))
            if valor is None: continue
            val_norm, un_norm = normalizar_unidade(valor, val_un_match.group(2))

            emissao = {
                "nome_empresa": emp_doc, "hash_md5": documento["hash_md5"],
                "nome_arquivo": documento["nome_arquivo"], "caminho_arquivo": documento.get("caminho_arquivo"),
                "pagina": pagina["pagina"], "escopo": escopo_atual, "ano_referencia": ano_doc,
                "valor_original": valor, "unidade_original": val_un_match.group(2),
                "valor_normalizado": val_norm, "unidade_normalizada": un_norm,
                "trecho": texto_contexto
            }

            if not any(e["pagina"] == emissao["pagina"] and e["escopo"] == emissao["escopo"] and e["valor_original"] == emissao["valor_original"] for e in emissoes):
                emissoes.append(emissao)
                escopo_atual, contexto = None, []

    return emissoes

def transformar_documentos(documentos: list) -> list[dict]:
    todas_emissoes = []
    print("\n========== TRANSFORMAÇÃO ==========\n")
    for doc in documentos:
        emissoes = transformar_documento(doc)
        todas_emissoes.extend(emissoes)
    return todas_emissoes