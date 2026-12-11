import os
import secrets

from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from fastapi import (APIRouter, Depends, HTTPException, status, Form, Request)

from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from sqlalchemy import select
from passlib.context import CryptContext

from app.db.database import SessionLocal
from app.db.models import Usuario
from app.utils.email import enviar_codigo_verificacao
from app.core.security import excedeu_limite, limpar



pwd_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto"
)


router = APIRouter(
    prefix="/auth",
    tags=["Autenticação"]
)


def get_db():
    db = SessionLocal()

    try:
        yield db

    finally:
        db.close()


# ============================================================
# SENHAS
# ============================================================

def verificar_senha(
    senha_plana: str,
    senha_hash: str
) -> bool:
    return pwd_context.verify(
        senha_plana,
        senha_hash
    )


def obter_hash_senha(
    senha: str
) -> str:
    return pwd_context.hash(senha)


def validar_forca_senha(
    senha: str
) -> bool:
    """
    Verifica se a senha atende aos requisitos mínimos.

    Requisitos:
    - pelo menos 8 caracteres;
    - uma letra maiúscula;
    - uma letra minúscula;
    - um número;
    - um caractere especial.
    """

    if len(senha) < 8:
        return False

    if not any(c.isupper() for c in senha):
        return False

    if not any(c.islower() for c in senha):
        return False

    if not any(c.isdigit() for c in senha):
        return False

    if not any(not c.isalnum() for c in senha):
        return False

    return True


# ============================================================
# VERIFICAÇÃO DE E-MAIL
# ============================================================

def gerar_codigo_verificacao() -> str:
    """
    Gera um código numérico aleatório de 6 dígitos.
    """

    return f"{secrets.randbelow(1_000_000):06d}"


def obter_hash_codigo(
    codigo: str
) -> str:
    """
    Gera o hash do código de verificação.
    """

    return pwd_context.hash(codigo)


def verificar_codigo(
    codigo: str,
    codigo_hash: str
) -> bool:
    """
    Verifica se o código informado corresponde
    ao hash armazenado.
    """

    return pwd_context.verify(
        codigo,
        codigo_hash
    )


# ============================================================
# REGISTRO
# ============================================================

@router.post("/registrar")
def registrar(
    nome: str = Form(...),
    email: str = Form(...),
    senha: str = Form(...),
    confirmar_senha: str = Form(...),
    db: Session = Depends(get_db)
):
    """
    Cria uma nova conta de usuário.

    Usuários registrados recebem automaticamente
    o perfil Analista e precisam verificar o
    endereço de e-mail antes de realizar o login.
    """

    # --------------------------------------------------------
    # Verifica se as senhas são iguais
    # --------------------------------------------------------

    if senha != confirmar_senha:

        mensagem = "As senhas não coincidem."

        return RedirectResponse(
            url=f"/registro_de_conta?erro={quote(mensagem)}",
            status_code=303
        )

    # --------------------------------------------------------
    # Verifica força da senha
    # --------------------------------------------------------

    if not validar_forca_senha(senha):

        mensagem = (
            "A senha deve possuir pelo menos 8 caracteres, "
            "uma letra maiúscula, uma letra minúscula, "
            "um número e um caractere especial."
        )

        return RedirectResponse(
            url=f"/registro_de_conta?erro={quote(mensagem)}",
            status_code=303
        )

    # --------------------------------------------------------
    # Normaliza o e-mail
    # --------------------------------------------------------

    email_normalizado = email.strip().lower()

    # --------------------------------------------------------
    # Verifica se o e-mail já existe
    # --------------------------------------------------------

    usuario_existente = db.execute(
        select(Usuario).where(
            Usuario.email == email_normalizado
        )
    ).scalar_one_or_none()

    if usuario_existente:

        mensagem = "Este e-mail já está cadastrado."

        return RedirectResponse(
            url=f"/registro_de_conta?erro={quote(mensagem)}",
            status_code=303
        )

    # --------------------------------------------------------
    # Gera código de verificação
    # --------------------------------------------------------

    codigo_verificacao = gerar_codigo_verificacao()

    codigo_verificacao_hash = obter_hash_codigo(
        codigo_verificacao
    )

    codigo_verificacao_expira_em = (
        datetime.now(timezone.utc)
        + timedelta(minutes=10)
    )

    # --------------------------------------------------------
    # Cria usuário
    # --------------------------------------------------------

    agora = datetime.now(timezone.utc)

    novo_usuario = Usuario(
        nome=nome.strip(),
        email=email_normalizado,
        senha_hash=obter_hash_senha(senha),
        perfil="Analista",
        ativo=True,

        # E-mail ainda não foi confirmado
        email_verificado=False,

        # Código armazenado somente como hash
        codigo_verificacao_hash=codigo_verificacao_hash,

        # Código válido durante 10 minutos
        codigo_verificacao_expira_em=codigo_verificacao_expira_em,

        data_criacao=agora,
        data_modificacao=agora
    )

    db.add(novo_usuario)
    db.commit()
    db.refresh(novo_usuario)
    enviar_codigo_verificacao(email_normalizado, codigo_verificacao)

    # --------------------------------------------------------
    # Redireciona para a tela de verificação
    # --------------------------------------------------------

    return RedirectResponse(
        url=(
            "/verificar_email?email="
            + quote(email_normalizado)
        ),
        status_code=303
    )

# ============================================================
# VERIFICAÇÃO DE E-MAIL
# ============================================================

@router.post("/verificar_email")
def verificar_email(
    request: Request,
    email: str = Form(...),
    codigo: str = Form(...),
    db: Session = Depends(get_db)
):
    """
    Verifica o código enviado para o e-mail do usuário.
    """

    email_normalizado = email.strip().lower()

    # Código de 6 dígitos: no máximo 5 tentativas a cada 10 minutos por e-mail.
    if excedeu_limite(f"codigo:{email_normalizado}", 5, 600):
        mensagem = "Muitas tentativas. Aguarde alguns minutos ou solicite um novo código."
        return RedirectResponse(
            url="/verificar_email?email=" + quote(email_normalizado) + "&erro=" + quote(mensagem),
            status_code=303
        )

    # --------------------------------------------------------
    # Busca usuário
    # --------------------------------------------------------

    usuario = db.execute(
        select(Usuario).where(
            Usuario.email == email_normalizado
        )
    ).scalar_one_or_none()

    if not usuario:

        # Mensagem genérica: não revela quais e-mails estão cadastrados.
        mensagem = "Código de verificação incorreto."

        return RedirectResponse(
            url=f"/verificar_email?erro={quote(mensagem)}",
            status_code=303
        )

    # --------------------------------------------------------
    # Verifica se o e-mail já foi confirmado
    # --------------------------------------------------------

    if usuario.email_verificado:

        mensagem = "Este e-mail já foi verificado."

        return RedirectResponse(
            url=f"/login?sucesso={quote(mensagem)}",
            status_code=303
        )

    # --------------------------------------------------------
    # Verifica se existe código
    # --------------------------------------------------------

    if not usuario.codigo_verificacao_hash:

        mensagem = (
            "Não existe um código de verificação válido. "
            "Solicite um novo código."
        )

        return RedirectResponse(
            url=(
                "/verificar_email?email="
                + quote(email_normalizado)
                + "&erro="
                + quote(mensagem)
            ),
            status_code=303
        )

    # --------------------------------------------------------
    # Verifica se o código expirou
    # --------------------------------------------------------

    agora = datetime.now(timezone.utc)

    if (
        not usuario.codigo_verificacao_expira_em
        or usuario.codigo_verificacao_expira_em < agora
    ):

        mensagem = (
            "O código de verificação expirou. "
            "Solicite um novo código."
        )

        return RedirectResponse(
            url=(
                "/verificar_email?email="
                + quote(email_normalizado)
                + "&erro="
                + quote(mensagem)
            ),
            status_code=303
        )

    # --------------------------------------------------------
    # Verifica o formato do código
    # --------------------------------------------------------

    codigo = codigo.strip()

    if (
        len(codigo) != 6
        or not codigo.isdigit()
    ):

        mensagem = "Digite um código de 6 dígitos."

        return RedirectResponse(
            url=(
                "/verificar_email?email="
                + quote(email_normalizado)
                + "&erro="
                + quote(mensagem)
            ),
            status_code=303
        )

    # --------------------------------------------------------
    # Compara o código com o hash
    # --------------------------------------------------------

    if not verificar_codigo(
        codigo,
        usuario.codigo_verificacao_hash
    ):

        mensagem = "Código de verificação incorreto."

        return RedirectResponse(
            url=(
                "/verificar_email?email="
                + quote(email_normalizado)
                + "&erro="
                + quote(mensagem)
            ),
            status_code=303
        )

    # --------------------------------------------------------
    # Confirma o e-mail
    # --------------------------------------------------------

    usuario.email_verificado = True

    # Remove o código utilizado
    usuario.codigo_verificacao_hash = None
    usuario.codigo_verificacao_expira_em = None

    usuario.data_modificacao = agora

    db.commit()

    # --------------------------------------------------------
    # Redireciona para login
    # --------------------------------------------------------

    mensagem = (
        "E-mail verificado com sucesso! "
        "Agora você pode fazer login."
    )

    return RedirectResponse(
        url=f"/login?sucesso={quote(mensagem)}",
        status_code=303
    )


# ============================================================
# REENVIAR CÓDIGO DE VERIFICAÇÃO
# ============================================================

@router.post("/reenviar_codigo")
def reenviar_codigo(
    email: str = Form(...),
    db: Session = Depends(get_db)
):
    """
    Gera um novo código de verificação para o usuário.
    """

    email_normalizado = email.strip().lower()
    mensagem_reenvio = "Se o e-mail estiver cadastrado e pendente, um novo código foi enviado."

    # Cada reenvio dispara um e-mail: no máximo 3 a cada 10 minutos por endereço.
    if excedeu_limite(f"reenvio:{email_normalizado}", 3, 600):
        mensagem = "Muitos pedidos de código. Aguarde alguns minutos."
        return RedirectResponse(
            url="/verificar_email?email=" + quote(email_normalizado) + "&erro=" + quote(mensagem),
            status_code=303
        )

    # --------------------------------------------------------
    # Busca usuário
    # --------------------------------------------------------

    usuario = db.execute(
        select(Usuario).where(
            Usuario.email == email_normalizado
        )
    ).scalar_one_or_none()

    if not usuario:

        # Mesma resposta de sucesso: não revela quais e-mails estão cadastrados.
        return RedirectResponse(
            url="/verificar_email?email=" + quote(email_normalizado) + "&sucesso=" + quote(mensagem_reenvio),
            status_code=303
        )

    # --------------------------------------------------------
    # Verifica se já foi confirmado
    # --------------------------------------------------------

    if usuario.email_verificado:

        mensagem = "Este e-mail já foi verificado."

        return RedirectResponse(
            url=f"/login?sucesso={quote(mensagem)}",
            status_code=303
        )

    # --------------------------------------------------------
    # Gera novo código
    # --------------------------------------------------------

    codigo_verificacao = gerar_codigo_verificacao()

    codigo_verificacao_hash = obter_hash_codigo(
        codigo_verificacao
    )

    codigo_verificacao_expira_em = (
        datetime.now(timezone.utc)
        + timedelta(minutes=10)
    )

    # --------------------------------------------------------
    # Atualiza usuário
    # --------------------------------------------------------

    usuario.codigo_verificacao_hash = (
        codigo_verificacao_hash
    )

    usuario.codigo_verificacao_expira_em = (
        codigo_verificacao_expira_em
    )

    usuario.data_modificacao = (
        datetime.now(timezone.utc)
    )

    db.commit()
    enviar_codigo_verificacao(email_normalizado, codigo_verificacao)
    mensagem = ("Um novo código de verificação foi gerado.")

    return RedirectResponse(
        url=(
            "/verificar_email?email="
            + quote(email_normalizado)
            + "&sucesso="
            + quote(mensagem)
        ),
        status_code=303
    )
# ============================================================
# LOGIN
# ============================================================

@router.post("/login")
def login(
    request: Request,
    email: str = Form(...),
    senha: str = Form(...),
    db: Session = Depends(get_db)
):
    email_normalizado = email.strip().lower()

    # No máximo 10 tentativas de login a cada 15 minutos por e-mail.
    if excedeu_limite(f"login:{email_normalizado}", 10, 900):
        return RedirectResponse(
            url="/login?erro=" + quote("Muitas tentativas. Aguarde alguns minutos e tente novamente."),
            status_code=303
        )

    # --------------------------------------------------------
    # Busca usuário
    # --------------------------------------------------------

    usuario = db.execute(
        select(Usuario).where(
            Usuario.email == email_normalizado
        )
    ).scalar_one_or_none()

    # --------------------------------------------------------
    # Verifica credenciais
    # --------------------------------------------------------

    if (
        not usuario
        or not verificar_senha(
            senha,
            usuario.senha_hash
        )
    ):

        return RedirectResponse(
            url="/login?erro=E-mail%20ou%20senha%20incorretos.",
            status_code=303
        )

    # --------------------------------------------------------
    # Verifica se usuário está ativo
    # --------------------------------------------------------

    if not usuario.ativo:

        raise HTTPException(
            status_code=400,
            detail="Usuário inativo."
        )

    # --------------------------------------------------------
    # Verifica e-mail
    # --------------------------------------------------------

    if not usuario.email_verificado:

        return RedirectResponse(
            url=(
                "/verificar_email?email="
                + quote(usuario.email)
            ),
            status_code=303
        )

    # --------------------------------------------------------
    # Atualiza último acesso
    # --------------------------------------------------------

    usuario.ultimo_acesso = datetime.now(timezone.utc)

    db.commit()
    limpar(f"login:{email_normalizado}")

    # --------------------------------------------------------
    # Salva usuário na sessão
    # --------------------------------------------------------

    request.session.clear()
    request.session.update(
        usuario_id=usuario.id,
        usuario_nome=usuario.nome,
        usuario_email=usuario.email,
        usuario_perfil=usuario.perfil,
    )

    # A autenticação é por sessão (cookie assinado pelo SessionMiddleware).

    # --------------------------------------------------------
    # Acesso ao dashboard
    # --------------------------------------------------------

    return RedirectResponse(
        url="/dashboard",
        status_code=303
    )


# ============================================================
# USUÁRIO ATUAL
# ============================================================

def obter_usuario_atual(
    request: Request,
    db: Session = Depends(get_db)
):
    usuario_id = request.session.get(
        "usuario_id"
    )

    try:
        if isinstance(usuario_id, bool):
            raise ValueError
        usuario_id = int(usuario_id)
        if usuario_id < 1:
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        request.session.clear()
        raise HTTPException(status_code=401, detail="Entre novamente no sistema.")

    if not usuario_id:

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuário não autenticado."
        )

    usuario = db.execute(
        select(Usuario).where(
            Usuario.id == usuario_id
        )
    ).scalar_one_or_none()

    if not usuario:

        request.session.clear()

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuário não encontrado."
        )

    if not usuario.ativo:

        request.session.clear()

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuário inativo."
        )

    return usuario


def administrador_obrigatorio(
    usuario: Usuario = Depends(obter_usuario_atual),
):
    # O perfil vem do banco em cada requisição, nunca do formulário ou da sessão.
    if usuario.perfil != "Administrador":
        raise HTTPException(status_code=403, detail="Acesso exclusivo de administradores.")
    return usuario


# ============================================================
# LOGOUT
# ============================================================

@router.post("/logout")
def logout(
    request: Request
):
    request.session.clear()

    return RedirectResponse(
        url="/",
        status_code=303
    )


# ============================================================
# LISTAR USUÁRIOS
# ============================================================

@router.get("/usuarios", dependencies=[Depends(administrador_obrigatorio)])
def listar_usuarios(
    db: Session = Depends(get_db)
):
    usuarios = db.execute(
        select(Usuario)
    ).scalars().all()

    return [
        {
            "id": usuario.id,
            "nome": usuario.nome,
            "email": usuario.email,
            "perfil": usuario.perfil,
            "ativo": usuario.ativo,
            "email_verificado": usuario.email_verificado,
            "data_criacao": usuario.data_criacao,
            "data_modificacao": usuario.data_modificacao,
            "ultimo_acesso": usuario.ultimo_acesso
        }
        for usuario in usuarios
    ]