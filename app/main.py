from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.api import auth
from app.api import dashboard

@asynccontextmanager
async def lifespan(app: FastAPI):

    print("\n" + "=" * 50)
    print("🚀 SERVIDOR INICIADO COM SUCESSO!")
    print("🌐 Front-end (HTML): http://localhost:8000/")
    print("⚙️  Swagger API:     http://localhost:8000/docs")
    print("=" * 50 + "\n")
    yield

BASE_DIR = Path(__file__).resolve().parent


app = FastAPI(
    title="API ESG",
    description="API Modularizada para o sistema de relatórios ESG",
    lifespan=lifespan
)

app.add_middleware(
    SessionMiddleware,
    secret_key="123#@"
)


app.mount(
    "/static",
    StaticFiles(
        directory=str(BASE_DIR / "static")
    ),
    name="static"
)

templates = Jinja2Templates(
    directory=str(BASE_DIR / "templates")
)


print(templates)

print("BASE_DIR:", BASE_DIR)
print("Templates existe:", (BASE_DIR / "templates").exists())
print("Teste existe:", (BASE_DIR / "templates" / "teste.html").exists())

app.include_router(
    auth.router,
    prefix="/api"
)

app.include_router(
    dashboard.router,
    prefix="/api"
)

# Rotas principais da main, não confudir com o dashboard.py

# Pagina principal para home do projeto!
@app.get("/")
async def painel_home(request: Request):

    return templates.TemplateResponse(
        request=request,
        name="home.html",
        context={
            "request": request
        }
    )

@app.get("/dashboard")
async def pagina_dashboard(request: Request):

    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "request": request
        }
    )

@app.get("/empresas")
async def empresas(request: Request):

    return templates.TemplateResponse(
        request=request,
        name="empresas.html",
        context={
            "request": request
        }
    )


@app.get("/relatorios")
async def relatorios(request: Request):

    return templates.TemplateResponse(
        request=request,
        name="relatorios.html",
        context={
            "request": request
        }
    )


@app.get("/emissoes")
async def emissoes(request: Request):

    return templates.TemplateResponse(
        request=request,
        name="emissoes.html",
        context={
            "request": request
        }
    )


@app.get("/analytics")
async def analytics(request: Request):

    return templates.TemplateResponse(
        request=request,
        name="analytics.html",
        context={
            "request": request
        }
    )


@app.get("/configuracoes")
async def configuracoes(request: Request):

    return templates.TemplateResponse(
        request=request,
        name="configuracoes.html",
        context={
            "request": request
        }
    )


# ============================================================
# AUTENTICAÇÃO - PÁGINAS
# ============================================================

@app.get("/registro_de_conta")
def registro(request: Request):

    erro = request.query_params.get("erro")
    sucesso = request.query_params.get("sucesso")

    return templates.TemplateResponse(
        request=request,
        name="registro.html",
        context={
            "request": request,
            "erro": erro,
            "sucesso": sucesso
        }
    )


@app.get("/esqueci_senha")
def esqueci_senha(request: Request):

    return templates.TemplateResponse(
        request=request,
        name="esqueci_senha.html",
        context={
            "request": request
        }
    )

@app.get("/login")
def login(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={}
    )