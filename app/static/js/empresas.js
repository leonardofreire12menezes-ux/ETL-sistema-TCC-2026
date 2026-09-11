const empresasApi = "http://127.0.0.1:8000/api/dashboard/empresas";

let empresas = [];


/* INICIALIZAÇÃO */

document.addEventListener("DOMContentLoaded", () => {

    carregarEmpresas();

    const campoBusca = document.getElementById("buscarEmpresa");

    campoBusca.addEventListener("input", () => {

        const termo = campoBusca.value
            .toLowerCase()
            .trim();

        filtrarEmpresas(termo);
    });

});


/* BUSCAR EMPRESAS NA API */

async function carregarEmpresas() {

    console.log("1 - Função carregarEmpresas foi chamada");

    const tabela = document.getElementById("tabelaEmpresas");

    try {

        console.log("2 - Buscando:", empresasApi);

        const resposta = await fetch(empresasApi);

        console.log("3 - Resposta:", resposta);

        if (!resposta.ok) {
            throw new Error(
                `Erro HTTP: ${resposta.status}`
            );
        }

        empresas = await resposta.json();

        console.log("4 - Empresas recebidas:", empresas);

        atualizarQuantidade(empresas.length);

        renderizarEmpresas(empresas);

    } catch (erro) {

        console.error(
            "ERRO AO CARREGAR EMPRESAS:",
            erro
        );

        tabela.innerHTML = `
            <tr>
                <td colspan="7" class="loading">
                    <i class="fa-solid fa-triangle-exclamation"></i>
                    Erro ao carregar empresas.
                </td>
            </tr>
        `;
    }
}


/* RENDERIZAR EMPRESAS */

function renderizarEmpresas(lista) {

    const tabela = document.getElementById("tabelaEmpresas");
    const semEmpresas = document.getElementById("semEmpresas");

    tabela.innerHTML = "";

    if (lista.length === 0) {

        semEmpresas.classList.remove("hidden");

        return;
    }

    semEmpresas.classList.add("hidden");

    lista.forEach(empresa => {

        const linha = document.createElement("tr");

        linha.innerHTML = `

            <td>

                <span class="empresa-nome">
                    ${empresa.nome}
                </span>

                <span class="empresa-id">
                    ID: ${empresa.id}
                </span>

            </td>

            <td>
                <span class="empresa-setor">
                    ${empresa.setor || "Não informado"}
                </span>
            </td>

            <td>
                ${empresa.relatorios}
            </td>

            <td>
                <span class="valor-emissao">
                    ${formatarNumero(empresa.emissoes_totais)}
                </span>

                <span class="unidade">
                    tCO₂e
                </span>
            </td>

            <td>
                ${formatarNumero(empresa.escopo_1)}
                <span class="unidade">tCO₂e</span>
            </td>

            <td>
                ${formatarNumero(empresa.escopo_2)}
                <span class="unidade">tCO₂e</span>
            </td>

            <td>
                ${formatarNumero(empresa.escopo_3)}
                <span class="unidade">tCO₂e</span>
            </td>

        `;

        tabela.appendChild(linha);

    });
}


/* FILTRO */

function filtrarEmpresas(termo) {

    const resultado = empresas.filter(empresa => {

        const nome = (
            empresa.nome || ""
        ).toLowerCase();

        const setor = (
            empresa.setor || ""
        ).toLowerCase();

        return (
            nome.includes(termo) ||
            setor.includes(termo)
        );

    });

    atualizarQuantidade(resultado.length);

    renderizarEmpresas(resultado);
}


/* QUANTIDADE */

function atualizarQuantidade(quantidade) {

    const elemento =
        document.getElementById("totalEmpresas");

    elemento.textContent = quantidade;
}


/* FORMATAÇÃO */

function formatarNumero(valor) {

    return Number(valor || 0).toLocaleString(
        "pt-BR",
        {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        }
    );
}

