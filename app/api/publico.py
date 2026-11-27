"""API da consulta pública: somente leitura, sem login.

Expõe apenas a visão consolidada das emissões, os alertas de aumento, a
comparação setorial e o PDF de origem (relatórios que as empresas já publicam).
Não expõe usuários, itens pendentes de revisão, upload nem administração.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.dashboard import get_db
from app.api.pdfs import localizar_pdf
from app.core.security import excedeu_limite
from app.services import painel_publico
from app.services.exportacao import responder_tabela


def limitar_acesso(request: Request):
    """Até 120 requisições por minuto por endereço, para conter raspagem abusiva."""
    origem = request.client.host if request.client else "desconhecido"
    if excedeu_limite(f"publico:{origem}", 120, 60):
        raise HTTPException(status_code=429, detail="Muitas consultas em pouco tempo. Aguarde um minuto.")


router = APIRouter(prefix="/publico", tags=["Consulta pública"], dependencies=[Depends(limitar_acesso)])


@router.get("/empresas")
def empresas(
    busca: str = Query("", max_length=100),
    setor: str = Query("", max_length=250),
    db: Session = Depends(get_db),
):
    return painel_publico.listar_empresas(db, busca, setor)


@router.get("/setores")
def setores(db: Session = Depends(get_db)):
    return [s for s in painel_publico.listar_setores(db) if s["empresas"] > 0]


@router.get("/empresas/{id_empresa}")
def empresa(id_empresa: int, db: Session = Depends(get_db)):
    dados = painel_publico.detalhar_empresa(db, id_empresa)
    if dados is None:
        raise HTTPException(status_code=404, detail="Empresa sem dados publicados.")
    return dados


@router.get("/relatorios/{relatorio_id}/pdf")
def pdf_relatorio(relatorio_id: int, db: Session = Depends(get_db)):
    """Abre o relatório de origem para conferência (o relatório já é público)."""
    caminho, nome = localizar_pdf(relatorio_id, db)
    return FileResponse(
        path=str(caminho),
        media_type="application/pdf",
        filename=painel_publico.nome_relatorio(nome),
        content_disposition_type="inline",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "public, max-age=3600"},
    )


@router.get("/dados")
def dados_abertos(
    formato: str = Query("csv", pattern="^(csv|json)$"),
    db: Session = Depends(get_db),
):
    return responder_tabela(painel_publico.dados_abertos(db), formato, "emissoes_consolidadas")
