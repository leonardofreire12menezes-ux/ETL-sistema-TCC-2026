import argparse
import hashlib
import json
import logging
import os
import re
import smtplib
import ssl
import unicodedata

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from email.message import EmailMessage
from email.utils import make_msgid
from html import escape
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import select, update
from sqlalchemy.orm import joinedload

from app.db.database import SessionLocal
from app.db.models import Emissao, LogETL, Relatorio


load_dotenv()

logger = logging.getLogger(__name__)

ETAPA = "email_orgao_publico"

BASE_DIR = Path(__file__).resolve().parents[2]


def agora():
    return datetime.now(timezone.utc)


def normalizar(valor):
    texto = unicodedata.normalize(
        "NFKD",
        str(valor or ""),
    )

    return " ".join(
        "".join(
            caractere
            for caractere in texto
            if not unicodedata.combining(caractere)
        ).lower().split()
    )


def numero(valor):
    if valor is None:
        return None

    try:
        convertido = Decimal(str(valor))

        return (
            convertido
            if convertido.is_finite()
            else None
        )

    except (InvalidOperation, ValueError):
        return None


def formatar(valor):
    if valor is None:
        return "Não disponível"

    return format(
        valor,
        ",.2f",
    ).translate(
        str.maketrans(",.", ".,")
    )


def destinatarios():
    bruto = os.getenv(
        "EMAIL_RELATORIOS_DESTINATARIOS",
        "",
    )

    if "\r" in bruto or "\n" in bruto:
        raise ValueError(
            "Lista de destinatários inválida."
        )

    emails = list(
        dict.fromkeys(
            item.strip().lower()
            for item in bruto.replace(";", ",").split(",")
            if item.strip()
        )
    )

    if not emails or any(
        not re.fullmatch(
            r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+",
            email,
        )
        for email in emails
    ):
        raise ValueError(
            "Configure EMAIL_RELATORIOS_DESTINATARIOS."
        )

    return emails


def valor_escopo(registros, ano, escopo):
    linhas = [
        emissao
        for emissao in registros
        if emissao.ano_referencia == ano
        and emissao.escopo
        and normalizar(emissao.escopo.nome) == normalizar(escopo)
    ]

    if not linhas:
        return None, "sem dados"

    categorias_totais = {
        "total",
        "total do escopo",
        "total do " + normalizar(escopo),
        "total " + normalizar(escopo),
        "total de emissoes",
    }

    totais = [
        emissao
        for emissao in linhas
        if normalizar(emissao.categoria) in categorias_totais
    ]

    if totais:
        linhas = totais

    elif len(linhas) != 1 or normalizar(linhas[0].categoria):
        return None, "sem total inequívoco"

    valores = []

    for emissao in linhas:
        unidade = normalizar(
            emissao.unidade_normalizada
        ).replace(" ", "")

        valor = numero(
            emissao.valor_normalizado
        )

        if (
            unidade != "tco2e"
            or valor is None
            or normalizar(emissao.status_validacao) in {
                "erro",
                "invalido",
                "rejeitado",
                "reprovado",
            }
        ):
            return None, "valor ou unidade não confirmados"

        valores.append(valor)

    if len(set(valores)) != 1:
        return None, "totais conflitantes"

    return valores[0], "valor extraído"


def montar_resumo(db, relatorio):
    ano = relatorio.ano_referencia

    atual = db.scalars(
        select(Emissao)
        .options(
            joinedload(Emissao.escopo)
        )
        .where(
            Emissao.id_relatorio == relatorio.id
        )
    ).all()

    anteriores = db.scalars(
        select(Emissao)
        .join(Relatorio)
        .options(
            joinedload(Emissao.escopo)
        )
        .where(
            Relatorio.id_empresa == relatorio.id_empresa,
            Relatorio.id != relatorio.id,
            Relatorio.status_processamento.in_(
                # "transformado" é o status gravado pelo pipeline de linha de comando.
                ["concluido", "processado", "sucesso", "transformado"]
            ),
            Emissao.ano_referencia == ano - 1,
        )
    ).all()

    grupos = {}

    for emissao in anteriores:
        grupos.setdefault(
            emissao.id_relatorio,
            [],
        ).append(emissao)

    empresa = relatorio.empresa.razao_social

    titulo = (
        f"Central ESG | Emissões de {empresa} | {ano}"
    )

    cabecalho = [
        "Escopo",
        str(ano - 1),
        str(ano),
        "Variação",
        "Percentual",
        "Base",
    ]

    linhas = []

    for escopo in (
        "Escopo 1",
        "Escopo 2",
        "Escopo 3",
    ):
        valor_atual, motivo_atual = valor_escopo(
            atual,
            ano,
            escopo,
        )

        anterior, motivo_base = valor_escopo(
            atual,
            ano - 1,
            escopo,
        )

        base = "Mesmo PDF"

        if motivo_base == "sem dados":
            candidatos = []

            for id_relatorio, registros in grupos.items():
                valor, motivo = valor_escopo(
                    registros,
                    ano - 1,
                    escopo,
                )

                if valor is not None:
                    candidatos.append(
                        (valor, id_relatorio)
                    )

            if len(candidatos) == 1:
                anterior, origem = candidatos[0]
                base = f"Relatório #{origem}"

            else:
                motivo_base = (
                    "mais de um relatório de base"
                    if candidatos
                    else "sem base para comparação"
                )

        variacao = "Sem comparação"
        percentual = "Não calculado"

        if valor_atual is None:
            base = motivo_atual

        elif anterior is None:
            base = motivo_base

        else:
            diferenca = valor_atual - anterior

            direcao = (
                "Aumento"
                if diferenca > 0
                else "Redução"
                if diferenca < 0
                else "Sem alteração"
            )

            variacao = (
                f"{direcao}: "
                f"{formatar(abs(diferenca))} tCO₂e"
            )

            if anterior > 0:
                percentual = (
                    f"{formatar(diferenca / anterior * 100)}%"
                )

            else:
                percentual = "Base zero ou negativa"

        linhas.append(
            [
                escopo,
                formatar(anterior),
                formatar(valor_atual),
                variacao,
                percentual,
                base,
            ]
        )

    nota = (
        "Comparação automática de valores extraídos dos PDFs, "
        "em tCO₂e. A comparabilidade de limites organizacionais, "
        "metodologia e modalidade do Escopo 2 precisa ser "
        "conferida nos documentos. Valores ausentes ou "
        "ambíguos não são tratados como zero."
    )

    texto = (
        f"Empresa: {empresa}\n"
        f"Ano de referência: {ano}\n"
        f"Documento: {relatorio.nome_arquivo}\n\n"
        + " | ".join(cabecalho)
        + "\n"
        + "\n".join(
            " | ".join(linha)
            for linha in linhas
        )
        + "\n\n"
        + nota
    )

    tabela = (
        "<tr>"
        + "".join(
            '<th style="padding:10px;text-align:left;'
            'background:#edf6f1">'
            f"{escape(coluna)}</th>"
            for coluna in cabecalho
        )
        + "</tr>"
    )

    for linha in linhas:
        tabela += (
            "<tr>"
            + "".join(
                '<td style="padding:10px;'
                'border-bottom:1px solid #e5ece7">'
                f"{escape(coluna)}</td>"
                for coluna in linha
            )
            + "</tr>"
        )

    html = (
        '<html><body style="font-family:Arial,sans-serif;'
        'color:#304a3b;padding:20px">'
        '<h2 style="color:#0b655b">'
        "Central ESG — Comparativo de emissões</h2>"
        f"<p><strong>Empresa:</strong> {escape(empresa)}<br>"
        f"<strong>Ano:</strong> {ano}<br>"
        "<strong>Documento:</strong> "
        f"{escape(relatorio.nome_arquivo)}</p>"
        '<table style="border-collapse:collapse;font-size:13px">'
        f"{tabela}</table>"
        '<p style="font-size:12px;color:#6e8074">'
        f"{escape(nota)}</p>"
        "</body></html>"
    )

    return {
        "assunto": titulo.replace("\r", " ").replace("\n", " "),
        "texto": texto,
        "html": html,
        "caminho_pdf": relatorio.caminho_arquivo,
        "nome_pdf": relatorio.nome_arquivo,
        "hash_pdf": relatorio.hash_md5,
    }


def agendar_notificacoes(id_relatorio):
    ativo = os.getenv(
        "EMAIL_RELATORIOS_ATIVO",
        "false",
    ).lower() == "true"

    if not ativo:
        return {
            "status": "desativado",
            "ids": [],
        }

    emails = destinatarios()

    with SessionLocal() as db:
        relatorio = db.scalar(
            select(Relatorio)
            .where(
                Relatorio.id == id_relatorio
            )
            .with_for_update()
        )

        if (
            relatorio is None
            or relatorio.status_processamento != "concluido"
        ):
            raise ValueError(
                "O relatório ainda não foi concluído."
            )

        existentes = db.scalars(
            select(LogETL).where(
                LogETL.id_relatorio == id_relatorio,
                LogETL.etapa == ETAPA,
            )
        ).all()

        usados = {}

        for registro in existentes:
            dados = json.loads(
                registro.mensagem
            )

            usados[dados["destinatario"]] = registro

        resumo = montar_resumo(
            db,
            relatorio,
        )

        ids = []

        for email in emails:
            existente = usados.get(email)

            if existente is not None:
                if existente.status == "pendente":
                    ids.append(existente.id)

                continue

            dados = {
                **resumo,
                "destinatario": email,
                "message_id": make_msgid(
                    domain="central-esg.local"
                ),
            }

            registro = LogETL(
                id_relatorio=id_relatorio,
                etapa=ETAPA,
                status="pendente",
                mensagem=json.dumps(
                    dados,
                    ensure_ascii=False,
                ),
                data_criacao=agora(),
            )

            db.add(registro)
            db.flush()

            ids.append(registro.id)

        db.commit()

    return {
        "status": (
            "agendado"
            if ids
            else "ja_registrado"
        ),
        "ids": ids,
    }


def preparar_mensagem(dados):
    remetente = os.getenv(
        "EMAIL_USER",
        "",
    ).strip()

    senha = os.getenv(
        "EMAIL_PASSWORD",
        "",
    )

    if not remetente or not senha:
        raise ValueError(
            "Configure EMAIL_USER e EMAIL_PASSWORD."
        )

    msg = EmailMessage()

    msg["From"] = remetente
    msg["To"] = dados["destinatario"]
    msg["Subject"] = dados["assunto"]
    msg["Message-ID"] = dados["message_id"]

    texto = dados["texto"]
    html = dados["html"]
    anexo = None

    anexar = os.getenv(
        "EMAIL_RELATORIOS_ANEXAR_PDF",
        "true",
    ).lower() == "true"

    if anexar:
        caminho = Path(
            dados.get("caminho_pdf") or ""
        )

        if not caminho.is_absolute():
            caminho = BASE_DIR / caminho

        caminho = caminho.resolve()

        permitido = any(
            caminho.is_relative_to(pasta.resolve())
            for pasta in (
                BASE_DIR / "arquivos",
                BASE_DIR / "app" / "arquivos",
            )
        )

        if not permitido or not caminho.is_file():
            nota = (
                "PDF não anexado: arquivo indisponível."
            )

        elif caminho.stat().st_size > 15 * 1024 * 1024:
            nota = (
                "PDF não anexado: arquivo maior que 15 MB."
            )

        else:
            conteudo = caminho.read_bytes()

            if (
                len(conteudo) > 15 * 1024 * 1024
                or not conteudo.startswith(b"%PDF-")
                or hashlib.md5(conteudo).hexdigest()
                != dados.get("hash_pdf")
            ):
                nota = (
                    "PDF não anexado: não foi possível "
                    "confirmar o arquivo original."
                )

            else:
                anexo = conteudo
                nota = "PDF de origem anexado."

        texto += "\n\n" + nota

        html = html.replace(
            "</body>",
            f"<p>{escape(nota)}</p></body>",
        )

    msg.set_content(texto)

    msg.add_alternative(
        html,
        subtype="html",
    )

    if anexo is not None:
        nome = (
            str(dados["nome_pdf"])
            .replace("\\", "/")
            .split("/")[-1]
        )

        msg.add_attachment(
            anexo,
            maintype="application",
            subtype="pdf",
            filename=nome,
        )

    return msg, remetente, senha


class EntregaIncerta(Exception):
    pass


def transmitir(dados):
    msg, remetente, senha = preparar_mensagem(
        dados
    )

    host = os.getenv(
        "EMAIL_HOST",
        "smtp.gmail.com",
    )

    porta = int(
        os.getenv("EMAIL_PORT", "587")
    )

    contexto = ssl.create_default_context()

    servidor = None

    try:
        if porta == 465:
            servidor = smtplib.SMTP_SSL(
                host,
                porta,
                timeout=30,
                context=contexto,
            )

        else:
            servidor = smtplib.SMTP(
                host,
                porta,
                timeout=30,
            )

            servidor.ehlo()

            servidor.starttls(
                context=contexto
            )

            servidor.ehlo()

        servidor.login(
            remetente,
            senha,
        )

        try:
            recusados = servidor.send_message(
                msg,
                from_addr=remetente,
                to_addrs=[
                    dados["destinatario"]
                ],
            )

        except (
            smtplib.SMTPRecipientsRefused,
            smtplib.SMTPSenderRefused,
            smtplib.SMTPDataError,
        ):
            raise

        except Exception as erro:
            raise EntregaIncerta(
                "Resultado SMTP não confirmado."
            ) from erro

        if recusados:
            raise smtplib.SMTPRecipientsRefused(
                recusados
            )

    finally:
        if servidor is not None:
            try:
                servidor.quit()

            except Exception:
                try:
                    servidor.close()

                except Exception:
                    pass


def enviar_notificacao(id_log):
    ativo = os.getenv(
        "EMAIL_RELATORIOS_ATIVO",
        "false",
    ).lower() == "true"

    if not ativo:
        return

    with SessionLocal() as db:
        obtido = db.execute(
            update(LogETL)
            .where(
                LogETL.id == id_log,
                LogETL.etapa == ETAPA,
                LogETL.status == "pendente",
            )
            .values(
                status="enviando",
                inicio=agora(),
                fim=None,
            )
        )

        db.commit()

        if obtido.rowcount != 1:
            return

        registro = db.get(
            LogETL,
            id_log,
        )

        if registro is None:
            return

        dados = json.loads(
            registro.mensagem
        )

    try:
        transmitir(dados)

        status = "enviado"
        erro = None

    except EntregaIncerta:
        status = "incerto"

        erro = (
            "Confirme com o destinatário "
            "antes de reenviar."
        )

    except Exception as falha:
        status = "erro"
        erro = type(falha).__name__

        logger.warning(
            "Falha no e-mail log=%s tipo=%s",
            id_log,
            erro,
        )

    with SessionLocal() as db:
        registro = db.get(
            LogETL,
            id_log,
        )

        if registro is not None:
            registro.status = status
            registro.fim = agora()

            dados["erro"] = erro

            registro.mensagem = json.dumps(
                dados,
                ensure_ascii=False,
            )

            db.commit()


def processar_pendentes():
    with SessionLocal() as db:
        ids = db.scalars(
            select(LogETL.id).where(
                LogETL.etapa == ETAPA,
                LogETL.status == "pendente",
            )
        ).all()

    for id_log in ids:
        enviar_notificacao(id_log)


def tentar_novamente(id_log):
    with SessionLocal() as db:
        resultado = db.execute(
            update(LogETL)
            .where(
                LogETL.id == id_log,
                LogETL.etapa == ETAPA,
                LogETL.status == "erro",
            )
            .values(
                status="pendente",
                fim=None,
            )
        )

        db.commit()

        if resultado.rowcount != 1:
            raise ValueError(
                "Somente registros com status erro "
                "podem ser reenviados."
            )

    enviar_notificacao(id_log)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--tentar",
        type=int,
    )

    argumentos = parser.parse_args()

    if argumentos.tentar is not None:
        tentar_novamente(
            argumentos.tentar
        )

    else:
        processar_pendentes()