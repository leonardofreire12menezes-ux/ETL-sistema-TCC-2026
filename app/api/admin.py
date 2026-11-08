import os
from getpass import getpass

from sqlalchemy import select

from app.db.database import SessionLocal
from app.db.models import Usuario
from app.api.auth import obter_hash_senha, validar_forca_senha
from datetime import datetime, timezone


def criar_admin():
    email = (
        os.getenv("ADMIN_EMAIL")
        or input("E-mail do administrador: ")
    ).strip().lower()

    nome = (
        os.getenv("ADMIN_NOME")
        or "Administrador"
    ).strip()

    if not email or "@" not in email:
        raise ValueError("Informe um e-mail válido.")

    with SessionLocal() as db:
        usuario = db.scalar(
            select(Usuario).where(
                Usuario.email == email
            )
        )

        agora = datetime.now(timezone.utc)

        if usuario is not None:
            # Promove a conta existente, mantendo sua senha.
            usuario.perfil = "Administrador"
            usuario.ativo = True
            usuario.email_verificado = True
            usuario.data_modificacao = agora

            mensagem = (
                "Conta existente definida como administradora. "
                "Continue usando a senha que ela já possuía."
            )

        else:
            senha = (
                os.getenv("ADMIN_SENHA")
                or getpass("Senha do administrador: ")
            )

            if not validar_forca_senha(senha):
                raise ValueError(
                    "A senha precisa ter pelo menos 8 caracteres, "
                    "maiúscula, minúscula, número e símbolo."
                )

            usuario = Usuario(
                nome=nome,
                email=email,
                senha_hash=obter_hash_senha(senha),
                perfil="Administrador",
                ativo=True,
                email_verificado=True,
                data_criacao=agora,
                data_modificacao=agora,
            )

            db.add(usuario)

            mensagem = "Conta administradora criada com sucesso."

        db.commit()

        print(mensagem)
        print(f"E-mail: {email}")


if __name__ == "__main__":
    criar_admin()