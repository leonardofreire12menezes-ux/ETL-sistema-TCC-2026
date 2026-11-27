"""Visão consolidada (sem dupla contagem) e geração de alertas de aumento."""
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

from app.db.database import SessionLocal
from app.db.models import Alerta, Emissao, Empresa, Escopo, Linhagem, Relatorio, Setor
from app.services.alertas import gerar_alertas
from app.services.consolidacao import escolher


def emissao(id_, escopo, categoria, valor, ano_relatorio=2025, id_relatorio=1):
    return SimpleNamespace(
        id=id_, categoria=categoria, valor_normalizado=valor,
        escopo=SimpleNamespace(nome=escopo),
        relatorio=SimpleNamespace(id=id_relatorio, ano_referencia=ano_relatorio),
    )


def test_escopo_2_prefere_localizacao_e_nao_soma_mercado():
    valor, ids = escolher([
        emissao(1, "Escopo 2", "total | mercado", 51000),
        emissao(2, "Escopo 2", "total | localização", 236000),
    ])
    assert valor == Decimal(236000) and ids == {2}


def test_escopo_1_prefere_controle_operacional():
    valor, ids = escolher([
        emissao(1, "Escopo 1", "total | participação societária", 5852774.1),
        emissao(2, "Escopo 1", "total | controle operacional", 5853984.06),
    ])
    assert ids == {2}


def test_total_tem_prioridade_sobre_parcelas():
    valor, ids = escolher([
        emissao(1, "Escopo 3", "categoria 1 – Compra de produtos", 1654895),
        emissao(2, "Escopo 3", "total", 4001344),
    ])
    assert valor == Decimal(4001344) and ids == {2}


def test_sem_total_soma_as_categorias():
    valor, _ = escolher([
        emissao(1, "Escopo 1", "resíduos gerados", 101330),
        emissao(2, "Escopo 1", "combustão estacionária", 43133),
    ])
    assert valor == Decimal(144463)


def test_relatorio_mais_recente_substitui_o_anterior():
    valor, ids = escolher([
        emissao(1, "Escopo 1", "total", 2416419, ano_relatorio=2023, id_relatorio=1),
        emissao(2, "Escopo 1", "total", 2420000, ano_relatorio=2024, id_relatorio=2),
    ])
    assert ids == {2}


def test_alerta_gerado_quando_aumento_passa_do_limiar(monkeypatch):
    monkeypatch.setenv("ALERTA_LIMIAR_PERCENTUAL", "10")
    agora = datetime.now(timezone.utc)
    with SessionLocal() as db:
        setor = Setor(nome="Teste alertas", data_criacao=agora, data_modificacao=agora)
        db.add(setor)
        db.flush()
        empresa = Empresa(razao_social="Empresa Alerta (pytest)", id_setor=setor.id,
                          data_criacao=agora, data_modificacao=agora)
        db.add(empresa)
        db.flush()
        escopo = db.query(Escopo).filter(Escopo.nome == "Escopo 1").first()
        if escopo is None:
            escopo = Escopo(nome="Escopo 1", data_criacao=agora, data_modificacao=agora)
            db.add(escopo)
            db.flush()
        relatorio = Relatorio(id_empresa=empresa.id, nome_arquivo="alerta.pdf", ano_referencia=2025,
                              hash_md5=None, data_criacao=agora, data_modificacao=agora)
        db.add(relatorio)
        db.flush()
        for ano, valor in ((2024, 100000), (2025, 125000)):
            e = Emissao(id_relatorio=relatorio.id, id_escopo=escopo.id, ano_referencia=ano, categoria="total",
                        valor_normalizado=valor, unidade_normalizada="tCO2e", data_criacao=agora, data_modificacao=agora)
            db.add(e)
            db.flush()
            db.add(Linhagem(id_emissao=e.id, pagina=1, data_criacao=agora))
        db.commit()
        id_empresa, id_relatorio, id_setor = empresa.id, relatorio.id, setor.id

    try:
        with SessionLocal() as db:
            novos = gerar_alertas(db, id_empresa)
            repetidos = gerar_alertas(db, id_empresa)

        assert len(novos) == 1
        assert novos[0]["escopo"] == "Escopo 1" and novos[0]["ano"] == 2025
        assert novos[0]["variacao_percentual"] == 25.0
        assert novos[0]["severidade"] == "alta"
        assert repetidos == []  # não duplica alerta já gravado
    finally:
        with SessionLocal() as db:
            ids = [i for (i,) in db.query(Emissao.id).filter(Emissao.id_relatorio == id_relatorio).all()]
            db.query(Alerta).filter(Alerta.id_emissao.in_(ids)).delete(synchronize_session=False)
            db.query(Linhagem).filter(Linhagem.id_emissao.in_(ids)).delete(synchronize_session=False)
            db.query(Emissao).filter(Emissao.id.in_(ids)).delete(synchronize_session=False)
            db.query(Relatorio).filter(Relatorio.id == id_relatorio).delete(synchronize_session=False)
            db.query(Empresa).filter(Empresa.id == id_empresa).delete(synchronize_session=False)
            db.query(Setor).filter(Setor.id == id_setor).delete(synchronize_session=False)
            db.commit()


def test_recorte_geografico_nao_entra_na_soma():
    # Caso real (Itaú 2023): "recorte: Brasil" é parte do total e não pode ser somado.
    valor, ids = escolher([
        emissao(1, "Escopo 3", "Outras - Brasil e Unidades internacionais", 63490),
        emissao(2, "Escopo 3", "recorte: Brasil", 62682),
    ])
    assert valor == Decimal(63490) and ids == {1}


def test_variacao_so_entre_anos_com_a_mesma_composicao():
    from app.services.consolidacao import comparaveis
    from app.services.painel_publico import _variacao, atipica

    total_2024 = {"valor": 82097.0, "composicao": "total"}
    total_2025 = {"valor": 66543.0, "composicao": "total"}
    soma_2023 = {"valor": 22515204.0, "composicao": "categorias: emissões financiadas, outras"}
    assert comparaveis(total_2024, total_2025)
    assert _variacao(total_2025, total_2024) == -18.9
    # Total × soma de categorias: a queda de 99,6% seria mudança de perímetro, não redução real.
    assert _variacao(total_2024, soma_2023) is None
    assert atipica(271.6) and atipica(-99.6) and not atipica(-18.9)
