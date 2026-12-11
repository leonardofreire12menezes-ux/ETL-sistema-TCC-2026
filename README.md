# Sistema-TCC — Extração, estruturação e análise de emissões de GEE em relatórios corporativos

Aplicação web (FastAPI + PostgreSQL) que recebe relatórios de sustentabilidade em PDF,
extrai as emissões dos Escopos 1, 2 e 3 (texto, tabelas e OCR), normaliza para tCO₂e,
grava com linhagem (página e coordenadas no PDF), consolida um valor por empresa, escopo
e ano e gera alertas quando as emissões sobem acima de um limiar.

Há duas áreas:

- **Consulta pública** (`/consulta`, sem login): qualquer pessoa vê as emissões publicadas
  por empresa, a evolução ano a ano, os alertas de aumento, a comparação com empresas do
  mesmo setor e a página do relatório de onde cada número saiu. Dados abertos em CSV/JSON.
- **Área de gestão** (com login): envio de relatórios (Administrador), painel, emissões
  detalhadas, exportação, classificação setorial das empresas e administração de usuários.

## Requisitos

- Python 3.13 ou 3.14
- PostgreSQL 14 ou superior
- Tesseract OCR com os idiomas `por` e `eng` (instalado à parte; não vem pelo pip).
  No Windows: instalador do projeto UB-Mannheim; depois configure `TESSERACT_CMD` no `.env`
  se o executável não estiver no PATH.

## Instalação

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env            # Linux/macOS: cp .env.example .env  — depois preencha
alembic upgrade head              # cria as tabelas e cadastra os setores da B3
python -c "from app.api.admin import criar_admin; criar_admin()"   # cria o administrador
```

## Executar

```bash
uvicorn app.main:app --reload
```

- Aplicação: http://localhost:8000/
- Consulta pública: http://localhost:8000/consulta
- Documentação da API (Swagger): http://localhost:8000/docs — só com `EXPOR_DOCS=true` no `.env`
- Upload de relatórios: tela **Relatórios** (perfil Administrador).
- Setor das empresas: tela **Empresas** (perfil Administrador), para a comparação setorial.

Pipeline sem a interface web (processa um PDF ou a pasta `arquivos/`):

```bash
python -m app.etl.pipeline <id_empresa> [caminho_do_pdf]
```

## Testes

```bash
pytest                      # todos os testes (unitários, caixa-preta, integração e carga)
pytest testes/unit          # só os unitários
```

Os testes de banco usam a empresa "Empresa Teste (pytest)" e dois usuários de teste,
criados automaticamente e apagados ao fim da execução. Mesmo assim, use um banco de
desenvolvimento, não o de apresentação.

## Estrutura

| Pasta | Conteúdo |
|---|---|
| `app/etl/` | `extract.py` (PyMuPDF, pdfplumber, Tesseract), `transform.py` (regras de leitura), `load.py`, `pipeline.py` |
| `app/services/` | `consolidacao.py` (um valor por empresa/escopo/ano), `alertas.py` (limiar), `painel_publico.py` (consulta pública e comparação setorial), `exportacao.py` (CSV/JSON), `notificacoes.py` (e-mail) |
| `app/api/` | Rotas de autenticação, painel, upload, conta, configurações e `publico.py` (consulta sem login) |
| `app/templates/`, `app/static/` | Telas (Jinja2, JavaScript, Chart.js) |
| `alembic/` | Migrações do banco |
| `testes/` | Testes unitários, de regressão de layouts, caixa-preta, integração e carga |

## Regras de consolidação (o que o painel soma)

Um valor por empresa, escopo e ano: total antes de parcelas; Escopo 2 por localização
(senão, sem abordagem declarada; por último, mercado); Escopos 1 e 3 por controle
operacional; relatório mais recente quando o mesmo ano aparece em mais de um; recortes
geográficos ("Brasil") nunca entram em somas. A variação entre dois anos só é calculada
(e só gera alerta) quando os dois valores têm a mesma composição (total × total, ou as
mesmas categorias somadas). Todos os registros extraídos continuam visíveis na tela
**Emissões**.

## Docker

```bash
docker build -t sistema-tcc .
docker run --env-file .env -p 8000:8000 sistema-tcc
```

O `DATABASE_URL` precisa apontar para um PostgreSQL acessível de dentro do contêiner.

## Comandos úteis do Alembic

```bash
alembic revision --autogenerate -m "Nome da migração"
alembic upgrade head
alembic downgrade -1
```
# ETL-sistema-TCC-2026
