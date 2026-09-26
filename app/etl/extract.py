import hashlib
import pymupdf, pdfplumber
import pandas as pd
from pathlib import Path
from sqlalchemy import select
from app.db.models import Relatorio
from app.db.database import SessionLocal 

PASTA_ENTRADA = Path(__file__).resolve().parents[2] / "arquivos"

def calcular_md5(caminho_arquivo: Path) -> str:
    md5 = hashlib.md5()
    with open(caminho_arquivo, "rb") as arquivo:
        while bloco := arquivo.read(4096):
            md5.update(bloco)
    return md5.hexdigest()

def extrair_texto_e_tabelas_pdf(caminho_arquivo: Path) -> list[dict]:
    paginas_dados = []

    # 1. Extração de texto bruto com PyMuPDF
    documento = pymupdf.open(caminho_arquivo)
    textos_por_pagina = {}
    
    for numero_pagina, pagina in enumerate(documento, start=1):
        blocos = pagina.get_text("blocks")
        texto_estruturado = "\n".join([bloco[4] for bloco in blocos])
        textos_por_pagina[numero_pagina] = texto_estruturado
        
    documento.close()

    # 2. Extração de Tabelas com pdfplumber e tratamento com Pandas
    with pdfplumber.open(caminho_arquivo) as pdf:
        for i, pagina in enumerate(pdf.pages):
            numero_pagina = i + 1
            tabelas_limpas = []
            
            tabelas = pagina.extract_tables()
            for tabela in tabelas:
                if tabela and len(tabela) > 1:
                    df = pd.DataFrame(tabela[1:], columns=tabela[0])
                    df = df.replace('\n', ' ', regex=True).fillna('')
                    
                    for _, row in df.iterrows():
                        # Junta a linha da tabela separada por " | "
                        linha_texto = " | ".join(str(val) for val in row.values if str(val).strip())
                        if linha_texto:
                            tabelas_limpas.append(linha_texto)

            # Combina o texto solto com o texto das tabelas
            texto_final = textos_por_pagina.get(numero_pagina, "")
            if tabelas_limpas:
                texto_final += "\n" + "\n".join(tabelas_limpas)

            paginas_dados.append({
                "pagina": numero_pagina,
                "texto": texto_final
            })

    return paginas_dados

def extrair_pdf(caminho_arquivo: Path) -> dict:
    paginas = extrair_texto_e_tabelas_pdf(caminho_arquivo)
    return {
        "nome_arquivo": caminho_arquivo.name,
        "caminho_arquivo": str(caminho_arquivo),
        "hash_md5": calcular_md5(caminho_arquivo),
        "quantidade_paginas": len(paginas),
        "paginas": paginas
    }

def encontrar_pdfs() -> list[Path]:
    if not PASTA_ENTRADA.exists():
        raise FileNotFoundError(f"A pasta {PASTA_ENTRADA} não existe.")
    return list(PASTA_ENTRADA.glob("*.pdf"))

def documento_existe(session, hash_md5: str) -> bool:
    stmt = select(Relatorio.id).where(Relatorio.hash_md5 == hash_md5)
    return session.execute(stmt).scalar_one_or_none() is not None

def executar_extracao():
    arquivos = encontrar_pdfs()
    resultados = []
    print(f"\nEncontrados {len(arquivos)} PDFs.\n")

    with SessionLocal() as session:
        for arquivo in arquivos:
            hash_md5 = calcular_md5(arquivo)
            if documento_existe(session, hash_md5):
                print(f"Arquivo '{arquivo.name}' já processado. Ignorando.")
                continue

            print(f"Extraindo {arquivo.name}...")
            dados = extrair_pdf(arquivo)
            resultados.append(dados)

    return resultados

