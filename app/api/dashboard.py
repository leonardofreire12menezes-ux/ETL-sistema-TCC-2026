from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import select

from app.db.database import SessionLocal
from app.db.models import Emissao, Relatorio

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@router.get("/emissoes")
def listar_emissoes_dashboard(db: Session = Depends(get_db)):
    stmt = (
        select(Emissao)
        .options(
            joinedload(Emissao.escopo),
            joinedload(Emissao.relatorio).joinedload(Relatorio.empresa)
        )
    )
    
    emissoes = db.execute(stmt).scalars().unique().all()
    
    resultado = []
    for e in emissoes:
        resultado.append({
            "id_emissao": e.id,
            "ano_referencia": e.ano_referencia,
            "valor_tco2e": e.valor_normalizado,
            "escopo": e.escopo.nome if e.escopo else "Não classificado",
            "empresa": e.relatorio.empresa.razao_social if e.relatorio and e.relatorio.empresa else "Desconhecida",
            "cnpj_empresa": e.relatorio.empresa.cnpj if e.relatorio and e.relatorio.empresa else "N/A",
            "nome_relatorio": e.relatorio.nome_arquivo if e.relatorio else "N/A"
        })
        
    return {"total": len(resultado), "dados": resultado}