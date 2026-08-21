# Declarando as tabelas do banco, vamos usar SQLAlchemy para montar.
from typing import List, Optional
from datetime import datetime
from sqlalchemy import ForeignKey, String, BigInteger, Boolean, DateTime, Integer, Numeric, Text, TIMESTAMP
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass

# Tabela de setores
class Setor(Base):
    __tablename__ = "setores"

    # Chave primaria e usar tipo BIGITIM.
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    nome: Mapped[str] = mapped_column(String(250))
    descricao: Mapped[Optional[str]] = mapped_column(String(250))

    # Data de criação
    data_criacao: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True))
    # Data de modificação caso tenha.
    data_modificacao: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True))

    # Usar para log, saber se os dados estão passando pela tabela
    def __repr__(self) -> str:
        return f"Setor(id={self.id!r}, nome={self.nome!r}, descricao={self.descricao!r}, data_criacao={self.data_criacao!r}, data_modificacao{self.data_modificacao!r})"