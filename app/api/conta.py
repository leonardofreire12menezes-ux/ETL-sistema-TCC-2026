import os
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dashboard import get_db

from app.api.configuracoes import (
    PerfilEntrada,
    SenhaEntrada,
    agora,
    atualizar_sessao,
    salvar,
    usuario_publico,
    validar_csrf,
    verificar_senha,
    pwd_context,
)

from app.db.models import Usuario


router = APIRouter(
    prefix="/conta",
    tags=["Minha conta"],
)


def usuario_autenticado(
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Identifica a conta pela sessão e consulta seu estado no banco.
    """
    identidade = request.session.get("usuario_id")

    try:
        if isinstance(identidade, bool):
            raise ValueError

        identidade = int(identidade)

        if identidade < 1:
            raise ValueError

    except (TypeError, ValueError, OverflowError):
        raise HTTPException(
            status_code=401,
            detail="Entre novamente no sistema.",
        )

    usuario = db.get(Usuario, identidade)

    if usuario is None or not usuario.ativo:
        request.session.clear()

        raise HTTPException(
            status_code=401,
            detail="Sua conta não está disponível.",
        )

    return usuario


def recuperacao_url():
    """
    Retorna a página do fluxo de recuperação por token existente.
    """
    caminho = os.getenv(
        "CONTA_RECUPERAR_SENHA_URL",
        "",
    ).strip()

    if (
        not caminho.startswith("/")
        or caminho.startswith("//")
        or "\\" in caminho
        or any(ord(caractere) < 32 for caractere in caminho)
    ):
        return None

    return caminho


@router.get("/sessao")
def sessao(
    request: Request,
    response: Response,
    usuario: Usuario = Depends(usuario_autenticado),
):
    response.headers["Cache-Control"] = "no-store"

    token = request.session.get("config_csrf")

    if not isinstance(token, str) or not token:
        token = secrets.token_urlsafe(32)
        request.session["config_csrf"] = token

    atualizar_sessao(request, usuario)

    return {
        "usuario": usuario_publico(usuario),
        "csrf_token": token,
        "recuperar_senha_url": recuperacao_url(),
    }


@router.put(
    "/perfil",
    dependencies=[Depends(validar_csrf)],
)
def perfil(
    dados: PerfilEntrada,
    request: Request,
    response: Response,
    usuario: Usuario = Depends(usuario_autenticado),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"

    verificar_senha(usuario, dados.senha_atual)

    duplicado = db.scalar(
        select(Usuario.id).where(
            func.lower(Usuario.email) == dados.email,
            Usuario.id != usuario.id,
        )
    )

    if duplicado is not None:
        raise HTTPException(
            status_code=409,
            detail="Este e-mail já está sendo utilizado.",
        )

    mudou_email = usuario.email.lower() != dados.email

    usuario.nome = dados.nome
    usuario.email = dados.email
    usuario.data_modificacao = agora()

    if mudou_email:
        campos = {
            "email_verificado": False,
            "codigo_verificacao_hash": None,
            "codigo_verificacao_expira_em": None,
        }

        for campo, valor in campos.items():
            if hasattr(usuario, campo):
                setattr(usuario, campo, valor)

    salvar(db)
    atualizar_sessao(request, usuario)

    mensagem = (
        "Dados salvos. Solicite um código para verificar o novo e-mail."
        if mudou_email
        else "Dados atualizados com sucesso."
    )

    return {
        "mensagem": mensagem,
        "usuario": usuario_publico(usuario),
    }


@router.put(
    "/senha",
    dependencies=[Depends(validar_csrf)],
)
def senha(
    dados: SenhaEntrada,
    request: Request,
    response: Response,
    usuario: Usuario = Depends(usuario_autenticado),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"

    verificar_senha(usuario, dados.senha_atual)

    if dados.nova_senha != dados.confirmar_senha:
        raise HTTPException(
            status_code=400,
            detail="A confirmação da senha não confere.",
        )

    if dados.nova_senha == dados.senha_atual:
        raise HTTPException(
            status_code=400,
            detail="Escolha uma senha diferente da atual.",
        )

    usuario.senha_hash = pwd_context.hash(dados.nova_senha)
    usuario.data_modificacao = agora()

    salvar(db)

    request.session.clear()
    atualizar_sessao(request, usuario)

    token = secrets.token_urlsafe(32)
    request.session["config_csrf"] = token

    return {
        "mensagem": "Senha alterada com sucesso.",
        "csrf_token": token,
    }