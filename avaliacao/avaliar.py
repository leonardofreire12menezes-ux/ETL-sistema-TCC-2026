"""Avalia o ETL contra o gabarito manual (avaliacao/gabarito.json).

Uso, na raiz do projeto:
    python -m avaliacao.avaliar                      # todos os relatórios do gabarito
    python -m avaliacao.avaliar --conjunto inedito   # só os relatórios nunca vistos pelas regras
    python -m avaliacao.avaliar --grupo ajuste       # inéditos usados para diagnosticar e ajustar
    python -m avaliacao.avaliar --grupo teste_final  # inéditos que só medem (nunca guiam regras)
    python -m avaliacao.avaliar --sem-ocr            # mais rápido, sem Tesseract
    python -m avaliacao.avaliar --saida resultado.json
    python -m avaliacao.avaliar --arquivo Caixa      # só os relatórios com "Caixa" no nome

Procura cada PDF em avaliacao/ineditos/, arquivos/ e arquivos/uploads/ (ignorando o
prefixo aleatório que o upload acrescenta ao nome). Não usa o banco de dados.

Classificação por campo (empresa × escopo no ano de referência):
    exato         diferença de até 0,01%
    tolerancia_5  diferença de até 5%
    errado        valor devolvido, mas fora de 5%
    nao_extraido  o relatório divulga e o sistema não devolveu valor
    falso_positivo o relatório não divulga e o sistema devolveu valor
    acerto_ausencia o relatório não divulga e o sistema não devolveu valor
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from app.etl import extract, transform  # noqa: E402
from app.services.consolidacao import escolher  # noqa: E402

PASTAS = [RAIZ / "avaliacao" / "ineditos", RAIZ / "arquivos", RAIZ / "arquivos" / "uploads"]
ESCOPOS = {"escopo_1": "Escopo 1", "escopo_2": "Escopo 2", "escopo_3": "Escopo 3"}


def nome_base(caminho: Path) -> str:
    """Remove prefixos hexadecimais de 32 caracteres acrescentados pelo upload."""
    nome = caminho.name
    while re.match(r"^[0-9a-f]{32}_", nome):
        nome = nome[33:]
    return nome


def localizar(arquivo: str) -> Path | None:
    for pasta in PASTAS:
        if not pasta.exists():
            continue
        for pdf in sorted(pasta.glob("*.pdf")):
            if nome_base(pdf) == arquivo:
                return pdf
    return None


def valor_consolidado(emissoes: list[dict], escopo: str, ano: int) -> float | None:
    grupo = [
        SimpleNamespace(
            id=i,
            categoria=e["categoria"],
            valor_normalizado=e["valor_normalizado"],
            escopo=SimpleNamespace(nome=e["escopo"]),
            relatorio=SimpleNamespace(id=1, ano_referencia=ano),
        )
        for i, e in enumerate(emissoes)
        if e["escopo"] == escopo and e["ano_referencia"] == ano
    ]
    valor, _ = escolher(grupo)
    return float(valor) if valor is not None else None


def classificar(obtido: float | None, esperado: float | None) -> str:
    if esperado is None:
        return "acerto_ausencia" if obtido is None else "falso_positivo"
    if obtido is None:
        return "nao_extraido"
    erro = abs(obtido - esperado) / esperado if esperado else abs(obtido)
    if erro <= 0.0001:
        return "exato"
    if erro <= 0.05:
        return "tolerancia_5"
    return "errado"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--conjunto", choices=["desenvolvimento", "inedito", "todos"], default="todos")
    parser.add_argument("--grupo", choices=["ajuste", "teste_final"],
                        help="entre os inéditos, avalia só o grupo de ajuste ou só o de teste final")
    parser.add_argument("--sem-ocr", action="store_true")
    parser.add_argument("--saida", type=Path)
    parser.add_argument("--arquivo", default="", help="avalia só os relatórios cujo nome contém este texto")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)

    gabarito = json.loads((RAIZ / "avaliacao" / "gabarito.json").read_text(encoding="utf-8"))["relatorios"]
    itens = [g for g in gabarito if not g["arquivo"].startswith("EXEMPLO_")]
    if args.conjunto != "todos":
        itens = [g for g in itens if g["conjunto"] == args.conjunto]
    if args.grupo:
        itens = [g for g in itens if g.get("grupo") == args.grupo]
    if args.arquivo:
        itens = [g for g in itens if args.arquivo.lower() in g["arquivo"].lower()]

    linhas, contagem = [], Counter()
    for g in itens:
        pdf = localizar(g["arquivo"])
        if pdf is None:
            print(f"[faltando] {g['arquivo']}")
            continue
        t0 = time.perf_counter()
        doc = extract.extrair_pdf(pdf, usar_ocr=not args.sem_ocr)
        resultado = transform.analisar_documento(doc)
        tempo = time.perf_counter() - t0
        empresa_ok = g["empresa_contem"].lower() in transform.normalizar_texto(resultado["nome_empresa"])
        linha = {"arquivo": g["arquivo"], "conjunto": g["conjunto"], "estrato": g["estrato"],
                 "paginas": doc["quantidade_paginas"], "tempo_s": round(tempo, 1),
                 "empresa": resultado["nome_empresa"], "empresa_ok": empresa_ok,
                 "pendentes": resultado["resumo"]["pendentes"]}
        for chave, escopo in ESCOPOS.items():
            obtido = valor_consolidado(resultado["emissoes"], escopo, g["ano"])
            status = classificar(obtido, g[chave])
            linha[chave] = {"esperado": g[chave], "obtido": obtido, "status": status}
            contagem[(g["conjunto"], status)] += 1
        linhas.append(linha)
        marcas = " ".join(f"{e[-1]}:{linha[e]['status']}" for e in ESCOPOS)
        print(f"{g['conjunto'][:4]} | {g['arquivo'][:45]:45} | {marcas} | empresa {'ok' if empresa_ok else 'ERRO'} | {tempo:.0f}s")

    print("\nResumo por conjunto:")
    for conjunto in sorted({c for c, _ in contagem}):
        s = {st: n for (c, st), n in contagem.items() if c == conjunto}
        divulgados = sum(v for k, v in s.items() if k in ("exato", "tolerancia_5", "errado", "nao_extraido"))
        sem_divulgacao = s.get("acerto_ausencia", 0) + s.get("falso_positivo", 0)
        exato = s.get("exato", 0)
        tol = exato + s.get("tolerancia_5", 0)
        print(f"  {conjunto}: exato {exato}/{divulgados} ({100 * exato / max(divulgados, 1):.1f}%), "
              f"até 5% {tol}/{divulgados} ({100 * tol / max(divulgados, 1):.1f}%), "
              f"falsos positivos {s.get('falso_positivo', 0)}/{sem_divulgacao}, "
              f"não extraídos {s.get('nao_extraido', 0)}, errados {s.get('errado', 0)}")

    if args.saida:
        args.saida.write_text(json.dumps(linhas, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
