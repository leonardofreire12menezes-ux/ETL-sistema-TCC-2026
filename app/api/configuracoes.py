import hashlib
import json
import logging
import re
import secrets

from datetime import datetime, timezone
from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
)
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    field_validator,
)
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.auth import (
    administrador_obrigatorio,
    get_db,
    pwd_context,
)
from app.db import models
from app.db.models import (
    Emissao,
    Empresa,
    Relatorio,
    Setor,
    Usuario,
)


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/dashboard/configuracoes",
    tags=["Configurações administrativas"],
    dependencies=[Depends(administrador_obrigatorio)],
)

STATUS_BLOQUEADOS = {
    "fila",
    "na_fila",
    "em_fila",
    "pendente",
    "iniciado",
    "processando",
    "em_processamento",
    "queued",
    "running",
    "processing",
}


class Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PerfilEntrada(Entrada):
    nome: str = Field(min_length=1, max_length=250)
    email: str = Field(min_length=3, max_length=255)
    senha_atual: str = Field(min_length=1, max_length=1024)

    @field_validator("nome")
    @classmethod
    def validar_nome(cls, valor: str):
        valor = valor.strip()

        if not valor:
            raise ValueError("Informe o nome.")

        return valor

    @field_validator("email")
    @classmethod
    def validar_email(cls, valor: str):
        valor = valor.strip().lower()

        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", valor):
            raise ValueError("Informe um e-mail válido.")

        return valor


class SenhaEntrada(Entrada):
    senha_atual: str = Field(min_length=1, max_length=1024)
    nova_senha: str = Field(min_length=8, max_length=72)
    confirmar_senha: str = Field(min_length=8, max_length=72)

    @field_validator("nova_senha", "confirmar_senha")
    @classmethod
    def validar_tamanho_senha(cls, valor: str):
        if len(valor.encode("utf-8")) > 72:
            raise ValueError(
                "A senha pode ter no máximo 72 bytes em UTF-8."
            )

        return valor


class AcessoEntrada(Entrada):
    perfil: Literal["Analista", "Auditor", "Administrador"]
    ativo: StrictBool


class ExcluirUsuarioEntrada(Entrada):
    confirmacao: str = Field(min_length=1, max_length=100)


class ExcluirRelatorioEntrada(Entrada):
    confirmacao: str = Field(min_length=1, max_length=100)
    versao: str = Field(pattern=r"^[a-f0-9]{64}$")


class SetorEmpresa(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id_setor: int = Field(gt=0)

def agora():
    return datetime.now(timezone.utc)


def iso(valor):
    return valor.isoformat() if valor else None


def usuario_publico(usuario):
    return {
        "id": str(usuario.id),
        "nome": usuario.nome,
        "email": usuario.email,
        "perfil": usuario.perfil,
        "ativo": usuario.ativo,
        "email_verificado": getattr(
            usuario, "email_verificado", None
        ),
        "data_criacao": iso(
            getattr(usuario, "data_criacao", None)
        ),
        "ultimo_acesso": iso(
            getattr(usuario, "ultimo_acesso", None)
        ),
    }


def atualizar_sessao(request: Request, usuario):
    request.session.update(
        usuario_id=usuario.id,
        usuario_nome=usuario.nome,
        usuario_email=usuario.email,
        usuario_perfil=usuario.perfil,
    )


def validar_csrf(request: Request):
    esperado = request.session.get("config_csrf")
    recebido = request.headers.get("X-CSRF-Token", "")

    if (
        not isinstance(esperado, str)
        or not esperado
        or not secrets.compare_digest(
            esperado.encode("utf-8"),
            recebido.encode("utf-8"),
        )
    ):
        raise HTTPException(
            status_code=403,
            detail="Sessão de edição inválida. Atualize a página.",
        )


def verificar_senha(usuario, senha: str):
    try:
        valida = pwd_context.verify(senha, usuario.senha_hash)
    except (ValueError, TypeError):
        valida = False

    if not valida:
        raise HTTPException(
            status_code=400,
            detail="Senha atual incorreta.",
        )


def salvar(db: Session):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()

        raise HTTPException(
            status_code=409,
            detail=(
                "Há conflito com dados existentes. "
                "Nenhuma alteração foi salva."
            ),
        )


def bloquear_administradores(db: Session, usuario):
    db.scalars(
        select(Usuario)
        .where(
            Usuario.perfil == "Administrador",
            Usuario.ativo.is_(True),
        )
        .order_by(Usuario.id)
        .with_for_update()
    ).all()

    ator = db.scalar(
        select(Usuario)
        .where(Usuario.id == usuario.id)
        .execution_options(populate_existing=True)
    )

    if (
        ator is None
        or not ator.ativo
        or ator.perfil != "Administrador"
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                "Seu acesso administrativo foi alterado. "
                "Entre novamente."
            ),
        )

    return ator


def buscar_usuario_bloqueado(db: Session, usuario_id: int):
    alvo = db.scalar(
        select(Usuario)
        .where(Usuario.id == usuario_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if alvo is None:
        raise HTTPException(
            status_code=404,
            detail="Usuário não encontrado.",
        )

    return alvo


def verificar_outro_administrador(db: Session, alvo):
    if not alvo.ativo or alvo.perfil != "Administrador":
        return

    outros = db.scalar(
        select(func.count())
        .select_from(Usuario)
        .where(
            Usuario.id != alvo.id,
            Usuario.perfil == "Administrador",
            Usuario.ativo.is_(True),
        )
    )

    if not outros:
        raise HTTPException(
            status_code=409,
            detail="Mantenha pelo menos um administrador ativo.",
        )

@router.get("/sessao")
def obter_sessao(
    request: Request,
    response: Response,
    usuario: Usuario = Depends(administrador_obrigatorio),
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
    }


@router.get("/resumo")
def obter_resumo(db: Session = Depends(get_db)):
    usuarios = db.scalar(
        select(func.count()).select_from(Usuario)
    )

    ativos = db.scalar(
        select(func.count())
        .select_from(Usuario)
        .where(Usuario.ativo.is_(True))
    )

    administradores = db.scalar(
        select(func.count())
        .select_from(Usuario)
        .where(
            Usuario.ativo.is_(True),
            Usuario.perfil == "Administrador",
        )
    )

    relatorios = db.scalar(
        select(func.count()).select_from(Relatorio)
    )

    return {
        "usuarios": usuarios or 0,
        "ativos": ativos or 0,
        "administradores": administradores or 0,
        "relatorios": relatorios or 0,
    }


@router.put("/perfil", dependencies=[Depends(validar_csrf)])
def atualizar_perfil(
    dados: PerfilEntrada,
    request: Request,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(administrador_obrigatorio),
):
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

        for atributo, valor in campos.items():
            if hasattr(usuario, atributo):
                setattr(usuario, atributo, valor)

    salvar(db)
    atualizar_sessao(request, usuario)

    logger.info(
        "config_perfil_atualizado usuario=%s",
        usuario.id,
    )

    return {
        "mensagem": "Perfil atualizado com sucesso.",
        "usuario": usuario_publico(usuario),
    }


@router.put("/senha", dependencies=[Depends(validar_csrf)])
def atualizar_senha(
    dados: SenhaEntrada,
    request: Request,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(administrador_obrigatorio),
):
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

    logger.info(
        "config_senha_atualizada usuario=%s",
        usuario.id,
    )

    return {
        "mensagem": "Senha alterada com sucesso.",
        "csrf_token": token,
    }


@router.get("/usuarios")
def listar_usuarios(
    q: str = Query("", max_length=100),
    pagina: int = Query(1, ge=1),
    tamanho: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
):
    consulta = select(Usuario)

    if q.strip():
        busca = q.strip().lower()

        consulta = consulta.where(
            or_(
                func.lower(Usuario.nome).contains(
                    busca, autoescape=True
                ),
                func.lower(Usuario.email).contains(
                    busca, autoescape=True
                ),
            )
        )

    total = db.scalar(
        select(func.count()).select_from(consulta.subquery())
    )

    usuarios = db.scalars(
        consulta
        .order_by(Usuario.nome, Usuario.id)
        .offset((pagina - 1) * tamanho)
        .limit(tamanho)
    ).all()

    return {
        "itens": [usuario_publico(u) for u in usuarios],
        "total": total or 0,
        "pagina": pagina,
        "tamanho": tamanho,
    }


@router.patch(
    "/usuarios/{usuario_id}",
    dependencies=[Depends(validar_csrf)],
)
def alterar_acesso(
    dados: AcessoEntrada,
    usuario_id: int = Path(ge=1),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(administrador_obrigatorio),
):
    ator = bloquear_administradores(db, usuario)
    alvo = buscar_usuario_bloqueado(db, usuario_id)

    if alvo.id == ator.id:
        raise HTTPException(
            status_code=409,
            detail=(
                "Use Minha conta para alterar seus dados pessoais."
            ),
        )

    if not dados.ativo or dados.perfil != "Administrador":
        verificar_outro_administrador(db, alvo)

    alvo.perfil = dados.perfil
    alvo.ativo = dados.ativo
    alvo.data_modificacao = agora()

    salvar(db)

    logger.info(
        "config_acesso_alterado administrador=%s usuario=%s",
        ator.id,
        alvo.id,
    )

    return {
        "mensagem": "Acesso atualizado com sucesso.",
        "usuario": usuario_publico(alvo),
    }


@router.delete(
    "/usuarios/{usuario_id}",
    dependencies=[Depends(validar_csrf)],
)
def excluir_usuario(
    dados: ExcluirUsuarioEntrada,
    usuario_id: int = Path(ge=1),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(administrador_obrigatorio),
):
    ator = bloquear_administradores(db, usuario)
    alvo = buscar_usuario_bloqueado(db, usuario_id)

    if alvo.id == ator.id:
        raise HTTPException(
            status_code=409,
            detail="Você não pode excluir a própria conta.",
        )

    verificar_outro_administrador(db, alvo)

    if dados.confirmacao != f"EXCLUIR USUARIO {alvo.id}":
        raise HTTPException(
            status_code=400,
            detail="Digite a confirmação exatamente como exibida.",
        )

    id_excluido = alvo.id
    id_administrador = ator.id

    try:
        db.execute(
            delete(Usuario)
            .where(Usuario.id == id_excluido)
            .execution_options(synchronize_session=False)
        )
        db.commit()

    except IntegrityError:
        db.rollback()

        raise HTTPException(
            status_code=409,
            detail=(
                "Este usuário possui registros vinculados que "
                "impedem a exclusão. Você pode desativar o acesso."
            ),
        )

    logger.info(
        "config_usuario_excluido administrador=%s usuario=%s",
        id_administrador,
        id_excluido,
    )

    return {
        "mensagem": "Usuário excluído com sucesso.",
        "id": str(id_excluido),
    }


# ============================================================
# RELATÓRIOS
# ============================================================

@router.get("/relatorios")
def listar_relatorios(
    q: str = Query("", max_length=100),
    pagina: int = Query(1, ge=1),
    tamanho: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
):
    consulta = (
        select(Relatorio, Empresa.razao_social)
        .outerjoin(
            Empresa,
            Empresa.id == Relatorio.id_empresa,
        )
    )

    if q.strip():
        busca = q.strip().lower()

        consulta = consulta.where(
            or_(
                func.lower(Relatorio.nome_arquivo).contains(
                    busca, autoescape=True
                ),
                func.lower(Empresa.razao_social).contains(
                    busca, autoescape=True
                ),
            )
        )

    total = db.scalar(
        select(func.count()).select_from(consulta.subquery())
    )

    registros = db.execute(
        consulta
        .order_by(
            Relatorio.data_upload.desc().nullslast(),
            Relatorio.id.desc(),
        )
        .offset((pagina - 1) * tamanho)
        .limit(tamanho)
    ).all()

    itens = [
        {
            "id": str(relatorio.id),
            "empresa": empresa or "Não informado",
            "nome_arquivo": relatorio.nome_arquivo,
            "ano_referencia": relatorio.ano_referencia,
            "status_processamento": relatorio.status_processamento,
            "data_upload": iso(relatorio.data_upload),
        }
        for relatorio, empresa in registros
    ]

    return {
        "itens": itens,
        "total": total or 0,
        "pagina": pagina,
        "tamanho": tamanho,
    }


def filtros_vinculados(relatorio_id: int):
    ids_emissoes = select(Emissao.id).where(
        Emissao.id_relatorio == relatorio_id
    )

    filtros = []

    # Registros dependentes devem ser excluídos antes das emissões.
    for nome, chave in [
        ("Alerta", "alertas"),
        ("Linhagem", "linhagens"),
    ]:
        modelo = getattr(models, nome, None)

        if modelo is not None and hasattr(modelo, "id_emissao"):
            filtros.append(
                (
                    chave,
                    modelo,
                    modelo.id_emissao.in_(ids_emissoes),
                )
            )

    log_etl = getattr(models, "LogETL", None)

    if log_etl is not None and hasattr(log_etl, "id_relatorio"):
        filtros.append(
            (
                "logs_etl",
                log_etl,
                log_etl.id_relatorio == relatorio_id,
            )
        )

    filtros.append(
        (
            "emissoes",
            Emissao,
            Emissao.id_relatorio == relatorio_id,
        )
    )

    return filtros


def conferir_processamento(db: Session, relatorio):
    status = (
        str(relatorio.status_processamento or "")
        .strip()
        .lower()
        .replace(" ", "_")
    )

    if status in STATUS_BLOQUEADOS:
        raise HTTPException(
            status_code=409,
            detail=(
                "Relatório na fila ou em processamento. "
                "Aguarde o término."
            ),
        )

    log_etl = getattr(models, "LogETL", None)

    if (
        log_etl is not None
        and hasattr(log_etl, "id_relatorio")
        and hasattr(log_etl, "fim")
        and hasattr(log_etl, "status")
    ):
        em_andamento = db.scalar(
            select(log_etl.id)
            .where(
                log_etl.id_relatorio == relatorio.id,
                log_etl.fim.is_(None),
                func.lower(log_etl.status).in_(
                    [
                        "iniciado",
                        "processando",
                        "em_processamento",
                        "running",
                    ]
                ),
            )
            .limit(1)
        )

        if em_andamento is not None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Existe um processamento em andamento "
                    "para este relatório."
                ),
            )


def impacto_exclusao(db: Session, relatorio):
    contagens = {
        "emissoes": 0,
        "linhagens": 0,
        "alertas": 0,
        "logs_etl": 0,
    }

    marcas = {}

    for chave, modelo, condicao in filtros_vinculados(relatorio.id):
        quantidade, ultimo_id = db.execute(
            select(
                func.count(),
                func.max(modelo.id),
            )
            .select_from(modelo)
            .where(condicao)
        ).one()

        contagens[chave] = quantidade
        marcas[chave] = [
            quantidade,
            str(ultimo_id) if ultimo_id is not None else None,
        ]

    conteudo = {
        "id": str(relatorio.id),
        "nome": relatorio.nome_arquivo,
        "hash": relatorio.hash_md5,
        "status": relatorio.status_processamento,
        "modificado": iso(
            getattr(relatorio, "data_modificacao", None)
        ),
        "marcas": marcas,
    }

    versao = hashlib.sha256(
        json.dumps(
            conteudo,
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()

    return {
        "id": str(relatorio.id),
        "nome_arquivo": relatorio.nome_arquivo,
        "contagens": contagens,
        "versao": versao,
        "confirmacao": f"EXCLUIR {relatorio.id}",
        "pdf_fisico_preservado": True,
    }


@router.get("/relatorios/{relatorio_id}/exclusao")
def previa_exclusao_relatorio(
    relatorio_id: int = Path(ge=1),
    db: Session = Depends(get_db),
):
    relatorio = db.get(Relatorio, relatorio_id)

    if relatorio is None:
        raise HTTPException(
            status_code=404,
            detail="Relatório não encontrado.",
        )

    conferir_processamento(db, relatorio)

    return impacto_exclusao(db, relatorio)


@router.delete(
    "/relatorios/{relatorio_id}",
    dependencies=[Depends(validar_csrf)],
)
def excluir_relatorio(
    dados: ExcluirRelatorioEntrada,
    relatorio_id: int = Path(ge=1),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(administrador_obrigatorio),
):
    relatorio = db.scalar(
        select(Relatorio)
        .where(Relatorio.id == relatorio_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if relatorio is None:
        raise HTTPException(
            status_code=404,
            detail="Relatório não encontrado.",
        )

    conferir_processamento(db, relatorio)

    db.scalars(
        select(Emissao.id)
        .where(Emissao.id_relatorio == relatorio_id)
        .order_by(Emissao.id)
        .with_for_update()
    ).all()

    atual = impacto_exclusao(db, relatorio)

    if dados.confirmacao != atual["confirmacao"]:
        raise HTTPException(
            status_code=400,
            detail="Digite a confirmação exatamente como exibida.",
        )

    if not secrets.compare_digest(
        dados.versao,
        atual["versao"],
    ):
        raise HTTPException(
            status_code=409,
            detail=(
                "O relatório mudou. Feche a confirmação "
                "e consulte a exclusão novamente."
            ),
        )

    # Guardados antes da exclusão e do commit.
    id_administrador = usuario.id
    id_empresa = relatorio.id_empresa

    try:
        # 1. Exclui alertas, linhagens, logs e emissões.
        for _, modelo, condicao in filtros_vinculados(relatorio_id):
            db.execute(
                delete(modelo)
                .where(condicao)
                .execution_options(synchronize_session=False)
            )

        # 2. Exclui o relatório.
        db.execute(
            delete(Relatorio)
            .where(Relatorio.id == relatorio_id)
            .execution_options(synchronize_session=False)
        )

        # 3. Exclui a empresa somente se não restar outro relatório.
        possui_relatorios = (
            select(Relatorio.id)
            .where(Relatorio.id_empresa == Empresa.id)
            .exists()
        )

        resultado_empresa = db.execute(
            delete(Empresa)
            .where(
                Empresa.id == id_empresa,
                ~possui_relatorios,
            )
            .execution_options(synchronize_session=False)
        )

        empresa_excluida = resultado_empresa.rowcount == 1

        # Todas as exclusões são confirmadas juntas.
        db.commit()

    except IntegrityError:
        db.rollback()

        raise HTTPException(
            status_code=409,
            detail=(
                "Existem outros vínculos no banco que impedem "
                "a exclusão. Nenhum registro foi excluído."
            ),
        )

    logger.info(
        "config_relatorio_excluido administrador=%s relatorio=%s",
        id_administrador,
        relatorio_id,
    )

    return {
        "mensagem": (
            "Relatório e dados vinculados excluídos do sistema. "
            "PDF físico preservado."
        ),
        "empresa_excluida": empresa_excluida,
        "excluidos": {
            **atual["contagens"],
            "empresas": int(empresa_excluida),
        },
        "pdf_fisico_preservado": True,
    }

@router.put(
    "/empresas/{empresa_id}/setor",
    dependencies=[Depends(validar_csrf)],
)
def alterar_setor_empresa(
    dados: SetorEmpresa,
    empresa_id: int = Path(gt=0),
    db: Session = Depends(get_db),
):
    empresa = db.get(Empresa, empresa_id)

    if empresa is None:
        raise HTTPException(
            status_code=404,
            detail="Empresa não encontrada.",
        )

    setor = db.get(Setor, dados.id_setor)

    if setor is None:
        raise HTTPException(
            status_code=404,
            detail="Setor não encontrado.",
        )

    empresa.id_setor = setor.id
    empresa.data_modificacao = agora()

    salvar(db)

    return {
        "id": empresa.id,
        "setor": setor.nome,
    }