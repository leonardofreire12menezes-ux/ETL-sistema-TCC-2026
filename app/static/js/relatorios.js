(() => {
    "use strict";

    function inicializarRelatorios() {
        const raiz = document.getElementById("paginaRelatorios");

        if (!raiz || raiz.dataset.inicializado === "true") {
            return;
        }

        raiz.dataset.inicializado = "true";

        const API = {
            relatorios: "/api/dashboard/relatorios",
            empresas: "/api/dashboard/empresas",
            upload: "/api/dashboard/relatorios/upload"
        };

        const $ = id => raiz.querySelector(`#${id}`);

        const pesquisa = $("pesquisaRelatorio");
        const filtroAno = $("filtroAno");
        const filtroStatus = $("filtroStatus");
        const btnNovoRelatorio = $("btnNovoRelatorio");
        const arquivoRelatorio = $("arquivoRelatorio");
        const mensagemUpload = $("mensagemUpload");
        const tbody = $("listaRelatorios");
        const tabela = $("tabelaRelatorios");

        let todosRelatorios = [];
        let todasEmpresas = [];
        let carregando = false;
        let dadosCarregados = false;
        let enviando = false;

        function elemento(tag, classe, texto) {
            const el = document.createElement(tag);

            if (classe) {
                el.className = classe;
            }

            if (texto !== undefined && texto !== null) {
                el.textContent = String(texto);
            }

            return el;
        }

        function icone(classe) {
            const el = elemento("i", classe);

            el.setAttribute("aria-hidden", "true");

            return el;
        }

        function extrairErro(resultado, padrao) {
            const detalhe = resultado?.detail;

            if (typeof detalhe === "string") {
                return detalhe;
            }

            if (Array.isArray(detalhe)) {
                return detalhe
                    .map(item => item.msg || "Dados inválidos.")
                    .join("\n");
            }

            if (detalhe && typeof detalhe.mensagem === "string") {
                return detalhe.mensagem;
            }

            return padrao;
        }

        async function lerResposta(resposta, mensagem) {
            if (resposta.status === 401 || resposta.redirected) {
                throw new Error(
                    "Sua sessão expirou. Entre novamente no sistema."
                );
            }

            const json = (
                resposta.headers.get("content-type") || ""
            ).includes("application/json");

            const resultado = json
                ? await resposta.json()
                : null;

            if (!resposta.ok) {
                throw new Error(
                    extrairErro(
                        resultado,
                        resposta.status === 403
                            ? "Sua conta não tem permissão para esta ação."
                            : mensagem
                    )
                );
            }

            if (!json) {
                throw new Error(
                    "O servidor retornou uma resposta inesperada."
                );
            }

            return resultado;
        }

        async function carregarDados() {
            if (carregando) {
                return;
            }

            carregando = true;
            dadosCarregados = false;

            tabela.setAttribute("aria-busy", "true");

            mostrarEstado(
                "carregando",
                "Carregando relatórios",
                "Consultando os documentos cadastrados."
            );

            $("contadorRelatorios").textContent =
                "Carregando relatórios…";

            try {
                const resultados = await Promise.allSettled([
                    fetch(API.relatorios, {
                        credentials: "same-origin",
                        cache: "no-store"
                    }).then(resposta => lerResposta(
                        resposta,
                        "Não foi possível carregar os relatórios."
                    )),

                    fetch(API.empresas, {
                        credentials: "same-origin",
                        cache: "no-store"
                    }).then(resposta => lerResposta(
                        resposta,
                        "Não foi possível consultar as empresas."
                    ))
                ]);

                if (resultados[0].status === "rejected") {
                    throw resultados[0].reason;
                }

                if (!Array.isArray(resultados[0].value)) {
                    throw new Error(
                        "A lista de relatórios retornou em formato inválido."
                    );
                }

                todosRelatorios = resultados[0].value;

                if (
                    resultados[1].status === "fulfilled" &&
                    Array.isArray(resultados[1].value)
                ) {
                    todasEmpresas = resultados[1].value;
                }

                dadosCarregados = true;

                preencherFiltroAnos();
                aplicarFiltros();

            } catch (erro) {
                mostrarEstado(
                    "erro",
                    "Não foi possível carregar os relatórios",
                    erro instanceof TypeError
                        ? "Não foi possível conectar ao servidor."
                        : erro.message,
                    true
                );

                $("contadorRelatorios").textContent =
                    "Consulta indisponível";

            } finally {
                carregando = false;

                tabela.setAttribute(
                    "aria-busy",
                    "false"
                );
            }
        }

        function preencherFiltroAnos() {
            const selecionado = filtroAno.value;

            const anos = [
                ...new Set(
                    todosRelatorios
                        .map(item => item.ano_referencia)
                        .filter(ano => (
                            ano !== null &&
                            ano !== undefined &&
                            ano !== ""
                        ))
                        .map(String)
                )
            ].sort((a, b) => Number(b) - Number(a));

            filtroAno.replaceChildren();

            const todos = elemento(
                "option",
                "",
                "Todos os anos"
            );

            todos.value = "";
            filtroAno.appendChild(todos);

            anos.forEach(ano => {
                const option = elemento("option", "", ano);

                option.value = ano;

                filtroAno.appendChild(option);
            });

            if (anos.includes(selecionado)) {
                filtroAno.value = selecionado;
            }
        }

        function normalizarTexto(valor) {
            return String(valor ?? "")
                .trim()
                .toLowerCase()
                .normalize("NFD")
                .replace(/[\u0300-\u036f]/g, "");
        }

        function normalizarStatus(status) {
            const valor = normalizarTexto(status)
                .replace(/[\s-]+/g, "_");

            if (
                [
                    "processado",
                    "transformado",
                    "sucesso",
                    "concluido",
                    "completed",
                    "done"
                ].includes(valor)
            ) {
                return "concluido";
            }

            if (
                [
                    "processando",
                    "em_processamento",
                    "iniciado",
                    "processing",
                    "running"
                ].includes(valor)
            ) {
                return "processando";
            }

            if (
                [
                    "erro",
                    "falha",
                    "falhou",
                    "error",
                    "failed"
                ].includes(valor)
            ) {
                return "erro";
            }

            return "pendente";
        }

        function encontrarEmpresa(relatorio) {
            if (
                typeof relatorio.empresa === "string" &&
                relatorio.empresa.trim()
            ) {
                return relatorio.empresa;
            }

            if (relatorio.empresa?.razao_social) {
                return relatorio.empresa.razao_social;
            }

            const empresa = todasEmpresas.find(
                item => String(item.id) === String(relatorio.id_empresa)
            );

            if (empresa) {
                return empresa.razao_social ||
                    empresa.nome ||
                    "Não informada";
            }

            return relatorio.id_empresa
                ? `Empresa #${relatorio.id_empresa}`
                : "Não informada";
        }

        function aplicarFiltros() {
            if (!dadosCarregados) {
                return;
            }

            const texto = normalizarTexto(pesquisa.value);
            const ano = filtroAno.value;
            const status = filtroStatus.value;

            const resultado = todosRelatorios.filter(relatorio => {
                const empresa = normalizarTexto(
                    encontrarEmpresa(relatorio)
                );

                const arquivo = normalizarTexto(
                    relatorio.nome_arquivo
                );

                return (
                    (
                        !texto ||
                        empresa.includes(texto) ||
                        arquivo.includes(texto)
                    ) &&
                    (
                        !ano ||
                        String(relatorio.ano_referencia) === ano
                    ) &&
                    (
                        !status ||
                        normalizarStatus(relatorio.status_processamento) ===
                        normalizarStatus(status)
                    )
                );
            });

            renderizarRelatorios(resultado);

            const quantidade = resultado.length;
            const total = todosRelatorios.length;

            $("contadorRelatorios").textContent =
                quantidade === total
                    ? `${total} ${total === 1 ? "relatório cadastrado" : "relatórios cadastrados"}`
                    : `${quantidade} de ${total} relatórios`;
        }

        function criarStatus(status) {
            const valor = normalizarStatus(status);

            const opcoes = {
                pendente: [
                    "Pendente",
                    "fa-regular fa-clock"
                ],

                processando: [
                    "Processando",
                    "fa-solid fa-spinner relatorios-girando"
                ],

                concluido: [
                    "Processado",
                    "fa-solid fa-check"
                ],

                erro: [
                    "Erro",
                    "fa-solid fa-exclamation"
                ]
            };

            const badge = elemento(
                "span",
                "relatorio-status"
            );

            badge.dataset.status = valor;

            badge.append(
                icone(opcoes[valor][1]),
                elemento("span", "", opcoes[valor][0])
            );

            return badge;
        }

        function criarAcao(relatorio, baixar) {
            const link = elemento(
                "a",
                "relatorio-botao-acao"
            );

            const id = encodeURIComponent(
                String(relatorio.id)
            );

            const descricao = baixar
                ? "Baixar PDF"
                : "Visualizar PDF";

            link.href = `${API.relatorios}/${id}/${
                baixar ? "download" : "pdf"
            }`;

            link.target = "_blank";
            link.rel = "noopener noreferrer";
            link.title = descricao;

            link.setAttribute(
                "aria-label",
                `${descricao}: ${relatorio.nome_arquivo || "relatório"}`
            );

            if (baixar) {
                link.setAttribute(
                    "download",
                    relatorio.nome_arquivo || "relatorio.pdf"
                );
            }

            link.appendChild(
                icone(
                    baixar
                        ? "fa-solid fa-arrow-down"
                        : "fa-regular fa-eye"
                )
            );

            return link;
        }

        function formatarData(valor) {
            if (!valor) {
                return "—";
            }

            const data = new Date(valor);

            if (Number.isNaN(data.getTime())) {
                return "—";
            }

            return data.toLocaleDateString("pt-BR");
        }

        function renderizarRelatorios(relatorios) {
            tbody.replaceChildren();

            if (!relatorios.length) {
                const filtrando = (
                    pesquisa.value.trim() ||
                    filtroAno.value ||
                    filtroStatus.value
                );

                mostrarEstado(
                    "vazio",
                    filtrando
                        ? "Nenhum resultado encontrado"
                        : "Nenhum relatório cadastrado",
                    filtrando
                        ? "Tente outro nome, ano ou status."
                        : "Os documentos enviados aparecerão nesta lista."
                );

                return;
            }

            const fragmento = document.createDocumentFragment();

            relatorios.forEach(relatorio => {
                const linha = elemento("tr");

                const empresa = encontrarEmpresa(relatorio);

                const empresaCell = elemento("td");

                const empresaNome = elemento(
                    "strong",
                    "relatorio-empresa",
                    empresa
                );

                empresaNome.title = empresa;

                empresaCell.appendChild(empresaNome);

                const anoCell = elemento(
                    "td",
                    "",
                    relatorio.ano_referencia ?? "—"
                );

                const arquivoCell = elemento("td");

                const arquivoContainer = elemento(
                    "div",
                    "relatorio-arquivo"
                );

                const arquivoIcone = elemento(
                    "span",
                    "relatorio-arquivo-icone"
                );

                arquivoIcone.appendChild(
                    icone("fa-regular fa-file-pdf")
                );

                const arquivoNome = elemento(
                    "span",
                    "relatorio-arquivo-nome",
                    relatorio.nome_arquivo || "Arquivo não informado"
                );

                arquivoNome.title =
                    relatorio.nome_arquivo || "Arquivo não informado";

                arquivoContainer.append(
                    arquivoIcone,
                    arquivoNome
                );

                arquivoCell.appendChild(arquivoContainer);

                const dataCell = elemento(
                    "td",
                    "",
                    formatarData(relatorio.data_upload)
                );

                const statusCell = elemento("td");

                statusCell.appendChild(
                    criarStatus(relatorio.status_processamento)
                );

                const acoesCell = elemento("td");

                const acoes = elemento(
                    "div",
                    "relatorio-acoes"
                );

                acoes.append(
                    criarAcao(relatorio, false),
                    criarAcao(relatorio, true)
                );

                acoesCell.appendChild(acoes);

                linha.append(
                    empresaCell,
                    anoCell,
                    arquivoCell,
                    dataCell,
                    statusCell,
                    acoesCell
                );

                fragmento.appendChild(linha);
            });

            tbody.appendChild(fragmento);
        }

        function mostrarEstado(
            tipo,
            titulo,
            descricao,
            tentarNovamente = false
        ) {
            tbody.replaceChildren();

            const linha = elemento("tr");

            const celula = elemento(
                "td",
                "relatorio-estado-cell"
            );

            celula.colSpan = 6;

            const estado = elemento(
                "div",
                "relatorio-estado"
            );

            estado.dataset.tipo = tipo;
            estado.setAttribute("role", "status");

            const icones = {
                carregando: "fa-solid fa-spinner relatorios-girando",
                erro: "fa-solid fa-exclamation",
                vazio: "fa-regular fa-folder-open"
            };

            const caixaIcone = elemento(
                "span",
                "relatorio-estado-icone"
            );

            caixaIcone.appendChild(
                icone(icones[tipo])
            );

            estado.append(
                caixaIcone,
                elemento("h4", "", titulo),
                elemento("p", "", descricao)
            );

            if (tentarNovamente) {
                const botao = elemento(
                    "button",
                    "relatorios-tentar-novamente",
                    "Tentar novamente"
                );

                botao.type = "button";

                botao.addEventListener(
                    "click",
                    carregarDados
                );

                estado.appendChild(botao);
            }

            celula.appendChild(estado);
            linha.appendChild(celula);
            tbody.appendChild(linha);
        }

        function mostrarMensagem(
            titulo,
            texto,
            tipo
        ) {
            const icones = {
                info: "fa-solid fa-spinner relatorios-girando",
                sucesso: "fa-solid fa-check",
                erro: "fa-solid fa-exclamation"
            };

            mensagemUpload.hidden = false;
            mensagemUpload.dataset.tipo = tipo;

            $("iconeMensagemUpload").className =
                icones[tipo];

            $("tituloMensagemUpload").textContent = titulo;
            $("textoMensagemUpload").textContent = texto;

            $("fecharMensagemUpload").hidden =
                tipo === "info";
        }

        async function enviarRelatorio() {
            const arquivo = arquivoRelatorio.files?.[0];

            if (!arquivo || enviando) {
                return;
            }

            const pdfValido = (
                arquivo.type === "application/pdf" ||
                arquivo.name.toLowerCase().endsWith(".pdf")
            );

            if (!pdfValido) {
                mostrarMensagem(
                    "Formato inválido",
                    "Selecione um documento PDF.",
                    "erro"
                );

                arquivoRelatorio.value = "";
                return;
            }

            if (!arquivo.size) {
                mostrarMensagem(
                    "Arquivo vazio",
                    "O documento selecionado não possui conteúdo.",
                    "erro"
                );

                arquivoRelatorio.value = "";
                return;
            }

            if (arquivo.size > 100 * 1024 * 1024) {
                mostrarMensagem(
                    "Arquivo acima do limite",
                    "Selecione um PDF com até 100 MB.",
                    "erro"
                );

                arquivoRelatorio.value = "";
                return;
            }

            const montarDados = nomeEmpresa => {
                const dados = new FormData();
                dados.append("arquivo", arquivo);

                if (nomeEmpresa) {
                    dados.append("nome_empresa", nomeEmpresa);
                }

                return dados;
            };

            const enviar = nomeEmpresa => fetch(API.upload, {
                method: "POST",
                body: montarDados(nomeEmpresa),
                credentials: "same-origin"
            });

            enviando = true;
            btnNovoRelatorio.disabled = true;

            $("textoBotaoUpload").textContent =
                "Processando…";

            mostrarMensagem(
                "Processando relatório",
                `Estamos analisando "${arquivo.name}". Aguarde a conclusão.`,
                "info"
            );

            try {
                let resposta = await enviar();

                // PDF sem empresa identificável: pede a razão social e reenvia.
                if (resposta.status === 422) {
                    const corpo = await resposta.clone().json().catch(() => null);

                    if (corpo?.detail?.codigo === "empresa_nao_identificada") {
                        const informada = window.prompt(corpo.detail.mensagem, "");

                        if (informada && informada.trim()) {
                            resposta = await enviar(informada.trim());
                        }
                    }
                }

                const resultado = await lerResposta(
                    resposta,
                    "Não foi possível processar o relatório."
                );

                const empresa = typeof resultado.empresa === "string"
                    ? resultado.empresa
                    : resultado.empresa?.razao_social ||
                      resultado.empresa?.nome ||
                      "Não informada";

                mostrarMensagem(
                    "Relatório processado com sucesso",
                    `Empresa: ${empresa}.\nEmissões registradas: ${resultado.emissoes ?? 0}.${resultado.pendentes_revisao ? `\nIndicadores para revisão: ${resultado.pendentes_revisao}.` : ""}${resultado.alertas?.length ? `\nAlertas de aumento: ${resultado.alertas.length}.` : ""}`,
                    "sucesso"
                );

                await carregarDados();

            } catch (erro) {
                mostrarMensagem(
                    "Não foi possível concluir o envio",
                    erro instanceof TypeError
                        ? "A conexão foi interrompida. Atualize a lista antes de reenviar para conferir se o documento foi registrado."
                        : erro.message,
                    "erro"
                );

            } finally {
                enviando = false;
                btnNovoRelatorio.disabled = false;
                arquivoRelatorio.value = "";

                $("textoBotaoUpload").textContent =
                    "Novo relatório";
            }
        }

        pesquisa.addEventListener("input", aplicarFiltros);
        filtroAno.addEventListener("change", aplicarFiltros);
        filtroStatus.addEventListener("change", aplicarFiltros);

        btnNovoRelatorio.addEventListener("click", () => {
            if (!enviando) {
                arquivoRelatorio.click();
            }
        });

        arquivoRelatorio.addEventListener(
            "change",
            enviarRelatorio
        );

        $("fecharMensagemUpload").addEventListener(
            "click",
            () => {
                mensagemUpload.hidden = true;
            }
        );

        carregarDados();
    }

    if (document.readyState === "loading") {
        document.addEventListener(
            "DOMContentLoaded",
            inicializarRelatorios
        );
    } else {
        inicializarRelatorios();
    }

    window.addEventListener(
        "pageshow",
        inicializarRelatorios
    );
})();