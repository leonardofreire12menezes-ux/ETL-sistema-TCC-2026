const respostaApi = "http://127.0.0.1:8000/api/dashboard/resumo"
const distribuicaEscoposApi = "http://127.0.0.1:8000/api/dashboard/distribuicao-escopos"

document.addEventListener("DOMContentLoaded", async ()=>{

    carregarResumo();

    const anual = await carregarGraficoAnual();

    const escopos = await carregarEscopos();

    console.log(anual);

    console.log(escopos);

});

async function carregarResumo(){

    try{

        const resposta = await fetch(respostaApi);

        const dados = await resposta.json();

        document.getElementById("totalCarbono").textContent =
            dados.emissoes_totais.toLocaleString("pt-BR");

        document.getElementById("escopo1").textContent =
            dados.escopo_1.toLocaleString("pt-BR");

        document.getElementById("escopo2").textContent =
            dados.escopo_2.toLocaleString("pt-BR");

        document.getElementById("escopo3").textContent =
            dados.escopo_3.toLocaleString("pt-BR");

    }

    catch(error){

        console.error(error);

    }

}

async function carregarEscopos(){

    const resposta = await fetch(distribuicaEscoposApi);

    return await resposta.json();

}