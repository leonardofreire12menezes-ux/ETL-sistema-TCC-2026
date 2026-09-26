import logging
import sys
from pathlib import Path

from app.etl.extract import executar_extracao, extrair_pdf
from app.etl.transform import transformar_documentos
from app.etl.load import executar_carga

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

def rodar_pipeline_esg(id_empresa: int, caminho_pdf: str | None = None):

    logging.info("=== INICIANDO PIPELINE ETL ESG ===")

    # 1. EXTRACT
    logging.info("Iniciando extração de documentos...")

    if caminho_pdf:
        caminho = Path(caminho_pdf)

        if not caminho.exists():
            raise FileNotFoundError(
                f"O arquivo informado não existe: {caminho}"
            )

        if not caminho.is_file():
            raise FileNotFoundError(
                f"O caminho informado não é um arquivo: {caminho}"
            )

        logging.info(f"Processando arquivo informado: {caminho}")

        documento = extrair_pdf(caminho)
        documentos = [documento]

    else:
        documentos = executar_extracao()

    if not documentos:
        logging.warning("Nenhum documento novo encontrado. Encerrando pipeline.")

        return {
            "status": "nenhum_documento",
            "relatorios": 0,
            "emissoes": 0
        }

    # 2. TRANSFORM
    logging.info(f"{len(documentos)} documento(s) extraído(s). " "Iniciando transformação...")

    emissoes = transformar_documentos(documentos)

    if not emissoes:
        logging.warning(
            "Nenhuma emissão encontrada nos documentos. "
            "Encerrando pipeline."
        )

        return {
            "status": "nenhuma_emissao",
            "relatorios": len(documentos),
            "emissoes": 0
        }

    # 3. LOAD
    logging.info(f"{len(emissoes)} emissão(ões) identificada(s). " "Carregando no banco de dados...")

    resultado_load = executar_carga(
        emissoes,
        id_empresa=id_empresa
    )

    logging.info("=== PIPELINE FINALIZADO COM SUCESSO ===")

    return resultado_load


# EXECUÇÃO PELO TERMINAL
if __name__ == "__main__":

    if len(sys.argv) < 2:
        print(
            "\nUso:"
            "\npython -m app.etl.pipeline <id_empresa> [caminho_pdf]"
        )
        sys.exit(1)

    id_empresa = int(sys.argv[1])

    caminho_pdf = sys.argv[2] if len(sys.argv) >= 3 else None

    try:

        resultado = rodar_pipeline_esg(id_empresa=id_empresa, caminho_pdf=caminho_pdf)

        print("\nResultado do pipeline:")
        print(resultado)

    except Exception as erro:

        logging.error(f"Erro durante o pipeline: {erro}")

        print("\nPipeline finalizado com erro.")
        print(f"Erro: {erro}")

        sys.exit(1)