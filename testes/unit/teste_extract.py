from pathlib import Path
import hashlib
import pymupdf

import app.etl.extract as extract

from unittest.mock import patch
from datetime import datetime, timezone
from app.etl.extract import extrair_texto_e_tabelas_pdf
from app.etl.extract import calcular_md5
from app.etl.extract import extrair_pdf
from app.etl.extract import encontrar_pdfs
from app.etl.extract import documento_existe
from app.db.database import SessionLocal
from app.db.models import Relatorio, Empresa


# Cenarios positivos dentro da aplicação, Caixa Branca!
# Primeiro teste
def test_calcular_md5():
    print("\n" + "=" * 60)
    print("TESTE UNITÁRIO - CÁLCULO DE MD5")
    print("=" * 60)

    caminho = Path("testes/unit/arquivo_teste.txt")
    conteudo = "teste de arquivo"

    print("[1] Criando arquivo:")
    print(f" {caminho}")

    caminho.parent.mkdir(parents=True, exist_ok=True)

    with open(caminho, "w", encoding="utf-8") as arquivo:
        arquivo.write(conteudo)

    print("[2] Arquivo criado com sucesso.")
    print(f"Nome: {caminho.name}")
    print(f"Tamanho: {caminho.stat().st_size} bytes")

    print("[3] Conteúdo armazenado no arquivo:")
    print(f"'{conteudo}'")

    print("[4] Executando calcular_md5()...")

    resultado = calcular_md5(caminho)

    print("MD5 calculado pelo sistema:")
    print(f"{resultado}")

    esperado = hashlib.md5(conteudo.encode("utf-8")).hexdigest()

    print("[5] MD5 esperado:")
    print(f"{esperado}")

    assert resultado == esperado

    print("[6] Resultado:")
    print("MD5 calculado = MD5 esperado")
    print("TESTE APROVADO")
    print("=" * 60)


# Segundo teste
def test_extrair_texto_e_tabelas_pdf():
    print("\n" + "=" * 70)
    print("TESTE UNITÁRIO - EXTRAÇÃO DE TEXTO E TABELAS DO PDF")
    print("=" * 70)

    # Caminho do PDF de teste
    caminho = "testes/unit/pdf_teste.pdf"

    # Conteúdo que será inserido no PDF
    texto = (
        "RELATÓRIO DE SUSTENTABILIDADE\n"
        "Empresa: Empresa Teste LTDA\n"
        "Ano de referência: 2025\n"
        "Emissões de Escopo 1: 150 tCO2e\n"
        "Emissões de Escopo 2: 200 tCO2e\n"
        "Emissões de Escopo 3: 500 tCO2e\n"
    )

    print("[1] Criando PDF de teste:")
    print(f"    {caminho}")

    # Cria o documento PDF
    documento = pymupdf.open()

    # Cria uma página
    pagina = documento.new_page()

    # Insere o texto
    pagina.insert_text((50, 50), texto, fontsize=12)

    # Salva o PDF
    documento.save(caminho)

    # Fecha o documento
    documento.close()

    print("[2] PDF criado com sucesso.")
    print(f"Nome: pdf_teste.pdf")

    print("\n[3] Conteúdo inserido no PDF:")
    print("--------------------------------------")
    print(texto)
    print("--------------------------------------")

    print("[4] Executando extrair_texto_e_tabelas_pdf()...")

    # Executa a função real do ETL
    resultado = extrair_texto_e_tabelas_pdf(caminho)

    print("\n[5] Resultado da extração:")
    print(f"Tipo do resultado: {type(resultado).__name__}")
    print(f"Quantidade de páginas: {len(resultado)}")

    for pagina in resultado:
        print(f"\n    Página: {pagina['pagina']}")
        print("Texto extraído:")
        print("--------------------------------------")
        print(pagina["texto"])
        print("--------------------------------------")

    # Verificações
    print("\n[6] Verificações:")

    assert isinstance(resultado, list)
    print("Resultado é uma lista: OK")

    assert len(resultado) == 1
    print("PDF possui 1 página: OK")

    assert resultado[0]["pagina"] == 1
    print("Página identificada corretamente: OK")

    assert "RELATÓRIO DE SUSTENTABILIDADE" in resultado[0]["texto"]
    print("Título extraído: OK")

    assert "Empresa Teste LTDA" in resultado[0]["texto"]
    print("Empresa extraída: OK")

    assert "2025" in resultado[0]["texto"]
    print("Ano extraído: OK")

    assert "Escopo 1: 150 tCO2e" in resultado[0]["texto"]
    print("Escopo 1 extraído: OK")

    assert "Escopo 2: 200 tCO2e" in resultado[0]["texto"]
    print("Escopo 2 extraído: OK")

    assert "Escopo 3: 500 tCO2e" in resultado[0]["texto"]
    print("Escopo 3 extraído: OK")

    print("\n[7] Resultado:")
    print("TESTE APROVADO")
    print("=" * 70)

# Terceiro teste
def test_extrair_pdf():
    print("\n" + "=" * 70)
    print("TESTE UNITÁRIO - EXTRAÇÃO COMPLETA DO PDF")
    print("=" * 70)

    caminho = Path("testes/unit/pdf_teste.pdf")

    print("[1] Utilizando PDF de teste já existente:")
    print(f"{caminho}")

    assert caminho.exists()
    print("[2] PDF encontrado com sucesso.")
    print(f"Nome: {caminho.name}")
    print(f"Tamanho: {caminho.stat().st_size} bytes")

    print("\n[3] Executando extrair_pdf()...")

    resultado = extrair_pdf(caminho)

    print("\n[4] Resultado retornado pela função:")
    print("--------------------------------------")

    print("Nome do arquivo:")
    print(f"{resultado['nome_arquivo']}")

    print("\n Caminho do arquivo:")
    print(f"{resultado['caminho_arquivo']}")

    print("\n Hash MD5:")
    print(f"{resultado['hash_md5']}")

    print("\n Quantidade de páginas:")
    print(f"{resultado['quantidade_paginas']}")

    print("\n Páginas extraídas:")

    for pagina in resultado["paginas"]:
        print(f"\n Página: {pagina['pagina']}")
        print("Texto extraído:")
        print("--------------------------------------")
        print(f"{pagina['texto']}")
        print("--------------------------------------")

    print("\n[5] Verificações:")

    assert isinstance(resultado, dict)
    print("Resultado é um dicionário: OK")

    assert resultado["nome_arquivo"] == caminho.name
    print("Nome do arquivo identificado corretamente: OK")

    assert resultado["caminho_arquivo"] == str(caminho)
    print("Caminho do arquivo identificado corretamente: OK")

    md5_esperado = hashlib.md5(caminho.read_bytes()).hexdigest()

    assert resultado["hash_md5"] == md5_esperado
    print("Hash MD5 calculado corretamente: OK")

    assert resultado["quantidade_paginas"] == 1
    print("Quantidade de páginas identificada corretamente: OK")

    assert isinstance(resultado["paginas"], list)
    print("Lista de páginas retornada corretamente: OK")

    assert len(resultado["paginas"]) == 1
    print("Página extraída corretamente: OK")

    assert "RELATÓRIO DE SUSTENTABILIDADE" in resultado["paginas"][0]["texto"]
    print("Título do relatório extraído: OK")

    assert "Empresa Teste LTDA" in resultado["paginas"][0]["texto"]
    print("Empresa extraída: OK")

    assert "2025" in resultado["paginas"][0]["texto"]
    print("Ano extraído: OK")

    assert "Escopo 1: 150 tCO2e" in resultado["paginas"][0]["texto"]
    print("Escopo 1 extraído: OK")

    assert "Escopo 2: 200 tCO2e" in resultado["paginas"][0]["texto"]
    print("Escopo 2 extraído: OK")

    assert "Escopo 3: 500 tCO2e" in resultado["paginas"][0]["texto"]
    print("Escopo 3 extraído: OK")

    print("\n[6] Resultado:")
    print("Todas as verificações foram aprovadas.")
    print("TESTE APROVADO")
    print("=" * 70)

# Quarto teste
def test_encontrar_pdfs():
    print("\n" + "=" * 70)
    print("TESTE UNITÁRIO - LOCALIZAÇÃO DOS ARQUIVOS PDF")
    print("=" * 70)

    print("[1] Executando encontrar_pdfs()...")

    resultado = encontrar_pdfs()

    # 1. Exibição dos arquivos encontrados
    print("\n[2] Resultado da busca:")
    print(f"Quantidade de PDFs encontrados: {len(resultado)}")

    for indice, arquivo in enumerate(resultado, start=1):
        print(f"\n PDF {indice}:")
        print(f"Nome: {arquivo.name}")
        print(f"Caminho: {arquivo}")

    # 2. Verificações
    print("\n[3] Verificações:")

    assert isinstance(resultado, list)
    print("Resultado é uma lista: OK")

    assert len(resultado) > 0
    print("Pelo menos um PDF foi encontrado: OK")

    assert all(isinstance(arquivo, Path) for arquivo in resultado)
    print("Todos os resultados são objetos Path: OK")

    assert all(arquivo.suffix.lower() == ".pdf" for arquivo in resultado)
    print("Todos os arquivos possuem extensão .pdf: OK")

    assert all(arquivo.exists() for arquivo in resultado)
    print("Todos os arquivos encontrados existem: OK")

    # 3. Resultado final
    print("\n[4] Resultado:")
    print("Todas as verificações foram aprovadas.")
    print("TESTE APROVADO")
    print("=" * 70)

# Quinto teste 
def test_documento_existe():
    print("\n" + "=" * 70)
    print("TESTE UNITÁRIO - VERIFICAÇÃO DE DOCUMENTO EXISTENTE")
    print("=" * 70)

    # 1. Utilizar PDF de teste existente
    caminho = Path("testes/unit/pdf_teste.pdf")

    print("[1] Utilizando PDF de teste:")
    print(f"{caminho}")

    assert caminho.exists()

    print("PDF encontrado com sucesso.")
    print(f"Nome: {caminho.name}")
    print(f"Tamanho: {caminho.stat().st_size} bytes")

    # 2. Calcular MD5
    print("\n[2] Calculando MD5 do PDF...")

    hash_md5 = hashlib.md5(caminho.read_bytes()).hexdigest()

    print(f"MD5: {hash_md5}")

    # 3. Abrir banco
    print("\n[3] Abrindo conexão com o banco de dados...")

    db = SessionLocal()

    try:

        # 4. Localizar uma empresa existente
        print("[4] Procurando uma empresa para associar ao relatório...")

        empresa = db.query(Empresa).first()

        assert empresa is not None

        print("Empresa encontrada:")
        print(f"ID: {empresa.id}")
        print(f"Razão social: {empresa.razao_social}")

        # 5. Criar relatório temporário

        print("\n[5] Criando relatório temporário...")

        agora = datetime.now(timezone.utc)

        relatorio = Relatorio(
            id_empresa=empresa.id,
            nome_arquivo=caminho.name,
            tipo_relatorio="Relatório ESG - Teste",
            ano_referencia=2025,
            hash_md5=hash_md5,
            caminho_arquivo=str(caminho),
            data_criacao=agora,
            data_modificacao=agora,
            status_processamento="concluido"
        )

        db.add(relatorio)

        # Envia o INSERT para o banco sem confirmar definitivamente
        db.flush()

        print("Relatório criado temporariamente.")
        print(f"ID do relatório: {relatorio.id}")
        print(f"Hash MD5: {relatorio.hash_md5}")

        # 6. Executar documento_existe()
        print("\n[6] Executando documento_existe()...")

        resultado = documento_existe(db, hash_md5)

        print(f"Resultado retornado: {resultado}")

        # 7. Verificações
        print("\n[7] Verificações:")

        assert resultado is True
        print("Documento identificado como existente: OK")

        # 8. Resultado
        print("\n[8] Resultado:")
        print("O documento foi encontrado no banco de dados.")
        print("TESTE APROVADO")

        # Não grava o registro permanentemente
        db.rollback()

        print("\nRegistro temporário desfeito com ROLLBACK.")

    finally:
        db.close()

    print("=" * 70)

# Sexto teste ( Ultimo teste de caixa branca do Extract )
def test_executar_extracao():
    print("\n" + "=" * 70)
    print("TESTE UNITÁRIO - EXECUÇÃO DO PROCESSO DE EXTRAÇÃO")
    print("=" * 70)

    # 1. Utilizar PDF de teste existente
    caminho = Path("testes/unit/pdf_teste.pdf")

    print("[1] Utilizando PDF de teste:")
    print(f"{caminho}")

    assert caminho.exists()

    print("    PDF encontrado com sucesso.")
    print(f"    Nome: {caminho.name}")

    # 2. Dados simulados para o teste
    dados_pdf = {
        "nome_arquivo": caminho.name,
        "caminho_arquivo": str(caminho),
        "hash_md5": "md5_teste",
        "quantidade_paginas": 1,
        "paginas": [
            {
                "pagina": 1,
                "texto": "Relatório ESG - Empresa Teste"
            }
        ]
    }

    print("\n[2] Preparando dados simulados do PDF...")
    print(f"Nome: {dados_pdf['nome_arquivo']}")
    print(f"Páginas: {dados_pdf['quantidade_paginas']}")

    # 3. Criar sessão simulada
    class SessaoTeste:

        def __enter__(self):
            print("\n[3] Abrindo sessão de banco simulada...")
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            print("Sessão de banco simulada encerrada.")

        def rollback(self):
            print("Rollback executado.")

    # 4. Simular as dependências da função
    print("\n[4] Executando executar_extracao()...")

    with patch.object(
        extract,
        "encontrar_pdfs",
        return_value=[caminho]
    ), patch.object(
        extract,
        "calcular_md5",
        return_value="md5_teste"
    ), patch.object(
        extract,
        "documento_existe",
        return_value=False
    ), patch.object(
        extract,
        "extrair_pdf",
        return_value=dados_pdf
    ), patch.object(
        extract,
        "SessionLocal",
        return_value=SessaoTeste()
    ):

        resultado = extract.executar_extracao()

    # 5. Exibir resultado
    print("\n[5] Resultado retornado:")

    print(f"Tipo: {type(resultado).__name__}")
    print(f"Quantidade de documentos processados: {len(resultado)}")

    for documento in resultado:
        print("\n    Documento:")
        print(f"Nome: {documento['nome_arquivo']}")
        print(f"Hash: {documento['hash_md5']}")
        print(f"Páginas: {documento['quantidade_paginas']}")

    # 6. Verificações
    print("\n[6] Verificações:")

    assert isinstance(resultado, list)
    print("Resultado é uma lista: OK")

    assert len(resultado) == 1
    print("Um PDF foi processado: OK")

    assert resultado[0]["nome_arquivo"] == "pdf_teste.pdf"
    print("Nome do PDF identificado corretamente: OK")

    assert resultado[0]["hash_md5"] == "md5_teste"
    print("Hash MD5 recebido corretamente: OK")

    assert resultado[0]["quantidade_paginas"] == 1
    print("Quantidade de páginas registrada corretamente: OK")

    assert resultado[0]["paginas"][0]["pagina"] == 1
    print("Página extraída corretamente: OK")

    # 7. Resultado final
    print("\n[7] Resultado:")
    print("O processo de extração foi executado corretamente.")
    print("TESTE APROVADO")
    print("=" * 70)

# Cenarios negativos, caixa branca!
# Primeiro teste negativo.
def test_calcular_md5_arquivo_inexistente():
    print("\n" + "=" * 70)
    print("TESTE NEGATIVO - CÁLCULO DE MD5 COM ARQUIVO INEXISTENTE")
    print("=" * 70)

    caminho = Path("testes/unit/arquivo_que_nao_existe.txt")

    print("[1] Arquivo utilizado no teste:")
    print(f"{caminho}")

    print("\n[2] Verificando se o arquivo realmente não existe...")

    assert not caminho.exists()

    print("Arquivo não existe: OK")

    print("\n[3] Executando calcular_md5()...")
    print("Comportamento esperado: FileNotFoundError")

    try:
        calcular_md5(caminho)

    except FileNotFoundError as erro:
        print("\n[4] Exceção identificada:")
        print(f"{type(erro).__name__}")
        print(f"{erro}")

        print("\n[5] Resultado:")
        print("O sistema identificou corretamente que o arquivo não existe.")
        print("TESTE NEGATIVO APROVADO")
        print("=" * 70)

    else:
        raise AssertionError("O teste deveria gerar FileNotFoundError.")

# Segundo teste
def test_extrair_texto_e_tabelas_pdf_pdf_corrompido():
    print("\n" + "=" * 70)
    print("TESTE NEGATIVO - EXTRAÇÃO DE PDF CORROMPIDO")
    print("=" * 70)

    caminho = Path("testes/unit/pdf_corrompido.pdf")

    # 1. Criar um PDF real
    print("[1] Criando PDF de teste:")
    print(f"    {caminho}")

    caminho.parent.mkdir(parents=True, exist_ok=True)

    documento = pymupdf.open()
    pagina = documento.new_page()

    pagina.insert_text(
        (50, 50),
        "RELATÓRIO DE SUSTENTABILIDADE\n"
        "Empresa: Empresa Teste LTDA\n"
        "Ano de referência: 2025\n"
        "Escopo 1: 150 tCO2e\n"
        "Escopo 2: 200 tCO2e\n"
        "Escopo 3: 500 tCO2e",
        fontsize=12
    )

    documento.save(caminho)
    documento.close()

    print("PDF criado com sucesso.")
    print(f"Tamanho original: {caminho.stat().st_size} bytes")

    # 2. Corromper o PDF
    print("\n[2] Corrompendo o arquivo PDF...")

    dados = caminho.read_bytes()

    # Remove parte dos dados finais do documento,
    # danificando sua estrutura.
    dados_corrompidos = dados[:len(dados) // 2]

    caminho.write_bytes(dados_corrompidos)

    print("PDF corrompido.")
    print(f"Tamanho após corrupção: {caminho.stat().st_size} bytes")

    # 3. Tentar extrair o conteúdo
    print("\n[3] Executando extrair_texto_e_tabelas_pdf()...")
    print("Comportamento esperado:")
    print("O sistema deve identificar que o PDF está corrompido.")

    try:
        extrair_texto_e_tabelas_pdf(caminho)

    except Exception as erro:
        print("\n[4] Exceção identificada:")
        print(f"Tipo: {type(erro).__name__}")
        print(f"Mensagem: {erro}")

        print("\n[5] Resultado:")
        print("O PDF corrompido gerou uma exceção durante a leitura.")
        print("TESTE NEGATIVO APROVADO")
        print("=" * 70)

    else:
        raise AssertionError(
            "O teste deveria gerar uma exceção ao tentar "
            "processar o PDF corrompido."
        )

    '''
    # Opcional, aqui faz a remoção do arquivo dentro da aplicação de teste.
    finally:
        if caminho.exists():
            caminho.unlink()
            print("\nPDF de teste removido.")
    '''

# Terceiro teste
def test_fluxo_extracao_arquivo_inacessivel():
    print("\n" + "=" * 70)
    print("TESTE NEGATIVO - FALHA NA PRIMEIRA ETAPA DA EXTRAÇÃO")
    print("=" * 70)

    caminho = Path("testes/unit/pdf_que_nao_existe.pdf")

    print("[1] Arquivo utilizado no teste:")
    print(f"{caminho}")

    print("\n[2] Verificando se o arquivo não existe...")

    assert not caminho.exists()

    print("Arquivo não encontrado: OK")

    print("\n[3] Iniciando o fluxo de extração...")
    print("Primeira etapa: cálculo do MD5")
    print("Comportamento esperado:")
    print("O processo deve ser interrompido antes da extração do PDF.")

    try:
        calcular_md5(caminho)

    except FileNotFoundError as erro:

        print("\n[4] Exceção identificada:")
        print(f"Tipo: {type(erro).__name__}")
        print(f"Mensagem: {erro}")

        print("\n[5] Fluxo interrompido:")
        print("MD5 não pôde ser calculado.")
        print("Extração do PDF não deve ser executada.")

        print("\n[6] Resultado:")
        print("A falha foi identificada na primeira etapa.")
        print("TESTE NEGATIVO APROVADO")
        print("=" * 70)

    else:
        raise AssertionError(
            "O teste deveria gerar FileNotFoundError "
            "na primeira etapa do fluxo."
        )

# Quarto teste
def test_encontrar_pdfs_pasta_inexistente():
    print("\n" + "=" * 70)
    print("TESTE NEGATIVO - LOCALIZAÇÃO DE PDFs EM PASTA INEXISTENTE")
    print("=" * 70)

    pasta_teste = Path("testes/unit/pasta_que_nao_existe")

    print("[1] Pasta utilizada no teste:")
    print(f"{pasta_teste}")

    print("\n[2] Verificando se a pasta realmente não existe...")

    assert not pasta_teste.exists()

    print("Pasta não existe: OK")

    print("\n[3] Executando encontrar_pdfs()...")
    print("Comportamento esperado:")
    print("O sistema deve identificar que a pasta não existe.")

    try:
        encontrar_pdfs(pasta_teste)

    except FileNotFoundError as erro:

        print("\n[4] Exceção identificada:")
        print(f"Tipo: {type(erro).__name__}")
        print(f"Mensagem: {erro}")

        print("\n[5] Resultado:")
        print("O sistema identificou corretamente")
        print("que a pasta de entrada não existe.")
        print("TESTE NEGATIVO APROVADO")
        print("=" * 70)

    else:
        raise AssertionError(
            "O teste deveria gerar FileNotFoundError "
            "quando a pasta não existe."
        )

# Quinto teste
def test_documento_nao_existe():
    print("\n" + "=" * 70)
    print("TESTE NEGATIVO - DOCUMENTO NÃO CADASTRADO")
    print("=" * 70)

    hash_md5 = "00000000000000000000000000000000"

    print("[1] Hash MD5 utilizado no teste:")
    print(f"{hash_md5}")

    print("\n[2] Abrindo conexão com o banco de dados...")

    db = SessionLocal()

    try:
        print("Conexão estabelecida.")

        print("\n[3] Executando documento_existe()...")
        print("Comportamento esperado:")
        print("O sistema deve informar que o documento não existe.")

        resultado = documento_existe(db, hash_md5)

        print("\n[4] Resultado retornado:")
        print(f"{resultado}")

        print("\n[5] Verificações:")

        assert resultado is False

        print("Documento não encontrado no banco: OK")

        print("\n[6] Resultado:")
        print("O sistema identificou corretamente que")
        print("o documento ainda não está cadastrado.")
        print("TESTE NEGATIVO APROVADO")
        print("=" * 70)

    finally:
        db.close()