import logging
from app.etl.extract import executar_extracao
from app.etl.transform import transformar_documentos
from app.etl.load import executar_carga

logging.basicConfig(level=logging.INFO,format="%(asctime)s - %(levelname)s - %(message)s"
)

def rodar_pipeline_esg(id_empresa: int):

    logging.info("=== INICIANDO PIPELINE ETL ESG ===")

    # 1. EXTRACT
    logging.info("Iniciando extração de documentos...")
    documentos = executar_extracao()
    
    if not documentos:
        logging.warning("Nenhum documento novo encontrado. Encerrando pipeline.")
        return {"status": "nenhum_documento", "relatorios": 0, "emissoes": 0}

    # 2. TRANSFORM
    logging.info(f"{len(documentos)} documento(s) extraído(s). Iniciando transformação...")
    emissoes = transformar_documentos(documentos)
    
    if not emissoes:
        logging.warning("Nenhuma emissão encontrada nos documentos. Encerrando pipeline.")
        return {"status": "nenhuma_emissao", "relatorios": len(documentos), "emissoes": 0}

    # 3. LOAD
    logging.info(f"{len(emissoes)} emissão(ões) identificada(s). Carregando no banco de dados...")
    resultado_load = executar_carga(emissoes, id_empresa=id_empresa)

    logging.info("=== PIPELINE FINALIZADO COM SUCESSO ===")
    return resultado_load

if __name__ == "__main__":
    resultado = rodar_pipeline_esg(id_empresa=1)
    print(resultado)