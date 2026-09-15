document.addEventListener("DOMContentLoaded", () => {
    const API = {
        relatorios: "/api/dashboard/relatorios",
        empresas: "/api/dashboard/empresas"
    };


    let todosRelatorios = [];
    let todasEmpresas = [];

    carregarDados();


    async function carregarDados() {

        try {

            const [
                relatoriosResponse,
                empresasResponse
            ] = await Promise.all([

                fetch(API.relatorios),

                fetch(API.empresas)

            ]);


            if (!relatoriosResponse.ok) {

                throw new Error(
                    "Erro ao carregar relatórios."
                );

            }

            todosRelatorios = await relatoriosResponse.json();


            if (empresasResponse.ok) {

                todasEmpresas = await empresasResponse.json();

            }


            prepararFiltros();

            renderizarRelatorios(todosRelatorios);


        } catch (erro) {

            console.error(
                "Erro ao carregar relatórios:",
                erro
            );


            mostrarErro();

        }

    }

    function prepararFiltros() {

        preencherFiltroAnos();

    }


    function preencherFiltroAnos() {

        const filtroAno = document.getElementById("filtroAno");

        if (!filtroAno) return;


        const anos = [
            ...new Set(
                todosRelatorios
                    .map(relatorio =>
                        relatorio.ano_referencia
                    )
                    .filter(Boolean)
            )
        ]
            .sort((a, b) => b - a);


        filtroAno.innerHTML = `
            <option value="">
                Todos os anos
            </option>
        `;


        anos.forEach(ano => {

            filtroAno.innerHTML += `
                <option value="${ano}">
                    ${ano}
                </option>
            `;

        });

    }

    const pesquisa = document.getElementById("pesquisaRelatorio");

    const filtroAno = document.getElementById("filtroAno");

    const filtroStatus = document.getElementById("filtroStatus");


    if (pesquisa) {

        pesquisa.addEventListener(
            "input",
            aplicarFiltros
        );

    }


    if (filtroAno) {

        filtroAno.addEventListener(
            "change",
            aplicarFiltros
        );

    }


    if (filtroStatus) {

        filtroStatus.addEventListener(
            "change",
            aplicarFiltros
        );

    }


    function aplicarFiltros() {

        const texto = pesquisa?.value.toLowerCase().trim() || "";

        const ano = filtroAno?.value || "";
        const status = filtroStatus?.value || "";


        const resultado =
            todosRelatorios.filter(relatorio => {

                const empresa = encontrarEmpresa(relatorio.id_empresa);

                const correspondePesquisa =

                    !texto ||

                    empresa
                        .toLowerCase()
                        .includes(texto) ||

                    String(
                        relatorio.nome_arquivo || ""
                    )
                        .toLowerCase()
                        .includes(texto);


                if (!correspondePesquisa) {
                    return false;
                }

                if (

                    ano &&

                    String(
                        relatorio.ano_referencia
                    ) !== String(ano)

                ) {

                    return false;

                }

                if (

                    status &&

                    normalizarStatus(
                        relatorio.status_processamento
                    ) !== status

                ) {

                    return false;

                }


                return true;

            });


        renderizarRelatorios(resultado);

    }

    function renderizarRelatorios(relatorios) {

        const tbody = document.getElementById("listaRelatorios");

        if (!tbody) {

            console.warn(
                "Elemento #listaRelatorios não encontrado."
            );

            return;

        }


        tbody.innerHTML = "";


        if (relatorios.length === 0) {

            tbody.innerHTML = `

                <tr>

                    <td
                        colspan="6"
                        style="text-align: center; padding: 30px;"
                    >

                        Nenhum relatório encontrado.

                    </td>

                </tr>

            `;

            return;

        }


        relatorios.forEach(relatorio => {

            const tr = document.createElement("tr");
            const empresa = encontrarEmpresa(relatorio.id_empresa);
            const status = criarStatus(relatorio.status_processamento);
            const dataUpload = formatarData(relatorio.data_upload);

            tr.innerHTML = `

                <td>

                    <div class="empresa-cell">

                        <strong>
                            ${escaparHTML(empresa)}
                        </strong>

                    </div>

                </td>


                <td>

                    ${relatorio.ano_referencia ?? "-"}

                </td>


                <td>

                    <div class="arquivo-cell">

                        <i class="fa-solid fa-file-pdf"></i>

                        <span>
                            ${escaparHTML(
                relatorio.nome_arquivo || "-"
            )}
                        </span>

                    </div>

                </td>


                <td>

                    ${dataUpload}

                </td>


                <td>

                    ${status}

                </td>


                <td>

                    <div class="acoes">

                        <button
                            class="action-btn"
                            title="Visualizar"
                            data-id="${relatorio.id}"
                            onclick="visualizarRelatorio(${relatorio.id})"
                        >

                            <i class="fa-solid fa-eye"></i>

                        </button>


                        <button
                            class="action-btn"
                            title="Baixar PDF"
                            data-id="${relatorio.id}"
                            onclick="baixarRelatorio(${relatorio.id})"
                        >

                            <i class="fa-solid fa-download"></i>

                        </button>


                        <button
                            class="action-btn"
                            title="Mais opções"
                            data-id="${relatorio.id}"
                            onclick="opcoesRelatorio(${relatorio.id})"
                        >

                            <i class="fa-solid fa-ellipsis-vertical"></i>

                        </button>

                    </div>

                </td>

            `;


            tbody.appendChild(tr);

        });

    }

    function criarStatus(status) {

        const valor =
            normalizarStatus(status);


        let texto = "Pendente";

        let classe = "pendente";

        let icone =
            "fa-clock";


        switch (valor) {

            case "processando":

                texto = "Processando";

                classe = "processando";

                icone = "fa-spinner";

                break;


            case "concluido":

                texto = "Processado";

                classe = "concluido";

                icone = "fa-circle-check";

                break;


            case "erro":

                texto = "Erro";

                classe = "erro";

                icone = "fa-circle-exclamation";

                break;


            case "pendente":

                texto = "Pendente";

                classe = "pendente";

                icone = "fa-clock";

                break;

        }


        return `

            <span class="status-badge ${classe}">

                <i class="fa-solid ${icone}"></i>

                ${texto}

            </span>

        `;

    }

    function normalizarStatus(status) {

        if (!status) {

            return "pendente";

        }


        return String(status)
            .toLowerCase()
            .normalize("NFD")
            .replace(/[\u0300-\u036f]/g, "");

    }

    function encontrarEmpresa(idEmpresa) {

        const empresa =
            todasEmpresas.find(
                item =>
                    Number(item.id) ===
                    Number(idEmpresa)
            );

        if (empresa) {

            return empresa.razao_social;

        }


        return `Empresa #${idEmpresa}`;

    }

    function formatarData(data) {

        if (!data) {

            return "-";

        }

        const dataObj = new Date(data);

        if (Number.isNaN(dataObj.getTime())) {

            return "-";

        }


        return dataObj.toLocaleDateString(
            "pt-BR",
            {
                day: "2-digit",
                month: "2-digit",
                year: "numeric"
            }
        );

    }

    window.visualizarRelatorio =
        function (id) {

            console.log(
                "Visualizar relatório:",
                id
            );
        };


    window.baixarRelatorio =
        function (id) {

            console.log(
                "Baixar relatório:",
                id
            );
        };


    window.opcoesRelatorio =
        function (id) {

            console.log("Opções do relatório:", id);

        };

    function escaparHTML(valor) {

        return String(valor ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#039;");

    }

    function mostrarErro() {

        const tbody = document.getElementById("listaRelatorios");

        if (!tbody) return;


        tbody.innerHTML = `

            <tr>

                <td
                    colspan="6"
                    style="text-align: center; padding: 30px;"
                >

                    <i
                        class="fa-solid fa-triangle-exclamation"
                    ></i>

                    Não foi possível carregar os relatórios.

                </td>

            </tr>

        `;

    }

});