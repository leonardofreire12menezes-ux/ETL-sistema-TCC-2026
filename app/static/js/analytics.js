(() => {
    "use strict";

    function iniciarAnalytics() {
        const raiz = document.querySelector(".analytics");

        if (!raiz || raiz.dataset.inicializado === "true") {
            return;
        }

        raiz.dataset.inicializado = "true";

        const API = {
            emissoes: "/api/dashboard/emissoes",
            empresas: "/api/dashboard/empresas",
            escopos: "/api/dashboard/escopos"
        };

        const elementos = {
            empresa: document.getElementById("analyticsEmpresa"),
            periodo: document.getElementById("analyticsPeriodo"),
            botao: document.getElementById("btnAnalytics"),
            status: document.getElementById("analyticsStatus"),
            total: document.getElementById("analyticsTotal"),
            variacao: document.getElementById("variacaoAnual"),
            maiorEmissor: document.getElementById("maiorEmissor"),
            escopoPredominante: document.getElementById("escopoPredominante"),
            ranking: document.getElementById("rankingEmpresas")
        };

        const cores = ["#0B5D52", "#31A88C", "#9DDFC8"];
        const formatoNumero = new Intl.NumberFormat("pt-BR", {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        });

        let emissoes = [];
        let empresas = [];
        let escopos = [];

        function mostrarStatus(mensagem = "", erro = false) {
            elementos.status.textContent = mensagem;
            elementos.status.hidden = !mensagem;
            elementos.status.classList.toggle("is-error", erro);
        }

        async function buscarLista(url, obrigatorio = true) {
            const controlador = new AbortController();
            const timeout = setTimeout(() => controlador.abort(), 20000);

            try {
                const resposta = await fetch(url, {
                    signal: controlador.signal,
                    headers: {
                        Accept: "application/json"
                    }
                });

                if (!resposta.ok) {
                    throw new Error(
                        `Não foi possível carregar ${url} (HTTP ${resposta.status}).`
                    );
                }

                const dados = await resposta.json();

                if (!Array.isArray(dados)) {
                    throw new Error(`Resposta inválida de ${url}.`);
                }

                return dados;
            } catch (erro) {
                if (obrigatorio) {
                    throw erro;
                }

                console.warn(erro);
                return [];
            } finally {
                clearTimeout(timeout);
            }
        }

        async function carregarDados() {
            elementos.botao.disabled = true;
            elementos.empresa.disabled = true;
            elementos.periodo.disabled = true;

            mostrarStatus("Carregando dados...");

            try {
                [emissoes, empresas, escopos] = await Promise.all([
                    buscarLista(API.emissoes),
                    buscarLista(API.empresas, false),
                    buscarLista(API.escopos, false)
                ]);

                prepararFiltros();
                aplicarFiltros();
            } catch (erro) {
                console.error(erro);

                mostrarStatus(
                    erro.name === "AbortError"
                        ? "O servidor demorou para responder. Recarregue a página para tentar novamente."
                        : "Não foi possível carregar os dados. Verifique a API e recarregue a página.",
                    true
                );
            } finally {
                elementos.botao.disabled = false;
                elementos.empresa.disabled = false;
                elementos.periodo.disabled = false;
            }
        }

        function valorEmissao(item) {
            // Registros fora da visão consolidada (outra abordagem, parcela ou relatório
            // mais antigo do mesmo ano) não entram nos somatórios.
            if (item.consolidada === false) {
                return 0;
            }

            const valor = Number(
                item.valor_normalizado ?? item.valor_tco2e ?? 0
            );

            return Number.isFinite(valor) ? valor : 0;
        }

        function anoEmissao(item) {
            const ano = Number(item.ano_referencia);

            return Number.isInteger(ano) && ano > 0 ? ano : null;
        }

        function nomeEmpresa(item) {
            const empresa = empresas.find(
                empresa => String(empresa.id) === String(item.id_empresa)
            );

            if (empresa?.razao_social) {
                return empresa.razao_social;
            }

            if (typeof item.empresa === "string" && item.empresa.trim()) {
                return item.empresa.trim();
            }

            if (item.empresa?.razao_social) {
                return item.empresa.razao_social;
            }

            if (item.id_empresa != null) {
                return `Empresa #${item.id_empresa}`;
            }

            return "Empresa não identificada";
        }

        function chaveEmpresa(item) {
            if (item.id_empresa != null) {
                return `id:${item.id_empresa}`;
            }

            const nome = nomeEmpresa(item);

            const correspondencias = empresas.filter(
                empresa => empresa.razao_social === nome
            );

            if (correspondencias.length === 1) {
                return `id:${correspondencias[0].id}`;
            }

            return `nome:${nome}`;
        }

        function numeroEscopo(item) {
            const cadastro = escopos.find(
                escopo => String(escopo.id) === String(item.id_escopo)
            );

            const nome = cadastro?.nome
                ?? (typeof item.escopo === "string"
                    ? item.escopo
                    : item.escopo?.nome);

            if (nome) {
                const correspondencia = String(nome).match(
                    /\b(?:escopo|scope)\s*([123])\b/i
                );

                return correspondencia ? Number(correspondencia[1]) : null;
            }

            return null;
        }

        function prepararFiltros() {
            elementos.empresa.replaceChildren(
                new Option("Todas as empresas", "")
            );

            const opcoes = new Map();

            empresas.forEach(empresa => {
                opcoes.set(`id:${empresa.id}`, empresa.razao_social);
            });

            emissoes.forEach(item => {
                const chave = chaveEmpresa(item);

                if (!opcoes.has(chave)) {
                    opcoes.set(chave, nomeEmpresa(item));
                }
            });

            [...opcoes.entries()]
                .sort((a, b) => a[1].localeCompare(b[1], "pt-BR"))
                .forEach(([chave, nome]) => {
                    elementos.empresa.add(new Option(nome, chave));
                });

            elementos.periodo.replaceChildren(
                new Option("Todos os anos", "")
            );

            const anos = [
                ...new Set(emissoes.map(anoEmissao).filter(ano => ano !== null))
            ].sort((a, b) => b - a);

            anos.forEach(ano => {
                elementos.periodo.add(new Option(String(ano), String(ano)));
            });
        }

        function filtrarEmpresa(dados) {
            const empresa = elementos.empresa.value;

            return empresa
                ? dados.filter(item => chaveEmpresa(item) === empresa)
                : dados;
        }

        function aplicarFiltros() {
            const dadosEmpresa = filtrarEmpresa(emissoes);
            const ano = elementos.periodo.value;

            const dados = ano
                ? dadosEmpresa.filter(item => anoEmissao(item) === Number(ano))
                : dadosEmpresa;

            atualizarIndicadores(dados, dadosEmpresa);
            criarRanking(dados, dadosEmpresa);

            if (typeof Chart === "undefined") {
                mostrarStatus(
                    "Os dados foram carregados, mas a biblioteca de gráficos não está disponível. Verifique sua conexão e recarregue a página.",
                    true
                );
                return;
            }

            criarGraficoComparativo(dados);
            criarGraficoEmpresas(dados);
            criarGraficoEscopos(dados);

            mostrarStatus(
                dados.length
                    ? ""
                    : "Nenhuma emissão encontrada para os filtros selecionados."
            );
        }

        function somar(dados) {
            return dados.reduce(
                (total, item) => total + valorEmissao(item),
                0
            );
        }

        function agruparPorEmpresa(dados) {
            const resultado = new Map();

            dados.forEach(item => {
                const chave = chaveEmpresa(item);

                if (!resultado.has(chave)) {
                    resultado.set(chave, {
                        chave,
                        nome: nomeEmpresa(item),
                        valor: 0
                    });
                }

                resultado.get(chave).valor += valorEmissao(item);
            });

            return [...resultado.values()].sort(
                (a, b) => b.valor - a.valor
            );
        }

        function calcularEscopos(dados) {
            const resultado = { 1: 0, 2: 0, 3: 0 };

            dados.forEach(item => {
                const escopo = numeroEscopo(item);

                if (escopo !== null) {
                    resultado[escopo] += valorEmissao(item);
                }
            });

            return resultado;
        }

        function calcularVariacao(dados) {
            const anos = dados
                .map(anoEmissao)
                .filter(ano => ano !== null);

            const anoAtual = elementos.periodo.value
                ? Number(elementos.periodo.value)
                : anos.length
                    ? Math.max(...new Set(anos))
                    : null;

            if (anoAtual === null) {
                return null;
            }

            const registrosAtuais = dados.filter(
                item => anoEmissao(item) === anoAtual
            );

            const registrosAnteriores = dados.filter(
                item => anoEmissao(item) === anoAtual - 1
            );

            if (!registrosAtuais.length || !registrosAnteriores.length) {
                return null;
            }

            const atual = somar(registrosAtuais);
            const anterior = somar(registrosAnteriores);

            return anterior === 0
                ? null
                : ((atual - anterior) / anterior) * 100;
        }

        function formatarVariacao(valor) {
            if (valor === null || !Number.isFinite(valor)) {
                return "--";
            }

            return `${valor > 0 ? "+" : ""}${valor.toLocaleString("pt-BR", {
                minimumFractionDigits: 1,
                maximumFractionDigits: 1
            })}%`;
        }

        function atualizarIndicadores(dados, dadosEmpresa) {
            elementos.total.textContent = formatoNumero.format(somar(dados));

            elementos.variacao.textContent = formatarVariacao(
                calcularVariacao(dadosEmpresa)
            );

            const ranking = agruparPorEmpresa(dados);

            elementos.maiorEmissor.textContent = ranking[0]?.nome ?? "--";

            const totaisEscopos = calcularEscopos(dados);

            const predominante = Object.entries(totaisEscopos).sort(
                (a, b) => b[1] - a[1]
            )[0];

            elementos.escopoPredominante.textContent =
                predominante && predominante[1] > 0
                    ? `Escopo ${predominante[0]}`
                    : "--";
        }

        function opcoesGrafico() {
            return {
                responsive: true,
                maintainAspectRatio: false,
                animation: false,
                plugins: {
                    legend: {
                        display: false
                    },
                    tooltip: {
                        callbacks: {
                            label(contexto) {
                                const valor = Number(contexto.raw);

                                return `${formatoNumero.format(valor)} tCO₂e`;
                            }
                        }
                    }
                }
            };
        }

        function renderizarGrafico(id, configuracao) {
            const canvas = document.getElementById(id);

            if (!canvas) {
                return;
            }

            const existente = Chart.getChart(canvas);

            if (existente) {
                existente.destroy();
            }

            new Chart(canvas, configuracao);
        }

        function criarGraficoComparativo(dados) {
            const porAno = new Map();

            dados.forEach(item => {
                const ano = anoEmissao(item);

                if (ano === null) {
                    return;
                }

                porAno.set(
                    ano,
                    (porAno.get(ano) ?? 0) + valorEmissao(item)
                );
            });

            const anos = [...porAno.keys()].sort((a, b) => a - b);
            const opcoes = opcoesGrafico();

            opcoes.scales = {
                y: {
                    beginAtZero: true,
                    title: {
                        display: true,
                        text: "tCO₂e"
                    }
                },
                x: {
                    grid: {
                        display: false
                    }
                }
            };

            renderizarGrafico("graficoComparativo", {
                type: "bar",
                data: {
                    labels: anos.map(String),
                    datasets: [{
                        label: "Emissões (tCO₂e)",
                        data: anos.map(ano => porAno.get(ano)),
                        backgroundColor: cores[0],
                        borderRadius: 6,
                        maxBarThickness: 70
                    }]
                },
                options: opcoes
            });
        }

        function criarGraficoEmpresas(dados) {
            const ranking = agruparPorEmpresa(dados).slice(0, 10);
            const opcoes = opcoesGrafico();

            opcoes.indexAxis = "y";

            opcoes.scales = {
                x: {
                    beginAtZero: true,
                    title: {
                        display: true,
                        text: "tCO₂e"
                    }
                },
                y: {
                    grid: {
                        display: false
                    },
                    ticks: {
                        callback(valor) {
                            const nome = String(this.getLabelForValue(valor));

                            return nome.length > 26
                                ? `${nome.slice(0, 26)}…`
                                : nome;
                        }
                    }
                }
            };

            renderizarGrafico("graficoEmpresas", {
                type: "bar",
                data: {
                    labels: ranking.map(item => item.nome),
                    datasets: [{
                        label: "Emissões (tCO₂e)",
                        data: ranking.map(item => item.valor),
                        backgroundColor: cores[1],
                        borderRadius: 5,
                        maxBarThickness: 28
                    }]
                },
                options: opcoes
            });
        }

        function criarGraficoEscopos(dados) {
            const valores = calcularEscopos(dados);
            const opcoes = opcoesGrafico();

            opcoes.cutout = "65%";
            opcoes.plugins.legend = {
                display: true,
                position: "bottom",
                labels: {
                    usePointStyle: true,
                    padding: 18
                }
            };

            renderizarGrafico("graficoAnalyticsEscopo", {
                type: "doughnut",
                data: {
                    labels: ["Escopo 1", "Escopo 2", "Escopo 3"],
                    datasets: [{
                        data: [valores[1], valores[2], valores[3]],
                        backgroundColor: cores,
                        borderColor: "#FFFFFF",
                        borderWidth: 3
                    }]
                },
                options: opcoes
            });
        }

        function criarRanking(dados, dadosEmpresa) {
            const ranking = agruparPorEmpresa(dados);
            const total = somar(dados);

            elementos.ranking.replaceChildren();

            if (!ranking.length) {
                const linha = document.createElement("tr");
                const celula = document.createElement("td");

                celula.colSpan = 5;
                celula.className = "empty-state";
                celula.textContent = "Nenhuma empresa encontrada.";

                linha.appendChild(celula);
                elementos.ranking.appendChild(linha);
                return;
            }

            const historico = new Map();

            dadosEmpresa.forEach(item => {
                const chave = chaveEmpresa(item);

                if (!historico.has(chave)) {
                    historico.set(chave, []);
                }

                historico.get(chave).push(item);
            });

            const fragmento = document.createDocumentFragment();

            ranking.forEach((empresa, indice) => {
                const participacao = total > 0
                    ? (empresa.valor / total) * 100
                    : 0;

                const variacao = calcularVariacao(
                    historico.get(empresa.chave) ?? []
                );

                const valores = [
                    String(indice + 1),
                    empresa.nome,
                    `${formatoNumero.format(empresa.valor)} tCO₂e`,
                    `${participacao.toLocaleString("pt-BR", {
                        minimumFractionDigits: 1,
                        maximumFractionDigits: 1
                    })}%`,
                    formatarVariacao(variacao)
                ];

                const linha = document.createElement("tr");

                valores.forEach(valor => {
                    const celula = document.createElement("td");
                    celula.textContent = valor;
                    linha.appendChild(celula);
                });

                fragmento.appendChild(linha);
            });

            elementos.ranking.appendChild(fragmento);
        }

        elementos.botao.addEventListener("click", aplicarFiltros);

        carregarDados();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", iniciarAnalytics, {
            once: true
        });
    } else {
        iniciarAnalytics();
    }
})();