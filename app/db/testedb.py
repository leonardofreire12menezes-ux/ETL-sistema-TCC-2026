import psycopg2

from settings import DB_CONFIG

# Função para teste de conexão, não afeta o fluxo do projeto em sí
def testar_conexao():
    print("Configuração utilizada:")
    print(DB_CONFIG)

    try:
        conn = psycopg2.connect(**DB_CONFIG)

        cursor = conn.cursor()
        cursor.execute("SELECT version();")

        db_version = cursor.fetchone()

        print("Conexão realizada com sucesso!")
        print(f"Versão do PostgreSQL: {db_version[0]}")

        cursor.close()
        conn.close()

    except Exception as e:
        print("Falha ao conectar no banco de dados!")
        print("Tipo do erro:", type(e))
        print("Representação do erro:", repr(e))


if __name__ == "__main__":
    testar_conexao()