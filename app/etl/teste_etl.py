from app.etl.extract import executar_extracao
from app.etl.transform import transformar_documentos
from app.etl.load import executar_carga

def main():
    print("\n====================================")
    print("       TESTE EXTRACT + TRANSFORM + LOAD")
    print("====================================")

    # 1. EXTRACT
    print("\n[1] EXTRAINDO DOCUMENTOS...\n")
    documentos = executar_extracao()

    if not documentos:
        print("\nNenhum documento novo encontrado para processar.")
        return

    # 2. TRANSFORM
    print("\n[2] TRANSFORMANDO DOCUMENTOS...\n")
    emissoes = transformar_documentos(documentos)

    if not emissoes:
        print("\nNenhuma emissão encontrada nos documentos.")
        return

    # 3. LOAD (Salvando no banco)
    print("\n[3] CARREGANDO NO BANCO DE DADOS...\n")
    # Passando ID 1 como exemplo. Quando fizermos a API, a API passará o ID real da empresa
    ID_EMPRESA_MOCK = 1 
    
    resultado_load = executar_carga(emissoes, id_empresa=ID_EMPRESA_MOCK)

    # RESULTADO FINAL
    print("\n====================================")
    print("             RESULTADO FINAL")
    print("====================================")
    print(f"Status: {resultado_load['status']}")
    print(f"Relatórios salvos: {resultado_load['relatorios']}")
    print(f"Emissões salvas: {resultado_load['emissoes']}")
    print("====================================\n")

if __name__ == "__main__":
    main()