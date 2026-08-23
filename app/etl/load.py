from datetime import datetime
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db.database import SessionLocal
from app.db.models import Relatorio, Escopo, Emissao, Linhagem

def buscar_relatorio(session, hash_md5: str):
    stmt = select(Relatorio).where(Relatorio.hash_md5 == hash_md5)
    return session.execute(stmt).scalar_one_or_none()

def buscar_ou_criar_escopo(session, nome_escopo: str):
    stmt = select(Escopo).where(Escopo.nome == nome_escopo)
    escopo = session.execute(stmt).scalar_one_or_none()

    if escopo:
        return escopo

    agora = datetime.now()

    escopo = Escopo(
        nome=nome_escopo,
        descricao=f"Emissões do {nome_escopo}",
        categoria=None,
        data_criacao=agora,
        data_modificacao=agora,
    )

    session.add(escopo)
    session.flush()

    return escopo


def salvar_relatorio(session, dados: dict, id_empresa: int):
    relatorio = buscar_relatorio(session, dados["hash_md5"])

    if relatorio:
        print(f"'{dados['nome_arquivo']}' já existe no banco.")
        return relatorio

    agora = datetime.now()

    relatorio = Relatorio(
        id_empresa=id_empresa,
        nome_arquivo=dados["nome_arquivo"],
        tipo_relatorio="ESG",
        ano_referencia=dados["ano_referencia"],
        hash_md5=dados["hash_md5"],
        caminho_arquivo=dados.get("caminho_arquivo"),
        data_upload=agora,
        status_processamento="transformado",
        data_criacao=agora,
        data_modificacao=agora,
    )

    session.add(relatorio)
    session.flush()

    print(f"Relatório '{dados['nome_arquivo']}' criado com ID {relatorio.id}.")
    return relatorio


def emissao_existe(session, id_relatorio: int, id_escopo: int, pagina: int, valor_normalizado: float) -> bool:

    stmt = select(Emissao.id).where(
        Emissao.id_relatorio == id_relatorio,
        Emissao.id_escopo == id_escopo,
        Emissao.valor_normalizado == valor_normalizado
    )
    
    return session.execute(stmt).scalar_one_or_none() is not None


def salvar_emissao(session, dados: dict, relatorio: Relatorio):
    escopo = buscar_ou_criar_escopo(session, dados["escopo"])

    stmt = select(Emissao).where(
        Emissao.id_relatorio == relatorio.id,
        Emissao.id_escopo == escopo.id,
        Emissao.ano_referencia == dados["ano_referencia"],
        Emissao.valor_original == dados["valor_original"],
        Emissao.unidade_original == dados["unidade_original"],
    )

    emissao_existente = session.execute(stmt).scalar_one_or_none()

    if emissao_existente:
        print(
            f"Emissão já existe: "
            f"{dados['escopo']} - "
            f"{dados['valor_original']} {dados['unidade_original']}"
        )
        return emissao_existente

    agora = datetime.now()

    emissao = Emissao(
        id_relatorio=relatorio.id,
        id_escopo=escopo.id,
        ano_referencia=dados["ano_referencia"],
        categoria=None,
        valor_original=dados["valor_original"],
        unidade_original=dados["unidade_original"],
        valor_normalizado=dados["valor_normalizado"],
        unidade_normalizada=dados["unidade_normalizada"],
        status_validacao="pendente",
        observacao_validacao=None,
        data_criacao=agora,
        data_modificacao=agora,
    )

    session.add(emissao)
    session.flush()

    linhagem = Linhagem(
        id_emissao=emissao.id,
        pagina=dados["pagina"],
        trecho_extraido=dados["trecho"],
        data_criacao=agora,
    )

    session.add(linhagem)

    print(
        f"  Emissão salva: {dados['escopo']} | "
        f"{dados['valor_normalizado']} {dados['unidade_normalizada']} | "
        f"página {dados['pagina']}"
    )

    return emissao


def executar_carga(emissoes: list[dict], id_empresa: int):
    if not emissoes:
        print("Nenhuma emissão para carregar.")
        return {
            "relatorios": 0,
            "emissoes": 0,
            "status": "nenhum_dado"
        }

    relatorios_processados = set()
    emissoes_salvas = 0

    print("\n========== LOAD ==========\n")

    with SessionLocal() as session:
        try:
            for dados in emissoes:
                hash_md5 = dados["hash_md5"]

                relatorio = salvar_relatorio(session, dados, id_empresa)

                if hash_md5 not in relatorios_processados:
                    relatorios_processados.add(hash_md5)

                emissao = salvar_emissao(session, dados, relatorio)

                if emissao:
                    emissoes_salvas += 1

            session.commit()

            print("\n==========================")
            print("LOAD concluído com sucesso.")
            print(f"Relatórios processados: {len(relatorios_processados)}")
            print(f"Emissões processadas: {emissoes_salvas}")

            return {
                "relatorios": len(relatorios_processados),
                "emissoes": emissoes_salvas,
                "status": "sucesso"
            }

        except IntegrityError as erro:
            session.rollback()
            print(f"Erro de integridade durante o LOAD: {erro}")
            raise

        except Exception as erro:
            session.rollback()
            print(f"Erro durante o LOAD: {erro}")
            raise