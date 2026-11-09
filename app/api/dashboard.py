import re
import unicodedata
import uuid
import logging

from datetime import datetime, timezone
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
    Form,
    UploadFile,
    File,
    BackgroundTasks,
)
from fastapi.responses import RedirectResponse

from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func

from passlib.context import CryptContext

from app.db.database import SessionLocal
from app.db.models import Empresa, Escopo, Emissao, Relatorio, Usuario, Setor
from app.etl.extract import extrair_pdf
from app.etl.transform import transformar_documento
from app.etl.load import executar_carga

from app.services.notificacoes import (
    agendar_notificacoes,
    enviar_notificacao,
)


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])
auth_router = APIRouter(tags=["Autenticação"])
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

MAX_TAMANHO_PDF = 100 * 1024 * 1024


def get_db():
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()


def get_usuario_atual(
    request: Request,
    db: Session = Depends(get_db),
):
    usuario_id = request.session.get("usuario_id")

    if not usuario_id:
        return None

    usuario = (
        db.query(Usuario)
        .filter(Usuario.id == usuario_id)
        .first()
    )

    if not usuario or not usuario.ativo:
        request.session.clear()
        return None

    return usuario


def usuario_obrigatorio(
    usuario: Usuario = Depends(get_usuario_atual),
):
    if not usuario:
        raise HTTPException(
            status_code=401,
            detail="Usuário não autenticado",
        )

    return usuario


def administrador_obrigatorio(
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    if usuario.perfil != "Administrador":
        raise HTTPException(
            status_code=403,
            detail="Acesso permitido apenas para administradores",
        )

    return usuario


def permissao_upload(
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    return usuario


@auth_router.post("/login")
def login(
    request: Request,
    email: str = Form(...),
    senha: str = Form(...),
    db: Session = Depends(get_db),
):
    email = email.strip().lower()

    usuario = (
        db.query(Usuario)
        .filter(Usuario.email == email)
        .first()
    )

    if not usuario:
        return RedirectResponse(
            "/login?erro=credenciais",
            status_code=303,
        )

    if not usuario.ativo:
        return RedirectResponse(
            "/login?erro=conta_inativa",
            status_code=303,
        )

    try:
        senha_valida = pwd_context.verify(
            senha,
            usuario.senha_hash,
        )
    except Exception:
        senha_valida = False

    if not senha_valida:
        return RedirectResponse(
            "/login?erro=credenciais",
            status_code=303,
        )

    request.session.clear()
    request.session["usuario_id"] = usuario.id
    request.session["usuario_nome"] = usuario.nome
    request.session["usuario_perfil"] = usuario.perfil

    usuario.ultimo_acesso = datetime.now(timezone.utc)

    db.commit()

    return RedirectResponse("/", status_code=303)


@auth_router.post("/registrar")
def registrar(
    request: Request,
    nome: str = Form(...),
    email: str = Form(...),
    senha: str = Form(...),
    confirmar_senha: str = Form(...),
    termos: str | None = Form(None),
    db: Session = Depends(get_db),
):
    nome = nome.strip()
    email = email.strip().lower()

    if not nome:
        return RedirectResponse(
            "/registrar?erro=nome",
            status_code=303,
        )

    if not email:
        return RedirectResponse(
            "/registrar?erro=email",
            status_code=303,
        )

    if len(senha) < 8:
        return RedirectResponse(
            "/registrar?erro=senha",
            status_code=303,
        )

    if senha != confirmar_senha:
        return RedirectResponse(
            "/registrar?erro=senhas",
            status_code=303,
        )

    if not termos:
        return RedirectResponse(
            "/registrar?erro=termos",
            status_code=303,
        )

    usuario_existente = (
        db.query(Usuario)
        .filter(Usuario.email == email)
        .first()
    )

    if usuario_existente:
        return RedirectResponse(
            "/registrar?erro=email_existente",
            status_code=303,
        )

    agora = datetime.now(timezone.utc)

    usuario = Usuario(
        nome=nome,
        email=email,
        senha_hash=pwd_context.hash(senha),
        perfil="Analista",
        ativo=True,
        data_criacao=agora,
        data_modificacao=agora,
    )

    db.add(usuario)
    db.commit()
    db.refresh(usuario)

    request.session.clear()
    request.session["usuario_id"] = usuario.id
    request.session["usuario_nome"] = usuario.nome
    request.session["usuario_perfil"] = usuario.perfil

    return RedirectResponse("/", status_code=303)


@auth_router.get("/logout")
def logout(request: Request):
    request.session.clear()

    return RedirectResponse("/login", status_code=303)


@router.get("/resumo")
def resumo_dashboard(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    total_emissoes = db.query(
        func.coalesce(
            func.sum(Emissao.valor_normalizado),
            0,
        )
    ).scalar()

    escopo1 = (
        db.query(
            func.coalesce(
                func.sum(Emissao.valor_normalizado),
                0,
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
                0,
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
                0,
            )
        )
        .join(Escopo)
        .filter(Escopo.nome == "Escopo 3")
        .scalar()
    )

    return {
        "emissoes_totais": float(total_emissoes or 0),
        "escopo_1": float(escopo1 or 0),
        "escopo_2": float(escopo2 or 0),
        "escopo_3": float(escopo3 or 0),
        "empresas": db.query(Empresa).count(),
        "relatorios": db.query(Relatorio).count(),
    }


@router.get("/grafico-anual")
def grafico_anual(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    dados = (
        db.query(
            Emissao.ano_referencia,
            func.coalesce(
                func.sum(Emissao.valor_normalizado),
                0,
            ).label("total"),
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
        ],
    }


@router.get("/distribuicao-escopos")
def distribuicao_escopos(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    dados = (
        db.query(
            Escopo.nome,
            func.coalesce(
                func.sum(Emissao.valor_normalizado),
                0,
            ).label("total"),
        )
        .join(Emissao, Emissao.id_escopo == Escopo.id)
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
        ],
    }


@router.get("/empresas")
def listar_empresas(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    empresas = (
        db.query(Empresa)
        .options(joinedload(Empresa.setor))
        .order_by(Empresa.razao_social)
        .all()
    )

    resultado = []

    for empresa in empresas:
        relatorios = (
            db.query(Relatorio)
            .filter(Relatorio.id_empresa == empresa.id)
            .all()
        )

        relatorio_ids = [
            relatorio.id
            for relatorio in relatorios
        ]

        if not relatorio_ids:
            resultado.append(
                {
                    "id": empresa.id,
                    "nome": empresa.razao_social,
                    "razao_social": empresa.razao_social,
                    "cnpj": empresa.cnpj,
                    "setor": (
                        empresa.setor.nome
                        if empresa.setor
                        else "Não informado"
                    ),
                    "relatorios": 0,
                    "emissoes_totais": 0,
                    "escopo_1": 0,
                    "escopo_2": 0,
                    "escopo_3": 0,
                }
            )
            continue

        emissoes = (
            db.query(Emissao)
            .options(joinedload(Emissao.escopo))
            .filter(
                Emissao.id_relatorio.in_(relatorio_ids)
            )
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

        resultado.append(
            {
                "id": empresa.id,
                "nome": empresa.razao_social,
                "razao_social": empresa.razao_social,
                "cnpj": empresa.cnpj,
                "setor": (
                    empresa.setor.nome
                    if empresa.setor
                    else "Não informado"
                ),
                "relatorios": len(relatorios),
                "emissoes_totais": total,
                "escopo_1": escopo_1,
                "escopo_2": escopo_2,
                "escopo_3": escopo_3,
            }
        )

    return resultado


@router.get("/relatorios")
def listar_relatorios(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    relatorios = (
        db.query(Relatorio)
        .options(joinedload(Relatorio.empresa))
        .order_by(Relatorio.data_upload.desc())
        .all()
    )

    return [
        {
            "id": relatorio.id,
            "id_empresa": relatorio.id_empresa,
            "empresa": (
                relatorio.empresa.razao_social
                if relatorio.empresa
                else "Não informado"
            ),
            "nome_arquivo": relatorio.nome_arquivo,
            "tipo_relatorio": relatorio.tipo_relatorio,
            "ano_referencia": relatorio.ano_referencia,
            "data_upload": (
                relatorio.data_upload.isoformat()
                if relatorio.data_upload
                else None
            ),
            "status_processamento": relatorio.status_processamento,
            "hash_arquivo": relatorio.hash_md5,
        }
        for relatorio in relatorios
    ]


def normalizar_nome_empresa(nome: str) -> str:
    nome = unicodedata.normalize("NFKD", nome)
    nome = nome.encode("ascii", "ignore").decode("ascii")
    nome = nome.upper()

    nome = re.sub(
        r"\b(?:S\.?\s*/?\s*A\.?|LTDA\.?|LIMITADA|EIRELI|S\.?A\.?S\.?)\b",
        " ",
        nome,
    )

    return re.sub(r"[^A-Z0-9]", "", nome)


def buscar_ou_criar_empresa(
    db: Session,
    nome_empresa: str,
):
    nome_normalizado = normalizar_nome_empresa(
        nome_empresa
    )

    if not nome_normalizado or len(nome_normalizado) < 3:
        raise HTTPException(
            status_code=422,
            detail="Não foi possível identificar a razão social da empresa no PDF.",
        )

    empresas = db.query(Empresa).all()

    for empresa in empresas:
        if (
            normalizar_nome_empresa(empresa.razao_social)
            == nome_normalizado
        ):
            return empresa, False

    agora = datetime.now(timezone.utc)

    setor = (
        db.query(Setor)
        .filter(Setor.nome == "Não informado")
        .first()
    )

    if setor is None:
        setor = Setor(
            nome="Não informado",
            codigo="NAO-INFORMADO",
            descricao="Setor ainda não identificado no relatório.",
            data_criacao=agora,
            data_modificacao=agora,
        )

        db.add(setor)
        db.flush()

    empresa = Empresa(
        razao_social=nome_empresa.strip()[:250],
        id_setor=setor.id,
        cnpj=None,
        porte=None,
        pais=None,
        data_criacao=agora,
        data_modificacao=agora,
    )

    db.add(empresa)
    db.flush()

    return empresa, True


@router.post("/relatorios/upload")
async def upload_relatorio(
    background_tasks: BackgroundTasks,
    arquivo: UploadFile = File(...),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(permissao_upload),
):
    tamanho_maximo = MAX_TAMANHO_PDF

    nome_original = (
        (arquivo.filename or "")
        .replace("\\", "/")
        .split("/")[-1]
    )

    if not nome_original:
        raise HTTPException(
            status_code=400,
            detail="Selecione um arquivo PDF.",
        )

    if not nome_original.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="Somente arquivos PDF são permitidos.",
        )

    conteudo = await arquivo.read(tamanho_maximo + 1)

    if not conteudo:
        raise HTTPException(
            status_code=400,
            detail="O arquivo enviado está vazio.",
        )

    if len(conteudo) > tamanho_maximo:
        raise HTTPException(
            status_code=413,
            detail="O PDF ultrapassa o limite de 100 MB.",
        )

    if b"%PDF-" not in conteudo[:1024]:
        raise HTTPException(
            status_code=400,
            detail=(
                "O arquivo enviado não possui "
                "uma assinatura PDF válida."
            ),
        )

    pasta_upload = (
        Path(__file__).resolve().parents[2]
        / "arquivos"
        / "uploads"
    )

    pasta_upload.mkdir(
        parents=True,
        exist_ok=True,
    )

    nome_seguro = re.sub(
        r"[^\w.\- ()]",
        "_",
        nome_original,
    )

    caminho = pasta_upload / (
        f"{uuid.uuid4().hex}_{nome_seguro}"
    )

    carga_concluida = False

    try:
        caminho.write_bytes(conteudo)

        documento = extrair_pdf(caminho)
        hash_md5 = documento["hash_md5"]

        duplicado = (
            db.query(Relatorio)
            .filter(Relatorio.hash_md5 == hash_md5)
            .first()
        )

        if duplicado:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Este PDF já foi enviado "
                    "e processado anteriormente."
                ),
            )

        documento["nome_arquivo"] = nome_original
        documento["caminho_arquivo"] = str(caminho)

        documento_transformacao = {
            **documento,
            "nome_arquivo": "",
            "caminho_arquivo": "",
        }

        emissoes = transformar_documento(
            documento_transformacao
        )

        emissoes = [
            emissao
            for emissao in emissoes
            if emissao.get("escopo") in {
                "Escopo 1",
                "Escopo 2",
                "Escopo 3",
            }
            and emissao.get("ano_referencia") is not None
            and emissao.get("valor_normalizado") is not None
        ]

        if not emissoes:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Nenhuma emissão válida dos Escopos "
                    "1, 2 ou 3 foi identificada no PDF."
                ),
            )

        nome_empresa = next(
            (
                emissao.get("nome_empresa", "").strip()
                for emissao in emissoes
                if emissao.get("nome_empresa", "").strip()
            ),
            "",
        )

        if not nome_empresa:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Não foi possível identificar "
                    "a empresa no conteúdo do PDF."
                ),
            )

        empresa, empresa_criada = buscar_ou_criar_empresa(
            db,
            nome_empresa,
        )

        for emissao in emissoes:
            emissao["nome_empresa"] = empresa.razao_social
            emissao["nome_arquivo"] = nome_original
            emissao["caminho_arquivo"] = str(caminho)
            emissao["hash_md5"] = hash_md5

        db.commit()

        resultado = executar_carga(
            emissoes,
            empresa.id,
        )

        if resultado.get("status") != "sucesso":
            raise HTTPException(
                status_code=422,
                detail=(
                    "Não foi possível concluir "
                    "a carga das emissões."
                ),
            )

        relatorio = (
            db.query(Relatorio)
            .filter(Relatorio.hash_md5 == hash_md5)
            .first()
        )

        if relatorio is None:
            raise HTTPException(
                status_code=500,
                detail=(
                    "A carga foi executada, mas o relatório "
                    "não foi encontrado no banco."
                ),
            )

        relatorio.status_processamento = "concluido"
        relatorio.nome_arquivo = nome_original
        relatorio.caminho_arquivo = str(caminho)

        db.commit()

        carga_concluida = True

        try:
            notificacao = agendar_notificacoes(
                relatorio.id
            )

            for id_log in notificacao["ids"]:
                background_tasks.add_task(
                    enviar_notificacao,
                    id_log,
                )

        except Exception:
            logger.exception(
                "Falha ao agendar e-mail do relatório %s",
                relatorio.id,
            )

            notificacao = {
                "status": "erro_agendamento",
                "ids": [],
            }

        return {
            "mensagem": (
                "Relatório enviado e processado com sucesso."
            ),
            "id_relatorio": relatorio.id,
            "id_empresa": empresa.id,
            "empresa": empresa.razao_social,
            "empresa_criada": empresa_criada,
            "ano_referencia": relatorio.ano_referencia,
            "emissoes": resultado.get("emissoes", 0),
            "status": "concluido",
            "notificacao_email": notificacao,
        }

    except HTTPException:
        db.rollback()

        if not carga_concluida:
            caminho.unlink(missing_ok=True)

        raise

    except Exception:
        db.rollback()

        if not carga_concluida:
            caminho.unlink(missing_ok=True)

        raise HTTPException(
            status_code=500,
            detail=(
                "Ocorreu um erro durante o processamento "
                "do PDF. Verifique o terminal da API."
            ),
        )


@router.get("/emissoes")
def listar_emissoes(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    emissoes = (
        db.query(Emissao)
        .options(
            joinedload(Emissao.escopo),
            joinedload(Emissao.relatorio).joinedload(
                Relatorio.empresa
            ),
        )
        .order_by(
            Emissao.ano_referencia.desc(),
            Emissao.id.desc(),
        )
        .all()
    )

    resultado = []

    for emissao in emissoes:
        empresa = (
            emissao.relatorio.empresa
            if emissao.relatorio
            else None
        )

        resultado.append(
            {
                "id": emissao.id,
                "id_relatorio": emissao.id_relatorio,
                "id_empresa": (
                    emissao.relatorio.id_empresa
                    if emissao.relatorio
                    else None
                ),
                "empresa": (
                    empresa.razao_social
                    if empresa
                    else "Não informado"
                ),
                "id_escopo": emissao.id_escopo,
                "escopo": (
                    emissao.escopo.nome
                    if emissao.escopo
                    else "Não informado"
                ),
                "ano_referencia": emissao.ano_referencia,
                "categoria": emissao.categoria,
                "valor_original": float(
                    emissao.valor_original or 0
                ),
                "unidade_original": emissao.unidade_original,
                "valor_normalizado": float(
                    emissao.valor_normalizado or 0
                ),
                "unidade_normalizada": emissao.unidade_normalizada,
                "status_validacao": emissao.status_validacao,
            }
        )

    return resultado


@router.get("/anos")
def listar_anos(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    dados = (
        db.query(Emissao.ano_referencia)
        .filter(Emissao.ano_referencia.isnot(None))
        .distinct()
        .order_by(Emissao.ano_referencia.desc())
        .all()
    )

    return {
        "anos": [
            registro.ano_referencia
            for registro in dados
        ]
    }


@router.get("/analytics/empresas")
def analytics_empresas(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    dados = (
        db.query(
            Empresa.id,
            Empresa.razao_social,
            func.coalesce(
                func.sum(Emissao.valor_normalizado),
                0,
            ).label("total"),
        )
        .join(
            Relatorio,
            Relatorio.id_empresa == Empresa.id,
        )
        .join(
            Emissao,
            Emissao.id_relatorio == Relatorio.id,
        )
        .group_by(
            Empresa.id,
            Empresa.razao_social,
        )
        .order_by(
            func.sum(Emissao.valor_normalizado).desc()
        )
        .all()
    )

    return [
        {
            "id": registro.id,
            "empresa": registro.razao_social,
            "total": float(registro.total or 0),
        }
        for registro in dados
    ]


@router.get("/analytics/evolucao-empresas")
def analytics_evolucao_empresas(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    dados = (
        db.query(
            Empresa.id,
            Empresa.razao_social,
            Emissao.ano_referencia,
            func.coalesce(
                func.sum(Emissao.valor_normalizado),
                0,
            ).label("total"),
        )
        .join(
            Relatorio,
            Relatorio.id_empresa == Empresa.id,
        )
        .join(
            Emissao,
            Emissao.id_relatorio == Relatorio.id,
        )
        .group_by(
            Empresa.id,
            Empresa.razao_social,
            Emissao.ano_referencia,
        )
        .order_by(
            Empresa.razao_social,
            Emissao.ano_referencia,
        )
        .all()
    )

    return [
        {
            "id_empresa": registro.id,
            "empresa": registro.razao_social,
            "ano": registro.ano_referencia,
            "total": float(registro.total or 0),
        }
        for registro in dados
    ]


@router.get("/analytics/escopos")
def analytics_escopos(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    dados = (
        db.query(
            Escopo.id,
            Escopo.nome,
            Emissao.ano_referencia,
            func.coalesce(
                func.sum(Emissao.valor_normalizado),
                0,
            ).label("total"),
        )
        .join(
            Emissao,
            Emissao.id_escopo == Escopo.id,
        )
        .group_by(
            Escopo.id,
            Escopo.nome,
            Emissao.ano_referencia,
        )
        .order_by(
            Emissao.ano_referencia,
            Escopo.nome,
        )
        .all()
    )

    return [
        {
            "id_escopo": registro.id,
            "escopo": registro.nome,
            "ano": registro.ano_referencia,
            "total": float(registro.total or 0),
        }
        for registro in dados
    ]