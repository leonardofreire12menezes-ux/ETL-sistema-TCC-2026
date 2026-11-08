"""
Script de verificação manual do ETL (extract + transform).

Uso, a partir da pasta backend:

    python -m app.etl.teste_etl
    python -m app.etl.teste_etl --pagina 131 --diagnostico
    python -m app.etl.teste_etl --pdf "arquivos/Outro Relatorio.pdf" --pagina 40 --sem-comparar
    python -m app.etl.teste_etl --todas-paginas

Os valores esperados abaixo servem só para VALIDAR o resultado do algoritmo
neste PDF de teste. Eles não são usados pelo transform.
"""
import argparse
import sys
from pathlib import Path

PDF_PADRAO = (
    Path(__file__).resolve().parents[2] / "arquivos" / "Relatrio ESG 2025 Itau.pdf"
)
PAGINA_PADRAO = 131

# (escopo, ano, tipo, valor original, unidade original)
ESPERADOS = [
    ("Escopo 1", 2026, "meta", 14723.0, "tCO2e"),
    ("Escopo 3", 2026, "meta", 30064.0, "tCO2e"),
    ("Escopo 1", 2025, "meta", 16061.0, "tCO2e"),
    ("Escopo 1", 2025, "realizado", 16634.0, "tCO2e"),
    ("Escopo 2", 2025, "meta", 17993.0, "tCO2e"),
    ("Escopo 2", 2025, "realizado", 13366.0, "tCO2e"),
    ("Escopo 3", 2025, "meta", 32797.0, "tCO2e"),
    ("Escopo 3", 2025, "realizado", 35288.0, "tCO2e"),
    ("Escopo 3", 2023, "baseline", 38263.0, "tCO2e"),
]


def chave(item: dict) -> tuple:
    return (
        item["escopo"],
        item["ano_referencia"],
        item["tipo_indicador"],
        item["valor_original"],
        item["unidade_original"],
    )


def formatar_valor(valor) -> str:
    if valor is None:
        return "None"
    return f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def imprimir_secao(titulo: str, itens: list[dict]) -> None:
    print(f"\n=== {titulo} ({len(itens)}) ===")

    if not itens:
        print("(nenhum)")
        return

    for item in itens:
        print(
            f"pág. {item['pagina']} | "
            f"{item['escopo'] or item.get('escopos_candidatos') or '??'} | "
            f"{item['ano_referencia']} | "
            f"{item['tipo_indicador']} | "
            f"{formatar_valor(item['valor_original'])} {item['unidade_original']} "
            f"({item['confianca']})"
        )
        print(f"    trecho: {item['trecho']}")

        if item.get("motivo_revisao"):
            print(f"    motivo: {item['motivo_revisao']}")


def comparar_com_esperados(emissoes: list[dict]) -> bool:
    obtidos = {chave(e) for e in emissoes}
    esperados = set(ESPERADOS)

    faltando = sorted(esperados - obtidos, key=str)
    extras = sorted(obtidos - esperados, key=str)

    print("\n=== COMPARAÇÃO COM OS INDICADORES ESPERADOS ===")

    for esperado in ESPERADOS:
        situacao = "OK       " if esperado in obtidos else "FALTANDO "
        escopo, ano, tipo, valor, unidade = esperado
        print(f"{situacao}{escopo} | {ano} | {tipo} | {formatar_valor(valor)} {unidade}")

    for extra in extras:
        escopo, ano, tipo, valor, unidade = extra
        print(
            f"EXTRA     {escopo} | {ano} | {tipo} | "
            f"{formatar_valor(valor)} {unidade}"
        )

    aprovado = not faltando and not extras
    print(
        f"\nResultado: {len(esperados) - len(faltando)}/{len(esperados)} esperados, "
        f"{len(extras)} extra(s) -> {'APROVADO' if aprovado else 'REPROVADO'}"
    )

    return aprovado


def imprimir_diagnostico(pagina: dict) -> None:
    """Mostra o que o transform enxerga: linhas, cabeçalhos e fluxos."""
    from app.etl.transform import agrupar_fluxos, detectar_cabecalhos, obter_linhas

    linhas = obter_linhas(pagina)
    origem = "linhas posicionadas" if pagina.get("linhas") else "BLOCOS (extract antigo?)"

    print(f"\n=== DIAGNÓSTICO DA PÁGINA {pagina.get('pagina')} ===")
    print(f"tamanho da página: {pagina.get('largura_pagina')} x {pagina.get('altura_pagina')}")
    print(f"origem das linhas: {origem} ({len(linhas)} linhas)")

    print("\n--- Linhas (x0, y0, x1, y1, tamanho) ---")
    for linha in sorted(linhas, key=lambda l: (l.y0, l.x0)):
        tamanho = f"{linha.tamanho:.1f}" if linha.tamanho else "-"
        print(
            f"[{linha.x0:6.1f} {linha.y0:6.1f} {linha.x1:6.1f} {linha.y1:6.1f}] "
            f"tam={tamanho:>5} {linha.texto}"
        )

    cabecalhos = detectar_cabecalhos(linhas)
    print(f"\n--- Cabeçalhos informativos ({len(cabecalhos)}) ---")
    for c in cabecalhos:
        print(f"y={c.linha.y0:6.1f} anos={sorted(c.anos)} tipo={c.tipo} | {c.linha.texto}")

    ids_cabecalho = {id(c.linha) for c in cabecalhos}
    fluxos = agrupar_fluxos([l for l in linhas if id(l) not in ids_cabecalho])
    print(f"\n--- Fluxos ({len(fluxos)}) ---")
    for i, fluxo in enumerate(fluxos, start=1):
        print(f"fluxo {i}: " + " / ".join(l.texto for l in fluxo))


def imprimir_palavras(pdf: Path, numero_pagina: int) -> None:
    """Dump bruto do PyMuPDF (blocos e palavras), útil para depurar o extract."""
    import pymupdf

    with pymupdf.open(pdf) as doc:
        pag = doc[numero_pagina - 1]
        print("\ntamanho:", pag.rect)

        print("\n=== BLOCOS ===")
        for b in pag.get_text("blocks", sort=True):
            print([round(v, 1) for v in b[:4]], repr(b[4]))

        print("\n=== PALAVRAS ===")
        for w in pag.get_text("words", sort=True):
            print([round(v, 1) for v in w[:4]], w[4])


def main() -> int:
    parser = argparse.ArgumentParser(description="Verificação manual do ETL")
    parser.add_argument("--pdf", type=Path, default=PDF_PADRAO)
    parser.add_argument("--pagina", type=int, default=PAGINA_PADRAO,
                        help="página (começando em 1) a transformar")
    parser.add_argument("--todas-paginas", action="store_true",
                        help="transforma o documento inteiro, não só a página")
    parser.add_argument("--diagnostico", action="store_true",
                        help="mostra linhas, cabeçalhos e fluxos da página")
    parser.add_argument("--palavras", action="store_true",
                        help="mostra o dump bruto de blocos e palavras do PyMuPDF")
    parser.add_argument("--sem-comparar", action="store_true",
                        help="não compara com os indicadores esperados do PDF de teste")
    args = parser.parse_args()

    from app.etl.extract import extrair_pdf
    from app.etl.transform import analisar_documento

    print(f"PDF: {args.pdf}")
    documento = extrair_pdf(args.pdf)

    if args.palavras:
        imprimir_palavras(args.pdf, args.pagina)

    if not args.todas_paginas:
        paginas = [p for p in documento["paginas"] if p["pagina"] == args.pagina]

        if not paginas:
            print(f"Página {args.pagina} não encontrada "
                  f"(o PDF tem {documento['quantidade_paginas']} páginas).")
            return 2

        documento = {**documento, "paginas": paginas}

    if args.diagnostico:
        for pagina in documento["paginas"]:
            imprimir_diagnostico(pagina)

    resultado = analisar_documento(documento)

    print(f"\nEmpresa identificada: {resultado['nome_empresa']}")
    print(f"Ano do relatório: {resultado['ano_documento']}")

    imprimir_secao("INDICADORES PRONTOS PARA CARGA", resultado["emissoes"])
    imprimir_secao("PENDENTES DE REVISÃO", resultado["pendentes"])
    imprimir_secao("IGNORADOS (com justificativa)", resultado["ignorados"])

    if args.sem_comparar:
        return 0

    return 0 if comparar_com_esperados(resultado["emissoes"]) else 1


if __name__ == "__main__":
    sys.exit(main())