import logging
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse
from sqlalchemy.exc import OperationalError
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from app.api import auth, conta, dashboard, pdfs, publico
from app.api import configuracoes as configuracoes_api
from app.services.alertas import limiar_percentual

BASE_DIR = Path(__file__).resolve().parent
os.environ.setdefault("CONTA_RECUPERAR_SENHA_URL", "/esqueci_senha")

@asynccontextmanager
async def lifespan(app: FastAPI):
    print("SERVIDOR INICIADO COM SUCESSO!")
    print("Front-end: http://localhost:8000/")
    print("Consulta pública: http://localhost:8000/consulta")
    if EXPOR_DOCS:
        print("Swagger: http://localhost:8000/docs")
    yield

# A documentação automática (/docs) expõe o mapa das rotas; fica desligada fora do desenvolvimento.
EXPOR_DOCS = os.getenv("EXPOR_DOCS", "false").lower() == "true"

app = FastAPI(
    title="API ESG",
    description="API Modularizada para o sistema de relatórios ESG",
    lifespan=lifespan,
    docs_url="/docs" if EXPOR_DOCS else None,
    redoc_url="/redoc" if EXPOR_DOCS else None,
    openapi_url="/openapi.json" if EXPOR_DOCS else None,
)
app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("SESSION_SECRET_KEY") or secrets.token_urlsafe(48),
    same_site="lax",
)
@app.exception_handler(OperationalError)
async def banco_indisponivel(request: Request, erro: OperationalError):
    """Banco fora do ar ou inacessível: responde 503 em vez de deixar a requisição pendurada ou dar 500."""
    logging.getLogger(__name__).error("Banco de dados indisponível: %s", erro.orig or erro)
    mensagem = "Banco de dados indisponível no momento. Tente novamente em instantes."
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": mensagem}, status_code=503)
    return PlainTextResponse(mensagem, status_code=503)


app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
for router in (pdfs.router, auth.router, dashboard.router, configuracoes_api.router, conta.router, publico.router):
    app.include_router(router, prefix="/api")


def usuario_da_pagina(request: Request, db=Depends(auth.get_db)):
    try:
        usuario = auth.obter_usuario_atual(request, db)
    except HTTPException as erro:
        if erro.status_code != 401:
            raise
        return None
    conta.atualizar_sessao(request, usuario)
    return usuario


def renderizar(request, nome, usuario=None, **contexto):
    resposta = templates.TemplateResponse(
        request=request,
        name=nome,
        context={"request": request, "usuario": usuario, **contexto},
    )
    resposta.headers["Cache-Control"] = "no-store"
    return resposta


@app.get("/")
def painel_home(request: Request, usuario=Depends(usuario_da_pagina)):
    return renderizar(request, "home.html", usuario)


@app.get("/dashboard")
def pagina_dashboard(request: Request, usuario=Depends(usuario_da_pagina)):
    if usuario is None:
        return RedirectResponse("/login", status_code=303)
    return renderizar(request, "dashboard.html", usuario)


@app.get("/empresas")
def pagina_empresas(request: Request, usuario=Depends(usuario_da_pagina)):
    if usuario is None:
        return RedirectResponse("/login", status_code=303)
    return renderizar(request, "empresas.html", usuario)


@app.get("/relatorios")
def pagina_relatorios(request: Request, usuario=Depends(usuario_da_pagina)):
    if usuario is None:
        return RedirectResponse("/login", status_code=303)
    return renderizar(request, "relatorios.html", usuario)


@app.get("/emissoes")
def pagina_emissoes(request: Request, usuario=Depends(usuario_da_pagina)):
    if usuario is None:
        return RedirectResponse("/login", status_code=303)
    return renderizar(request, "emissoes.html", usuario)


@app.get("/analytics")
def pagina_analytics(request: Request, usuario=Depends(usuario_da_pagina)):
    if usuario is None:
        return RedirectResponse("/login", status_code=303)
    return renderizar(request, "analytics.html", usuario)


@app.get("/consulta")
def pagina_consulta(request: Request, usuario=Depends(usuario_da_pagina)):
    """Consulta pública: qualquer pessoa vê as emissões publicadas, sem login."""
    return renderizar(request, "consulta.html", usuario, id_empresa="", limiar=limiar_percentual())


@app.get("/consulta/empresa/{id_empresa}")
def pagina_consulta_empresa(id_empresa: int, request: Request, usuario=Depends(usuario_da_pagina)):
    return renderizar(request, "consulta.html", usuario, id_empresa=id_empresa, limiar=limiar_percentual())


@app.get("/configuracoes")
def pagina_configuracoes(request: Request, usuario=Depends(usuario_da_pagina)):
    if usuario is None:
        return RedirectResponse("/login", status_code=303)
    if usuario.perfil != "Administrador":
        return RedirectResponse("/minha-conta", status_code=303)
    return renderizar(request, "configuracoes.html", usuario)


@app.get("/minha-conta")
def pagina_minha_conta(request: Request, usuario=Depends(usuario_da_pagina)):
    if usuario is None:
        return RedirectResponse("/login", status_code=303)
    return renderizar(request, "conta.html", usuario)


@app.get("/registro_de_conta")
def pagina_registro(request: Request):
    return renderizar(request, "registro.html", erro=request.query_params.get("erro"), sucesso=request.query_params.get("sucesso"))


@app.get("/esqueci_senha")
def pagina_esqueci_senha(request: Request):
    return renderizar(request, "esqueci_senha.html")


@app.get("/login")
def pagina_login(request: Request):
    return renderizar(request, "login.html", erro=request.query_params.get("erro"), sucesso=request.query_params.get("sucesso"))


@app.get("/verificar_email")
def pagina_verificar_email(request: Request, email: str = "", erro: str = "", sucesso: str = ""):
    return renderizar(request, "verificar_email.html", email=email, erro=erro, sucesso=sucesso)
