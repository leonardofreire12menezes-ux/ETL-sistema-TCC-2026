import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

from app.db.settings import DB_CONFIG

DATABASE_URL = (
    f"postgresql://"
    f"{DB_CONFIG['user']}:"
    f"{DB_CONFIG['password']}@"
    f"{DB_CONFIG['host']}:"
    f"{DB_CONFIG['port']}/"
    f"{DB_CONFIG['dbname']}"
)

# SQL_ECHO=true imprime todo o SQL (útil só para depuração; expõe e-mails e hashes no terminal).
# Sem limite explícito, o psycopg espera até 130 s por conexão e a página fica "carregando" para sempre
# quando o banco está fora do ar. Com 5 s por tentativa, a API responde 503 rápido (ver app/main.py).
engine = create_engine(
    DATABASE_URL,
    echo=os.getenv("SQL_ECHO", "false").lower() == "true",
    connect_args={"connect_timeout": int(os.getenv("DB_CONNECT_TIMEOUT", "5"))},
    pool_timeout=10,
    pool_pre_ping=True,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def get_db():
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()