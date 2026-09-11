from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import select, func

from app.db.database import SessionLocal
from app.db.models import (
    Empresa,
    Escopo,
    Emissao,
    Relatorio
)

router = APIRouter(
    prefix="/dashboard",
    tags=["Dashboard"]
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@router.get("/resumo")
def resumo_dashboard(db: Session = Depends(get_db)):

    # Total de emissões
    total_emissoes = (
        db.query(
            func.coalesce(func.sum(Emissao.valor_normalizado), 0)
        ).scalar()
    )

    # Escopo 1
    escopo1 = (
        db.query(
            func.coalesce(func.sum(Emissao.valor_normalizado), 0)
        )
        .join(Escopo)
        .filter(Escopo.nome == "Escopo 1")
        .scalar()
    )

    # Escopo 2
    escopo2 = (
        db.query(
            func.coalesce(func.sum(Emissao.valor_normalizado), 0)
        )
        .join(Escopo)
        .filter(Escopo.nome == "Escopo 2")
        .scalar()
    )

    # Escopo 3
    escopo3 = (
        db.query(
            func.coalesce(func.sum(Emissao.valor_normalizado), 0)
        )
        .join(Escopo)
        .filter(Escopo.nome == "Escopo 3")
        .scalar()
    )

    # Empresas
    total_empresas = db.query(Empresa).count()

    # Relatórios
    total_relatorios = db.query(Relatorio).count()

    return {

        "emissoes_totais": float(total_emissoes),

        "escopo_1": float(escopo1),

        "escopo_2": float(escopo2),

        "escopo_3": float(escopo3),

        "empresas": total_empresas,

        "relatorios": total_relatorios

    }

@router.get("/grafico-anual")
def grafico_anual(db: Session = Depends(get_db)):

    dados = (
        db.query(
            Emissao.ano_referencia,
            func.coalesce(func.sum(Emissao.valor_normalizado), 0).label("total")
        )
        .group_by(Emissao.ano_referencia)
        .order_by(Emissao.ano_referencia)
        .all()
    )

    return {
        "labels": [registro.ano_referencia for registro in dados],
        "valores": [float(registro.total) for registro in dados]
    }

@router.get("/distribuicao-escopos")
def distribuicao_escopos(db: Session = Depends(get_db)):

    dados = (
        db.query(
            Escopo.nome,
            func.coalesce(func.sum(Emissao.valor_normalizado), 0).label("total")
        )
        .join(Emissao, Emissao.id_escopo == Escopo.id)
        .group_by(Escopo.nome)
        .order_by(Escopo.nome)
        .all()
    )

    return {
        "labels": [registro.nome for registro in dados],
        "valores": [float(registro.total) for registro in dados]
    }

@router.get("/empresas")
def listar_empresas(db: Session = Depends(get_db)):

    empresas = (
        db.query(Empresa)
        .options(
            joinedload(Empresa.setor)
        )
        .order_by(Empresa.razao_social)
        .all()
    )

    resultado = []

    for empresa in empresas:

        # Relatórios da empresa
        relatorios = (
            db.query(Relatorio)
            .filter(Relatorio.id_empresa == empresa.id)
            .all()
        )

        relatorio_ids = [relatorio.id for relatorio in relatorios]

        # Se não tiver relatórios
        if not relatorio_ids:
            resultado.append({
                "id": empresa.id,
                "nome": empresa.razao_social,
                "setor": (
                    empresa.setor.razao_social
                    if empresa.setor
                    else "Não informado"
                ),
                "relatorios": 0,
                "emissoes_totais": 0,
                "escopo_1": 0,
                "escopo_2": 0,
                "escopo_3": 0
            })

            continue

        # Emissões relacionadas aos relatórios
        emissoes = (
            db.query(Emissao)
            .filter(Emissao.id_relatorio.in_(relatorio_ids))
            .all()
        )

        total = 0
        escopo_1 = 0
        escopo_2 = 0
        escopo_3 = 0

        for emissao in emissoes:

            valor = float(emissao.valor_normalizado or 0)

            total += valor

            if emissao.escopo:

                if emissao.escopo.nome == "Escopo 1":
                    escopo_1 += valor

                elif emissao.escopo.nome == "Escopo 2":
                    escopo_2 += valor

                elif emissao.escopo.nome == "Escopo 3":
                    escopo_3 += valor

        resultado.append({
            "id": empresa.id,
            "nome": empresa.razao_social,
            "setor": (
                empresa.setor.nome
                if empresa.setor
                else "Não informado"
            ),
            "relatorios": len(relatorios),
            "emissoes_totais": total,
            "escopo_1": escopo_1,
            "escopo_2": escopo_2,
            "escopo_3": escopo_3
        })

    return resultado