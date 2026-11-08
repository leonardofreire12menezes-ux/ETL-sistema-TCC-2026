"""Extração de PDFs ESG. Execute na raiz do projeto: python -m app.etl.extract.

Preserva palavras, coordenadas, tabelas e diagnósticos. O OCR complementa
regiões em imagem, mesmo quando a página também contém texto digital.
Tesseract deve estar instalado; TESSERACT_CMD pode indicar seu executável.
"""
from __future__ import annotations

import csv
import hashlib
import io
import logging
import os
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path
from statistics import median

import pdfplumber
import pymupdf

logger = logging.getLogger(__name__)
PASTA_ENTRADA = Path(__file__).resolve().parents[2] / "arquivos"


def calcular_md5(caminho_arquivo: Path) -> str:
    md5 = hashlib.md5()
    with Path(caminho_arquivo).open("rb") as arquivo:
        for bloco in iter(lambda: arquivo.read(1024 * 1024), b""):
            md5.update(bloco)
    return md5.hexdigest()


def quantidade_caracteres_utilizaveis(texto: str) -> int:
    return sum(c.isalnum() for c in (texto or ""))


def precisa_ocr(texto: str) -> bool:
    """Critério de página vazia; imagens são avaliadas separadamente."""
    return quantidade_caracteres_utilizaveis(texto) < 60


def _palavras(pagina, textpage=None) -> list[dict]:
    argumentos = {"sort": True}
    if textpage is not None:
        argumentos["textpage"] = textpage
    # Notas em sobrescrito não fazem parte de um ano, escopo ou valor.
    # Usa evidência tipográfica, sem adivinhar que "Escopo 35" seria Escopo 3.
    notas = []
    try:
        for bloco in pagina.get_text("dict", **argumentos).get("blocks", []):
            for linha in bloco.get("lines", []):
                for span in linha.get("spans", []):
                    if span.get("flags", 0) & 1 and str(span.get("text", "")).strip().isdigit():
                        notas.append((pymupdf.Rect(span["bbox"]), str(span["text"]).strip()))
    except Exception:
        logger.debug("Sem metadados tipográficos na página %s", pagina.number + 1)
    palavras = []
    for w in pagina.get_text("words", **argumentos):
        texto = str(w[4])
        rect = pymupdf.Rect(w[:4])
        removidas = []
        for caixa, nota in sorted(notas, key=lambda n: n[0].x0, reverse=True):
            # A nota deve pertencer geometricamente à palavra.
            inter = rect & caixa
            if not inter.is_empty and inter.get_area() >= caixa.get_area() * 0.9:
                import re
                limpo = re.sub(re.escape(nota) + r"(?=[)\],;:.]*$)", "", texto)
                if limpo == texto:continue
                texto = limpo
                removidas.append(nota)
        if texto.strip():
            palavras.append({"x0": float(w[0]), "y0": float(w[1]), "x1": float(w[2]),
                             "y1": float(w[3]), "texto": texto, "texto_original": str(w[4]),
                             "notas_removidas": removidas, "origem": "nativo", "confianca_ocr": None})
    return palavras


def agrupar_palavras_em_linhas(palavras: list[dict]) -> list[dict]:
    """Alinha pela altura, sem confundir sobrescritos com outra linha."""
    grupos = []
    for palavra in sorted(palavras, key=lambda w: ((w["y0"] + w["y1"]) / 2, w["x0"])):
        cy = (palavra["y0"] + palavra["y1"]) / 2
        altura = max(1, palavra["y1"] - palavra["y0"])
        candidatas = [g for g in grupos[-8:] if abs(cy - g["cy"]) <= 0.55 * min(altura, g["h"])]
        if candidatas:
            grupo = min(candidatas, key=lambda g: abs(cy - g["cy"]))
            grupo["palavras"].append(palavra)
            grupo["cy"] = median((w["y0"] + w["y1"]) / 2 for w in grupo["palavras"])
        else:
            grupos.append({"cy": cy, "h": altura, "palavras": [palavra]})
    linhas = []
    for grupo in grupos:
        ws = sorted(grupo["palavras"], key=lambda w: w["x0"])
        linhas.append({"x0": min(w["x0"] for w in ws), "y0": min(w["y0"] for w in ws),
                       "x1": max(w["x1"] for w in ws), "y1": max(w["y1"] for w in ws),
                       "texto": " ".join(w["texto"] for w in ws),
                       "tamanho": median(w["y1"] - w["y0"] for w in ws), "palavras": ws})
    return sorted(linhas, key=lambda l: (l["y0"], l["x0"]))


def extrair_blocos(pagina, textpage=None) -> list[dict]:
    argumentos = {"sort": True}
    if textpage is not None:
        argumentos["textpage"] = textpage
    return [{"x0": float(b[0]), "y0": float(b[1]), "x1": float(b[2]),
             "y1": float(b[3]), "texto": str(b[4]).strip()}
            for b in pagina.get_text("blocks", **argumentos)
            if len(b) >= 7 and b[6] == 0 and str(b[4]).strip()]


def extrair_linhas(pagina, textpage=None) -> list[dict]:
    return agrupar_palavras_em_linhas(_palavras(pagina, textpage))


@lru_cache(maxsize=1)
def _configuracao_tesseract():
    comando = os.getenv("TESSERACT_CMD") or shutil.which("tesseract")
    if not comando:
        raise RuntimeError("Tesseract não encontrado. Instale-o e configure TESSERACT_CMD ou o PATH.")
    proc = subprocess.run([comando, "--list-langs"], capture_output=True, text=True, timeout=20)
    if proc.returncode:
        raise RuntimeError(proc.stderr.strip() or "Falha ao consultar idiomas do Tesseract.")
    instalados = set(proc.stdout.splitlines()[1:])
    desejados = os.getenv("OCR_LANG", "por+eng").split("+")
    idiomas = [i for i in desejados if i in instalados]
    if not idiomas:
        raise RuntimeError("Instale os dados de idioma por e/ou eng do Tesseract.")
    faltantes = set(desejados) - instalados
    if faltantes:
        logger.warning("Idiomas OCR ausentes: %s. Usando %s.", sorted(faltantes), "+".join(idiomas))
    return comando, "+".join(idiomas)


def _ocr_regiao(pagina, regiao, dpi=300) -> list[dict]:
    """TSV do próprio Tesseract: não depende de pytesseract ou pandas."""
    comando, idiomas = _configuracao_tesseract()
    pix = pagina.get_pixmap(clip=regiao, dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
    proc = subprocess.run(
        [comando, "stdin", "stdout", "-l", idiomas, "--psm", "11", "tsv"],
        input=pix.tobytes("png"), capture_output=True, timeout=180,
    )
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode("utf-8", errors="replace")[-1200:])
    # Origem real do pixmap inclui o arredondamento para pixels do recorte.
    escala = dpi / 72
    palavras = []
    for row in csv.DictReader(io.StringIO(proc.stdout.decode("utf-8", errors="replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
        texto = (row.get("text") or "").strip()
        if not texto or row.get("level") != "5":
            continue
        x, y = float(row["left"]), float(row["top"])
        largura, altura = float(row["width"]), float(row["height"])
        palavras.append({"x0": (pix.x + x) / escala, "y0": (pix.y + y) / escala,
                         "x1": (pix.x + x + largura) / escala,
                         "y1": (pix.y + y + altura) / escala, "texto": texto,
                         "origem": "ocr", "confianca_ocr": float(row["conf"])})
    return palavras


def _regioes_ocr(pagina, palavras, forcar=False):
    if forcar or precisa_ocr(" ".join(w["texto"] for w in palavras)):
        return [pagina.rect]
    regioes = []
    for imagem in pagina.get_image_info():
        rect = pymupdf.Rect(imagem["bbox"]) & pagina.rect
        if rect.is_empty or rect.get_area() < pagina.rect.get_area() * 0.035:
            continue
        if imagem.get("width", 0) < 150 or imagem.get("height", 0) < 50:
            continue
        dentro = [w for w in palavras if rect.contains(pymupdf.Point((w["x0"]+w["x1"])/2, (w["y0"]+w["y1"])/2))]
        # Fundos de página com muito texto digital não precisam de OCR total.
        # Use forcar_ocr=True para tabelas/gráficos mistos não detectados.
        if len(dentro) >= 15:
            continue
        if not any(r.contains(rect) for r in regioes):
            regioes = [r for r in regioes if not rect.contains(r)]
            regioes.append(rect)
    return regioes


def _sobrepoe(a, b):
    inter = pymupdf.Rect(a["x0"], a["y0"], a["x1"], a["y1"]) & pymupdf.Rect(b["x0"], b["y0"], b["x1"], b["y1"])
    area = max(1, (a["x1"]-a["x0"])*(a["y1"]-a["y0"]))
    return not inter.is_empty and inter.get_area() / area > 0.60


def extrair_conteudo_pagina(pagina, usar_ocr=True, forcar_ocr=False) -> dict:
    avisos, erros, palavras = [], [], []
    try:
        palavras = _palavras(pagina)
    except Exception as erro:
        erros.append(f"Texto nativo: {erro}")
    nativas = list(palavras)
    regioes = _regioes_ocr(pagina, nativas, forcar_ocr)
    total_ocr = 0
    for regiao in regioes:
        if not usar_ocr:
            avisos.append("Região em imagem não reconhecida: OCR desativado.")
            continue
        try:
            novas = _ocr_regiao(pagina, regiao)
            # Texto digital tem prioridade sobre reconhecimento da mesma região.
            novas = [w for w in novas if not any(_sobrepoe(w, n) for n in nativas)]
            palavras.extend(novas)
            total_ocr += len(novas)
        except Exception as erro:
            erros.append(f"OCR região {tuple(regiao)}: {erro}")
            logger.warning("Página %s: %s", pagina.number + 1, erros[-1])
    linhas = agrupar_palavras_em_linhas(palavras)
    try:
        blocos = extrair_blocos(pagina)
    except Exception:
        blocos = []
    metodo = "nativo+ocr" if nativas and total_ocr else "ocr" if total_ocr else "texto_nativo" if palavras else "sem_texto"
    return {"texto": "\n".join(l["texto"] for l in linhas), "palavras": palavras,
            "linhas": linhas, "blocos": blocos,
            "texto_nativo": "\n".join(l["texto"] for l in agrupar_palavras_em_linhas(nativas)),
            "ocr_utilizado": total_ocr > 0,
            "metodo_extracao": metodo, "avisos_extracao": avisos,
            "erro_extracao": "; ".join(erros) or None,
            "regioes_ocr_detectadas": len(regioes)}


def extrair_ocr_posicionado(pagina) -> dict:
    palavras = _ocr_regiao(pagina, pagina.rect)
    linhas = agrupar_palavras_em_linhas(palavras)
    return {"texto": "\n".join(l["texto"] for l in linhas), "palavras": palavras,
            "linhas": linhas, "blocos": [], "sucesso": bool(palavras)}


def extrair_texto_ocr(pagina) -> str:
    return extrair_ocr_posicionado(pagina)["texto"]


def normalizar_linha_tabela(linha) -> str:
    return " | ".join(" ".join(str(v or "").split()) for v in linha)


def extrair_tabelas_estruturadas(pagina_pdf, palavras_pagina=None) -> list[dict]:
    """Mantém cada tabela, matriz e caixas das células separadamente.

    Estratégia por texto é evidência auxiliar: pode interpretar parágrafos
    como tabelas. A transformação não aceita células sem contexto semântico.
    """
    resultado, vistos = [], set()
    for estrategia in ("lines", "text"):
        try:
            tabelas = pagina_pdf.find_tables({"vertical_strategy": estrategia,
                                             "horizontal_strategy": estrategia})
            for tabela in tabelas:
                matriz = tabela.extract()
                # Células continuam separadas; palavras limpas removem apenas
                # notas confirmadas por tipografia. Preserva extração original
                # quando não há correspondência geométrica.
                if palavras_pagina:
                    for i, row in enumerate(tabela.rows):
                        for j, caixa in enumerate(row.cells):
                            if caixa is None or matriz[i][j] is None:continue
                            ws = [w for w in palavras_pagina
                                  if caixa[0] <= (w["x0"]+w["x1"])/2 <= caixa[2]
                                  and caixa[1] <= (w["y0"]+w["y1"])/2 <= caixa[3]]
                            if ws:
                                matriz[i][j] = "\n".join(l["texto"] for l in agrupar_palavras_em_linhas(ws))
                chave = (tuple(round(x, 1) for x in tabela.bbox), str(matriz))
                if chave in vistos:
                    continue
                vistos.add(chave)
                resultado.append({"bbox": list(tabela.bbox), "estrategia": estrategia,
                                  "dados": matriz,
                                  "celulas": [[list(c) if c else None for c in r.cells] for r in tabela.rows]})
        except Exception as erro:
            logger.warning("Tabelas, página %s, estratégia %s: %s", pagina_pdf.page_number, estrategia, erro)
    return resultado


def extrair_tabelas_robusto(pagina_pdf) -> list[str]:
    """Compatibilidade com chamadas antigas; novo fluxo usa tabelas estruturadas."""
    return list(dict.fromkeys(normalizar_linha_tabela(r)
                             for t in extrair_tabelas_estruturadas(pagina_pdf)
                             for r in t["dados"] if any(r)))


def _pistas_pagina(pagina, dados, *, primeira=False, ultima=False):
    """Preserva posição e origem das inscrições, inclusive logos já reconhecidos."""
    altura, largura = float(pagina.rect.height), float(pagina.rect.width)
    pistas=[]
    for origem in ("nativo", "ocr"):
        ws=[w for w in dados.get("palavras",[]) if w.get("origem","nativo")==origem
            and (origem=="nativo" or (w.get("confianca_ocr") or 0)>=80)]
        for linha in agrupar_palavras_em_linhas(ws):
            regioes=[]
            if primeira:regioes.append("capa")
            if ultima:regioes.append("contracapa")
            if linha["y0"]<=altura*.16:regioes.append("cabecalho")
            if linha["y1"]>=altura*.84:regioes.append("rodape")
            if linha["x1"]<=largura*.10 or linha["x0"]>=largura*.90:regioes.append("lateral")
            if not regioes:continue
            confs=[w.get("confianca_ocr") for w in linha["palavras"] if w.get("confianca_ocr") is not None]
            pistas.append({"texto":linha["texto"],"regioes":regioes,"origem":origem,
                           "confianca_ocr":min(confs) if confs else None,
                           **{k:linha[k] for k in ("x0","y0","x1","y1")}})
    dados["pistas_identidade"]=pistas
    dados["links"]=[]
    for link in pagina.get_links():
        uri=link.get("uri")
        if not uri or not uri.lower().startswith(("https://","http://","mailto:")):continue
        box=link.get("from")
        dados["links"].append({"uri":uri,"bbox":list(box) if box else None,"origem":"anotacao_pdf"})
    # Endereços impressos também contam, mesmo sem um hyperlink clicável.
    import re
    for linha in dados.get("linhas",[]):
        for m in re.finditer(r"(?:https?://|www\.)[^\s<>]+",linha["texto"],re.I):
            uri=m.group().rstrip(".,;)")
            if uri.lower().startswith("www."):uri="https://"+uri
            if any(l["uri"]==uri for l in dados["links"]):continue
            dados["links"].append({"uri":uri,"bbox":[linha[k] for k in ("x0","y0","x1","y1")],"origem":"texto_impresso"})


def _complementar_logos(documento, paginas, *, usar_ocr=True):
    """OCR limitado a margens de páginas amostradas, sem misturar com indicadores.

    Não repete OCR nas páginas que já passaram pelo reconhecimento de imagens.
    Ficha institucional com CNPJ/nome fantasia dispensa essa tentativa adicional.
    """
    import re
    iniciais="\n".join(p.get("texto_nativo","") for p in paginas[:3])
    if not usar_ocr or re.search(r"nome fantasia|raz[aã]o social|CNPJ",iniciais,re.I):return
    indices=sorted({0,min(1,len(paginas)-1),len(paginas)-1})
    for i in indices:
        dados=paginas[i]
        if dados.get("ocr_utilizado"):continue
        p=documento[i];r=p.rect
        for regiao,box in (("cabecalho",pymupdf.Rect(r.x0,r.y0,r.x1,r.y0+r.height*.20)),
                           ("rodape",pymupdf.Rect(r.x0,r.y1-r.height*.16,r.x1,r.y1))):
            try:
                palavras=[w for w in _ocr_regiao(p,box,dpi=220) if (w.get("confianca_ocr") or 0)>=80]
                for linha in agrupar_palavras_em_linhas(palavras):
                    confs=[w["confianca_ocr"] for w in linha["palavras"] if w.get("confianca_ocr") is not None]
                    if not confs or min(confs)<75:continue
                    dados["pistas_identidade"].append({"texto":linha["texto"],"regioes":[regiao],
                        "origem":"ocr_identidade","confianca_ocr":min(confs),
                        **{k:linha[k] for k in ("x0","y0","x1","y1")}})
            except Exception as erro:
                dados.setdefault("avisos_identidade",[]).append(f"OCR de {regiao}: {erro}")
                logger.debug("Identidade, página %s: %s",i+1,erro)
                break


def extrair_texto_e_tabelas_pdf(caminho_arquivo: Path, *, usar_ocr=True,
                               forcar_ocr=False, extrair_tabelas=True, ocr_identidade=True) -> list[dict]:
    caminho = Path(caminho_arquivo)
    if not caminho.is_file():
        raise FileNotFoundError(f"PDF não encontrado: {caminho}")
    paginas = []
    with pymupdf.open(caminho) as documento:
        if documento.needs_pass:
            raise ValueError("PDF protegido por senha.")
        if not documento.page_count:
            raise ValueError("PDF sem páginas.")
        for i, pagina in enumerate(documento, 1):
            try:
                dados = extrair_conteudo_pagina(pagina, usar_ocr, forcar_ocr)
            except Exception as erro:
                logger.exception("Falha na página %s", i)
                dados = {"texto": "", "palavras": [], "linhas": [], "blocos": [],
                         "ocr_utilizado": False, "metodo_extracao": "erro",
                         "erro_extracao": str(erro), "avisos_extracao": []}
            dados.update(pagina=i, largura_pagina=float(pagina.rect.width),
                         altura_pagina=float(pagina.rect.height), tabelas=[], quantidade_tabelas=0)
            _pistas_pagina(pagina,dados,primeira=i==1,ultima=i==len(documento))
            paginas.append(dados)
            logger.info("Página %s/%s: %s, %s palavras", i, len(documento), dados["metodo_extracao"], len(dados["palavras"]))
        if ocr_identidade:_complementar_logos(documento,paginas,usar_ocr=usar_ocr)
    if extrair_tabelas:
        try:
            with pdfplumber.open(caminho) as pdf:
                for p, origem in zip(paginas, pdf.pages):
                    # Mantém a leitura de TODAS as páginas. Limita apenas a
                    # detecção auxiliar de tabelas a páginas com tema de GEE.
                    texto = p["texto"].casefold()
                    if not any(t in texto for t in ("escopo", "scope", "co2", "co₂", "305-1", "305-2", "305-3")):
                        origem.close()
                        continue
                    p["tabelas"] = extrair_tabelas_estruturadas(origem, p["palavras"])
                    p["quantidade_tabelas"] = len(p["tabelas"])
                    origem.close()
        except Exception as erro:
            logger.exception("Falha na extração auxiliar de tabelas")
            for p in paginas:
                p["avisos_extracao"].append(f"Tabelas auxiliares: {erro}")
    return paginas


def extrair_pdf(caminho_arquivo: Path, **opcoes) -> dict:
    caminho = Path(caminho_arquivo)
    if caminho.suffix.lower() != ".pdf":
        raise ValueError(f"Extensão inválida: {caminho}")
    paginas = extrair_texto_e_tabelas_pdf(caminho, **opcoes)
    with pymupdf.open(caminho) as pdf:
        metadados={k:(pdf.metadata or {}).get(k,"") for k in ("title","author","subject","keywords")}
    return {"metadados_pdf":metadados,"nome_arquivo": caminho.name, "caminho_arquivo": str(caminho.resolve()),
            "hash_md5": calcular_md5(caminho), "quantidade_paginas": len(paginas),
            "paginas": paginas}


def encontrar_pdfs(pasta: Path = PASTA_ENTRADA) -> list[Path]:
    pasta = Path(pasta)
    if not pasta.is_dir():
        raise FileNotFoundError(f"Pasta de entrada não encontrada: {pasta}")
    return sorted(p for p in pasta.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf")


def documento_existe(session, hash_md5: str) -> bool:
    from sqlalchemy import select
    from app.db.models import Relatorio
    return session.execute(select(Relatorio.id).where(Relatorio.hash_md5 == hash_md5)).first() is not None


def executar_extracao(ignorar_existentes=True, **opcoes) -> list[dict]:
    from app.db.database import SessionLocal
    resultados = []
    for arquivo in encontrar_pdfs():
        try:
            if ignorar_existentes:
                with SessionLocal() as session:
                    existe = documento_existe(session, calcular_md5(arquivo))
                if existe:
                    print(f"Já cadastrado: {arquivo.name}. Use ignorar_existentes=False para reextrair.")
                    continue
            dados = extrair_pdf(arquivo, **opcoes)
            resultados.append(dados)
            erros = sum(bool(p.get("erro_extracao")) for p in dados["paginas"])
            print(f"{arquivo.name}: {dados['quantidade_paginas']} páginas; {erros} páginas com falha parcial/total.")
        except Exception:
            logger.exception("Falha ao extrair %s", arquivo.name)
    return resultados


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    executar_extracao()
