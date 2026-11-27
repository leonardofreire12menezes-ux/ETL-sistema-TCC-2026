document.addEventListener("DOMContentLoaded", () => {
    const API = {
        emissoes: "/api/dashboard/emissoes",
        empresas: "/api/dashboard/empresas"
    };

    const valorSomavel = emissao =>
        emissao.consolidada === false
            ? 0
            : Number(emissao.valor_normalizado || 0);

    const filtroEmpresa = document.getElementById("filtroEmpresa");
    const filtroAno = document.getElementById("filtroAno");
    const filtroEscopo = document.getElementById("filtroEscopo");
    const btnFiltrar = document.getElementById("btnFiltrar");

    const totalEmissoes = document.getElementById("totalEmissoes");
    const totalEscopo1 = document.getElementById("totalEscopo1");
    const totalEscopo2 = document.getElementById("totalEscopo2");
    const totalEscopo3 = document.getElementById("totalEscopo3");

    const tabelaEmissoes = document.getElementById("tabelaEmissoes");

    const paginaAnterior = document.getElementById("paginaAnterior");
    const paginaProxima = document.getElementById("paginaProxima");
    const paginas = document.getElementById("paginas");

    let todasEmissoes = [];
    let emissoesFiltradas = [];
    let paginaAtual = 1;

    const ITENS_POR_PAGINA = 10;

    let graficoEmissoes = null;
    let graficoEscopos = null;

    async function carregarDados() {
        try {
            const [resEmissoes, resEmpresas] = await Promise.all([
                fetch(API.emissoes),
                fetch(API.empresas)
            ]);

            if (!resEmissoes.ok) {
                throw new Error("Erro ao carregar emissões.");
            }

            if (!resEmpresas.ok) {
                throw new Error("Erro ao carregar empresas.");
            }

            todasEmissoes = await resEmissoes.json();

            const empresas = await resEmpresas.json();

            preencherEmpresas(empresas);
            preencherAnos(todasEmissoes);
            aplicarFiltros();
        } catch (error) {
            console.error(error);

            tabelaEmissoes.innerHTML = `
                <tr>
                    <td colspan="5" style="text-align:center; padding:30px;">
                        Não foi possível carregar as emissões.
                    </td>
                </tr>
            `;
        }
    }

    function preencherEmpresas(empresas) {
        if (!Array.isArray(empresas)) {
            return;
        }

        empresas.forEach(empresa => {
            const option = document.createElement("option");

            option.value = empresa.id;

            option.textContent =
                empresa.nome ||
                empresa.razao_social ||
                `Empresa ${empresa.id}`;

            filtroEmpresa.appendChild(option);
        });
    }

    function preencherAnos(emissoes) {
        const anos = [
            ...new Set(
                emissoes
                    .map(emissao => emissao.ano_referencia)
                    .filter(ano => ano !== null && ano !== undefined)
            )
        ].sort((a, b) => b - a);

        anos.forEach(ano => {
            const option = document.createElement("option");

            option.value = ano;
            option.textContent = ano;

            filtroAno.appendChild(option);
        });
    }

    function aplicarFiltros() {
        const empresaSelecionada = filtroEmpresa.value;
        const anoSelecionado = filtroAno.value;
        const escopoSelecionado = filtroEscopo.value;

        emissoesFiltradas = todasEmissoes.filter(emissao => {
            const empresaOk =
                !empresaSelecionada ||
                String(emissao.id_empresa) === String(empresaSelecionada);

            const anoOk =
                !anoSelecionado ||
                String(emissao.ano_referencia) === String(anoSelecionado);

            const escopoOk =
                !escopoSelecionado ||
                String(emissao.id_escopo) === String(escopoSelecionado);

            return empresaOk && anoOk && escopoOk;
        });

        paginaAtual = 1;

        atualizarTudo();
    }

    function atualizarTudo() {
        atualizarCards();
        atualizarTabela();
        atualizarPaginacao();
        atualizarGraficos();
    }

    function atualizarCards() {
        const total = emissoesFiltradas.reduce(
            (soma, emissao) => soma + valorSomavel(emissao),
            0
        );

        const escopo1 = emissoesFiltradas
            .filter(emissao => String(emissao.id_escopo) === "1")
            .reduce(
                (soma, emissao) => soma + valorSomavel(emissao),
                0
            );

        const escopo2 = emissoesFiltradas
            .filter(emissao => String(emissao.id_escopo) === "2")
            .reduce(
                (soma, emissao) => soma + valorSomavel(emissao),
                0
            );

        const escopo3 = emissoesFiltradas
            .filter(emissao => String(emissao.id_escopo) === "3")
            .reduce(
                (soma, emissao) => soma + valorSomavel(emissao),
                0
            );

        totalEmissoes.textContent = formatarNumero(total);
        totalEscopo1.textContent = formatarNumero(escopo1);
        totalEscopo2.textContent = formatarNumero(escopo2);
        totalEscopo3.textContent = formatarNumero(escopo3);
    }

    function atualizarTabela() {
        tabelaEmissoes.innerHTML = "";

        if (emissoesFiltradas.length === 0) {
            tabelaEmissoes.innerHTML = `
                <tr>
                    <td colspan="5" style="text-align:center; padding:30px;">
                        Nenhuma emissão encontrada.
                    </td>
                </tr>
            `;

            return;
        }

        const inicio = (paginaAtual - 1) * ITENS_POR_PAGINA;
        const fim = inicio + ITENS_POR_PAGINA;

        const registrosPagina = emissoesFiltradas.slice(inicio, fim);

        registrosPagina.forEach(emissao => {
            const tr = document.createElement("tr");

            const empresa =
                emissao.empresa ||
                emissao.razao_social ||
                "—";

            const ano = emissao.ano_referencia || "—";

            const escopo =
                emissao.escopo ||
                `Escopo ${emissao.id_escopo || "—"}`;

            const categoria = emissao.categoria || "—";
            const valor = Number(emissao.valor_normalizado || 0);
            const unidade = emissao.unidade_normalizada || "tCO₂e";

            tr.innerHTML = `
                <td>${escaparHTML(empresa)}</td>
                <td>${escaparHTML(String(ano))}</td>
                <td>${escaparHTML(escopo)}</td>
                <td>${escaparHTML(categoria)}</td>
                <td>
                    ${formatarNumero(valor)} ${escaparHTML(unidade)}
                </td>
            `;

            tabelaEmissoes.appendChild(tr);
        });
    }

    function atualizarPaginacao() {
        const totalPaginas = Math.ceil(
            emissoesFiltradas.length / ITENS_POR_PAGINA
        );

        paginas.innerHTML = "";

        if (totalPaginas <= 1) {
            paginaAnterior.disabled = true;
            paginaProxima.disabled = true;
            return;
        }

        paginaAnterior.disabled = paginaAtual === 1;
        paginaProxima.disabled = paginaAtual === totalPaginas;

        for (let pagina = 1; pagina <= totalPaginas; pagina++) {
            const botao = document.createElement("button");

            botao.type = "button";
            botao.className = "pagina-numero";
            botao.textContent = pagina;

            if (pagina === paginaAtual) {
                botao.classList.add("ativa");
                botao.setAttribute("aria-current", "page");
            }

            botao.addEventListener("click", () => {
                paginaAtual = pagina;

                atualizarTabela();
                atualizarPaginacao();
            });

            paginas.appendChild(botao);
        }
    }

    function atualizarGraficos() {
        if (typeof window.Chart !== "function") {
            console.error("A biblioteca Chart.js não foi carregada.");
            return;
        }

        atualizarGraficoEvolucao();
        atualizarGraficoEscopos();
    }

    function atualizarGraficoEvolucao() {
        const dados = {};

        emissoesFiltradas.forEach(emissao => {
            const ano = emissao.ano_referencia;

            if (!ano) {
                return;
            }

            if (!dados[ano]) {
                dados[ano] = 0;
            }

            dados[ano] += valorSomavel(emissao);
        });

        const labels = Object.keys(dados).sort((a, b) => a - b);
        const valores = labels.map(ano => dados[ano]);

        const canvas = document.getElementById("graficoEmissoes");

        if (!canvas) {
            return;
        }

        if (graficoEmissoes) {
            graficoEmissoes.destroy();
        }

        graficoEmissoes = new Chart(canvas, {
            type: "line",
            data: {
                labels,
                datasets: [{
                    label: "Emissões",
                    data: valores,
                    borderColor: "#0b655b",
                    backgroundColor: "rgba(11, 101, 91, 0.08)",
                    pointBackgroundColor: "#0b655b",
                    pointBorderColor: "#ffffff",
                    pointHoverBackgroundColor: "#08564d",
                    pointHoverBorderColor: "#ffffff",
                    pointBorderWidth: 2,
                    pointRadius: 4,
                    pointHoverRadius: 6,
                    borderWidth: 2,
                    tension: 0.3,
                    fill: true
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                interaction: {
                    intersect: false,
                    mode: "index"
                },
                plugins: {
                    legend: {
                        display: false
                    },
                    tooltip: {
                        backgroundColor: "#0b655b",
                        titleColor: "#ffffff",
                        bodyColor: "#ffffff",
                        padding: 12,
                        cornerRadius: 8,
                        displayColors: false,
                        titleFont: {
                            family: "Inter",
                            size: 12
                        },
                        bodyFont: {
                            family: "Inter",
                            size: 12
                        },
                        callbacks: {
                            label: contexto =>
                                `${formatarNumero(contexto.parsed.y)} tCO₂e`
                        }
                    }
                },
                scales: {
                    x: {
                        border: {
                            display: false
                        },
                        grid: {
                            display: false
                        },
                        ticks: {
                            color: "#809486",
                            font: {
                                family: "Inter",
                                size: 11
                            }
                        }
                    },
                    y: {
                        beginAtZero: true,
                        border: {
                            display: false
                        },
                        grid: {
                            color: "#edf2ee",
                            drawTicks: false
                        },
                        ticks: {
                            color: "#809486",
                            padding: 10,
                            font: {
                                family: "Inter",
                                size: 11
                            },
                            callback: valor =>
                                Number(valor).toLocaleString("pt-BR")
                        }
                    }
                }
            }
        });
    }

    function atualizarGraficoEscopos() {
        const dados = {
            "Escopo 1": 0,
            "Escopo 2": 0,
            "Escopo 3": 0
        };

        emissoesFiltradas.forEach(emissao => {
            const valor = valorSomavel(emissao);
            const id = String(emissao.id_escopo);

            if (id === "1") {
                dados["Escopo 1"] += valor;
            }

            if (id === "2") {
                dados["Escopo 2"] += valor;
            }

            if (id === "3") {
                dados["Escopo 3"] += valor;
            }
        });

        const canvas = document.getElementById("graficoEscopos");

        if (!canvas) {
            return;
        }

        if (graficoEscopos) {
            graficoEscopos.destroy();
        }

        graficoEscopos = new Chart(canvas, {
            type: "doughnut",
            data: {
                labels: Object.keys(dados),
                datasets: [{
                    data: Object.values(dados),
                    backgroundColor: [
                        "#0b655b",
                        "#68ac93",
                        "#bbd5c5"
                    ],
                    hoverBackgroundColor: [
                        "#08564d",
                        "#52977e",
                        "#a4c6b2"
                    ],
                    borderColor: "#ffffff",
                    borderWidth: 3,
                    hoverOffset: 6
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: "70%",
                layout: {
                    padding: 8
                },
                plugins: {
                    legend: {
                        position: "bottom",
                        labels: {
                            color: "#6e8776",
                            padding: 18,
                            usePointStyle: true,
                            pointStyle: "circle",
                            boxWidth: 9,
                            boxHeight: 9,
                            font: {
                                family: "Inter",
                                size: 11
                            }
                        }
                    },
                    tooltip: {
                        backgroundColor: "#0b655b",
                        titleColor: "#ffffff",
                        bodyColor: "#ffffff",
                        padding: 12,
                        cornerRadius: 8,
                        titleFont: {
                            family: "Inter",
                            size: 12
                        },
                        bodyFont: {
                            family: "Inter",
                            size: 12
                        },
                        callbacks: {
                            label: contexto =>
                                `${contexto.label}: ${formatarNumero(contexto.parsed)} tCO₂e`
                        }
                    }
                }
            }
        });
    }

    function formatarNumero(valor) {
        return Number(valor || 0).toLocaleString("pt-BR", {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        });
    }

    function escaparHTML(valor) {
        return String(valor)
            .replaceAll("&", "&amp;")
            .replaceAll("<", "&lt;")
            .replaceAll(">", "&gt;")
            .replaceAll('"', "&quot;")
            .replaceAll("'", "&#039;");
    }

    btnFiltrar.addEventListener("click", aplicarFiltros);

    paginaAnterior.addEventListener("click", () => {
        if (paginaAtual > 1) {
            paginaAtual--;

            atualizarTabela();
            atualizarPaginacao();
        }
    });

    paginaProxima.addEventListener("click", () => {
        const totalPaginas = Math.ceil(
            emissoesFiltradas.length / ITENS_POR_PAGINA
        );

        if (paginaAtual < totalPaginas) {
            paginaAtual++;

            atualizarTabela();
            atualizarPaginacao();
        }
    });

    carregarDados();
});