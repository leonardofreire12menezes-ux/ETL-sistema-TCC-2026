from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api import dashboard
from app.db.models import Relatorio


router = APIRouter(
    prefix="/dashboard/relatorios",
    tags=["Arquivos dos relatórios"],
)

BASE_DIR = Path(__file__).resolve().parents[2]

PASTAS_PERMITIDAS = (
    BASE_DIR / "arquivos",
    BASE_DIR / "app" / "arquivos",
)


def localizar_pdf(
    relatorio_id: int,
    db: Session,
):
    relatorio = db.get(Relatorio, relatorio_id)

    if relatorio is None:
        raise HTTPException(
            status_code=404,
            detail="Relatório não encontrado.",
        )

    caminho_salvo = str(
        relatorio.caminho_arquivo or ""
    ).strip()

    if not caminho_salvo:
        raise HTTPException(
            status_code=404,
            detail="Este relatório não possui um PDF vinculado.",
        )

    caminho_original = Path(caminho_salvo)

    candidatos = (
        [caminho_original]
        if caminho_original.is_absolute()
        else [
            BASE_DIR / caminho_original,
            BASE_DIR / "app" / caminho_original,
        ]
    )

    for candidato in candidatos:
        try:
            caminho = candidato.resolve()

            permitido = any(
                caminho.is_relative_to(pasta.resolve())
                for pasta in PASTAS_PERMITIDAS
            )

            if (
                permitido
                and caminho.is_file()
                and caminho.suffix.lower() == ".pdf"
            ):
                nome = str(
                    relatorio.nome_arquivo or caminho.name
                ).replace("\\", "/").split("/")[-1]

                if not nome.lower().endswith(".pdf"):
                    nome = caminho.name

                return caminho, nome

        except (OSError, RuntimeError, ValueError):
            continue

    raise HTTPException(
        status_code=404,
        detail="O PDF não foi encontrado na pasta de arquivos do projeto.",
    )


def responder_pdf(
    relatorio_id: int,
    db: Session,
    usuario,
    baixar: bool,
):
    if usuario is None:
        raise HTTPException(
            status_code=401,
            detail="Entre novamente no sistema.",
        )

    caminho, nome = localizar_pdf(
        relatorio_id,
        db,
    )

    return FileResponse(
        path=str(caminho),
        media_type="application/pdf",
        filename=nome,
        content_disposition_type=(
            "attachment"
            if baixar
            else "inline"
        ),
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{relatorio_id}/pdf")
def visualizar_pdf(
    relatorio_id: int,
    db: Session = Depends(dashboard.get_db),
    usuario=Depends(dashboard.get_usuario_atual),
):
    return responder_pdf(
        relatorio_id=relatorio_id,
        db=db,
        usuario=usuario,
        baixar=False,
    )


@router.get("/{relatorio_id}/download")
def baixar_pdf(
    relatorio_id: int,
    db: Session = Depends(dashboard.get_db),
    usuario=Depends(dashboard.get_usuario_atual),
):
    return responder_pdf(
        relatorio_id=relatorio_id,
        db=db,
        usuario=usuario,
        baixar=True,
    )