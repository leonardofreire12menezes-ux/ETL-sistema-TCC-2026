# Alterações feitas na revisão (nov/2026)

## O que fazer na sua máquina depois de copiar (09/11)
1. **Apagar** os arquivos vazios que saíram do projeto (a cópia não consegue apagar por você):
   `app/schemas/` (pasta inteira) e `app/templates/teste.html`.
2. No seu `.env`: acrescentar `SESSION_SECRET_KEY=` (gere com `python -c "import secrets; print(secrets.token_urlsafe(48))"`)
   e, se quiser, `EXPOR_DOCS=true` só no desenvolvimento. Retirar `JWT_SECRET_KEY`, que não é mais usado.
3. Reinstalar as dependências num venv novo: `pip install -r requirements.txt`.
4. `alembic upgrade head` (cadastra os setores da B3) e, na tela **Empresas**, escolher o setor de cada empresa.
5. Antes do push: `git rm --cached .env` (o `.gitignore` não tira do git um arquivo que já está nele).

## Rodada de 09/11: consulta pública, RF07, RF10 e correções do relatório v3
- **Consulta pública** sem login: `/consulta` (lista com busca e filtro por setor) e `/consulta/empresa/<id>`
  (evolução ano a ano, alertas, comparação setorial, link para a página do PDF de cada valor, aviso de
  que os dados não são auditados, guia "como ler"). API em `app/api/publico.py` (limite de 120 consultas/min
  por endereço) e regras em `app/services/painel_publico.py`. Dados abertos em `/api/publico/dados?formato=csv|json`.
- **RF07 (comparação setorial)**: migração `d4b2e9a1f6c3_setores_b3.py` com os setores econômicos da B3;
  o administrador escolhe o setor de cada empresa na tela Empresas (`PUT /api/dashboard/configuracoes/empresas/<id>/setor`, com CSRF).
- **RF10 (exportação)**: `GET /api/dashboard/emissoes/exportar?formato=csv|json` e botões na tela Emissões.
- **Consolidação mais segura para publicar**: recortes ("recorte: Brasil") nunca entram em somas; a variação
  e os alertas só são calculados entre anos com a mesma composição (total × total); variações atípicas
  (< −80% ou > +200%) aparecem marcadas na consulta. Ex.: a queda falsa de 99,6% no Escopo 3 do Itaú some.
- Segurança: removida a biblioteca de JWT sem uso (`python-jose`, 3 vulnerabilidades); `/docs` desligado por
  padrão (`EXPOR_DOCS`); páginas internas redirecionam para o login. `pip-audit`: nenhuma vulnerabilidade conhecida.
- `requirements.txt` enxuto: saíram camelot, tabula, pytesseract, opencv, pandas, plotly (nunca importados).
- `Dockerfile` funcional e `.dockerignore`; home com chamada para a consulta pública; link no menu.
- Testes: 77 (eram 61) — novos `testes/api/test_api.py` (14, camada web) e 2 de consolidação;
  `testes/conftest.py` apaga a empresa e os usuários de teste ao fim da execução.
- Resultado no gabarito inalterado: 24 de 26 exatos, 0 falsos positivos.

---

Base: ZIP `Sistema-TCC-main` enviado em 08/11/2026. Nada foi enviado ao GitHub; o push fica por sua conta.

## ETL (`app/etl/transform.py`)
- Painéis lado a lado na mesma página passam a ser lidos separadamente.
- Linhas como "Por localização" / "Por escolha de compra" herdam o escopo do cabeçalho da tabela.
- Rótulos quebrados em duas linhas (linha de cima termina em preposição) são unidos.
- Títulos de tabela (até 12 palavras) dão contexto às linhas; tabelas de intensidade, biogênico ou créditos de carbono são ignoradas.
- Categorias numeradas "(01)" viram "categoria 1 – …" e não são lidas como valor.
- Recortes geográficos ("Brasil") são marcados como recorte e vão para revisão.
- Expressões de exclusão ampliadas: créditos de carbono, biogênico, metas ("emitir até", "limite de emissões"), intensidades ("/receita", "por funcionário").
- Notas de rodapé sobrescritas (¹ ²) são removidas antes da leitura dos números.
- Identificação da empresa: verbo "é" não confunde mais com a conjunção "e"; domínio do site citado muitas vezes ganha pontos; "S.A." mantém o ponto final.
- O mesmo valor publicado com arredondamentos diferentes é unido (fica o mais preciso); valores realmente diferentes vão para "Valores divergentes".

## Novos serviços
- `app/services/consolidacao.py`: um valor por empresa, escopo e ano (total em vez de parcelas; Escopo 2 por localização; controle operacional; relatório mais recente).
- `app/services/alertas.py`: grava alertas quando a emissão sobe acima de `ALERTA_LIMIAR_PERCENTUAL` (padrão 10%), sem duplicar; severidade "alta" acima de 2× o limiar.

## API e telas
- Upload: hash MD5 conferido antes da extração (409 se repetido), campo opcional `nome_empresa`, 422 com código `empresa_nao_identificada` quando a empresa não é reconhecida; retorna pendências e alertas.
- Novo `GET /api/dashboard/alertas`; resumo, gráfico, empresas e analytics usam a consolidação.
- Login: limite de tentativas (10/15 min), código (5/10 min), reenvio (3/10 min); mensagens genéricas.
- `SQL_ECHO` controla o log de SQL; `JWT_SECRET_KEY` lido do ambiente.
- Front-end: pergunta o nome da empresa quando necessário, mostra pendências/alertas, bloco de alertas no dashboard, somas ignoram valores não consolidados, Chart.js fixado em 4.4.8.

## Projeto
- `.gitignore` e `.env.example` novos (o `.env` real não deve ir para o GitHub).
- `requirements.txt` com versões fixas (psycopg 3 no lugar de psycopg2).
- `README.md` reescrito.

## Testes (61, todos aprovados em 3 execuções)
- Novos: `testes/unit/teste_transform_layouts.py` (12), `testes/unit/teste_consolidacao_alertas.py` (6), `testes/apoio.py`, `testes/unit/pdf_corrompido.pdf`.
- Ajustados: extract, load, etl, caixa-preta, integração (positivo e negativo), carga.
- Rodar: `pytest` na raiz, com o PostgreSQL de teste configurado no `.env`.

## Resultado no corpus de 11 relatórios
- Valor exato: 24 de 26 campos (92,3%), antes 13 de 26 (50%). Falsos positivos: 0 de 7.
- Limitação restante: Escopo 2 por localização do Mercado Livre (rótulo quebrado, sem a palavra "Escopo").
