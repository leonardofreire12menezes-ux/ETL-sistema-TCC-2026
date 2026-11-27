(() => {
    "use strict";

    const raiz = document.getElementById("consulta");

    if (!raiz) return;

    const ESCOPOS = ["Escopo 1", "Escopo 2", "Escopo 3"];

    const CORES = {
        "Escopo 1": "#087f70",
        "Escopo 2": "#c27c0e",
        "Escopo 3": "#4a5d8f"
    };

    const numero = new Intl.NumberFormat("pt-BR", {
        maximumFractionDigits: 0
    });

    const decimal = new Intl.NumberFormat("pt-BR", {
        minimumFractionDigits: 1,
        maximumFractionDigits: 1
    });

    const ATIPICA = [-80, 200];
    const $ = id => document.getElementById(id);

    let empresas = [];
    let grafico = null;

    function el(tag, classe, texto) {
        const elemento = document.createElement(tag);

        if (classe) {
            elemento.className = classe;
        }

        if (texto !== undefined && texto !== null) {
            elemento.textContent = String(texto);
        }

        return elemento;
    }

    function icone(classe) {
        const elemento = el("i", classe);
        elemento.setAttribute("aria-hidden", "true");
        return elemento;
    }

    function tco2(valor) {
        return valor === null || valor === undefined
            ? "não divulgado"
            : `${numero.format(valor)} tCO₂e`;
    }

    function variacao(valor) {
        if (valor === null || valor === undefined) {
            return el("span", "var var-nd", "—");
        }

        if (valor < ATIPICA[0] || valor > ATIPICA[1]) {
            const atipica = el("span", "var var-atipica");

            atipica.append(
                icone("fa-solid fa-circle-exclamation"),
                document.createTextNode(
                    ` ${valor > 0 ? "+" : "−"}${decimal.format(Math.abs(valor))}%`
                )
            );

            atipica.title =
                "Variação atípica: pode ser mudança de método ou de perímetro. Confira a fonte.";

            atipica.setAttribute(
                "aria-label",
                `variação atípica de ${decimal.format(valor)}%, confira a fonte`
            );

            return atipica;
        }

        if (Number(valor) === 0) {
            const span = el("span", "var var-nd", "0,0%");
            span.title = "Sem variação em relação ao ano anterior";
            return span;
        }

        const sobe = valor > 0;
        const span = el("span", sobe ? "var var-sobe" : "var var-desce");

        span.append(
            icone(sobe ? "fa-solid fa-arrow-up" : "fa-solid fa-arrow-down"),
            document.createTextNode(
                ` ${sobe ? "+" : "−"}${decimal.format(Math.abs(valor))}%`
            )
        );

        span.title = sobe
            ? "Aumentou em relação ao ano anterior"
            : "Diminuiu em relação ao ano anterior";

        span.setAttribute(
            "aria-label",
            `${sobe ? "aumento" : "redução"} de ${decimal.format(Math.abs(valor))}% em relação ao ano anterior`
        );

        return span;
    }

    async function obter(url) {
        const resposta = await fetch(url, {
            headers: {
                Accept: "application/json"
            }
        });

        if (resposta.status === 429) {
            throw new Error(
                "Muitas consultas em pouco tempo. Aguarde um minuto."
            );
        }

        if (resposta.status === 404) {
            throw new Error(
                "Esta empresa ainda não tem dados publicados."
            );
        }

        if (!resposta.ok) {
            throw new Error(
                "Não foi possível carregar os dados agora."
            );
        }

        return resposta.json();
    }

    function normalizar(texto) {
        return String(texto || "")
            .toLowerCase()
            .normalize("NFD")
            .replace(/[\u0300-\u036f]/g, "");
    }

    function renderizarLista() {
        const termo = normalizar($("busca").value);
        const setor = $("filtroSetor").value;

        const lista = empresas.filter(empresa =>
            (!setor || empresa.setor === setor) &&
            (
                !termo ||
                normalizar(empresa.nome).includes(termo) ||
                normalizar(empresa.setor).includes(termo)
            )
        );

        const ul = $("listaEmpresas");
        ul.replaceChildren();

        $("estadoLista").textContent = lista.length
            ? `${lista.length} ${lista.length === 1 ? "empresa" : "empresas"} com dados publicados`
            : "Nenhuma empresa encontrada.";

        for (const empresa of lista) {
            const li = el("li", "cartao");
            const link = el("a", "cartao-link");

            link.href = `/consulta/empresa/${encodeURIComponent(empresa.id)}`;

            const topo = el("div", "cartao-topo");
            const nome = el("div");

            nome.append(
                el("h2", null, empresa.nome),
                el(
                    "p",
                    "setor",
                    `${empresa.setor} · dados de ${empresa.ultimo_ano}`
                )
            );

            topo.append(nome);

            if (empresa.alertas > 0) {
                const selo = el("span", "selo-alerta");

                selo.append(
                    icone("fa-solid fa-triangle-exclamation"),
                    document.createTextNode(
                        ` ${empresa.alertas} ${empresa.alertas === 1 ? "alerta" : "alertas"}`
                    )
                );

                topo.append(selo);
            }

            const dl = el("dl", "cartao-escopos");

            for (const escopo of ESCOPOS) {
                const bloco = el("div");
                const dd = el("dd", null, tco2(empresa.escopos[escopo]));

                dd.append(
                    document.createTextNode(" "),
                    variacao(empresa.variacoes[escopo])
                );

                bloco.append(
                    el("dt", null, escopo),
                    dd
                );

                dl.append(bloco);
            }

            link.append(
                topo,
                dl,
                el("span", "cartao-ver", "Ver evolução e fontes →")
            );

            li.append(link);
            ul.append(li);
        }
    }

    async function iniciarLista() {
        try {
            const [lista, setores] = await Promise.all([
                obter("/api/publico/empresas"),
                obter("/api/publico/setores")
            ]);

            empresas = lista;

            const select = $("filtroSetor");

            for (const setor of setores) {
                const option = el(
                    "option",
                    null,
                    `${setor.nome} (${setor.empresas})`
                );

                option.value = setor.nome;
                select.append(option);
            }

            renderizarLista();

            $("busca").addEventListener("input", renderizarLista);
            select.addEventListener("change", renderizarLista);
        } catch (erro) {
            $("estadoLista").textContent = erro.message;
        }
    }

    function linkFonte(fonte) {
        const link = el("a", "fonte");
        const pagina = fonte.pagina ? `#page=${fonte.pagina}` : "";

        link.href =
            `/api/publico/relatorios/${encodeURIComponent(fonte.id_relatorio)}/pdf${pagina}`;

        link.target = "_blank";
        link.rel = "noopener";

        link.append(
            icone("fa-regular fa-file-pdf"),
            document.createTextNode(
                ` ${fonte.pagina ? `p. ${fonte.pagina}` : "relatório"}`
            )
        );

        link.title =
            `${fonte.relatorio}${fonte.trecho ? `\nTrecho lido: ${fonte.trecho}` : ""}`;

        return link;
    }

    function mensagemGrafico(texto) {
        if (grafico) {
            grafico.destroy();
            grafico = null;
        }

        $("containerGrafico").hidden = true;
        $("estadoGrafico").textContent = texto;
        $("estadoGrafico").hidden = false;
    }

    function desenharGrafico(dados, escopo) {
        if (typeof window.Chart !== "function") {
            mensagemGrafico(
                "Não foi possível carregar a biblioteca do gráfico. Recarregue a página."
            );
            return;
        }

        const pontos = dados.serie
            .filter(ponto =>
                ponto.escopo === escopo &&
                ponto.valor !== null &&
                ponto.valor !== undefined &&
                String(ponto.valor).trim() !== "" &&
                Number.isFinite(Number(ponto.valor))
            )
            .sort((a, b) => Number(a.ano) - Number(b.ano));

        if (!pontos.length) {
            mensagemGrafico(
                "Não há dados disponíveis para gerar o gráfico deste escopo."
            );
            return;
        }

        $("estadoGrafico").hidden = true;
        $("containerGrafico").hidden = false;

        try {
            if (grafico) {
                grafico.destroy();
                grafico = null;
            }

            const canvas = $("graficoEvolucao");
            const existente = window.Chart.getChart(canvas);

            if (existente) {
                existente.destroy();
            }

            grafico = new window.Chart(canvas, {
                type: "bar",
                data: {
                    labels: pontos.map(ponto => String(ponto.ano)),
                    datasets: [
                        {
                            label: `${escopo} (tCO₂e)`,
                            data: pontos.map(ponto => Number(ponto.valor)),
                            backgroundColor: CORES[escopo],
                            borderRadius: 4,
                            maxBarThickness: 80
                        }
                    ]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: {
                            display: false
                        },
                        tooltip: {
                            callbacks: {
                                label: contexto =>
                                    `${numero.format(contexto.parsed.y)} tCO₂e`
                            }
                        }
                    },
                    scales: {
                        x: {
                            grid: {
                                display: false
                            }
                        },
                        y: {
                            beginAtZero: true,
                            ticks: {
                                callback: valor => numero.format(valor)
                            }
                        }
                    }
                }
            });
        } catch (erro) {
            console.error("Erro ao gerar o gráfico de emissões:", erro);

            mensagemGrafico(
                "Não foi possível gerar o gráfico. Os dados continuam disponíveis na tabela."
            );
        }
    }

    function renderizarEmpresa(dados) {
        document.title = `${dados.nome} | Consulta pública de emissões`;

        $("nomeEmpresa").textContent = dados.nome;

        $("setorEmpresa").textContent =
            `Setor: ${dados.setor} · anos disponíveis: ${dados.anos.join(", ")}`;

        $("avisoEmpresa").textContent = dados.aviso;

        const destaques = $("destaques");
        destaques.replaceChildren();

        for (const escopo of ESCOPOS) {
            const card = el("div", "destaque");
            const valor = dados.escopos[escopo];
            const divulgado = valor !== null && valor !== undefined;

            card.append(
                el(
                    "span",
                    "destaque-rotulo",
                    `${escopo} · ${dados.ultimo_ano}`
                ),
                el(
                    "strong",
                    null,
                    divulgado ? numero.format(valor) : "não divulgado"
                ),
                el(
                    "span",
                    "destaque-unidade",
                    divulgado ? "tCO₂e" : ""
                ),
                variacao(dados.variacoes[escopo])
            );

            destaques.append(card);
        }

        const seletor = $("seletorEscopo");
        seletor.replaceChildren();

        const disponiveis = ESCOPOS.filter(escopo =>
            dados.serie.some(ponto => ponto.escopo === escopo)
        );

        disponiveis.forEach((escopo, indice) => {
            const botao = el("button", "chip", escopo);

            botao.type = "button";

            botao.setAttribute(
                "aria-pressed",
                indice === 0 ? "true" : "false"
            );

            botao.addEventListener("click", () => {
                seletor.querySelectorAll("button").forEach(elemento => {
                    elemento.setAttribute("aria-pressed", "false");
                });

                botao.setAttribute("aria-pressed", "true");
                desenharGrafico(dados, escopo);
            });

            seletor.append(botao);
        });

        const corpo = $("tabelaSerie");
        corpo.replaceChildren();

        for (const ponto of [...dados.serie].reverse()) {
            const tr = el("tr");
            const fontes = el("td");

            (ponto.fontes || []).forEach((fonte, indice) => {
                if (indice) {
                    fontes.append(document.createTextNode(" "));
                }

                fontes.append(linkFonte(fonte));
            });

            const tdVariacao = el("td");
            tdVariacao.append(variacao(ponto.variacao));

            if (ponto.nota) {
                tdVariacao.append(
                    el("small", "nota-linha", ponto.nota)
                );
            }

            const tdValor = el(
                "td",
                "num",
                ponto.valor === null || ponto.valor === undefined
                    ? "—"
                    : numero.format(ponto.valor)
            );

            if (ponto.composicao && ponto.composicao !== "total") {
                tdValor.append(
                    el(
                        "small",
                        "nota-linha",
                        `Soma de ${ponto.composicao.replace(/^categorias: /, "")}`
                    )
                );
            }

            tr.append(
                el("td", null, ponto.ano),
                el("td", null, ponto.escopo),
                tdValor,
                tdVariacao,
                fontes
            );

            corpo.append(tr);
        }

        const alertas = $("listaAlertas");
        alertas.replaceChildren();

        if (!dados.alertas.length) {
            alertas.append(
                el(
                    "li",
                    "sem-alerta",
                    "Nenhum aumento acima do limite foi registrado."
                )
            );
        }

        for (const alerta of dados.alertas) {
            const li = el(
                "li",
                `alerta alerta-${alerta.severidade === "alta" ? "alta" : "media"}`
            );

            li.append(
                icone("fa-solid fa-arrow-trend-up"),
                el(
                    "span",
                    null,
                    `${alerta.escopo} subiu ${decimal.format(alerta.percentual)}% em ${alerta.ano} (limite: ${decimal.format(alerta.limiar)}%).`
                )
            );

            alertas.append(li);
        }

        const comparacao = dados.comparacao_setorial;
        const tabela = $("tabelaSetor");
        const corpoSetor = $("corpoSetor");

        corpoSetor.replaceChildren();

        if (!comparacao) {
            $("mensagemSetor").textContent =
                "O setor desta empresa ainda não foi informado.";

            tabela.hidden = true;
        } else {
            $("mensagemSetor").textContent =
                comparacao.mensagem ||
                `Empresas do setor ${comparacao.setor}, no ano mais recente de cada uma. A posição vai da menor para a maior emissão; empresas maiores tendem a emitir mais.`;

            tabela.hidden = comparacao.empresas.length < 2;

            for (const empresa of comparacao.empresas) {
                const tr = el(
                    "tr",
                    empresa.atual ? "linha-atual" : null
                );

                const nome = el("td");

                if (empresa.atual) {
                    nome.append(el("strong", null, empresa.nome));
                } else {
                    const link = el("a", null, empresa.nome);

                    link.href =
                        `/consulta/empresa/${encodeURIComponent(empresa.id)}`;

                    nome.append(link);
                }

                tr.append(
                    nome,
                    el("td", null, empresa.ano)
                );

                for (const escopo of ESCOPOS) {
                    const valor = empresa.escopos[escopo];

                    const td = el(
                        "td",
                        "num",
                        valor === null || valor === undefined
                            ? "—"
                            : numero.format(valor)
                    );

                    if (empresa.posicao && empresa.posicao[escopo]) {
                        td.append(
                            el(
                                "small",
                                "posicao",
                                empresa.posicao[escopo]
                            )
                        );
                    }

                    tr.append(td);
                }

                corpoSetor.append(tr);
            }
        }

        $("visaoLista").hidden = true;
        $("visaoEmpresa").hidden = false;
        $("estadoEmpresa").hidden = true;
        $("conteudoEmpresa").hidden = false;

        requestAnimationFrame(() => {
            if (disponiveis.length) {
                desenharGrafico(dados, disponiveis[0]);
            } else {
                mensagemGrafico(
                    "Não há dados disponíveis para gerar o gráfico."
                );
            }
        });
    }

    async function iniciarEmpresa(id) {
        try {
            const dados = await obter(
                `/api/publico/empresas/${encodeURIComponent(id)}`
            );

            renderizarEmpresa(dados);
        } catch (erro) {
            $("estadoEmpresa").hidden = false;
            $("estadoEmpresa").textContent = erro.message;
        }
    }

    const id = String(raiz.dataset.empresa || "").trim();

    if (id && id !== "None" && id !== "null" && id !== "undefined") {
        iniciarEmpresa(id);
    } else {
        iniciarLista();
    }
})();