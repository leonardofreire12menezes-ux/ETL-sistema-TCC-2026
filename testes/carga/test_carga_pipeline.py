import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pytest

# CONFIGURAÇÕES
QUANTIDADE_EXECUCOES = 10
'''
No caso de QUANTIDADE_EXECUCOES, se o projeto tiver 1000 rodando o projeto vai sofrer perda de dados e ate mesmo cair toda a aplicação!
Manter número baixo, nesse caso é um cenário negativo dentro do sistema.

Solução seria aumentar o hardware ou uma trava no sistema para não deixar subir +1000
'''

WORKERS = 5
TIMEOUT_EXECUCAO = 60

from testes.apoio import id_empresa_teste
PDF = Path("testes/unit/pdf_teste.pdf")

def executar_pipeline(numero: int):

    inicio = time.perf_counter()

    comando = [
        sys.executable,
        "-m",
        "app.etl.pipeline",
        str(id_empresa_teste()),
        str(PDF)
    ]

    try:
        resultado = subprocess.run(
            comando,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_EXECUCAO
        )

        tempo = time.perf_counter() - inicio

        return {
            "numero": numero,
            "sucesso": resultado.returncode == 0,
            "timeout": False,
            "codigo": resultado.returncode,
            "tempo": tempo,
            "stdout": resultado.stdout,
            "stderr": resultado.stderr
        }

    except subprocess.TimeoutExpired as erro:

        return {
            "numero": numero,
            "sucesso": False,
            "timeout": True,
            "codigo": None,
            "tempo": time.perf_counter() - inicio,
            "stdout": erro.stdout or "",
            "stderr": erro.stderr or ""
        }


@pytest.mark.performance
def test_carga_pipeline_concorrente():

    print("\n" + "=" * 80)
    print("TESTE DE CARGA - PIPELINE ETL ESG")
    print("=" * 80)

    assert PDF.exists(), f"Arquivo não encontrado: {PDF}"

    print(f"\nExecuções: {QUANTIDADE_EXECUCOES}")
    print(f"Workers: {WORKERS}")
    print(f"Timeout: {TIMEOUT_EXECUCAO}s")
    print(f"PDF: {PDF}")

    resultados = []

    inicio_total = time.perf_counter()

    with ThreadPoolExecutor(max_workers=WORKERS) as executor:

        futuros = {
            executor.submit(executar_pipeline, numero): numero
            for numero in range(1, QUANTIDADE_EXECUCOES + 1)
        }

        for futuro in as_completed(futuros):

            resultado = futuro.result()
            resultados.append(resultado)

            status = (
                "SUCESSO"
                if resultado["sucesso"]
                else "TIMEOUT"
                if resultado["timeout"]
                else "FALHA"
            )

            print(
                f"Execução {resultado['numero']:04d} | "
                f"{status} | "
                f"{resultado['tempo']:.2f}s"
            )

    tempo_total = time.perf_counter() - inicio_total

    sucessos = [
        r for r in resultados
        if r["sucesso"]
    ]

    falhas = [
        r for r in resultados
        if not r["sucesso"]
    ]

    timeouts = [
        r for r in resultados
        if r["timeout"]
    ]

    tempos = [
        r["tempo"]
        for r in resultados
    ]

    tempo_medio = sum(tempos) / len(tempos)
    tempo_minimo = min(tempos)
    tempo_maximo = max(tempos)

    taxa_sucesso = (
        len(sucessos) / QUANTIDADE_EXECUCOES
    ) * 100

    throughput = (
        QUANTIDADE_EXECUCOES / tempo_total
    )

    print("\n" + "=" * 80)
    print("RESULTADOS")
    print("=" * 80)

    print(f"Execuções: {len(resultados)}")
    print(f"Sucessos: {len(sucessos)}")
    print(f"Falhas: {len(falhas)}")
    print(f"Timeouts: {len(timeouts)}")
    print(f"Taxa de sucesso: {taxa_sucesso:.2f}%")
    print(f"Tempo total: {tempo_total:.2f}s")
    print(f"Tempo médio: {tempo_medio:.2f}s")
    print(f"Tempo mínimo: {tempo_minimo:.2f}s")
    print(f"Tempo máximo: {tempo_maximo:.2f}s")
    print(f"Throughput: {throughput:.2f} execuções/s")

    if falhas:

        print("\nPRIMEIRAS FALHAS:")

        for resultado in falhas[:10]:

            print(
                f"\nExecução {resultado['numero']} "
                f"| código={resultado['codigo']}"
            )

            if resultado["stdout"]:
                print(resultado["stdout"])

            if resultado["stderr"]:
                print(resultado["stderr"])

    assert len(resultados) == QUANTIDADE_EXECUCOES
    assert len(sucessos) == QUANTIDADE_EXECUCOES
    assert len(timeouts) == 0

    print("\nTESTE DE CARGA APROVADO")