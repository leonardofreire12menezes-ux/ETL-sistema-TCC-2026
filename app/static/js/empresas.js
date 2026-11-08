(() => {
    "use strict";

    function iniciarEmpresas() {
        const raiz = document.getElementById("paginaEmpresas");

        if (!raiz || raiz.dataset.inicializado === "true") {
            return;
        }

        raiz.dataset.inicializado = "true";

        const API = "/api/dashboard/empresas";

        const $ = id => raiz.querySelector(`#${id}`);

        const tabela = $("tabelaEmpresas");
        const busca = $("buscarEmpresa");
        const botaoAtualizar = $("btnAtualizarEmpresas");
        const tabelaPrincipal = $("listaEmpresasTabela");
        const vazio = $("semEmpresas");

        const numeroBR = new Intl.NumberFormat("pt-BR", {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        });

        const inteiroBR = new Intl.NumberFormat("pt-BR", {
            maximumFractionDigits: 0
        });

        let empresas = [];
        let carregando = false;
        let dadosCarregados = false;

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

        function numero(valor) {
            if (
                valor === null ||
                valor === undefined ||
                typeof valor === "boolean" ||
                (
                    typeof valor === "string" &&
                    !valor.trim()
                ) ||
                !["string", "number"].includes(typeof valor)
            ) {
                return null;
            }

            const convertido = Number(valor);

            return Number.isFinite(convertido)
                ? convertido
                : null;
        }

        function formatarNumero(valor) {
            const convertido = numero(valor);

            return convertido === null
                ? "—"
                : numeroBR.format(convertido);
        }

        function normalizar(valor) {
            return String(valor ?? "")
                .trim()
                .toLowerCase()
                .normalize("NFD")
                .replace(/[\u0300-\u036f]/g, "");
        }

        function nomeEmpresa(empresa) {
            return empresa.razao_social ||
                empresa.nome ||
                "Empresa não informada";
        }

        function setorEmpresa(empresa) {
            if (typeof empresa.setor === "string") {
                return empresa.setor || "Não informado";
            }

            return empresa.setor?.nome || "Não informado";
        }

        async function carregarEmpresas() {
            if (carregando) {
                return;
            }

            carregando = true;
            dadosCarregados = false;

            busca.disabled = true;
            botaoAtualizar.disabled = true;
            vazio.hidden = true;

            tabelaPrincipal.setAttribute(
                "aria-busy",
                "true"
            );

            $("totalEmpresas").textContent = "—";

            $("contadorEmpresas").textContent =
                "Carregando empresas…";

            mostrarEstado(
                "carregando",
                "Carregando empresas",
                "Consultando os dados cadastrados."
            );

            const controlador = new AbortController();

            const timer = setTimeout(
                () => controlador.abort(),
                20000
            );

            try {
                const resposta = await fetch(API, {
                    credentials: "same-origin",
                    cache: "no-store",
                    signal: controlador.signal,
                    headers: {
                        Accept: "application/json"
                    }
                });

                if (
                    resposta.status === 401 ||
                    resposta.redirected
                ) {
                    throw new Error(
                        "Sua sessão expirou. Entre novamente no sistema."
                    );
                }

                if (resposta.status === 403) {
                    throw new Error(
                        "Sua conta não tem permissão para consultar as empresas."
                    );
                }

                if (!resposta.ok) {
                    throw new Error(
                        "Não foi possível consultar as empresas."
                    );
                }

                const tipo = resposta.headers.get(
                    "content-type"
                ) || "";

                if (!tipo.includes("application/json")) {
                    throw new Error(
                        "O servidor retornou uma resposta inesperada."
                    );
                }

                const dados = await resposta.json();

                if (
                    !Array.isArray(dados) ||
                    dados.some(item => (
                        !item ||
                        typeof item !== "object" ||
                        Array.isArray(item)
                    ))
                ) {
                    throw new Error(
                        "A lista de empresas retornou em formato inválido."
                    );
                }

                empresas = dados;
                dadosCarregados = true;
                busca.disabled = false;

                aplicarBusca();

            } catch (erro) {
                const mensagem = erro.name === "AbortError"
                    ? "O servidor demorou para responder. Tente novamente."
                    : erro instanceof TypeError
                        ? "Não foi possível conectar ao servidor."
                        : erro.message;

                mostrarEstado(
                    "erro",
                    "Não foi possível carregar as empresas",
                    mensagem
                );

                $("contadorEmpresas").textContent =
                    "Consulta indisponível";

            } finally {
                clearTimeout(timer);

                carregando = false;
                botaoAtualizar.disabled = false;

                tabelaPrincipal.setAttribute(
                    "aria-busy",
                    "false"
                );
            }
        }

        function aplicarBusca() {
            if (!dadosCarregados) {
                return;
            }

            const termo = normalizar(busca.value);

            const resultado = empresas.filter(empresa => (
                normalizar(nomeEmpresa(empresa)).includes(termo) ||
                normalizar(setorEmpresa(empresa)).includes(termo)
            ));

            renderizarEmpresas(resultado);

            $("totalEmpresas").textContent =
                inteiroBR.format(resultado.length);

            $("rotuloQuantidade").textContent =
                resultado.length === 1
                    ? "empresa"
                    : "empresas";

            $("contadorEmpresas").textContent = termo
                ? `${resultado.length} de ${empresas.length} empresas`
                : `${empresas.length} ${
                    empresas.length === 1
                        ? "empresa cadastrada"
                        : "empresas cadastradas"
                }`;
        }

        function criarValor(valor, total = false) {
            const celula = elemento("td");

            const texto = elemento(
                "span",
                total
                    ? "valor-emissao valor-emissao-total"
                    : "valor-emissao",
                formatarNumero(valor)
            );

            celula.appendChild(texto);

            return celula;
        }

        function renderizarEmpresas(lista) {
            tabela.replaceChildren();
            vazio.hidden = lista.length > 0;

            if (!lista.length) {
                const buscando = Boolean(
                    busca.value.trim()
                );

                $("tituloSemEmpresas").textContent = buscando
                    ? "Nenhuma empresa encontrada"
                    : "Nenhuma empresa cadastrada";

                $("descricaoSemEmpresas").textContent = buscando
                    ? "Tente pesquisar outro nome ou setor."
                    : "As empresas cadastradas aparecerão nesta lista.";

                return;
            }

            const fragmento = document.createDocumentFragment();

            lista.forEach(empresa => {
                const linha = elemento("tr");

                const nome = nomeEmpresa(empresa);
                const setor = setorEmpresa(empresa);

                const empresaCell = elemento("td");

                const identidade = elemento(
                    "div",
                    "empresa-identidade"
                );

                const avatar = elemento(
                    "span",
                    "empresa-avatar",
                    nome.trim().charAt(0).toUpperCase() || "E"
                );

                avatar.setAttribute(
                    "aria-hidden",
                    "true"
                );

                const textos = elemento(
                    "div",
                    "empresa-identidade-texto"
                );

                const nomeEl = elemento(
                    "span",
                    "empresa-nome",
                    nome
                );

                nomeEl.title = nome;

                const idEl = elemento(
                    "span",
                    "empresa-id",
                    `ID: ${empresa.id ?? "—"}`
                );

                textos.append(nomeEl, idEl);
                identidade.append(avatar, textos);
                empresaCell.appendChild(identidade);

                const setorCell = elemento("td");

                const setorEl = elemento(
                    "span",
                    "empresa-setor",
                    setor
                );

                setorEl.title = setor;
                setorCell.appendChild(setorEl);

                const relatoriosCell = elemento("td");

                const quantidade = numero(
                    empresa.relatorios
                );

                relatoriosCell.appendChild(
                    elemento(
                        "span",
                        "empresa-relatorios",
                        quantidade === null
                            ? "—"
                            : inteiroBR.format(quantidade)
                    )
                );

                linha.append(
                    empresaCell,
                    setorCell,
                    relatoriosCell,
                    criarValor(empresa.emissoes_totais, true),
                    criarValor(empresa.escopo_1),
                    criarValor(empresa.escopo_2),
                    criarValor(empresa.escopo_3)
                );

                fragmento.appendChild(linha);
            });

            tabela.appendChild(fragmento);
        }

        function mostrarEstado(tipo, titulo, descricao) {
            tabela.replaceChildren();
            vazio.hidden = true;

            const linha = elemento("tr");

            const celula = elemento(
                "td",
                "empresas-estado-cell"
            );

            celula.colSpan = 7;

            const estado = elemento(
                "div",
                "empresas-estado"
            );

            estado.dataset.tipo = tipo;
            estado.setAttribute("role", "status");

            const caixaIcone = elemento(
                "span",
                "empresas-estado-icone"
            );

            caixaIcone.appendChild(
                icone(
                    tipo === "erro"
                        ? "fa-solid fa-exclamation"
                        : "fa-solid fa-spinner empresas-girando"
                )
            );

            estado.append(
                caixaIcone,
                elemento("h3", "", titulo),
                elemento("p", "", descricao)
            );

            if (tipo === "erro") {
                const tentar = elemento(
                    "button",
                    "empresas-tentar-novamente",
                    "Tentar novamente"
                );

                tentar.type = "button";

                tentar.addEventListener(
                    "click",
                    carregarEmpresas
                );

                estado.appendChild(tentar);
            }

            celula.appendChild(estado);
            linha.appendChild(celula);
            tabela.appendChild(linha);
        }

        busca.addEventListener(
            "input",
            aplicarBusca
        );

        botaoAtualizar.addEventListener(
            "click",
            carregarEmpresas
        );

        carregarEmpresas();
    }

    if (document.readyState === "loading") {
        document.addEventListener(
            "DOMContentLoaded",
            iniciarEmpresas
        );
    } else {
        iniciarEmpresas();
    }

    window.addEventListener(
        "pageshow",
        iniciarEmpresas
    );
})();