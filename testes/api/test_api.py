"""Testes da camada web (rotas, login, permissões, consulta pública e exportação).

Usam o TestClient do FastAPI contra o banco configurado no .env. Os usuários
criados aqui são removidos ao fim do módulo.
"""
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from passlib.context import CryptContext

from app.db.database import SessionLocal
from app.db.models import Empresa, Setor, Usuario
from app.main import app

SENHA = "Senha@Teste123"
SUFIXO = uuid.uuid4().hex[:8]
EMAIL_ADMIN = f"admin-{SUFIXO}@teste.local"
EMAIL_ANALISTA = f"analista-{SUFIXO}@teste.local"


@pytest.fixture(scope="module", autouse=True)
def usuarios():
    agora = datetime.now(timezone.utc)
    hash_senha = CryptContext(schemes=["bcrypt"]).hash(SENHA)
    with SessionLocal() as db:
        for email, perfil in ((EMAIL_ADMIN, "Administrador"), (EMAIL_ANALISTA, "Analista")):
            db.add(Usuario(nome=f"Teste {perfil}", email=email, senha_hash=hash_senha, perfil=perfil,
                           ativo=True, email_verificado=True, data_criacao=agora, data_modificacao=agora))
        db.commit()
    yield
    with SessionLocal() as db:
        db.query(Usuario).filter(Usuario.email.in_([EMAIL_ADMIN, EMAIL_ANALISTA])).delete(synchronize_session=False)
        db.commit()


def cliente(email=None):
    c = TestClient(app, follow_redirects=False)
    if email:
        resposta = c.post("/api/auth/login", data={"email": email, "senha": SENHA})
        assert resposta.status_code == 303 and resposta.headers["location"] == "/dashboard"
    return c


# ---------- Visitante (sem login) ----------

def test_dados_internos_exigem_login():
    c = cliente()
    for rota in ("/api/dashboard/resumo", "/api/dashboard/emissoes", "/api/dashboard/alertas",
                 "/api/dashboard/emissoes/exportar", "/api/dashboard/setores"):
        assert c.get(rota).status_code == 401, rota


def test_upload_sem_login_recusado():
    resposta = cliente().post("/api/dashboard/relatorios/upload",
                              files={"arquivo": ("a.pdf", b"%PDF-1.4 teste", "application/pdf")})
    assert resposta.status_code == 401


def test_paginas_internas_redirecionam_para_login():
    c = cliente()
    for pagina in ("/dashboard", "/empresas", "/relatorios", "/emissoes", "/analytics", "/configuracoes"):
        resposta = c.get(pagina)
        assert resposta.status_code == 303 and resposta.headers["location"] == "/login", pagina


def test_documentacao_automatica_desligada():
    c = cliente()
    assert c.get("/docs").status_code == 404
    assert c.get("/openapi.json").status_code == 404


# ---------- Consulta pública ----------

def test_consulta_publica_abre_sem_login():
    c = cliente()
    assert c.get("/consulta").status_code == 200
    resposta = c.get("/api/publico/empresas")
    assert resposta.status_code == 200
    empresas = resposta.json()
    assert isinstance(empresas, list)
    for empresa in empresas:
        assert {"id", "nome", "setor", "ultimo_ano", "escopos", "variacoes"} <= set(empresa)
        assert "email" not in str(empresa).lower()


def test_consulta_publica_detalhe_tem_fonte_e_aviso():
    c = cliente()
    empresas = c.get("/api/publico/empresas").json()
    if not empresas:
        pytest.skip("Banco sem dados consolidados.")
    detalhe = c.get(f"/api/publico/empresas/{empresas[0]['id']}").json()
    assert detalhe["aviso"]
    assert detalhe["serie"]
    for ponto in detalhe["serie"]:
        assert ponto["fontes"], "todo valor publicado precisa ter fonte"
        assert {"id_relatorio", "relatorio", "pagina"} <= set(ponto["fontes"][0])


def test_consulta_publica_empresa_inexistente():
    assert cliente().get("/api/publico/empresas/999999999").status_code == 404


def test_dados_abertos_csv_e_json():
    c = cliente()
    csv = c.get("/api/publico/dados?formato=csv")
    assert csv.status_code == 200
    assert csv.headers["content-type"].startswith("text/csv")
    assert csv.text.startswith("﻿empresa;setor;ano;escopo;valor_tco2e") or csv.text == "﻿"
    json = c.get("/api/publico/dados?formato=json")
    assert json.status_code == 200 and isinstance(json.json(), list)
    assert c.get("/api/publico/dados?formato=xml").status_code == 422


# ---------- Usuário logado ----------

def test_login_com_senha_errada_nao_entra():
    resposta = cliente().post("/api/auth/login", data={"email": EMAIL_ANALISTA, "senha": "errada"})
    assert resposta.status_code == 303 and resposta.headers["location"].startswith("/login?erro=")


def test_analista_nao_envia_relatorio():
    resposta = cliente(EMAIL_ANALISTA).post(
        "/api/dashboard/relatorios/upload",
        files={"arquivo": ("a.pdf", b"%PDF-1.4 teste", "application/pdf")},
    )
    assert resposta.status_code == 403


def test_admin_recusa_arquivo_que_nao_e_pdf():
    resposta = cliente(EMAIL_ADMIN).post(
        "/api/dashboard/relatorios/upload",
        files={"arquivo": ("planilha.pdf", b"isto nao e um pdf", "application/pdf")},
    )
    assert resposta.status_code == 400


def test_exportacao_rf10():
    c = cliente(EMAIL_ANALISTA)
    csv = c.get("/api/dashboard/emissoes/exportar?formato=csv")
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    json = c.get("/api/dashboard/emissoes/exportar?formato=json")
    assert json.status_code == 200 and isinstance(json.json(), list)


def test_setor_so_muda_com_admin_e_csrf():
    with SessionLocal() as db:
        empresa = db.query(Empresa).first()
        setor = db.query(Setor).filter(Setor.nome != "Não informado").first()
        if empresa is None or setor is None:
            pytest.skip("Banco sem empresa ou setor.")
        id_empresa, setor_original, id_setor = empresa.id, empresa.id_setor, setor.id

    rota = f"/api/dashboard/configuracoes/empresas/{id_empresa}/setor"
    assert cliente(EMAIL_ANALISTA).put(rota, json={"id_setor": id_setor}).status_code == 403

    admin = cliente(EMAIL_ADMIN)
    assert admin.put(rota, json={"id_setor": id_setor}).status_code == 403  # sem token CSRF
    token = admin.get("/api/dashboard/configuracoes/sessao").json()["csrf_token"]
    try:
        resposta = admin.put(rota, json={"id_setor": id_setor}, headers={"X-CSRF-Token": token})
        assert resposta.status_code == 200 and resposta.json()["setor"] == setor.nome
    finally:
        admin.put(rota, json={"id_setor": setor_original}, headers={"X-CSRF-Token": token})


def test_limite_de_tentativas_de_login():
    c = cliente()
    email = f"inexistente-{SUFIXO}@teste.local"
    for _ in range(10):
        c.post("/api/auth/login", data={"email": email, "senha": "x"})
    bloqueado = c.post("/api/auth/login", data={"email": email, "senha": "x"})
    assert "Muitas%20tentativas" in bloqueado.headers["location"] or "Muitas tentativas" in bloqueado.headers["location"]
