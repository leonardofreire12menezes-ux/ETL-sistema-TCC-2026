document.addEventListener("DOMContentLoaded", () => {
    const API = {
        emissoes: "/api/dashboard/emissoes",
        empresas: "/api/dashboard/empresas",
        escopos: "/api/dashboard/escopos"
    };

    let emissoes = [];
    let empresas = [];
    let escopos = [];

    let graficoComparativo = null;
    let graficoEmpresas = null;
    let graficoEscopo = null;

    carregarDados();


    async function carregarDados() {

        try {

            const [
                emissoesResponse,
                empresasResponse,
                escoposResponse
            ] = await Promise.all([

                fetch(API.emissoes),

                fetch(API.empresas),

                fetch(API.escopos)

            ]);


            if (!emissoesResponse.ok) {
                throw new Error("Erro ao carregar emissões.");
            }


            emissoes =
                await emissoesResponse.json();


            if (empresasResponse.ok) {
                empresas =
                    await empresasResponse.json();
            }


            if (escoposResponse.ok) {
                escopos =
                    await escoposResponse.json();
            }


            prepararFiltros();

            atualizarAnalytics(emissoes);


        } catch (erro) {

            console.error(erro);

        }

    }

    function prepararFiltros() {

        const selectEmpresa = document.getElementById("analyticsEmpresa");

        const selectPeriodo = document.getElementById("analyticsPeriodo");

        if (selectEmpresa) {

            selectEmpresa.innerHTML =
                `<option value="">Todas as empresas</option>`;


            empresas.forEach(empresa => {

                selectEmpresa.innerHTML += `
                    <option value="${empresa.id}">
                        ${empresa.razao_social}
                    </option>
                `;

            });

        }

        if (selectPeriodo) {

            const anos = [
                ...new Set(
                    emissoes.map(
                        emissao => emissao.ano_referencia
                    )
                )
            ]
            .filter(Boolean)
            .sort((a, b) => b - a);


            selectPeriodo.innerHTML =
                `<option value="">Todos os anos</option>`;


            anos.forEach(ano => {

                selectPeriodo.innerHTML += `
                    <option value="${ano}">
                        ${ano}
                    </option>
                `;

            });

        }

    }

    const btn = document.getElementById("btnAnalytics");


    if (btn) {

        btn.addEventListener(
            "click",
            aplicarFiltros
        );

    }


    function aplicarFiltros() {

        const empresa = document.getElementById("analyticsEmpresa")?.value;
        const ano = document.getElementById("analyticsPeriodo")?.value;

        const resultado = emissoes.filter(emissao => {

                if (
                    empresa &&
                    String(emissao.id_empresa) !==
                    String(empresa)
                ) {
                    return false;
                }


                if (
                    ano &&
                    String(emissao.ano_referencia) !==
                    String(ano)
                ) {
                    return false;
                }


                return true;

            });


        atualizarAnalytics(resultado);

    }

    function atualizarAnalytics(dados) {

        atualizarIndicadores(dados);

        criarGraficoComparativo(dados);

        criarGraficoEmpresas(dados);

        criarGraficoEscopos(dados);

        criarRanking(dados);

    }

    function atualizarIndicadores(dados) {

        const total = somar(dados);

        document.getElementById("analyticsTotal").textContent = formatarNumero(total);

        const empresasTotais = agruparPorEmpresa(dados);


        let maior = null;


        Object.entries(empresasTotais).forEach(([id, valor]) => {
                if (!maior || valor > maior.valor) {

                    maior = {
                        id: id,
                        valor: valor
                    };

                }

            });


        if (maior) {

            const empresa = empresas.find(
                    item =>
                        String(item.id) ===
                        String(maior.id)
                );


            document.getElementById(
                "maiorEmissor"
            ).textContent =
                empresa
                    ? empresa.razao_social
                    : "Empresa #" + maior.id;

        } else {

            document.getElementById("maiorEmissor").textContent = "--";

        }


        const escopos = calcularEscopos(dados);


        let maiorEscopo = 1;


        if (escopos[2] > escopos[maiorEscopo]) {
            maiorEscopo = 2;
        }


        if (escopos[3] > escopos[maiorEscopo]) {
            maiorEscopo = 3;
        }


        document.getElementById("escopoPredominante").textContent = "Escopo " + maiorEscopo;


        calcularVariacao(dados);

    }


    function calcularVariacao(dados) {

        const anos = [
            ...new Set(
                dados
                    .map(item => item.ano_referencia)
                    .filter(Boolean)
            )
        ].sort();


        const elemento = document.getElementById("variacaoAnual");


        if (anos.length < 2) {

            elemento.textContent = "--";

            return;

        }

        const anoAtual = anos[anos.length - 1];

        const anoAnterior = anos[anos.length - 2];


        const atual = somar(
                dados.filter(
                    item =>
                        item.ano_referencia === anoAtual
                )
            );


        const anterior = somar(
                dados.filter(
                    item =>
                        item.ano_referencia === anoAnterior
                )
            );


        if (anterior === 0) {

            elemento.textContent = "--";

            return;

        }

        const variacao = ((atual - anterior) / anterior) * 100;

        elemento.textContent = `${variacao >= 0 ? "+" : ""}${variacao.toFixed(1)}%`;

    }

    function criarGraficoComparativo(dados) {

        const canvas = document.getElementById("graficoComparativo");

        if (!canvas) return;


        const porAno = {};


        dados.forEach(item => {

            const ano = item.ano_referencia;

            if (!ano) return;

            porAno[ano] =
                (porAno[ano] || 0) +
                Number(item.valor_normalizado || 0);

        });

        const anos = Object.keys(porAno).sort();

        if (graficoComparativo) {
            graficoComparativo.destroy();
        }

        graficoComparativo =
            new Chart(canvas, {

                type: "bar",

                data: {

                    labels: anos,

                    datasets: [{

                        label: "Emissões (tCO₂e)",

                        data: anos.map(
                            ano => porAno[ano]
                        )

                    }]

                },

                options: {

                    responsive: true,

                    maintainAspectRatio: false,

                    scales: {

                        y: {
                            beginAtZero: true
                        }

                    }

                }

            });

    }

    function criarGraficoEmpresas(dados) {

        const canvas = document.getElementById("graficoEmpresas");

        if (!canvas) return;

        const agrupado = agruparPorEmpresa(dados);

        const lista = Object.entries(agrupado).sort((a, b) => b[1] - a[1]).slice(0, 10);

        const labels = lista.map(([id]) => {

                const empresa = empresas.find(
                        item =>
                            String(item.id) ===
                            String(id)
                    );

                return empresa
                    ? empresa.razao_social
                    : `Empresa ${id}`;

            });

        const valores = lista.map(([, valor]) => valor);

        if (graficoEmpresas) {
            graficoEmpresas.destroy();
        }

        graficoEmpresas =
            new Chart(canvas, {

                type: "bar",

                data: {

                    labels: labels,

                    datasets: [{

                        label: "tCO₂e",

                        data: valores

                    }]

                },

                options: {

                    indexAxis: "y",

                    responsive: true,

                    maintainAspectRatio: false

                }

            });

    }


    function criarGraficoEscopos(dados) {

        const canvas = document.getElementById("graficoAnalyticsEscopo");

        if (!canvas) return;

        const valores = calcularEscopos(dados);

        if (graficoEscopo) {
            graficoEscopo.destroy();
        }

        graficoEscopo =
            new Chart(canvas, {

                type: "doughnut",

                data: {

                    labels: [
                        "Escopo 1",
                        "Escopo 2",
                        "Escopo 3"
                    ],

                    datasets: [{

                        data: [
                            valores[1],
                            valores[2],
                            valores[3]
                        ]

                    }]

                },

                options: {

                    responsive: true,

                    maintainAspectRatio: false,

                    plugins: {

                        legend: {
                            position: "bottom"
                        }

                    }

                }

            });

    }

    function criarRanking(dados) {

        const tbody = document.getElementById("rankingEmpresas");

        if (!tbody) return;

        const agrupado = agruparPorEmpresa(dados);
        const ranking = Object.entries(agrupado).sort((a, b) => b[1] - a[1]);

        const total = somar(dados);


        tbody.innerHTML = "";

        ranking.forEach(
            ([id, valor], index) => {

                const empresa =empresas.find(
                        item =>
                            String(item.id) ===
                            String(id)
                    );


                const participacao =
                    total > 0
                        ? (valor / total) * 100
                        : 0;


                tbody.innerHTML += `

                    <tr>

                        <td>
                            ${index + 1}
                        </td>

                        <td>
                            ${
                                empresa
                                    ? empresa.razao_social
                                    : "Empresa #" + id
                            }
                        </td>

                        <td>
                            ${formatarNumero(valor)}
                            tCO₂e
                        </td>

                        <td>
                            ${participacao.toFixed(1)}%
                        </td>

                        <td>
                            --
                        </td>

                    </tr>

                `;

            }
        );

    }

    function somar(dados) {

        return dados.reduce(
            (total, item) =>
                total +
                Number(item.valor_normalizado || 0),
            0
        );

    }

    function agruparPorEmpresa(dados) {

        const resultado = {};

        dados.forEach(item => {

            const id =
                item.id_empresa;


            if (!id) return;


            resultado[id] =
                (resultado[id] || 0) +
                Number(item.valor_normalizado || 0);

        });


        return resultado;

    }

    function calcularEscopos(dados) {

        const resultado = {
            1: 0,
            2: 0,
            3: 0
        };


        dados.forEach(item => {

            const escopo =Number(item.id_escopo);

            if (resultado[escopo] !== undefined) {

                resultado[escopo] +=
                    Number(
                        item.valor_normalizado || 0
                    );

            }

        });


        return resultado;

    }

    function formatarNumero(valor) {

        return Number(valor || 0).toLocaleString(
            "pt-BR",
            {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2
            }
        );

    }

});