from datetime import datetime

import pytest

from app.db.database import SessionLocal
from app.db.models import Empresa, Escopo, Relatorio, Emissao
from app.etl.load import (
    agora_utc,
    ano_do_relatorio,
    validar_dados_relatorio,
    buscar_ou_criar_escopo,
    montar_observacao,
    salvar_relatorio,
    salvar_emissao,
    executar_carga,
)


# ---------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------

def empresa_teste(session):
    from testes.apoio import id_empresa_teste

    empresa = session.get(Empresa, id_empresa_teste())

    assert empresa is not None, (
        "É necessário existir ao menos uma empresa no banco."
    )

    return empresa


def emissao_exemplo():
    return {
        "nome_empresa": "Empresa Teste LTDA",
        "hash_md5": "hash_teste_load_001",
        "nome_arquivo": "relatorio_teste.pdf",
        "caminho_arquivo": "teste.pdf",
        "ano_documento": 2025,
        "ano_referencia": 2025,
        "pagina": 1,
        "escopo": "Escopo 1",
        "valor_original": 100,
        "unidade_original": "tCO2e",
        "valor_normalizado": 100,
        "unidade_normalizada": "tCO2e",
        "tipo_indicador": "realizado",
        "trecho": "Escopo 1: 100 tCO2e",
        "coordenada_x": 50,
        "coordenada_y": 100,
        "largura": 120,
        "altura": 12,
        "status_revisao": "ok",
    }


# ---------------------------------------------------------------------
# Testes simples
# ---------------------------------------------------------------------

def test_agora_utc():
    print("\n[TESTE] Data UTC")

    resultado = agora_utc()

    assert isinstance(resultado, datetime)
    assert resultado.tzinfo is not None

    print("OK: data UTC criada corretamente.")


def test_ano_do_relatorio():
    print("\n[TESTE] Ano do relatório")

    dados = {
        "ano_documento": 2025,
        "ano_referencia": 2024,
    }

    assert ano_do_relatorio(dados) == 2025

    print("OK: ano do documento priorizado.")


def test_validar_dados_relatorio():
    print("\n[TESTE] Validação dos dados")

    validar_dados_relatorio(emissao_exemplo())

    print("OK: dados aceitos.")


def test_validar_dados_relatorio_sem_hash():
    print("\n[TESTE NEGATIVO] Relatório sem hash")

    dados = emissao_exemplo()
    dados["hash_md5"] = None

    with pytest.raises(ValueError):
        validar_dados_relatorio(dados)

    print("OK: hash obrigatório validado.")


# ---------------------------------------------------------------------
# Escopos
# ---------------------------------------------------------------------

def test_buscar_ou_criar_escopo():
    print("\n[TESTE] Criar ou localizar escopo")

    with SessionLocal() as session:
        escopo = buscar_ou_criar_escopo(session, "Escopo 1")

        assert escopo.nome == "Escopo 1"

        escopo2 = buscar_ou_criar_escopo(session, "Escopo 1")

        assert escopo.id == escopo2.id

        session.rollback()

    print("OK: escopo reutilizado corretamente.")


# ---------------------------------------------------------------------
# Observação
# ---------------------------------------------------------------------

def test_montar_observacao():
    print("\n[TESTE] Observação")

    dados = emissao_exemplo()
    dados["observacao_validacao"] = "Valor conferido."

    texto = montar_observacao(dados)

    assert "realizado" in texto
    assert "Valor conferido." in texto

    print("OK: observação montada corretamente.")


# ---------------------------------------------------------------------
# Relatório
# ---------------------------------------------------------------------

def test_salvar_relatorio():
    print("\n[TESTE] Salvar relatório")

    with SessionLocal() as session:
        empresa = empresa_teste(session)

        dados = emissao_exemplo()
        dados["hash_md5"] = "hash_relatorio_teste"

        relatorio, criado = salvar_relatorio(
            session,
            dados,
            empresa.id,
        )

        assert criado is True
        assert relatorio.nome_arquivo == "relatorio_teste.pdf"

        session.rollback()

    print("OK: relatório criado.")


def test_salvar_relatorio_existente():
    print("\n[TESTE] Relatório duplicado")

    with SessionLocal() as session:
        empresa = empresa_teste(session)

        dados = emissao_exemplo()
        dados["hash_md5"] = "hash_existente"

        relatorio1, _ = salvar_relatorio(session, dados, empresa.id)
        relatorio2, criado = salvar_relatorio(session, dados, empresa.id)

        assert criado is False
        assert relatorio1.id == relatorio2.id

        session.rollback()

    print("OK: relatório existente reutilizado.")


# ---------------------------------------------------------------------
# Emissão
# ---------------------------------------------------------------------

def test_salvar_emissao():
    print("\n[TESTE] Salvar emissão")

    with SessionLocal() as session:
        empresa = empresa_teste(session)

        dados = emissao_exemplo()
        dados["hash_md5"] = "hash_emissao"

        relatorio, _ = salvar_relatorio(session, dados, empresa.id)

        emissao, criada = salvar_emissao(session, dados, relatorio)

        assert criada is True
        assert emissao.valor_normalizado == 100

        session.rollback()

    print("OK: emissão criada.")


def test_salvar_emissao_escopo_invalido():
    print("\n[TESTE NEGATIVO] Escopo inválido")

    with SessionLocal() as session:
        empresa = empresa_teste(session)

        dados = emissao_exemplo()
        dados["escopo"] = "Escopo 9"
        dados["hash_md5"] = "hash_invalido"

        relatorio, _ = salvar_relatorio(session, dados, empresa.id)

        with pytest.raises(ValueError):
            salvar_emissao(session, dados, relatorio)

        session.rollback()

    print("OK: escopo inválido rejeitado.")


# ---------------------------------------------------------------------
# LOAD completo
# ---------------------------------------------------------------------

def test_executar_carga():
    print("\n[TESTE] LOAD completo")

    with SessionLocal() as session:
        empresa = empresa_teste(session)

    dados = emissao_exemplo()
    dados["hash_md5"] = "hash_load_completo"

    resultado = executar_carga([dados], empresa.id)

    assert resultado["status"] == "sucesso"
    assert resultado["relatorios"] == 1
    # Idempotente: insere na 1ª execução e reconhece o registro nas seguintes.
    assert resultado["emissoes_inseridas"] + resultado["emissoes_existentes"] == 1

    print("OK: carga executada com sucesso.")


def test_executar_carga_sem_dados():
    print("\n[TESTE NEGATIVO] LOAD vazio")

    resultado = executar_carga([], 1)

    assert resultado["status"] == "nenhum_dado"

    print("OK: carga vazia tratada corretamente.")