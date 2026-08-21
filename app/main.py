from fastapi import FastAPI

# Criando o nome da API e sua descrição para começar a rodar ela
app = FastAPI(title="ESG Data Pipeline API", description="API para extração, transformação e analíse de dados", version="1.0.0")

# Definindo rota para consulta, usar apenas a rota sem endpoint para consulta
@app.get("/")
def root():
    return {
        "message": "ESG DATA PIPELINE API FUNCIONANDO",
        "version": "1.0.0",
    }

@app.get("/teste")
def teste_api():
    return {
        "message": "É HJ QUE A UNIP EXPLODE"
    }