import sys
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db.database import SessionLocal
from app.db.models import Relatorio, Escopo, Emissao, Linhagem


# No Windows o console é cp1252: um acento combinado (U+0301) vindo do PDF fazia o print levantar
# UnicodeEncodeError, que a carga tratava como "dado inválido" e descartava a emissão.
for _fluxo in (sys.stdout, sys.stderr):
    try:
        _fluxo.reconfigure(errors="replace")
    except Exception:
        pass


def agora_utc():
    return datetime.now(timezone.utc)


def buscar_relatorio(session, hash_md5: str):
    if not hash_md5:
        return None

    stmt = select(Relatorio).where(Relatorio.hash_md5 == hash_md5)
    return session.execute(stmt).scalar_one_or_none()


def buscar_ou_criar_escopo(session, nome_escopo: str):
    stmt = select(Escopo).where(Escopo.nome == nome_escopo)
    escopo = session.execute(stmt).scalar_one_or_none()

    if escopo:
        return escopo

    agora = agora_utc()

    escopo = Escopo(
        nome=nome_escopo,
        descricao=f"Emissões do {nome_escopo}",
        categoria=None,
        data_criacao=agora,
        data_modificacao=agora,
    )

    session.add(escopo)
    session.flush()

    print(f"Escopo criado: {nome_escopo}")
    return escopo


def ano_do_relatorio(dados: dict):
    """
    Ano do relatório (não do indicador).

    O transform informa "ano_documento"; "ano_referencia" é o ano de cada
    indicador (2026, 2025, 2023...) e não deve definir o ano do relatório.
    Sem "ano_documento" na chave (chamadores antigos), usa "ano_referencia".
    """
    if "ano_documento" in dados:
        return dados["ano_documento"]

    return dados.get("ano_referencia")


def validar_dados_relatorio(dados: dict):
    obrigatorios = {
        "hash_md5": dados.get("hash_md5"),
        "nome_arquivo": dados.get("nome_arquivo"),
        "ano do relatório": ano_do_relatorio(dados),
    }

    ausentes = [
        campo
        for campo, valor in obrigatorios.items()
        if valor is None or valor == ""
    ]

    if ausentes:
        raise ValueError(
            "Dados obrigatórios ausentes no relatório: "
            + ", ".join(ausentes)
        )

    try:
        ano = int(ano_do_relatorio(dados))
    except (TypeError, ValueError):
        raise ValueError("Ano de referência do relatório inválido.")

    if not 1900 <= ano <= 2100:
        raise ValueError(f"Ano de referência fora do intervalo esperado: {ano}")


def salvar_relatorio(session, dados: dict, id_empresa: int):
    validar_dados_relatorio(dados)

    relatorio = buscar_relatorio(session, dados["hash_md5"])

    if relatorio:
        if relatorio.id_empresa != id_empresa:
            raise ValueError(
                "O hash do arquivo já está associado a outra empresa. "
                "Verifique a identificação da empresa antes de continuar."
            )

        print(f"Relatório já existente: {relatorio.nome_arquivo}")
        return relatorio, False

    agora = agora_utc()

    relatorio = Relatorio(
        id_empresa=id_empresa,
        nome_arquivo=dados["nome_arquivo"],
        tipo_relatorio=dados.get("tipo_relatorio", "ESG"),
        ano_referencia=int(ano_do_relatorio(dados)),
        hash_md5=dados["hash_md5"],
        caminho_arquivo=dados.get("caminho_arquivo"),
        data_upload=agora,
        status_processamento="transformado",
        data_criacao=agora,
        data_modificacao=agora,
    )

    session.add(relatorio)
    session.flush()

    print(
        f"Relatório criado: {relatorio.nome_arquivo} "
        f"(ID {relatorio.id})"
    )

    return relatorio, True


def montar_observacao(dados: dict):
    observacoes = []

    tipo = dados.get("tipo_indicador")

    if tipo:
        observacoes.append(f"Tipo de indicador: {tipo}")

    observacao = dados.get("observacao_validacao")

    if observacao:
        observacoes.append(str(observacao))

    return " | ".join(observacoes) or None


def buscar_emissao_existente(session, relatorio, escopo, dados):
    stmt = select(Emissao).where(
        Emissao.id_relatorio == relatorio.id,
        Emissao.id_escopo == escopo.id,
        Emissao.ano_referencia == int(dados["ano_referencia"]),
        Emissao.valor_original == dados.get("valor_original"),
        Emissao.unidade_original == dados.get("unidade_original"),
        Emissao.categoria == dados.get("categoria"),
    )

    candidatas = session.execute(stmt).scalars().all()

    tipo_novo = dados.get("tipo_indicador")
    observacao_nova = montar_observacao(dados)

    for candidata in candidatas:
        linhagem = candidata.linhagem

        mesmo_trecho = (
            linhagem is not None
            and (linhagem.trecho_extraido or "").strip()
            == (dados.get("trecho") or "").strip()
        )

        mesma_classificacao = (
            (candidata.observacao_validacao or "")
            == (observacao_nova or "")
        )

        if mesmo_trecho and mesma_classificacao:
            return candidata

    return None


def salvar_emissao(session, dados: dict, relatorio: Relatorio):
    escopo_nome = dados.get("escopo")

    if escopo_nome not in {"Escopo 1", "Escopo 2", "Escopo 3"}:
        raise ValueError(f"Escopo inválido ou ausente: {escopo_nome!r}")

    try:
        ano = int(dados["ano_referencia"])
        valor_normalizado = dados["valor_normalizado"]
    except (KeyError, TypeError, ValueError):
        raise ValueError("Ano ou valor normalizado inválido.")

    if valor_normalizado is None:
        raise ValueError("Valor normalizado ausente.")

    escopo = buscar_ou_criar_escopo(session, escopo_nome)

    existente = buscar_emissao_existente(
        session,
        relatorio,
        escopo,
        dados,
    )

    if existente:
        print(
            f"Emissão já existente: {escopo_nome} | "
            f"{dados.get('valor_original')} "
            f"{dados.get('unidade_original')} | "
            f"página {dados.get('pagina')}"
        )
        return existente, False

    agora = agora_utc()

    emissao = Emissao(
        id_relatorio=relatorio.id,
        id_escopo=escopo.id,
        ano_referencia=ano,
        categoria=dados.get("categoria"),
        valor_original=dados.get("valor_original"),
        unidade_original=dados.get("unidade_original"),
        valor_normalizado=valor_normalizado,
        unidade_normalizada=dados.get("unidade_normalizada", "tCO2e"),
        status_validacao="pendente",
        observacao_validacao=montar_observacao(dados),
        data_criacao=agora,
        data_modificacao=agora,
    )

    session.add(emissao)
    session.flush()

    linhagem = Linhagem(
        id_emissao=emissao.id,
        pagina=dados.get("pagina"),
        coordenada_x=dados.get("coordenada_x"),
        coordenada_y=dados.get("coordenada_y"),
        largura=dados.get("largura"),
        altura=dados.get("altura"),
        trecho_extraido=dados.get("trecho"),
        data_criacao=agora,
    )

    session.add(linhagem)

    print(
        f"Nova emissão: {escopo_nome} | "
        f"{valor_normalizado} "
        f"{dados.get('unidade_normalizada', 'tCO2e')} | "
        f"ano {ano} | página {dados.get('pagina')}"
    )

    return emissao, True


def executar_carga(emissoes: list[dict], id_empresa: int):
    if not emissoes:
        print("Nenhuma emissão para carregar.")
        return {
            "relatorios": 0,
            "emissoes_inseridas": 0,
            "emissoes_existentes": 0,
            "emissoes_pendentes": 0,
            "erros": 0,
            "status": "nenhum_dado",
        }

    relatorios_processados = set()
    relatorios_criados = set()
    emissoes_inseridas = 0
    emissoes_existentes = 0
    emissoes_pendentes = 0
    erros = 0

    print("\n========== LOAD ==========\n")

    with SessionLocal() as session:
        try:
            for dados in emissoes:
                # Indicadores em revisão, ignorados ou sem ano identificado
                # não são carregados (e não contam como erro).
                if (
                    dados.get("status_revisao") in {"pendente", "ignorado"}
                    or dados.get("ano_referencia") is None
                ):
                    emissoes_pendentes += 1
                    continue

                try:
                    validar_dados_relatorio(dados)

                    relatorio, foi_criado = salvar_relatorio(
                        session,
                        dados,
                        id_empresa,
                    )

                    relatorios_processados.add(relatorio.id)

                    if foi_criado:
                        relatorios_criados.add(relatorio.id)

                    _, foi_inserida = salvar_emissao(
                        session,
                        dados,
                        relatorio,
                    )

                    if foi_inserida:
                        emissoes_inseridas += 1
                    else:
                        emissoes_existentes += 1

                except (ValueError, KeyError, TypeError) as erro:
                    erros += 1
                    print(
                        f"Registro ignorado por dados inválidos: {erro}"
                    )

            session.commit()

            status = "sucesso" if erros == 0 else "concluido_com_erros"

            resultado = {
                "relatorios": len(relatorios_processados),
                "relatorios_criados": len(relatorios_criados),
                "emissoes_inseridas": emissoes_inseridas,
                "emissoes_existentes": emissoes_existentes,
                "emissoes_pendentes": emissoes_pendentes,
                "erros": erros,
                "status": status,
            }

            print("\n========== RESULTADO DO LOAD ==========")
            print(f"Relatórios processados: {resultado['relatorios']}")
            print(f"Relatórios criados: {resultado['relatorios_criados']}")
            print(f"Emissões inseridas: {emissoes_inseridas}")
            print(f"Emissões já existentes: {emissoes_existentes}")
            print(f"Emissões pendentes de revisão (não carregadas): {emissoes_pendentes}")
            print(f"Registros com erro: {erros}")
            print(f"Status: {status}")

            return resultado

        except IntegrityError as erro:
            session.rollback()
            print(f"Erro de integridade no LOAD: {erro}")
            raise

        except Exception as erro:
            session.rollback()
            print(f"Falha inesperada no LOAD: {erro}")
            raise