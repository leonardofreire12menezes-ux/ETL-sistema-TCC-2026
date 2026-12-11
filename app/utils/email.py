import os
import smtplib

from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from dotenv import load_dotenv

load_dotenv()

EMAIL_HOST = os.getenv(
    "EMAIL_HOST",
    "smtp.gmail.com"
)

EMAIL_PORT = int(
    os.getenv(
        "EMAIL_PORT",
        "587"
    )
)

EMAIL_USER = os.getenv("EMAIL_USER")

EMAIL_PASSWORD = os.getenv(
    "EMAIL_PASSWORD"
)


def enviar_codigo_verificacao(
    destinatario: str,
    codigo: str
):
    """
    Envia o código de verificação
    para o endereço de e-mail informado.
    """

    if not EMAIL_USER or not EMAIL_PASSWORD:
        raise RuntimeError(
            "EMAIL_USER e EMAIL_PASSWORD "
            "não foram configurados no .env."
        )

    mensagem = MIMEMultipart("alternative")

    mensagem["Subject"] = (
        "Código de verificação - Central ESG"
    )

    mensagem["From"] = EMAIL_USER

    mensagem["To"] = destinatario

    texto = f"""
Olá!

Recebemos uma solicitação para verificar
seu endereço de e-mail na plataforma Central ESG.

Seu código de verificação é:

{codigo}

Este código é válido por 10 minutos.

Se você não realizou este cadastro,
ignore este e-mail.

Central ESG
"""

    html = f"""
<!DOCTYPE html>
<html lang="pt-BR">

<head>
    <meta charset="UTF-8">
</head>

<body style="
    margin: 0;
    padding: 30px;
    background-color: #f4f7f6;
    font-family: Arial, sans-serif;
">

    <div style="
        max-width: 500px;
        margin: auto;
        background: #ffffff;
        padding: 30px;
        border-radius: 12px;
    ">

        <h2 style="
            margin-top: 0;
            color: #087f70;
        ">
            Central ESG
        </h2>

        <p>
            Olá!
        </p>

        <p>
            Recebemos uma solicitação para verificar
            seu endereço de e-mail na plataforma
            <strong>Central ESG</strong>.
        </p>

        <p>
            Seu código de verificação é:
        </p>

        <div style="
            margin: 25px 0;
            padding: 18px;
            text-align: center;
            background-color: #f1f7f5;
            border-radius: 10px;
            font-size: 32px;
            font-weight: bold;
            letter-spacing: 8px;
            color: #087f70;
        ">
            {codigo}
        </div>

        <p>
            Este código é válido por
            <strong>10 minutos</strong>.
        </p>

        <p style="
            color: #777;
            font-size: 13px;
        ">
            Se você não realizou este cadastro,
            ignore este e-mail.
        </p>

        <hr>

        <p style="
            color: #777;
            font-size: 12px;
        ">
            Central ESG
        </p>

    </div>

</body>

</html>
"""

    mensagem.attach(
        MIMEText(texto, "plain", "utf-8")
    )

    mensagem.attach(
        MIMEText(html, "html", "utf-8")
    )

    with smtplib.SMTP(
        EMAIL_HOST,
        EMAIL_PORT
    ) as servidor:

        servidor.starttls()

        servidor.login(
            EMAIL_USER,
            EMAIL_PASSWORD
        )

        servidor.sendmail(
            EMAIL_USER,
            destinatario,
            mensagem.as_string()
        )