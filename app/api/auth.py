from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from sqlalchemy import select
from jose import JWTError, jwt
from passlib.context import CryptContext
from urllib.parse import quote

from app.db.database import SessionLocal
from app.db.models import Usuario

SECRET_KEY = "chave-secreta-do-sistema-esg-2026"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60


# ============================================================
# PASSWORD HASH
# ============================================================

pwd_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto"
)


# ============================================================
# ROUTER
# ============================================================

router = APIRouter(
    prefix="/auth",
    tags=["Autenticação"]
)


# ============================================================
# BANCO
# ============================================================

def get_db():
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()


# ============================================================
# SENHAS
# ============================================================

def verificar_senha(senha_plana: str, senha_hash: str) -> bool:
    return pwd_context.verify(
        senha_plana,
        senha_hash
    )


def obter_hash_senha(senha: str) -> str:
    return pwd_context.hash(senha)


# ============================================================
# JWT
# ============================================================

def criar_token_acesso(
    dados: dict,
    tempo_expiracao: Optional[timedelta] = None
):
    para_codificar = dados.copy()

    expiracao = datetime.utcnow() + (
        tempo_expiracao
        or timedelta(minutes=15)
    )

    para_codificar.update({
        "exp": expiracao
    })

    return jwt.encode(
        para_codificar,
        SECRET_KEY,
        algorithm=ALGORITHM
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
    termos: Optional[str] = Form(None),
    db: Session = Depends(get_db)
):
    """
    Cria uma nova conta de usuário.

    Usuários registrados publicamente recebem
    automaticamente o perfil Analista.
    """

    # --------------------------------------------------------
    # Validação da senha
    # --------------------------------------------------------

    if senha != confirmar_senha:
        return RedirectResponse(
            url="/registro_de_conta?erro=As%20senhas%20não%20coincidem.",
            status_code=303
        )

    if len(senha) < 6:
        return RedirectResponse(
            url="/registro_de_conta?erro=A%20senha%20deve%20possuir%20pelo%20menos%206%20caracteres.",
            status_code=303
        )

    # --------------------------------------------------------
    # Validação dos termos
    # --------------------------------------------------------

    if not termos:
        return RedirectResponse(
            url="/registro_de_conta?erro=Você%20precisa%20aceitar%20os%20termos%20de%20uso.",
            status_code=303
        )

    # --------------------------------------------------------
    # Verifica se o e-mail já existe
    # --------------------------------------------------------

    email_normalizado = email.strip().lower()

    usuario_existente = db.execute(
        select(Usuario).where(
            Usuario.email == email_normalizado
        )
    ).scalar_one_or_none()

    if usuario_existente:
        return RedirectResponse(
            url="/registro_de_conta?erro=Este%20e-mail%20já%20está%20cadastrado.",
            status_code=303
        )

    # --------------------------------------------------------
    # Cria usuário
    # --------------------------------------------------------

    novo_usuario = Usuario(
        nome=nome.strip(),
        email=email_normalizado,
        senha_hash=obter_hash_senha(senha),
        perfil="Analista",
        ativo=True,
        data_criacao=datetime.now(timezone.utc),
        data_modificacao=datetime.now(timezone.utc)
    )

    db.add(novo_usuario)
    db.commit()
    db.refresh(novo_usuario)

    # --------------------------------------------------------
    # Cadastro concluído
    # --------------------------------------------------------

    return RedirectResponse(
        url="/login?sucesso=Conta%20criada%20com%20sucesso!%20Faça%20login%20para%20continuar.",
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
    """
    Realiza login usando e-mail e senha.
    """

    email_normalizado = email.strip().lower()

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
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="E-mail ou senha incorretos."
        )

    # --------------------------------------------------------
    # Verifica usuário ativo
    # --------------------------------------------------------

    if not usuario.ativo:
        raise HTTPException(
            status_code=400,
            detail="Usuário inativo."
        )

    # --------------------------------------------------------
    # Atualiza último acesso
    # --------------------------------------------------------

    usuario.ultimo_acesso = datetime.utcnow()

    db.commit()

    # --------------------------------------------------------
    # Salva usuário na sessão
    # --------------------------------------------------------

    request.session["usuario_id"] = usuario.id

    # --------------------------------------------------------
    # Cria JWT
    # --------------------------------------------------------

    tempo_token = timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES
    )

    token = criar_token_acesso(
        dados={
            "sub": usuario.email
        },
        tempo_expiracao=tempo_token
    )

    # --------------------------------------------------------
    # Redireciona para dashboard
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
    """
    Obtém o usuário atualmente autenticado
    através da sessão.
    """

    usuario_id = request.session.get("usuario_id")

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


# ============================================================
# LOGOUT
# ============================================================

@router.post("/logout")
def logout(request: Request):

    request.session.clear()

    return RedirectResponse(
        url="/",
        status_code=303
    )

# ============================================================
# CONSULTAR USUÁRIOS
# ============================================================

@router.get("/usuarios")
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
            "data_criacao": usuario.data_criacao,
            "data_modificacao": usuario.data_modificacao,
            "ultimo_acesso": usuario.ultimo_acesso
        }
        for usuario in usuarios
    ]