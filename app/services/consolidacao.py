"""Visão consolidada das emissões: um valor por empresa, escopo e ano.

O ETL preserva todas as formas como o relatório publica um número (Escopo 2 por
localização e por mercado, Escopo 1 por controle operacional e por participação
societária, total e parcelas, o mesmo ano repetido em relatórios de anos
seguintes). Somar tudo isso conta a mesma emissão mais de uma vez. Esta camada
escolhe um único valor por (empresa, escopo, ano), com regras fixas e auditáveis:

1. Totais têm prioridade sobre parcelas (categorias). Sem total, as categorias
   distintas são somadas, pois representam a decomposição publicada.
2. Abordagem preferida: Escopo 2 por localização (location-based); limite
   organizacional por controle operacional. Em seguida, total sem abordagem declarada;
   por último, a alternativa (mercado / participação societária).
3. Se o mesmo ano aparece em mais de um relatório da empresa, vale o relatório mais
   recente (dados reapresentados substituem os anteriores).
4. Recortes (ex.: "recorte: Brasil") são subconjuntos de um total e nunca entram na
   soma de categorias.

Cada linha informa a composição do valor ("total" ou a lista de categorias somadas).
Variações entre anos só são calculadas quando a composição é a mesma; caso contrário,
a diferença pode vir de mudança de método ou de perímetro, e não de mudança real.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from sqlalchemy.orm import Session, joinedload

from app.db.models import Emissao, Relatorio

# Duas dimensões independentes: abordagem do Escopo 2 e limite organizacional.
ABORDAGEM_ESCOPO_2 = ("localização", None, "mercado")
LIMITE_ORGANIZACIONAL = ("controle operacional", None, "participação societária")


def _metodo(categoria: str | None):
    partes = [p.strip() for p in (categoria or "").split("|")]
    return partes[1] if len(partes) > 1 and partes[1] else None


def _nome_categoria(categoria: str | None) -> str:
    return (categoria or "").split("|")[0].strip().lower()


def composicao(emissoes: list[Emissao]) -> str:
    """'total' ou as categorias somadas, para saber se dois anos são comparáveis."""
    if any(_eh_total(e.categoria) for e in emissoes):
        return "total"
    return "categorias: " + ", ".join(sorted({_nome_categoria(e.categoria) for e in emissoes}))


def comparaveis(linha_a: dict | None, linha_b: dict | None) -> bool:
    return bool(linha_a and linha_b and linha_a.get("composicao") == linha_b.get("composicao"))


def _eh_total(categoria: str | None) -> bool:
    return (categoria or "total").split("|")[0].strip().lower() in {"total", ""}


def _rank_metodo(escopo: str, metodo: str | None) -> tuple[int, int]:
    """Menor é melhor. Escopo 2: primeiro a abordagem (localização), depois o limite."""
    def posicao(ordem, valor):
        return ordem.index(valor) if valor in ordem else ordem.index(None)

    abordagem = metodo if metodo in ABORDAGEM_ESCOPO_2 else None
    limite = metodo if metodo in LIMITE_ORGANIZACIONAL else None
    if escopo == "Escopo 2":
        return posicao(ABORDAGEM_ESCOPO_2, abordagem), posicao(LIMITE_ORGANIZACIONAL, limite)
    return posicao(LIMITE_ORGANIZACIONAL, limite), 0


def escolher(emissoes: list[Emissao]) -> tuple[Decimal | None, set[int]]:
    """Recebe as emissões de uma mesma (empresa, escopo, ano) e devolve o valor e os ids usados."""
    if not emissoes:
        return None, set()

    # Relatório mais recente primeiro.
    def recencia(e):
        return (e.relatorio.ano_referencia or 0, e.relatorio.id or 0)

    mais_recente = max(recencia(e) for e in emissoes)
    candidatas = [e for e in emissoes if recencia(e) == mais_recente]
    escopo = candidatas[0].escopo.nome if candidatas[0].escopo else ""

    totais = [e for e in candidatas if _eh_total(e.categoria)]
    if totais:
        melhor = min(totais, key=lambda e: (_rank_metodo(escopo, _metodo(e.categoria)), e.id))
        return Decimal(str(melhor.valor_normalizado or 0)), {melhor.id}

    # Sem total publicado: soma uma ocorrência de cada categoria (mesma abordagem).
    # Recortes geográficos são subconjuntos e ficariam contados duas vezes.
    por_categoria = {}
    for e in sorted(candidatas, key=lambda e: (_rank_metodo(escopo, _metodo(e.categoria)), e.id)):
        nome = _nome_categoria(e.categoria)
        if nome.startswith("recorte"):
            continue
        por_categoria.setdefault(nome, e)
    usadas = list(por_categoria.values())
    if not usadas:
        return None, set()
    return sum((Decimal(str(e.valor_normalizado or 0)) for e in usadas), Decimal(0)), {e.id for e in usadas}


def consolidar(db: Session) -> tuple[list[dict], set[int]]:
    """Devolve as linhas consolidadas e o conjunto de ids de Emissao considerados."""
    emissoes = (
        db.query(Emissao)
        .options(joinedload(Emissao.escopo), joinedload(Emissao.relatorio).joinedload(Relatorio.empresa))
        .all()
    )
    grupos = defaultdict(list)
    for e in emissoes:
        if e.relatorio is None or e.escopo is None or e.valor_normalizado is None:
            continue
        grupos[(e.relatorio.id_empresa, e.escopo.nome, e.ano_referencia)].append(e)

    linhas, usados = [], set()
    for (id_empresa, escopo, ano), grupo in grupos.items():
        valor, ids = escolher(grupo)
        if valor is None:
            continue
        usados |= ids
        empresa = grupo[0].relatorio.empresa
        escolhidas = [e for e in grupo if e.id in ids]
        linhas.append({
            "id_empresa": id_empresa,
            "empresa": empresa.razao_social if empresa else "Não informado",
            "setor": empresa.setor.nome if empresa and empresa.setor else "Não informado",
            "escopo": escopo,
            "ano": ano,
            "valor": float(valor),
            "ids_emissao": sorted(ids),
            "composicao": composicao(escolhidas),
        })
    linhas.sort(key=lambda l: (l["empresa"], l["ano"], l["escopo"]))
    return linhas, usados
