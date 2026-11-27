"""Dados da consulta pública (sem login) e da comparação setorial (RF07).

Usa somente a visão consolidada (um valor por empresa, escopo e ano). Itens que o
ETL mandou para revisão não são carregados no banco e, portanto, nunca aparecem
aqui. Cada valor sai com a fonte: relatório e página do PDF de onde foi lido.
"""
from __future__ import annotations

import re
from collections import defaultdict

from sqlalchemy.orm import Session, joinedload

from app.db.models import Alerta, Emissao, Empresa, Relatorio, Setor
from app.services.consolidacao import comparaveis, consolidar

ESCOPOS = ("Escopo 1", "Escopo 2", "Escopo 3")

AVISO = (
    "Valores lidos automaticamente dos relatórios publicados pelas próprias empresas. "
    "O sistema não audita os números: confira cada valor na página indicada do relatório. "
    "Um aumento sinalizado não é acusação de irregularidade."
)


def nome_relatorio(nome_arquivo: str | None) -> str:
    """Remove o prefixo aleatório que o upload acrescenta ao nome do arquivo."""
    nome = str(nome_arquivo or "Relatório").replace("\\", "/").split("/")[-1]
    return re.sub(r"^[0-9a-f]{32}_", "", nome)


def _fontes(db: Session, ids: set[int]) -> dict[int, dict]:
    """Relatório e página de origem de cada emissão consolidada."""
    if not ids:
        return {}
    emissoes = (
        db.query(Emissao)
        .options(joinedload(Emissao.relatorio), joinedload(Emissao.linhagem))
        .filter(Emissao.id.in_(ids))
        .all()
    )
    return {
        e.id: {
            "id_relatorio": e.id_relatorio,
            "relatorio": nome_relatorio(e.relatorio.nome_arquivo if e.relatorio else None),
            "pagina": e.linhagem.pagina if e.linhagem else None,
            "trecho": (e.linhagem.trecho_extraido or "")[:200] if e.linhagem else "",
        }
        for e in emissoes
    }


# Variações fora desta faixa costumam indicar mudança de método, de perímetro ou erro
# de leitura, e não mudança real: a consulta mostra o valor com um aviso para conferir.
VARIACAO_ATIPICA = (-80.0, 200.0)


def _variacao(atual: dict | None, anterior: dict | None) -> float | None:
    """Variação percentual entre dois anos, só quando a composição do valor é a mesma."""
    if not comparaveis(atual, anterior) or anterior["valor"] <= 0:
        return None
    return round((atual["valor"] - anterior["valor"]) / anterior["valor"] * 100, 1)


def atipica(variacao: float | None) -> bool:
    return variacao is not None and not (VARIACAO_ATIPICA[0] <= variacao <= VARIACAO_ATIPICA[1])


def _sem_repeticao(fontes: list[dict]) -> list[dict]:
    vistas, unicas = set(), []
    for fonte in fontes:
        chave = (fonte["id_relatorio"], fonte["pagina"])
        if chave not in vistas:
            vistas.add(chave)
            unicas.append(fonte)
    return unicas


def _por_empresa(linhas: list[dict]) -> dict[int, dict]:
    """{id_empresa: {"nome", "setor", "valores": {(escopo, ano): linha}}}"""
    dados: dict[int, dict] = {}
    for linha in linhas:
        item = dados.setdefault(
            linha["id_empresa"],
            {"nome": linha["empresa"], "setor": linha["setor"], "valores": {}},
        )
        item["valores"][(linha["escopo"], linha["ano"])] = linha
    return dados


def _resumo(id_empresa: int, item: dict, alertas: dict[int, int]) -> dict:
    anos = sorted({ano for (_, ano) in item["valores"]})
    ultimo = anos[-1]
    escopos, variacoes = {}, {}
    for escopo in ESCOPOS:
        atual = item["valores"].get((escopo, ultimo))
        anterior = item["valores"].get((escopo, ultimo - 1))
        escopos[escopo] = atual["valor"] if atual else None
        variacoes[escopo] = _variacao(atual, anterior)
    return {
        "id": id_empresa,
        "nome": item["nome"],
        "setor": item["setor"],
        "anos": anos,
        "ultimo_ano": ultimo,
        "escopos": escopos,
        "variacoes": variacoes,
        "alertas": alertas.get(id_empresa, 0),
    }


def _contagem_alertas(db: Session) -> dict[int, int]:
    contagem: dict[int, int] = defaultdict(int)
    alertas = (
        db.query(Alerta)
        .options(joinedload(Alerta.emissao).joinedload(Emissao.relatorio))
        .all()
    )
    for alerta in alertas:
        if alerta.emissao and alerta.emissao.relatorio:
            contagem[alerta.emissao.relatorio.id_empresa] += 1
    return contagem


def listar_empresas(db: Session, busca: str = "", setor: str = "") -> list[dict]:
    linhas, _ = consolidar(db)
    dados = _por_empresa(linhas)
    alertas = _contagem_alertas(db)
    termo = (busca or "").strip().lower()
    resultado = []
    for id_empresa, item in dados.items():
        if termo and termo not in item["nome"].lower() and termo not in item["setor"].lower():
            continue
        if setor and item["setor"] != setor:
            continue
        resultado.append(_resumo(id_empresa, item, alertas))
    resultado.sort(key=lambda r: r["nome"].lower())
    return resultado


def listar_setores(db: Session) -> list[dict]:
    """Setores cadastrados, com a quantidade de empresas que têm dados publicados."""
    linhas, _ = consolidar(db)
    com_dados = defaultdict(set)
    for linha in linhas:
        com_dados[linha["setor"]].add(linha["id_empresa"])
    return [
        {"id": s.id, "nome": s.nome, "codigo": s.codigo, "empresas": len(com_dados.get(s.nome, ()))}
        for s in db.query(Setor).order_by(Setor.nome).all()
    ]


def comparacao_setorial(dados: dict[int, dict], id_empresa: int) -> dict | None:
    """Compara a empresa com as demais do mesmo setor, no ano mais recente de cada uma.

    Valores absolutos dependem do porte; por isso a comparação é por escopo e
    mostra também a variação de cada empresa em relação ao próprio ano anterior.
    """
    alvo = dados.get(id_empresa)
    if alvo is None or alvo["setor"] == "Não informado":
        return None
    linhas = []
    for outro_id, item in dados.items():
        if item["setor"] != alvo["setor"]:
            continue
        resumo = _resumo(outro_id, item, {})
        linhas.append({
            "id": outro_id,
            "nome": item["nome"],
            "ano": resumo["ultimo_ano"],
            "escopos": resumo["escopos"],
            "variacoes": resumo["variacoes"],
            "atual": outro_id == id_empresa,
        })
    if len(linhas) < 2:
        return {"setor": alvo["setor"], "empresas": linhas, "mensagem": "Ainda não há outra empresa deste setor com dados publicados."}
    for escopo in ESCOPOS:
        ordenadas = sorted((l for l in linhas if l["escopos"][escopo] is not None), key=lambda l: l["escopos"][escopo])
        for posicao, linha in enumerate(ordenadas, start=1):
            linha.setdefault("posicao", {})[escopo] = f"{posicao}º de {len(ordenadas)}"
    linhas.sort(key=lambda l: (l["escopos"]["Escopo 1"] is None, l["escopos"]["Escopo 1"] or 0))
    return {"setor": alvo["setor"], "empresas": linhas, "mensagem": None}


def detalhar_empresa(db: Session, id_empresa: int) -> dict | None:
    linhas, _ = consolidar(db)
    dados = _por_empresa(linhas)
    item = dados.get(id_empresa)
    if item is None:
        return None

    ids = {i for linha in item["valores"].values() for i in linha["ids_emissao"]}
    fontes = _fontes(db, ids)
    serie = []
    for (escopo, ano), linha in sorted(item["valores"].items(), key=lambda kv: (kv[0][1], kv[0][0])):
        origem = _sem_repeticao([fontes[i] for i in linha["ids_emissao"] if i in fontes])
        anterior = item["valores"].get((escopo, ano - 1))
        variacao = _variacao(linha, anterior)
        nota = None
        if anterior and not comparaveis(linha, anterior):
            nota = "Composição diferente do ano anterior (total × soma de categorias): variação não calculada."
        elif atipica(variacao):
            nota = "Variação atípica: pode ser mudança de método ou de perímetro. Confira a fonte."
        serie.append({
            "escopo": escopo,
            "ano": ano,
            "valor": linha["valor"],
            "variacao": variacao,
            "composicao": linha["composicao"],
            "nota": nota,
            "fontes": origem,
        })

    alertas = (
        db.query(Alerta)
        .join(Emissao, Alerta.id_emissao == Emissao.id)
        .join(Relatorio, Emissao.id_relatorio == Relatorio.id)
        .options(joinedload(Alerta.emissao).joinedload(Emissao.escopo))
        .filter(Relatorio.id_empresa == id_empresa)
        .order_by(Alerta.data_alerta.desc())
        .all()
    )
    resumo = _resumo(id_empresa, item, {id_empresa: len(alertas)})
    return {
        **resumo,
        "serie": serie,
        "alertas": [
            {
                "escopo": a.emissao.escopo.nome if a.emissao and a.emissao.escopo else None,
                "ano": a.emissao.ano_referencia if a.emissao else None,
                "percentual": float(a.percentual_variacao or 0),
                "limiar": float(a.limiar or 0),
                "severidade": a.severidade,
                "descricao": a.descricao,
            }
            for a in alertas
        ],
        "comparacao_setorial": comparacao_setorial(dados, id_empresa),
        "aviso": AVISO,
    }


def dados_abertos(db: Session) -> list[dict]:
    """Todos os valores consolidados com a fonte, para download (CSV/JSON)."""
    linhas, _ = consolidar(db)
    fontes = _fontes(db, {i for linha in linhas for i in linha["ids_emissao"]})
    resultado = []
    for linha in linhas:
        origem = _sem_repeticao([fontes[i] for i in linha["ids_emissao"] if i in fontes])
        resultado.append({
            "empresa": linha["empresa"],
            "setor": linha["setor"],
            "ano": linha["ano"],
            "escopo": linha["escopo"],
            "valor_tco2e": round(linha["valor"], 3),
            "composicao": linha["composicao"],
            "relatorio": "; ".join(sorted({o["relatorio"] for o in origem})),
            "paginas": "; ".join(str(o["pagina"]) for o in origem if o["pagina"] is not None),
        })
    return resultado


def empresa_existe(db: Session, id_empresa: int) -> bool:
    return db.get(Empresa, id_empresa) is not None
