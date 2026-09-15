from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func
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

# ============================================================
# RESUMO DO DASHBOARD
# ============================================================

@router.get("/resumo")
def resumo_dashboard(db: Session = Depends(get_db)):

    total_emissoes = (
        db.query(
            func.coalesce(
                func.sum(Emissao.valor_normalizado),
                0
            )
        )
        .scalar()
    )

    escopo1 = (
        db.query(
            func.coalesce(
                func.sum(Emissao.valor_normalizado),
                0
            )
        )
        .join(Escopo)
        .filter(Escopo.nome == "Escopo 1")
        .scalar()
    )

    escopo2 = (
        db.query(
            func.coalesce(
                func.sum(Emissao.valor_normalizado),
                0
            )
        )
        .join(Escopo)
        .filter(Escopo.nome == "Escopo 2")
        .scalar()
    )

    escopo3 = (
        db.query(
            func.coalesce(
                func.sum(Emissao.valor_normalizado),
                0
            )
        )
        .join(Escopo)
        .filter(Escopo.nome == "Escopo 3")
        .scalar()
    )

    total_empresas = db.query(Empresa).count()

    total_relatorios = db.query(Relatorio).count()

    return {
        "emissoes_totais": float(total_emissoes or 0),
        "escopo_1": float(escopo1 or 0),
        "escopo_2": float(escopo2 or 0),
        "escopo_3": float(escopo3 or 0),
        "empresas": total_empresas,
        "relatorios": total_relatorios
    }


# ============================================================
# GRÁFICO ANUAL
# ============================================================

@router.get("/grafico-anual")
def grafico_anual(db: Session = Depends(get_db)):

    dados = (
        db.query(
            Emissao.ano_referencia,
            func.coalesce(
                func.sum(Emissao.valor_normalizado),
                0
            ).label("total")
        )
        .group_by(Emissao.ano_referencia)
        .order_by(Emissao.ano_referencia)
        .all()
    )

    return {
        "labels": [
            registro.ano_referencia
            for registro in dados
        ],

        "valores": [
            float(registro.total or 0)
            for registro in dados
        ]
    }


# ============================================================
# DISTRIBUIÇÃO POR ESCOPO
# ============================================================

@router.get("/distribuicao-escopos")
def distribuicao_escopos(
    db: Session = Depends(get_db)
):

    dados = (
        db.query(
            Escopo.nome,

            func.coalesce(
                func.sum(
                    Emissao.valor_normalizado
                ),
                0
            ).label("total")
        )

        .join(
            Emissao,
            Emissao.id_escopo == Escopo.id
        )

        .group_by(Escopo.nome)

        .order_by(Escopo.nome)

        .all()
    )

    return {
        "labels": [
            registro.nome
            for registro in dados
        ],

        "valores": [
            float(registro.total or 0)
            for registro in dados
        ]
    }


# ============================================================
# EMPRESAS
# ============================================================

@router.get("/empresas")
def listar_empresas(
    db: Session = Depends(get_db)
):

    empresas = (
        db.query(Empresa)

        .options(
            joinedload(Empresa.setor)
        )

        .order_by(
            Empresa.razao_social
        )

        .all()
    )

    resultado = []


    for empresa in empresas:

        relatorios = (
            db.query(Relatorio)

            .filter(
                Relatorio.id_empresa == empresa.id
            )

            .all()
        )


        relatorio_ids = [
            relatorio.id
            for relatorio in relatorios
        ]


        if not relatorio_ids:

            resultado.append({

                "id": empresa.id,

                "nome": empresa.razao_social,

                "razao_social":
                    empresa.razao_social,

                "cnpj":
                    empresa.cnpj,

                "setor":
                    empresa.setor.nome
                    if empresa.setor
                    else "Não informado",

                "relatorios": 0,

                "emissoes_totais": 0,

                "escopo_1": 0,

                "escopo_2": 0,

                "escopo_3": 0
            })

            continue


        emissoes = (
            db.query(Emissao)

            .options(
                joinedload(
                    Emissao.escopo
                )
            )

            .filter(
                Emissao.id_relatorio.in_(
                    relatorio_ids
                )
            )

            .all()
        )


        total = 0

        escopo_1 = 0
        escopo_2 = 0
        escopo_3 = 0


        for emissao in emissoes:

            valor = float(
                emissao.valor_normalizado or 0
            )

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

            "nome":
                empresa.razao_social,

            "razao_social":
                empresa.razao_social,

            "cnpj":
                empresa.cnpj,

            "setor":
                empresa.setor.nome
                if empresa.setor
                else "Não informado",

            "relatorios":
                len(relatorios),

            "emissoes_totais":
                total,

            "escopo_1":
                escopo_1,

            "escopo_2":
                escopo_2,

            "escopo_3":
                escopo_3
        })


    return resultado


# ============================================================
# RELATÓRIOS
# ============================================================

@router.get("/relatorios")
def listar_relatorios(
    db: Session = Depends(get_db)
):

    relatorios = (
        db.query(Relatorio)

        .options(
            joinedload(
                Relatorio.empresa
            )
        )

        .order_by(
            Relatorio.data_upload.desc()
        )

        .all()
    )


    resultado = []


    for relatorio in relatorios:

        resultado.append({

            "id":
                relatorio.id,

            "id_empresa":
                relatorio.id_empresa,

            "empresa":
                relatorio.empresa.razao_social
                if relatorio.empresa
                else "Não informado",

            "nome_arquivo":
                relatorio.nome_arquivo,

            "tipo_relatorio":
                relatorio.tipo_relatorio,

            "ano_referencia":
                relatorio.ano_referencia,

            "data_upload":
                relatorio.data_upload.isoformat()
                if relatorio.data_upload
                else None,

            "status_processamento":
                relatorio.status_processamento,

            "hash_arquivo":
                relatorio.hash_arquivo
        })


    return resultado


# ============================================================
# EMISSÕES
# ============================================================

@router.get("/emissoes")
def listar_emissoes(
    db: Session = Depends(get_db)
):

    emissoes = (

        db.query(Emissao)

        .options(

            joinedload(
                Emissao.escopo
            ),

            joinedload(
                Emissao.relatorio
            )
            .joinedload(
                Relatorio.empresa
            )

        )

        .order_by(
            Emissao.ano_referencia.desc(),
            Emissao.id.desc()
        )

        .all()
    )


    resultado = []


    for emissao in emissoes:

        empresa = None


        if emissao.relatorio:

            empresa = emissao.relatorio.empresa


        resultado.append({

            "id":
                emissao.id,

            "id_relatorio":
                emissao.id_relatorio,

            "id_empresa":
                emissao.relatorio.id_empresa
                if emissao.relatorio
                else None,

            "empresa":
                empresa.razao_social
                if empresa
                else "Não informado",

            "id_escopo":
                emissao.id_escopo,

            "escopo":
                emissao.escopo.nome
                if emissao.escopo
                else "Não informado",

            "ano_referencia":
                emissao.ano_referencia,

            "categoria":
                emissao.categoria,

            "valor_original":
                float(emissao.valor_original or 0),

            "unidade_original":
                emissao.unidade_original,

            "valor_normalizado":
                float(
                    emissao.valor_normalizado or 0
                ),

            "unidade_normalizada":
                emissao.unidade_normalizada,

            "status_validacao":
                emissao.status_validacao
        })


    return resultado


# ============================================================
# ANOS DISPONÍVEIS
# ============================================================

@router.get("/anos")
def listar_anos(
    db: Session = Depends(get_db)
):

    dados = (
        db.query(
            Emissao.ano_referencia
        )

        .filter(
            Emissao.ano_referencia.isnot(None)
        )

        .distinct()

        .order_by(
            Emissao.ano_referencia.desc()
        )

        .all()
    )


    return {
        "anos": [
            registro.ano_referencia
            for registro in dados
        ]
    }


# ============================================================
# ANALYTICS - RANKING DE EMPRESAS
# ============================================================

@router.get("/analytics/empresas")
def analytics_empresas(
    db: Session = Depends(get_db)
):

    dados = (

        db.query(

            Empresa.id,

            Empresa.razao_social,

            func.coalesce(
                func.sum(
                    Emissao.valor_normalizado
                ),
                0
            ).label("total")

        )

        .join(
            Relatorio,
            Relatorio.id_empresa == Empresa.id
        )

        .join(
            Emissao,
            Emissao.id_relatorio == Relatorio.id
        )

        .group_by(
            Empresa.id,
            Empresa.razao_social
        )

        .order_by(
            func.sum(
                Emissao.valor_normalizado
            ).desc()
        )

        .all()
    )


    return [

        {

            "id":
                registro.id,

            "empresa":
                registro.razao_social,

            "total":
                float(registro.total or 0)

        }

        for registro in dados

    ]


# ============================================================
# ANALYTICS - EVOLUÇÃO POR EMPRESA
# ============================================================

@router.get("/analytics/evolucao-empresas")
def analytics_evolucao_empresas(
    db: Session = Depends(get_db)
):

    dados = (

        db.query(

            Empresa.id,

            Empresa.razao_social,

            Emissao.ano_referencia,

            func.coalesce(
                func.sum(
                    Emissao.valor_normalizado
                ),
                0
            ).label("total")

        )

        .join(
            Relatorio,
            Relatorio.id_empresa == Empresa.id
        )

        .join(
            Emissao,
            Emissao.id_relatorio == Relatorio.id
        )

        .group_by(

            Empresa.id,

            Empresa.razao_social,

            Emissao.ano_referencia

        )

        .order_by(

            Empresa.razao_social,

            Emissao.ano_referencia

        )

        .all()
    )


    return [

        {

            "id_empresa":
                registro.id,

            "empresa":
                registro.razao_social,

            "ano":
                registro.ano_referencia,

            "total":
                float(registro.total or 0)

        }

        for registro in dados

    ]


# ============================================================
# ANALYTICS - EVOLUÇÃO DOS ESCOPOS
# ============================================================

@router.get("/analytics/escopos")
def analytics_escopos(
    db: Session = Depends(get_db)
):

    dados = (

        db.query(

            Escopo.id,

            Escopo.nome,

            Emissao.ano_referencia,

            func.coalesce(
                func.sum(
                    Emissao.valor_normalizado
                ),
                0
            ).label("total")

        )

        .join(
            Emissao,
            Emissao.id_escopo == Escopo.id
        )

        .group_by(

            Escopo.id,

            Escopo.nome,

            Emissao.ano_referencia

        )

        .order_by(

            Emissao.ano_referencia,

            Escopo.nome

        )

        .all()
    )


    return [

        {

            "id_escopo":
                registro.id,

            "escopo":
                registro.nome,

            "ano":
                registro.ano_referencia,

            "total":
                float(registro.total or 0)

        }

        for registro in dados

    ]