from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles

from app.api import auth
from app.api import dashboard

@asynccontextmanager
async def lifespan(app: FastAPI):
    print("\n" + "="*50)
    print("🚀 SERVIDOR INICIADO COM SUCESSO!")
    print("🌐 Front-end (HTML): http://localhost:8000/")
    print("⚙️  Swagger API:     http://localhost:8000/docs")
    print("="*50 + "\n")
    yield  # Mantém o servidor rodando

BASE_DIR = Path(__file__).resolve().parent


app = FastAPI(title="API ESG", description="API Modularizada para o sistema de relatórios ESG", lifespan=lifespan)

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

print(templates)

print("BASE_DIR:", BASE_DIR)
print("Templates existe:", (BASE_DIR / "templates").exists())
print("Teste existe:", (BASE_DIR / "templates" / "teste.html").exists())
app.include_router(auth.router, prefix="/api")
app.include_router(dashboard.router, prefix="/api")

# Rotas das paginas para acessar pela main, não confundir com dashboard.py
@app.get("/")
async def painel_home(request: Request):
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
        context={}
    )


@app.get("/relatorios")
async def relatorios(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="relatorios.html",
        context={}
    )


@app.get("/emissoes")
async def emissoes(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="emissoes.html",
        context={}
    )


@app.get("/analytics")
async def analytics(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="analytics.html",
        context={}
    )


@app.get("/configuracoes")
async def configuracoes(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="configuracoes.html",
        context={}
    )