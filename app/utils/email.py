import os
import smtplib
import ssl

from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from html import escape

from dotenv import load_dotenv

load_dotenv()

EMAIL_HOST = os.getenv("EMAIL_HOST", "smtp.gmail.com")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_USER = os.getenv("EMAIL_USER")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD")


def enviar_codigo_verificacao(destinatario: str, codigo: str):
    enviar_codigo(
        destinatario=destinatario,
        codigo=codigo,
        assunto="Código de verificação - Central ESG",
        instrucao="Recebemos uma solicitação para verificar seu endereço de e-mail.",
        rotulo="Seu código de verificação é:",
        aviso="Se você não realizou este cadastro, ignore este e-mail.",
    )


def enviar_codigo_recuperacao(destinatario: str, codigo: str):
    enviar_codigo(
        destinatario=destinatario,
        codigo=codigo,
        assunto="Recuperação de senha - Central ESG",
        instrucao="Recebemos uma solicitação para redefinir sua senha.",
        rotulo="Seu código de recuperação é:",
        aviso="Se você não solicitou a recuperação de senha, ignore este e-mail.",
    )


def enviar_codigo(
    destinatario: str,
    codigo: str,
    assunto: str,
    instrucao: str,
    rotulo: str,
    aviso: str,
):
    if not EMAIL_USER or not EMAIL_PASSWORD:
        raise RuntimeError(
            "EMAIL_USER e EMAIL_PASSWORD não foram configurados no .env."
        )

    mensagem = MIMEMultipart("alternative")
    mensagem["Subject"] = assunto
    mensagem["From"] = EMAIL_USER
    mensagem["To"] = destinatario

    texto = f"""Olá!

{instrucao}

{rotulo}

{codigo}

Este código é válido por 10 minutos.

{aviso}

Central ESG
"""

    html = f"""<!doctype html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
</head>
<body style="margin:0;padding:30px;background:#f4f7f6;font-family:Arial,sans-serif;">
    <div style="max-width:500px;margin:auto;background:#fff;padding:30px;border-radius:12px;">
        <h2 style="margin-top:0;color:#087f70;">Central ESG</h2>
        <p>Olá!</p>
        <p>{escape(instrucao)}</p>
        <p>{escape(rotulo)}</p>
        <div style="margin:25px 0;padding:18px;text-align:center;background:#f1f7f5;border-radius:10px;font-size:32px;font-weight:bold;letter-spacing:8px;color:#087f70;">
            {escape(codigo)}
        </div>
        <p>Este código é válido por <strong>10 minutos</strong>.</p>
        <p style="color:#777;font-size:13px;">{escape(aviso)}</p>
        <hr>
        <p style="color:#777;font-size:12px;">Central ESG</p>
    </div>
</body>
</html>
"""

    mensagem.attach(MIMEText(texto, "plain", "utf-8"))
    mensagem.attach(MIMEText(html, "html", "utf-8"))

    with smtplib.SMTP(EMAIL_HOST, EMAIL_PORT, timeout=15) as servidor:
        servidor.starttls(context=ssl.create_default_context())
        servidor.login(EMAIL_USER, EMAIL_PASSWORD)
        servidor.sendmail(EMAIL_USER, destinatario, mensagem.as_string())