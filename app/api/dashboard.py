import hashlib
import os
import re
import unicodedata
import uuid
import logging

from datetime import datetime, timezone
from pathlib import Path


from fastapi import APIRouter, Depends, HTTPException, Request, Form, UploadFile, File, BackgroundTasks, Query
from fastapi.responses import RedirectResponse

from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func

from passlib.context import CryptContext

from app.db.database import SessionLocal
from app.db.models import Alerta, Empresa, Escopo, Emissao, Relatorio, Usuario, Setor
from app.etl.extract import extrair_pdf
from app.etl.transform import transformar_documento
from app.etl.load import executar_carga

from app.services.alertas import gerar_alertas
from app.services.consolidacao import consolidar
from app.services.exportacao import responder_tabela
from app.services.painel_publico import nome_relatorio
from app.services.notificacoes import (
    agendar_notificacoes,
    enviar_notificacao,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])
auth_router = APIRouter(tags=["Autenticação"])
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

MODO_TESTE_UPLOAD = os.getenv("MODO_TESTE_UPLOAD", "false").lower() == "true"
MAX_TAMANHO_PDF = 100 * 1024 * 1024


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_usuario_atual(request: Request, db: Session = Depends(get_db)):
    usuario_id = request.session.get("usuario_id")

    if not usuario_id:
        return None

    usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()

    if not usuario or not usuario.ativo:
        request.session.clear()
        return None

    return usuario


def usuario_obrigatorio(usuario: Usuario = Depends(get_usuario_atual)):
    if not usuario:
        raise HTTPException(status_code=401, detail="Usuário não autenticado")
    return usuario


def administrador_obrigatorio(usuario: Usuario = Depends(usuario_obrigatorio)):
    if usuario.perfil != "Administrador":
        raise HTTPException(
            status_code=403,
            detail="Acesso permitido apenas para administradores",
        )
    return usuario


def permissao_upload(usuario: Usuario = Depends(usuario_obrigatorio)):
    if MODO_TESTE_UPLOAD:
        return usuario

    if usuario.perfil != "Administrador":
        raise HTTPException(
            status_code=403,
            detail="Acesso permitido apenas para administradores",
        )

    return usuario


@auth_router.post("/login")
def login(
    request: Request,
    email: str = Form(...),
    senha: str = Form(...),
    db: Session = Depends(get_db),
):
    email = email.strip().lower()
    usuario = db.query(Usuario).filter(Usuario.email == email).first()

    if not usuario:
        return RedirectResponse("/login?erro=credenciais", status_code=303)

    if not usuario.ativo:
        return RedirectResponse("/login?erro=conta_inativa", status_code=303)

    try:
        senha_valida = pwd_context.verify(senha, usuario.senha_hash)
    except Exception:
        senha_valida = False

    if not senha_valida:
        return RedirectResponse("/login?erro=credenciais", status_code=303)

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
        return RedirectResponse("/registrar?erro=nome", status_code=303)

    if not email:
        return RedirectResponse("/registrar?erro=email", status_code=303)

    if len(senha) < 8:
        return RedirectResponse("/registrar?erro=senha", status_code=303)

    if senha != confirmar_senha:
        return RedirectResponse("/registrar?erro=senhas", status_code=303)

    if not termos:
        return RedirectResponse("/registrar?erro=termos", status_code=303)

    usuario_existente = db.query(Usuario).filter(Usuario.email == email).first()

    if usuario_existente:
        return RedirectResponse("/registrar?erro=email_existente", status_code=303)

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
    # Visão consolidada: um valor por empresa, escopo e ano (sem dupla contagem
    # de abordagens, parcelas ou anos repetidos em relatórios diferentes).
    linhas, _ = consolidar(db)
    por_escopo = {"Escopo 1": 0.0, "Escopo 2": 0.0, "Escopo 3": 0.0}
    for linha in linhas:
        por_escopo[linha["escopo"]] = por_escopo.get(linha["escopo"], 0.0) + linha["valor"]

    return {
        "emissoes_totais": sum(por_escopo.values()),
        "escopo_1": por_escopo["Escopo 1"],
        "escopo_2": por_escopo["Escopo 2"],
        "escopo_3": por_escopo["Escopo 3"],
        "empresas": db.query(Empresa).count(),
        "relatorios": db.query(Relatorio).count(),
    }


@router.get("/grafico-anual")
def grafico_anual(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    linhas, _ = consolidar(db)
    por_ano = {}
    for linha in linhas:
        por_ano[linha["ano"]] = por_ano.get(linha["ano"], 0.0) + linha["valor"]
    anos = sorted(por_ano)
    return {"labels": anos, "valores": [por_ano[ano] for ano in anos]}


@router.get("/distribuicao-escopos")
def distribuicao_escopos(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    linhas, _ = consolidar(db)
    por_escopo = {}
    for linha in linhas:
        por_escopo[linha["escopo"]] = por_escopo.get(linha["escopo"], 0.0) + linha["valor"]
    nomes = sorted(por_escopo)
    return {"labels": nomes, "valores": [por_escopo[nome] for nome in nomes]}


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
    linhas, _ = consolidar(db)
    somas = {}
    for linha in linhas:
        dados = somas.setdefault(linha["id_empresa"], {"Escopo 1": 0.0, "Escopo 2": 0.0, "Escopo 3": 0.0})
        dados[linha["escopo"]] = dados.get(linha["escopo"], 0.0) + linha["valor"]

    contagem = dict(
        db.query(Relatorio.id_empresa, func.count(Relatorio.id))
        .group_by(Relatorio.id_empresa)
        .all()
    )

    resultado = []
    for empresa in empresas:
        dados = somas.get(empresa.id, {"Escopo 1": 0.0, "Escopo 2": 0.0, "Escopo 3": 0.0})
        resultado.append(
            {
                "id": empresa.id,
                "nome": empresa.razao_social,
                "razao_social": empresa.razao_social,
                "cnpj": empresa.cnpj,
                "setor": empresa.setor.nome if empresa.setor else "Não informado",
                "relatorios": contagem.get(empresa.id, 0),
                "emissoes_totais": sum(dados.values()),
                "escopo_1": dados["Escopo 1"],
                "escopo_2": dados["Escopo 2"],
                "escopo_3": dados["Escopo 3"],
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
                relatorio.empresa.razao_social if relatorio.empresa else "Não informado"
            ),
            "nome_arquivo": relatorio.nome_arquivo,
            "tipo_relatorio": relatorio.tipo_relatorio,
            "ano_referencia": relatorio.ano_referencia,
            "data_upload": (
                relatorio.data_upload.isoformat() if relatorio.data_upload else None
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


def buscar_ou_criar_empresa(db: Session, nome_empresa: str):
    nome_normalizado = normalizar_nome_empresa(nome_empresa)

    if (
        not nome_normalizado
        or len(nome_normalizado) < 3
        or nome_normalizado == normalizar_nome_empresa(EMPRESA_NAO_IDENTIFICADA)
    ):
        raise HTTPException(
            status_code=422,
            detail=erro_empresa_nao_identificada(),
        )

    empresas = db.query(Empresa).all()

    for empresa in empresas:
        if normalizar_nome_empresa(empresa.razao_social) == nome_normalizado:
            return empresa, False

    agora = datetime.now(timezone.utc)
    setor = db.query(Setor).filter(Setor.nome == "Não informado").first()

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


EMPRESA_NAO_IDENTIFICADA = "Não identificada"


def erro_empresa_nao_identificada():
    return {
        "codigo": "empresa_nao_identificada",
        "mensagem": (
            "Não foi possível identificar com segurança a empresa no PDF. "
            "Informe a razão social para concluir o envio."
        ),
    }


# Upload síncrono de propósito: o FastAPI executa rotas "def" em thread separada,
# então a extração/OCR (que pode levar minutos) não trava as demais requisições.
@router.post("/relatorios/upload")
def upload_relatorio(
    background_tasks: BackgroundTasks,
    arquivo: UploadFile = File(...),
    nome_empresa: str | None = Form(None),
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

    conteudo = arquivo.file.read(tamanho_maximo + 1)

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

    # Duplicidade antes da extração: evita minutos de OCR para um PDF já processado.
    hash_md5 = hashlib.md5(conteudo).hexdigest()

    if db.query(Relatorio.id).filter(Relatorio.hash_md5 == hash_md5).first():
        raise HTTPException(
            status_code=409,
            detail=(
                "Este PDF já foi enviado "
                "e processado anteriormente."
            ),
        )

    nome_informado = " ".join((nome_empresa or "").split())[:250] or None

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

        documento_transformacao = {
            **documento,
            "nome_arquivo": "",
            "caminho_arquivo": "",
        }

        if nome_informado:
            # Nome informado pelo administrador tem precedência sobre a inferência.
            documento_transformacao["nome_empresa"] = nome_informado

        analise = transformar_documento(
            documento_transformacao,
            incluir_diagnostico=True,
        )

        emissoes = [
            emissao
            for emissao in analise["emissoes"]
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
                    + (
                        f" {analise['resumo']['pendentes']} indicador(es) ficaram para revisão manual."
                        if analise["resumo"]["pendentes"]
                        else ""
                    )
                ),
            )

        nome_identificado = (analise.get("nome_empresa") or "").strip()

        if not nome_identificado or nome_identificado == EMPRESA_NAO_IDENTIFICADA:
            raise HTTPException(
                status_code=422,
                detail=erro_empresa_nao_identificada(),
            )

        empresa, empresa_criada = buscar_ou_criar_empresa(
            db,
            nome_identificado,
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
            .filter(
                Relatorio.hash_md5 == hash_md5
            )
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
            alertas = gerar_alertas(db, empresa.id)
        except Exception:
            db.rollback()
            logger.exception("Falha ao gerar alertas do relatório %s", relatorio.id)
            alertas = []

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
            "confianca_empresa": (
                "informada" if nome_informado
                else analise["identificacao_empresa"].get("confianca")
            ),
            "ano_referencia": relatorio.ano_referencia,
            "emissoes": resultado.get("emissoes_inseridas", 0),
            "pendentes_revisao": analise["resumo"]["pendentes"],
            "alertas": alertas,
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
        logger.exception("Falha no processamento do upload %s", nome_original)

        if not carga_concluida:
            caminho.unlink(missing_ok=True)

        raise HTTPException(
            status_code=500,
            detail=(
                "Ocorreu um erro durante o processamento "
                "do PDF. Verifique o terminal da API."
            ),
        )


@router.get("/alertas")
def listar_alertas(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    alertas = (
        db.query(Alerta)
        .options(
            joinedload(Alerta.emissao)
            .joinedload(Emissao.relatorio)
            .joinedload(Relatorio.empresa),
            joinedload(Alerta.emissao).joinedload(Emissao.escopo),
        )
        .order_by(Alerta.data_alerta.desc())
        .all()
    )

    return [
        {
            "id": alerta.id,
            "tipo": alerta.tipo,
            "severidade": alerta.severidade,
            "descricao": alerta.descricao,
            "percentual_variacao": float(alerta.percentual_variacao or 0),
            "limiar": float(alerta.limiar or 0),
            "data_alerta": alerta.data_alerta.isoformat() if alerta.data_alerta else None,
            "visualizado": alerta.visualizado,
            "empresa": (
                alerta.emissao.relatorio.empresa.razao_social
                if alerta.emissao and alerta.emissao.relatorio and alerta.emissao.relatorio.empresa
                else None
            ),
            "escopo": alerta.emissao.escopo.nome if alerta.emissao and alerta.emissao.escopo else None,
            "ano": alerta.emissao.ano_referencia if alerta.emissao else None,
            "pagina_origem": (
                alerta.emissao.linhagem.pagina
                if alerta.emissao and alerta.emissao.linhagem
                else None
            ),
        }
        for alerta in alertas
    ]


@router.get("/emissoes")
def listar_emissoes(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    emissoes = (
        db.query(Emissao)
        .options(
            joinedload(Emissao.escopo),
            joinedload(Emissao.relatorio).joinedload(Relatorio.empresa),
        )
        .order_by(Emissao.ano_referencia.desc(), Emissao.id.desc())
        .all()
    )
    _, consolidadas = consolidar(db)

    resultado = []

    for emissao in emissoes:
        empresa = emissao.relatorio.empresa if emissao.relatorio else None

        resultado.append(
            {
                "id": emissao.id,
                "id_relatorio": emissao.id_relatorio,
                "id_empresa": (
                    emissao.relatorio.id_empresa if emissao.relatorio else None
                ),
                "empresa": empresa.razao_social if empresa else "Não informado",
                "id_escopo": emissao.id_escopo,
                "escopo": emissao.escopo.nome if emissao.escopo else "Não informado",
                "ano_referencia": emissao.ano_referencia,
                "categoria": emissao.categoria,
                "valor_original": float(emissao.valor_original or 0),
                "unidade_original": emissao.unidade_original,
                "valor_normalizado": float(emissao.valor_normalizado or 0),
                "unidade_normalizada": emissao.unidade_normalizada,
                "status_validacao": emissao.status_validacao,
                # True quando o registro entra nos somatórios da visão consolidada.
                "consolidada": emissao.id in consolidadas,
            }
        )

    return resultado


@router.get("/emissoes/exportar")
def exportar_emissoes(
    formato: str = Query("csv", pattern="^(csv|json)$"),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    """RF10: exporta todas as emissões carregadas, com a origem e a marca de consolidação."""
    emissoes = (
        db.query(Emissao)
        .options(
            joinedload(Emissao.escopo),
            joinedload(Emissao.linhagem),
            joinedload(Emissao.relatorio).joinedload(Relatorio.empresa).joinedload(Empresa.setor),
        )
        .order_by(Emissao.id)
        .all()
    )
    _, consolidadas = consolidar(db)
    linhas = []
    for e in emissoes:
        empresa = e.relatorio.empresa if e.relatorio else None
        linhas.append({
            "id_emissao": e.id,
            "empresa": empresa.razao_social if empresa else "",
            "setor": empresa.setor.nome if empresa and empresa.setor else "",
            "ano": e.ano_referencia,
            "escopo": e.escopo.nome if e.escopo else "",
            "categoria": e.categoria or "",
            "valor_original": float(e.valor_original) if e.valor_original is not None else None,
            "unidade_original": e.unidade_original or "",
            "valor_tco2e": float(e.valor_normalizado) if e.valor_normalizado is not None else None,
            "consolidada": e.id in consolidadas,
            "relatorio": nome_relatorio(e.relatorio.nome_arquivo) if e.relatorio else "",
            "pagina": e.linhagem.pagina if e.linhagem else None,
            "trecho": (e.linhagem.trecho_extraido or "") if e.linhagem else "",
        })
    return responder_tabela(linhas, formato, "emissoes")


@router.get("/setores")
def listar_setores(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    return [
        {"id": s.id, "nome": s.nome, "codigo": s.codigo}
        for s in db.query(Setor).order_by(Setor.nome).all()
    ]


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

    return {"anos": [registro.ano_referencia for registro in dados]}


@router.get("/analytics/empresas")
def analytics_empresas(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    linhas, _ = consolidar(db)
    totais = {}
    for linha in linhas:
        chave = (linha["id_empresa"], linha["empresa"])
        totais[chave] = totais.get(chave, 0.0) + linha["valor"]

    return [
        {"id": id_empresa, "empresa": nome, "total": total}
        for (id_empresa, nome), total in sorted(totais.items(), key=lambda item: item[1], reverse=True)
    ]


@router.get("/analytics/evolucao-empresas")
def analytics_evolucao_empresas(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    linhas, _ = consolidar(db)
    totais = {}
    for linha in linhas:
        chave = (linha["id_empresa"], linha["empresa"], linha["ano"])
        totais[chave] = totais.get(chave, 0.0) + linha["valor"]

    return [
        {"id_empresa": id_empresa, "empresa": nome, "ano": ano, "total": total}
        for (id_empresa, nome, ano), total in sorted(totais.items(), key=lambda item: (item[0][1], item[0][2]))
    ]


@router.get("/analytics/escopos")
def analytics_escopos(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_obrigatorio),
):
    escopos = {escopo.nome: escopo.id for escopo in db.query(Escopo).all()}
    linhas, _ = consolidar(db)
    totais = {}
    for linha in linhas:
        chave = (linha["escopo"], linha["ano"])
        totais[chave] = totais.get(chave, 0.0) + linha["valor"]

    return [
        {"id_escopo": escopos.get(escopo), "escopo": escopo, "ano": ano, "total": total}
        for (escopo, ano), total in sorted(totais.items(), key=lambda item: (item[0][1], item[0][0]))
    ]
