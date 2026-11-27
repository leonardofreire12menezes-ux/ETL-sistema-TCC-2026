from typing import List, Optional
from datetime import datetime, timezone

from sqlalchemy import (ForeignKey, String, BigInteger, Boolean, Integer, Numeric, Text, TIMESTAMP,)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass

# TABELA: SETOR
class Setor(Base):
    __tablename__ = "setores"

    # Chave primária
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    # Nome do setor
    nome: Mapped[str] = mapped_column(String(250), nullable=False)

    # Código da classificação do setor
    # Exemplo: código CNAE ou SASB
    codigo: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # Descrição do setor
    descricao: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Data de criação
    data_criacao: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)

    # Data da última modificação
    data_modificacao: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)

    # Relacionamento:
    # Um setor pode possuir várias empresas.
    empresas: Mapped[List["Empresa"]] = relationship(back_populates="setor")

    def __repr__(self) -> str:
        return (
            f"Setor("
            f"id={self.id!r}, "
            f"nome={self.nome!r}, "
            f"codigo={self.codigo!r}, "
            f"descricao={self.descricao!r}, "
            f"data_criacao={self.data_criacao!r}, "
            f"data_modificacao={self.data_modificacao!r}"
            f")"
        )

# TABELA: EMPRESA
class Empresa(Base):
    __tablename__ = "empresas"

    # Chave primária
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    # CNPJ da empresa
    cnpj: Mapped[Optional[str]] = mapped_column(String(18), unique=True, nullable=True)

    # Razão social
    razao_social: Mapped[str] = mapped_column(String(250), nullable=False)

    # Chave estrangeira para setores
    id_setor: Mapped[int] = mapped_column(ForeignKey("setores.id"), nullable=False)

    # Porte da empresa
    porte: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # País da empresa
    pais: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # Data de criação
    data_criacao: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )

    # Data da última modificação
    data_modificacao: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )

    # Relacionamento:
    # Muitas empresas pertencem a um setor.
    setor: Mapped["Setor"] = relationship(back_populates="empresas")

    # Uma empresa pode possuir vários relatórios.
    relatorios: Mapped[List["Relatorio"]] = relationship(back_populates="empresa")

    def __repr__(self) -> str:
        return (
            f"Empresa("
            f"id={self.id!r}, "
            f"cnpj={self.cnpj!r}, "
            f"razao_social={self.razao_social!r}, "
            f"id_setor={self.id_setor!r}, "
            f"porte={self.porte!r}, "
            f"pais={self.pais!r}, "
            f"data_criacao={self.data_criacao!r}, "
            f"data_modificacao={self.data_modificacao!r}"
            f")"
        )

# TABELA: RELATORIO
class Relatorio(Base):
    __tablename__ = "relatorios"

    # Chave primária
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    # Empresa proprietária do relatório
    id_empresa: Mapped[int] = mapped_column(ForeignKey("empresas.id"), nullable=False)

    # Nome do arquivo enviado
    nome_arquivo: Mapped[str] = mapped_column(String(255), nullable=False)

    # Tipo do relatório
    # Exemplo: Relatório ESG, Relatório de Sustentabilidade etc.
    tipo_relatorio: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # Ano ao qual o relatório se refere
    ano_referencia: Mapped[int] = mapped_column(Integer, nullable=False)

    # Hash MD5 utilizado para identificar o documento e evitar processamento duplicado.
    hash_md5: Mapped[Optional[str]] = mapped_column(
        String(32), unique=True, nullable=True
    )

    # Local onde o arquivo está armazenado
    caminho_arquivo: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # Data em que o arquivo foi enviado
    data_upload: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )

    # Situação atual do processamento
    # Exemplo: pendente, processando, concluido, erro
    status_processamento: Mapped[Optional[str]] = mapped_column(
        String(50), nullable=True
    )

    # Auditoria
    data_criacao: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )

    data_modificacao: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )

    # Relacionamento com empresa
    empresa: Mapped["Empresa"] = relationship(back_populates="relatorios")

    # Um relatório pode possuir várias emissões.
    emissoes: Mapped[List["Emissao"]] = relationship(back_populates="relatorio")

    # Um relatório pode possuir vários logs de ETL.
    logs_etl: Mapped[List["LogETL"]] = relationship(back_populates="relatorio")

    def __repr__(self) -> str:
        return (
            f"Relatorio("
            f"id={self.id!r}, "
            f"id_empresa={self.id_empresa!r}, "
            f"nome_arquivo={self.nome_arquivo!r}, "
            f"ano_referencia={self.ano_referencia!r}, "
            f"hash_md5={self.hash_md5!r}, "
            f"status_processamento={self.status_processamento!r}"
            f")"
        )


# TABELA: ESCOPO
class Escopo(Base):
    __tablename__ = "escopos"

    # Chave primária
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    # Nome do escopo
    # Exemplo: Escopo 1, Escopo 2, Escopo 3
    nome: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)

    # Descrição do escopo
    descricao: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Categoria relacionada ao escopo
    categoria: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)

    # Auditoria
    data_criacao: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )

    data_modificacao: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )

    # Um escopo pode possuir várias emissões.
    emissoes: Mapped[List["Emissao"]] = relationship(back_populates="escopo")

    def __repr__(self) -> str:
        return (
            f"Escopo("
            f"id={self.id!r}, "
            f"nome={self.nome!r}, "
            f"descricao={self.descricao!r}, "
            f"categoria={self.categoria!r}"
            f")"
        )


# TABELA: EMISSAO
class Emissao(Base):
    __tablename__ = "emissoes"

    # Chave primária
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    # Relatório de origem da emissão
    id_relatorio: Mapped[int] = mapped_column(
        ForeignKey("relatorios.id"), nullable=False
    )

    # Escopo ao qual a emissão pertence
    id_escopo: Mapped[int] = mapped_column(ForeignKey("escopos.id"), nullable=False)

    # Ano de referência da emissão
    ano_referencia: Mapped[int] = mapped_column(Integer, nullable=False)

    # Categoria da emissão
    categoria: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)

    # Valor encontrado originalmente no relatório
    valor_original: Mapped[Optional[float]] = mapped_column(
        Numeric(20, 4), nullable=True
    )

    # Unidade encontrada originalmente
    # Exemplo: kg CO2, tCO2, MWh etc.
    unidade_original: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # Valor convertido para o padrão do sistema
    valor_normalizado: Mapped[Optional[float]] = mapped_column(
        Numeric(20, 4), nullable=True
    )

    # Unidade padronizada
    # Padrão do projeto: tCO2e
    unidade_normalizada: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True
    )

    # Status da validação do valor
    status_validacao: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Observação feita durante a validação
    observacao_validacao: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Auditoria
    data_criacao: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )

    data_modificacao: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )

    # Relacionamento com relatório
    relatorio: Mapped["Relatorio"] = relationship(back_populates="emissoes")

    # Relacionamento com escopo
    escopo: Mapped["Escopo"] = relationship(back_populates="emissoes")

    # Uma emissão possui uma única linhagem.
    linhagem: Mapped[Optional["Linhagem"]] = relationship(
        back_populates="emissao", uselist=False
    )

    # Uma emissão pode possuir vários alertas.
    alertas: Mapped[List["Alerta"]] = relationship(back_populates="emissao")

    def __repr__(self) -> str:
        return (
            f"Emissao("
            f"id={self.id!r}, "
            f"id_relatorio={self.id_relatorio!r}, "
            f"id_escopo={self.id_escopo!r}, "
            f"ano_referencia={self.ano_referencia!r}, "
            f"categoria={self.categoria!r}, "
            f"valor_original={self.valor_original!r}, "
            f"valor_normalizado={self.valor_normalizado!r}, "
            f"unidade_normalizada={self.unidade_normalizada!r}, "
            f"status_validacao={self.status_validacao!r}"
            f")"
        )


# TABELA: LINHAGEM
class Linhagem(Base):
    __tablename__ = "linhagens"

    # Chave primária
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    # Emissão à qual essa linhagem pertence.
    #
    # unique=True é importante porque o relacionamento é 1:1:
    # uma emissão possui apenas uma linhagem.
    id_emissao: Mapped[int] = mapped_column(
        ForeignKey("emissoes.id"), unique=True, nullable=False
    )

    # Página do PDF onde o valor foi encontrado
    pagina: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Coordenada X no documento
    coordenada_x: Mapped[Optional[float]] = mapped_column(Numeric, nullable=True)

    # Coordenada Y no documento
    coordenada_y: Mapped[Optional[float]] = mapped_column(Numeric, nullable=True)

    # Largura da região identificada
    largura: Mapped[Optional[float]] = mapped_column(Numeric, nullable=True)

    # Altura da região identificada
    altura: Mapped[Optional[float]] = mapped_column(Numeric, nullable=True)

    # Texto que foi extraído do PDF
    trecho_extraido: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Data de criação
    data_criacao: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )

    # Relacionamento 1:1 com emissão
    emissao: Mapped["Emissao"] = relationship(back_populates="linhagem")

    def __repr__(self) -> str:
        return (
            f"Linhagem("
            f"id={self.id!r}, "
            f"id_emissao={self.id_emissao!r}, "
            f"pagina={self.pagina!r}, "
            f"coordenada_x={self.coordenada_x!r}, "
            f"coordenada_y={self.coordenada_y!r}, "
            f"largura={self.largura!r}, "
            f"altura={self.altura!r}"
            f")"
        )


# TABELA: ALERTA
class Alerta(Base):
    __tablename__ = "alertas"

    # Chave primária
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    # Emissão responsável pelo alerta
    id_emissao: Mapped[int] = mapped_column(ForeignKey("emissoes.id"), nullable=False)

    # Tipo do alerta
    tipo: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # Nível de severidade
    # Exemplo: baixo, médio, alto, crítico
    severidade: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Descrição do alerta
    descricao: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Variação encontrada
    percentual_variacao: Mapped[Optional[float]] = mapped_column(Numeric, nullable=True)

    # Limiar que foi ultrapassado
    limiar: Mapped[Optional[float]] = mapped_column(Numeric, nullable=True)

    # Data em que o alerta foi gerado
    data_alerta: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )

    # Indica se o usuário já visualizou o alerta
    visualizado: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Auditoria
    data_criacao: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )

    # Relacionamento com emissão
    emissao: Mapped["Emissao"] = relationship(back_populates="alertas")

    def __repr__(self) -> str:
        return (
            f"Alerta("
            f"id={self.id!r}, "
            f"id_emissao={self.id_emissao!r}, "
            f"tipo={self.tipo!r}, "
            f"severidade={self.severidade!r}, "
            f"percentual_variacao={self.percentual_variacao!r}, "
            f"limiar={self.limiar!r}, "
            f"visualizado={self.visualizado!r}"
            f")"
        )

# TABELA: USUARIO
class Usuario(Base):
    __tablename__ = "usuarios"

    # Chave primária
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    # Nome do usuário
    nome: Mapped[str] = mapped_column(String(250), nullable=False)

    # E-mail utilizado para autenticação
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)

    # Senha armazenada em formato de hash
    senha_hash: Mapped[str] = mapped_column(String(255), nullable=False)

    # Perfil do usuário
    # Analista, Auditor ou Administrador
    perfil: Mapped[str] = mapped_column(String(50), nullable=False)

    # Indica se o usuário está ativo
    ativo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Indica se o e-mail do usuário foi confirmado
    email_verificado: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Hash do código de verificação enviado por e-mail
    codigo_verificacao_hash: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    # Data e hora de expiração do código de verificação
    codigo_verificacao_expira_em: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP(timezone=True), nullable=True)

    codigo_recuperacao_hash: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    codigo_recuperacao_expira_em: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP(timezone=True), nullable=True)

    # Data de criação
    data_criacao: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    # Data da última modificação
    data_modificacao: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc)
    )

    # Último acesso do usuário
    ultimo_acesso: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=True
    )

    def __repr__(self) -> str:
        return (
            f"Usuario("
            f"id={self.id!r}, "
            f"nome={self.nome!r}, "
            f"email={self.email!r}, "
            f"perfil={self.perfil!r}, "
            f"ativo={self.ativo!r}, "
            f"email_verificado={self.email_verificado!r}, "
            f"codigo_verificacao_expira_em={self.codigo_verificacao_expira_em!r}, "
            f"ultimo_acesso={self.ultimo_acesso!r}"
            f")"
        )

# TABELA: LOG ETL
class LogETL(Base):
    __tablename__ = "logs_etl"

    # Chave primária
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    # Relatório que está sendo processado
    id_relatorio: Mapped[int] = mapped_column(
        ForeignKey("relatorios.id"), nullable=False
    )

    # Etapa do pipeline
    # Exemplo: extração, transformação, validação, carga
    etapa: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # Status da etapa
    # Exemplo: iniciado, concluido, erro
    status: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Mensagem produzida pelo processamento
    mensagem: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Momento em que a etapa iniciou
    inicio: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )

    # Momento em que a etapa terminou
    fim: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )

    # Tempo total de execução em milissegundos
    tempo_execucao_ms: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)

    # Data de criação do registro
    data_criacao: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )

    # Relacionamento com relatório
    relatorio: Mapped["Relatorio"] = relationship(back_populates="logs_etl")

    def __repr__(self) -> str:
        return (
            f"LogETL("
            f"id={self.id!r}, "
            f"id_relatorio={self.id_relatorio!r}, "
            f"etapa={self.etapa!r}, "
            f"status={self.status!r}, "
            f"inicio={self.inicio!r}, "
            f"fim={self.fim!r}, "
            f"tempo_execucao_ms={self.tempo_execucao_ms!r}"
            f")"
        )