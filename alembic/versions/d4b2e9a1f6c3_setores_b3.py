"""cadastra os setores econômicos da B3 (RF07)

Revision ID: d4b2e9a1f6c3
Revises: c7325aa83c55
Create Date: 2026-11-09 19:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd4b2e9a1f6c3'
down_revision: Union[str, Sequence[str], None] = 'c7325aa83c55'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Classificação setorial da B3 (setores econômicos). O código segue a ordem da B3.
SETORES = [
    ("B3-01", "Petróleo, Gás e Biocombustíveis"),
    ("B3-02", "Materiais Básicos"),
    ("B3-03", "Bens Industriais"),
    ("B3-04", "Consumo não Cíclico"),
    ("B3-05", "Consumo Cíclico"),
    ("B3-06", "Saúde"),
    ("B3-07", "Tecnologia da Informação"),
    ("B3-08", "Comunicações"),
    ("B3-09", "Utilidade Pública"),
    ("B3-10", "Financeiro"),
    ("B3-11", "Outros"),
    ("NAO-INFORMADO", "Não informado"),
]


def upgrade() -> None:
    conexao = op.get_bind()
    for codigo, nome in SETORES:
        existe = conexao.execute(sa.text("select 1 from setores where nome = :nome"), {"nome": nome}).first()
        if existe:
            continue
        conexao.execute(
            sa.text(
                "insert into setores (nome, codigo, descricao, data_criacao, data_modificacao) "
                "values (:nome, :codigo, :descricao, now(), now())"
            ),
            {"nome": nome, "codigo": codigo, "descricao": "Classificação setorial da B3" if codigo.startswith("B3") else "Setor ainda não informado."},
        )


def downgrade() -> None:
    conexao = op.get_bind()
    for codigo, nome in SETORES:
        if codigo == "NAO-INFORMADO":
            continue
        conexao.execute(
            sa.text("delete from setores where codigo = :codigo and not exists (select 1 from empresas e where e.id_setor = setores.id)"),
            {"codigo": codigo},
        )
