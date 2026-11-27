(() => {
    "use strict";

    const API = "/api/dashboard";

    const numeroBR = new Intl.NumberFormat("pt-BR", {
        maximumFractionDigits: 3
    });

    const inteiroBR = new Intl.NumberFormat("pt-BR", {
        maximumFractionDigits: 0
    });

    const graficos = new Map();

    let carregando = false;

    const el = id => document.getElementById(id);

    // Formatação e validação

    function numero(valor) {
        if (
            valor === null ||
            valor === undefined ||
            typeof valor === "boolean" ||
            (typeof valor === "string" && valor.trim() === "")
        ) {
            return null;
        }

        if (
            typeof valor !== "string" &&
            typeof valor !== "number"
        ) {
            return null;
        }

        const convertido = Number(valor);

        return Number.isFinite(convertido)
            ? convertido
            : null;
    }

    function formatar(valor) {
        const n = numero(valor);

        return n === null
            ? "—"
            : numeroBR.format(n);
    }

    function mensagem(id, texto = "", erro = false) {
        const alvo = el(id);

        alvo.textContent = texto;
        alvo.hidden = !texto;
        alvo.dataset.erro = String(erro);
    }

    function objeto(dados) {
        if (
            !dados ||
            typeof dados !== "object" ||
            Array.isArray(dados)
        ) {
            throw new Error(
                "A API retornou um objeto inválido."
            );
        }

        return dados;
    }

    function lista(dados) {
        if (
            !Array.isArray(dados) ||
            dados.some(item =>
                !item ||
                typeof item !== "object" ||
                Array.isArray(item)
            )
        ) {
            throw new Error(
                "A API retornou uma lista inválida."
            );
        }

        return dados;
    }

    // Consulta à API

    async function consultar(rota) {
        const controller = new AbortController();

        const timer = setTimeout(() => {
            controller.abort();
        }, 20000);

        try {
            const resposta = await fetch(`${API}${rota}`, {
                credentials: "same-origin",

                headers: {
                    Accept: "application/json"
                },

                cache: "no-store",
                signal: controller.signal
            });

            if (resposta.status === 401) {
                throw new Error(
                    "Sessão expirada. Entre novamente no sistema."
                );
            }

            if (resposta.status === 403) {
                throw new Error(
                    "Seu usuário não tem permissão para consultar estes dados."
                );
            }

            if (!resposta.ok) {
                throw new Error(
                    `Não foi possível consultar ${rota} ` +
                    `(HTTP ${resposta.status}).`
                );
            }

            const contentType =
                resposta.headers.get("content-type") || "";

            if (
                resposta.redirected ||
                !contentType.includes("application/json")
            ) {
                throw new Error(
                    "A API não retornou JSON. " +
                    "Verifique sua sessão e a rota consultada."
                );
            }

            return await resposta.json();

        } catch (erro) {
            if (erro.name === "AbortError") {
                throw new Error(
                    "A consulta excedeu 20 segundos. " +
                    "Tente atualizar os dados."
                );
            }

            if (erro instanceof TypeError) {
                throw new Error(
                    "Não foi possível conectar à API."
                );
            }

            throw erro;

        } finally {
            clearTimeout(timer);
        }
    }

    // Cards

    async function carregarResumo() {
        const dados = objeto(
            await consultar("/resumo")
        );

        const campos = {
            totalCarbono: "emissoes_totais",
            escopo1: "escopo_1",
            escopo2: "escopo_2",
            escopo3: "escopo_3"
        };

        // Valida antes de atualizar a tela.
        // Ausência de valor não é convertida em zero.

        for (const campo of Object.values(campos)) {
            if (
                !(campo in dados) ||
                (
                    dados[campo] !== null &&
                    numero(dados[campo]) === null
                )
            ) {
                throw new Error(
                    `Resumo inválido: campo ${campo} ` +
                    "ausente ou inválido."
                );
            }
        }

        for (const [id, campo] of Object.entries(campos)) {
            el(id).textContent = formatar(dados[campo]);
        }

        const contadores = [
            ["totalEmpresas", "empresas"],
            ["totalRelatorios", "relatorios"]
        ];

        for (const [id, campo] of contadores) {
            const n = numero(dados[campo]);

            el(id).textContent = n === null
                ? "—"
                : inteiroBR.format(n);
        }

        const possuiNulos = Object.values(campos).some(
            campo => dados[campo] === null
        );

        mensagem(
            "resumoMensagem",
            possuiNulos
                ? "Há valores de emissões não informados pela API (—)."
                : ""
        );
    }

    // Preparação dos dados dos gráficos

    function serie(dados) {
        objeto(dados);

        if (
            !Array.isArray(dados.labels) ||
            !Array.isArray(dados.valores) ||
            dados.labels.length !== dados.valores.length
        ) {
            throw new Error(
                "O gráfico recebeu rótulos e valores incompatíveis."
            );
        }

        return dados.labels.map((label, i) => {
            const valor = numero(dados.valores[i]);

            if (valor === null) {
                throw new Error(
                    "O gráfico recebeu um valor de emissão inválido."
                );
            }

            if (
                label !== null &&
                typeof label !== "string" &&
                typeof label !== "number"
            ) {
                throw new Error(
                    "O gráfico recebeu um rótulo inválido."
                );
            }

            return {
                label: label === null
                    ? "Ano não informado"
                    : String(label),

                valor
            };
        });
    }

    // Criação dos gráficos

    function desenharGrafico(id, tipo, linhas) {
        if (typeof window.Chart !== "function") {
            throw new Error(
                "A biblioteca de gráficos não carregou. " +
                "Verifique a conexão e atualize a página."
            );
        }

        const canvas = el(id);
        const antigo = graficos.get(id);

        if (antigo) {
            antigo.destroy();
            graficos.delete(id);
        }

        const cores = [
            "#0B5D52",
            "#38A58C",
            "#91D2C1",
            "#477998",
            "#D7A84E"
        ];

        canvas.hidden = false;

        try {
            const grafico = new window.Chart(canvas, {
                type: tipo,

                data: {
                    labels: linhas.map(linha => linha.label),

                    datasets: [
                        {
                            label: "Emissões (tCO₂e)",

                            data: linhas.map(
                                linha => linha.valor
                            ),

                            backgroundColor: tipo === "line"
                                ? "rgba(11,93,82,.10)"
                                : cores,

                            borderColor: tipo === "line"
                                ? "#0B5D52"
                                : "#ffffff",

                            borderWidth: 2,
                            fill: tipo === "line",
                            tension: 0.25
                        }
                    ]
                },

                options: {
                    responsive: true,
                    maintainAspectRatio: false,

                    interaction: {
                        mode: "nearest",
                        intersect: false
                    },

                    plugins: {
                        legend: {
                            display: tipo !== "line",
                            position: "bottom"
                        },

                        tooltip: {
                            callbacks: {
                                label: contexto =>
                                    `${contexto.dataset.label}: ` +
                                    `${formatar(contexto.raw)} tCO₂e`
                            }
                        }
                    },

                    ...(
                        tipo === "line"
                            ? {
                                scales: {
                                    x: {
                                        title: {
                                            display: true,
                                            text: "Ano de referência"
                                        }
                                    },

                                    y: {
                                        beginAtZero: true,

                                        title: {
                                            display: true,
                                            text: "tCO₂e"
                                        },

                                        ticks: {
                                            callback: valor =>
                                                formatar(valor)
                                        }
                                    }
                                }
                            }
                            : {}
                    )
                }
            });

            graficos.set(id, grafico);

        } catch (erro) {
            canvas.hidden = true;
            throw erro;
        }
    }

    // Evolução anual

    async function carregarGraficoAnual() {
        const linhas = serie(
            await consultar("/grafico-anual")
        );

        if (!linhas.length) {
            mensagem(
                "anualMensagem",
                "Nenhuma emissão anual cadastrada."
            );

            return;
        }

        desenharGrafico(
            "graficoLinha",
            "line",
            linhas
        );

        mensagem("anualMensagem");
    }

    // Distribuição dos escopos

    async function carregarEscopos() {
        const linhas = serie(
            await consultar("/distribuicao-escopos")
        );

        if (
            !linhas.length ||
            linhas.every(linha => linha.valor === 0)
        ) {
            mensagem(
                "escoposMensagem",
                "Sem valores para representar a distribuição. " +
                "Valores iguais a zero são preservados nos cards."
            );

            return;
        }

        if (linhas.some(linha => linha.valor < 0)) {
            throw new Error(
                "Há valores negativos. A distribuição em pizza " +
                "não representa esses dados; consulte os valores dos escopos."
            );
        }

        desenharGrafico(
            "graficoPizza",
            "doughnut",
            linhas
        );

        mensagem("escoposMensagem");
    }

    // Lista de empresas

    async function carregarEmpresas() {
        const empresas = lista(
            await consultar("/empresas")
        );

        const container = el("listaEmpresas");
        const fragmento = document.createDocumentFragment();

        for (const empresa of empresas) {
            const item = document.createElement("div");
            item.className = "empresa-item";

            const nome = document.createElement("strong");

            nome.textContent =
                empresa.razao_social ||
                empresa.nome ||
                "Empresa não informada";

            const detalhes = document.createElement("span");

            detalhes.textContent =
                `${formatar(empresa.emissoes_totais)} tCO₂e`;

            const quantidade = document.createElement("small");
            const n = numero(empresa.relatorios);

            quantidade.textContent = n === null
                ? "Relatórios não informados"
                : (
                    `${inteiroBR.format(n)} ` +
                    `relatório${n === 1 ? "" : "s"}`
                );

            detalhes.append(quantidade);
            item.append(nome, detalhes);
            fragmento.append(item);
        }

        container.replaceChildren(fragmento);

        mensagem(
            "empresasMensagem",
            empresas.length
                ? ""
                : "Nenhuma empresa cadastrada."
        );
    }

    // Status dos relatórios

    function statusRelatorio(valor) {
        const texto =
            typeof valor === "string" && valor.trim()
                ? valor.trim()
                : "Não informado";

        const chave = texto
            .normalize("NFD")
            .replace(/[\u0300-\u036f]/g, "")
            .toLowerCase()
            .replace(/[\s-]+/g, "_");

        const mapa = {
            concluido: [
                "Concluído",
                "concluido"
            ],

            processado: [
                "Processado",
                "concluido"
            ],

            sucesso: [
                "Sucesso",
                "concluido"
            ],

            lido_com_indicadores: [
                "Lido com indicadores",
                "concluido"
            ],

            pendente: [
                "Pendente",
                "pendente"
            ],

            em_processamento: [
                "Em processamento",
                "pendente"
            ],

            processando: [
                "Em processamento",
                "pendente"
            ],

            parcialmente_processado: [
                "Processamento parcial",
                "pendente"
            ],

            erro: [
                "Erro",
                "erro"
            ],

            falha: [
                "Falha",
                "erro"
            ],

            erro_leitura: [
                "Erro na leitura",
                "erro"
            ],

            lido_sem_indicadores: [
                "Lido sem indicadores",
                "pendente"
            ]
        };

        return mapa[chave] || [texto, "outro"];
    }

    // Últimos relatórios

    async function carregarRelatorios() {
        const relatorios = lista(
            await consultar("/relatorios")
        );

        // O backend já ordena por data_upload decrescente.

        const fragmento = document.createDocumentFragment();

        for (const relatorio of relatorios.slice(0, 5)) {
            const linha = document.createElement("tr");

            const empresa = document.createElement("td");

            empresa.textContent =
                relatorio.empresa ||
                "Empresa não informada";

            const ano = document.createElement("td");

            ano.textContent =
                relatorio.ano_referencia ?? "—";

            const celula = document.createElement("td");
            const badge = document.createElement("span");

            const [rotulo, tipo] = statusRelatorio(
                relatorio.status_processamento
            );

            badge.className = "status";
            badge.dataset.tipo = tipo;
            badge.textContent = rotulo;

            celula.append(badge);
            linha.append(empresa, ano, celula);
            fragmento.append(linha);
        }

        el("ultimosRelatorios").replaceChildren(fragmento);

        mensagem(
            "relatoriosMensagem",
            relatorios.length
                ? ""
                : "Nenhum relatório cadastrado."
        );
    }

    // Alertas de aumento (RF08 / UC06)

    async function carregarAlertas() {
        const alertas = lista(
            await consultar("/alertas")
        );

        const corpo = el("listaAlertas");
        const fragmento = document.createDocumentFragment();

        for (const alerta of alertas.slice(0, 10)) {
            const linha = document.createElement("tr");
            linha.title = alerta.descricao || "";

            const variacao = numero(alerta.percentual_variacao);

            for (const texto of [
                alerta.empresa || "Não informada",
                alerta.escopo || "—",
                alerta.ano ?? "—",
                variacao === null ? "—" : `+${variacao.toLocaleString("pt-BR", { maximumFractionDigits: 1 })}%`,
                alerta.severidade === "alta" ? "Alta" : "Média"
            ]) {
                const celula = document.createElement("td");
                celula.textContent = String(texto);
                linha.append(celula);
            }

            fragmento.append(linha);
        }

        corpo.replaceChildren(fragmento);

        mensagem(
            "alertasMensagem",
            alertas.length
                ? ""
                : "Nenhum aumento acima do limiar foi detectado."
        );
    }

    // Carregamento independente dos blocos

    async function carregarDashboard() {
        if (carregando) {
            return;
        }

        carregando = true;

        const botao = el("atualizarDashboard");
        botao.disabled = true;

        el("dashboard").setAttribute(
            "aria-busy",
            "true"
        );

        el("dashboardBanner").dataset.estado = "carregando";

        el("dashboardStatusTitulo").textContent =
            "Carregando dashboard";

        el("dashboardStatusMensagem").textContent =
            "Consultando os dados cadastrados.";

        const indicadores = [
            "totalCarbono",
            "escopo1",
            "escopo2",
            "escopo3",
            "totalEmpresas",
            "totalRelatorios"
        ];

        for (const id of indicadores) {
            el(id).textContent = "—";
        }

        for (const id of ["graficoLinha", "graficoPizza"]) {
            if (graficos.has(id)) {
                graficos.get(id).destroy();
                graficos.delete(id);
            }

            el(id).hidden = true;
        }

        el("listaEmpresas").replaceChildren();
        el("ultimosRelatorios").replaceChildren();
        el("listaAlertas").replaceChildren();

        const tarefas = [
            [
                "Resumo",
                "resumoDashboard",
                "resumoMensagem",
                carregarResumo
            ],
            [
                "Evolução anual",
                "blocoAnual",
                "anualMensagem",
                carregarGraficoAnual
            ],
            [
                "Distribuição por escopo",
                "blocoEscopos",
                "escoposMensagem",
                carregarEscopos
            ],
            [
                "Empresas",
                "blocoEmpresas",
                "empresasMensagem",
                carregarEmpresas
            ],
            [
                "Relatórios",
                "blocoRelatorios",
                "relatoriosMensagem",
                carregarRelatorios
            ],
            [
                "Alertas",
                "blocoAlertas",
                "alertasMensagem",
                carregarAlertas
            ]
        ];

        const resultados = await Promise.allSettled(
            tarefas.map(
                async ([nome, bloco, aviso, carregar]) => {
                    el(bloco).setAttribute(
                        "aria-busy",
                        "true"
                    );

                    mensagem(
                        aviso,
                        `Carregando ${nome.toLowerCase()}…`
                    );

                    try {
                        await carregar();

                    } catch (erro) {
                        console.error(
                            `[Dashboard: ${nome}]`,
                            erro
                        );

                        mensagem(
                            aviso,
                            erro.message ||
                                "Não foi possível carregar este bloco.",
                            true
                        );

                        throw erro;

                    } finally {
                        el(bloco).setAttribute(
                            "aria-busy",
                            "false"
                        );
                    }
                }
            )
        );

        const falhas = resultados.filter(
            resultado => resultado.status === "rejected"
        ).length;

        el("dashboardBanner").dataset.estado =
            falhas === 0
                ? "concluido"
                : falhas === tarefas.length
                    ? "erro"
                    : "parcial";

        el("dashboardStatusTitulo").textContent =
            falhas === 0
                ? "Dados carregados"
                : falhas === tarefas.length
                    ? "Não foi possível carregar o dashboard"
                    : "Dashboard carregado parcialmente";

        el("dashboardStatusMensagem").textContent = falhas
            ? (
                `${falhas} de ${tarefas.length} blocos falharam. ` +
                "Consulte a mensagem de cada bloco e tente atualizar."
            )
            : (
                `Consultado em ${new Date().toLocaleString("pt-BR")}. ` +
                "O status do processamento de cada PDF aparece " +
                "na lista de relatórios."
            );

        el("dashboard").setAttribute(
            "aria-busy",
            "false"
        );

        botao.disabled = false;
        carregando = false;
    }

    // Inicialização

    function iniciar() {
        if (!el("dashboard")) {
            return;
        }

        el("atualizarDashboard").addEventListener(
            "click",
            carregarDashboard
        );

        carregarDashboard();
    }

    if (document.readyState === "loading") {
        document.addEventListener(
            "DOMContentLoaded",
            iniciar,
            { once: true }
        );
    } else {
        iniciar();
    }
})();